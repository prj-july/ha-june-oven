"""Asynchronous client and pairing flow for June ovens."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import secrets
import ssl
import time
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse

from aiohttp import (
    ClientError,
    ClientResponse,
    ClientSession,
    ClientSSLError,
    ClientWebSocketResponse,
    WSMsgType,
    WSServerHandshakeError,
)

from .const import DEFAULT_MODES, NO_RESTART_MODES
from .cooklog import CookRecorder, utcnow
from .protocol import (
    JUNE_APP_VERSION,
    JUNE_CLIENT_ID,
    JUNE_CLIENT_SECRET,
    JUNE_PLATFORM_VERSION,
    JUNE_USER_AGENT,
    MC_ACK,
    MC_CAMERA,
    MC_CANCEL,
    MC_CANCELLED,
    MC_DEVICE_STATE,
    MC_KEEPALIVE,
    MC_NOTIFICATION,
    MC_PAIRING_INFO,
    MC_PAIRING_INVALIDATED,
    MC_PLAN,
    MC_PLAN_STARTED,
    MC_PREHEAT,
    MC_SET_TEMPERATURE,
    MC_SET_TIMER,
    MC_TELEMETRY,
    MC_TEMPERATURE,
    PHASE_IDLE,
    PROJECT_JULY_CA,
    CookPlan,
    JuneEndpoints,
    OrderGenerator,
    PreheatWatch,
    SrpServer,
    build_endpoints,
    build_shown_code,
    build_signed_frame,
    cook_phase,
    fahrenheit_to_celsius,
    fahrenheit_to_millic,
    find_long_base64,
    millic_to_celsius,
    parse_cook_plan,
    parse_cook_progress,
    parse_eta_status,
    parse_status,
)

_LOGGER = logging.getLogger(__name__)

REQUEST_TIMEOUT = 15
COMMAND_TIMEOUT = 6
PAIRING_TIMEOUT = 5 * 60
CAMERA_WAKE_SECONDS = 20
CAMERA_WAKE_INTERVAL = 15.0
TRIGGER_PULSE_SECONDS = 30
TRUSTED_CAMERA_HOSTS = {"api.junelife.com", "june-api.s3.amazonaws.com"}

# How long to wait for the oven to report the plan of a cook that was just
# started, before sending a timer for it (see JuneClient._await_running_plan).
PLAN_START_TIMEOUT = 3.0
# How long a start waits for its own plan report before the REST status and
# the replaced cook's plan count again (see JuneClient._apply_plan).
PLAN_START_HOLD = 10.0

# aiohttp's per-request ``ssl`` value: True verifies against the system store,
# False skips verification, and a context trusts a specific CA.
SSLOption = ssl.SSLContext | bool


class JuneError(Exception):
    """Base error for the June API."""


class JuneAuthenticationError(JuneError):
    """June rejected the companion credentials."""


class JuneConnectionError(JuneError):
    """June's cloud or the local server could not be reached."""


class JuneCertificateError(JuneConnectionError):
    """The server's TLS certificate was not trusted."""


class JuneNotLocalServerError(JuneError):
    """The endpoint answered, but it is not a Project July local server."""


class JuneCommandError(JuneError):
    """The oven rejected or did not acknowledge a command."""


class JunePairingNotReady(JuneError):
    """The oven has not finished pairing yet."""


@dataclass(slots=True)
class JuneIdentity:
    """Persistent per-oven companion identity."""

    oven_id: str
    device_id: str
    device_name: str
    password: str
    ed25519_seed_hex: str
    access_token: str
    refresh_token: str
    client_id: str = JUNE_CLIENT_ID
    client_secret: str = JUNE_CLIENT_SECRET

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> JuneIdentity:
        """Construct an identity from config-entry data."""
        return cls(
            oven_id=str(data["oven_id"]),
            device_id=str(data["device_id"]),
            device_name=str(data["device_name"]),
            password=str(data["password"]),
            ed25519_seed_hex=str(data["ed25519_seed_hex"]),
            access_token=str(data.get("access_token", "")),
            refresh_token=str(data.get("refresh_token", "")),
            client_id=str(data.get("client_id", JUNE_CLIENT_ID)),
            client_secret=str(data.get("client_secret", JUNE_CLIENT_SECRET)),
        )

    def as_dict(self) -> dict[str, str]:
        """Return serializable config-entry data."""
        return asdict(self)


@dataclass(slots=True)
class JuneState:
    """Latest state retained in memory for Home Assistant entities."""

    # Normalized to "online", "offline", or "unknown".
    connection_state: str = "unknown"
    active: bool = False
    current_temp_c: float | None = None
    target_temp_c: float | None = None
    # The primitive or program name the oven reports, such as "bake" or "proof".
    cook_mode: str | None = None
    plan_id: int = 0
    cook_phase: str = PHASE_IDLE
    progress_percent: float | None = None
    cook_elapsed_s: float | None = None
    probe_temp_c: float | None = None
    probe_present: bool | None = None
    probe_target_c: float | None = None
    # Time left on the oven's timer, and whether its estimate has settled.
    cook_time_remaining_s: float | None = None
    eta_status: str | None = None
    # When the last cook finished on its own (not cancelled).
    last_cook_completed: datetime | None = None
    ready: bool = False
    done: bool = False
    # When the oven last sent its readings.
    telemetry_at: datetime | None = None
    snapshot_url: str | None = None
    last_ack_status: str | None = None

    @property
    def online(self) -> bool:
        """Return whether June reports the oven online."""
        return self.connection_state == "online"


TokenCallback = Callable[[JuneIdentity], None]
UpdateCallback = Callable[[JuneState], None]
CookCallback = Callable[[dict[str, Any]], None]


class JuneClient:
    """Long-lived June cloud client."""

    def __init__(
        self,
        session: ClientSession,
        identity: JuneIdentity,
        *,
        endpoints: JuneEndpoints | None = None,
        ssl_option: SSLOption = True,
        token_callback: TokenCallback | None = None,
        update_callback: UpdateCallback | None = None,
    ) -> None:
        self.session = session
        self.identity = identity
        self.endpoints = endpoints or build_endpoints()
        self._ssl = ssl_option
        self.state = JuneState()
        self.token_callback = token_callback
        self.update_callback = update_callback
        self._orders = OrderGenerator()
        # A timer must name the plan of the running cook.  A start or the end
        # of a cook clears this, the oven's next plan report sets it, and
        # _await_running_plan waits for it.
        self.plan_start_timeout = PLAN_START_TIMEOUT
        self.plan_start_hold = PLAN_START_HOLD
        self._plan_current = False
        # While a start waits for its plan (until this monotonic time), the
        # cook it replaces can still report its own; see _apply_plan.
        self._start_until = 0.0
        self._replaced_plan: int | None = None
        # The mode HA started and is running: only such a cook is restarted
        # when the oven refuses a temperature change.
        self._started_mode: str | None = None
        self._ws: ClientWebSocketResponse | None = None
        self._ws_task: asyncio.Task[None] | None = None
        self._keepalive_task: asyncio.Task[None] | None = None
        self._pulse_tasks: dict[str, asyncio.Task[None]] = {}
        self._pending: dict[int, asyncio.Future[str | None]] = {}
        self._connected = asyncio.Event()
        self._stopped = False
        self._last_cancelled = False
        self._presentation: str | None = None
        self._label_type: str | None = None
        self._preheat = PreheatWatch()
        self._command_lock = asyncio.Lock()
        self._last_camera_wake = 0.0
        self._recorder = CookRecorder()
        # Called with each finished cook's record (see cooklog.py).
        self.cook_callback: CookCallback | None = None

    def set_update_callback(self, callback: UpdateCallback) -> None:
        """Set the callback used for push updates."""
        self.update_callback = callback

    async def async_refresh_token(self) -> None:
        """Mint a fresh seven-day bearer token by re-registering the device."""
        body = {
            "password": self.identity.password,
            "device_id": self.identity.device_id,
            "client_id": self.identity.client_id,
            "client_secret": self.identity.client_secret,
            "device_type": "companion",
            "device_name": self.identity.device_name,
            "platform": "android",
            "version": JUNE_APP_VERSION,
            "platform_version": JUNE_PLATFORM_VERSION,
        }
        try:
            async with asyncio.timeout(REQUEST_TIMEOUT):
                async with self.session.post(
                    f"{self.endpoints.api_url}/2/devices/register",
                    json=body,
                    headers={"User-Agent": JUNE_USER_AGENT},
                    ssl=self._ssl,
                ) as response:
                    payload = await self._checked_json(response, "Token refresh")
        except JuneError:
            raise
        except ClientSSLError as err:
            raise JuneCertificateError(f"Token refresh failed: {err}") from err
        except (TimeoutError, ClientError) as err:
            raise JuneConnectionError(f"Token refresh failed: {err}") from err

        token = payload.get("token")
        if not isinstance(token, dict) or not isinstance(
            token.get("access_token"), str
        ):
            raise JuneError("June returned an invalid token response")
        self.identity.access_token = token["access_token"]
        refresh_token = token.get("refresh_token")
        if isinstance(refresh_token, str):
            self.identity.refresh_token = refresh_token
        if self.token_callback:
            self.token_callback(self.identity)

    async def async_fetch_status(self, *, retry_auth: bool = True) -> JuneState:
        """Fetch the oven's REST status snapshot."""
        url = (
            f"{self.endpoints.messaging_url}/1/messaging/device/"
            f"{self.identity.oven_id}/status"
        )
        try:
            async with asyncio.timeout(REQUEST_TIMEOUT):
                async with self.session.get(
                    url, headers=self._authorization_headers(), ssl=self._ssl
                ) as response:
                    if response.status == 401 and retry_auth:
                        response.release()
                        await self.async_refresh_token()
                        return await self.async_fetch_status(retry_auth=False)
                    payload = await self._checked_json(response, "Status")
        except JuneError:
            raise
        except (TimeoutError, ClientError) as err:
            raise JuneConnectionError(f"Status failed: {err}") from err

        self._apply_status(payload)
        self._notify()
        return self.state

    def async_start_websocket(self) -> None:
        """Start the persistent messaging connection."""
        if self._ws_task and not self._ws_task.done():
            return
        self._stopped = False
        self._ws_task = asyncio.create_task(
            self._websocket_runner(), name="june-oven-websocket"
        )

    async def async_stop(self) -> None:
        """Stop background work and settle pending commands."""
        self._stopped = True
        self._connected.clear()
        tasks = [
            task
            for task in (
                self._keepalive_task,
                self._ws_task,
                *self._pulse_tasks.values(),
            )
            if task is not None
        ]
        for task in tasks:
            task.cancel()
        if self._ws is not None:
            await self._ws.close()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._ws = None
        self._ws_task = None
        self._keepalive_task = None
        self._pulse_tasks.clear()
        for future in self._pending.values():
            if not future.done():
                future.set_result(None)
        self._pending.clear()

    async def async_preheat(
        self, mode: str, temperature_f: float, plan_index: int | None = None
    ) -> None:
        """Start a cook/preheat and require a success acknowledgement."""
        self._last_cancelled = False
        payload: dict[str, Any] = {
            "primitive_type": mode,
            "temperature_cavity": fahrenheit_to_millic(temperature_f),
        }
        if plan_index is not None:
            # Toast level - 1, or grill heat; without it the oven runs its default plan.
            payload["plan_index"] = plan_index
        # A start replaces any running cook, so its plan id no longer applies.
        was_current = self._plan_current
        self._replaced_plan = (
            self.state.plan_id if was_current and self.state.active else None
        )
        self._plan_current = False
        self._start_until = time.monotonic() + self.plan_start_hold
        status = await self._async_send_command(MC_PREHEAT, payload)
        if status is not None and status != "success":
            # Refused outright: whatever was running still is, under its plan.
            # An unanswered start may still have gone through, so it waits on.
            self._start_until = 0.0
            self._plan_current = was_current
        self._require_success(status, "start cook")
        self._started_mode = mode
        self.state.cook_mode = mode
        self.state.target_temp_c = fahrenheit_to_celsius(temperature_f)
        self.state.done = False
        self._notify()

    async def async_cancel(self) -> None:
        """Cancel the active cook."""
        self._last_cancelled = True
        plan_id = self.state.plan_id
        if self._start_pending:
            # Just after a start, stop the new cook by its own plan once the
            # oven reports it, rather than by the plan it replaced.
            running = await self._await_running_plan()
            if running is not None:
                plan_id = running
        status = await self._async_send_command(MC_CANCEL, {"plan_id": plan_id})
        if status not in ("success", "not-allowed"):
            self._last_cancelled = False
            self._require_success(status, "cancel cook")

    async def async_set_target_f(self, temperature_f: float, mode: str) -> None:
        """Set a target, changing an active cook in place when the oven allows."""
        if not self.state.active:
            self.state.target_temp_c = fahrenheit_to_celsius(temperature_f)
            self._notify()
            return
        plan_id = await self._await_running_plan()
        if plan_id is None:
            raise JuneCommandError(
                "The oven has not reported the running cook yet; "
                "the temperature was not changed."
            )
        status = await self._async_send_command(
            MC_SET_TEMPERATURE,
            {
                "plan_id": plan_id,
                "temperature_cavity": fahrenheit_to_millic(temperature_f),
            },
        )
        if status == "success":
            self.state.target_temp_c = fahrenheit_to_celsius(temperature_f)
            self._notify()
            return
        # Restart only after a definite refusal (a timeout may still have
        # applied the change), and only a cook that a start of this mode can
        # replace: a remote start (plan 0, or one HA made), not a program from
        # the oven's screen that shares the mode's name (proof runs as plan
        # 114), and not a mode whose temperature is the plan's own.
        restartable = (
            mode in DEFAULT_MODES
            and mode not in NO_RESTART_MODES
            and (plan_id == 0 or self._started_mode == mode)
        )
        if status is None or not restartable:
            self._require_success(status, "change the temperature")
        await self.async_cancel()
        await asyncio.sleep(0.4)
        await self.async_preheat(mode, temperature_f)

    async def async_set_mode(
        self, mode: str, temperature_f: float, plan_index: int | None = None
    ) -> None:
        """Select a cook mode, restarting an active cook if needed.

        ``plan_index`` is the toast level - 1 or the grill heat, as for a start.
        """
        self.state.cook_mode = mode
        if not self.state.active:
            self.state.target_temp_c = fahrenheit_to_celsius(temperature_f)
            self._notify()
            return
        self._notify()
        await self.async_cancel()
        await asyncio.sleep(0.4)
        await self.async_preheat(mode, temperature_f, plan_index)

    @property
    def _start_pending(self) -> bool:
        """A start is still waiting for the oven to report its plan."""
        return time.monotonic() < self._start_until

    async def _await_running_plan(self) -> int | None:
        """Return the plan id of the running cook, waiting out the start.

        The oven acknowledges a start (10020) before it reports the cook's plan
        (10014/10018).  A timer sent in that window carries the previous plan id
        or none at all, and the oven then applies it to the wrong plan;
        cancelling that cook afterwards reboots the oven (seen 2026-10-11:
        11006 arrived 5 ms after the start ack with plan_id 0 while the running
        reheat plan was id 2, and the first 11004 rebooted the oven).  The
        companion app only sets its timer once the cook is running.

        A cook that was already running when HA restarts it (a new mode from
        the card) stays active throughout, so being active is not enough: the
        plan has to have been reported since the last start.
        """
        deadline = time.monotonic() + self.plan_start_timeout
        while not (self.state.active and self._plan_current):
            if time.monotonic() >= deadline:
                return None
            await asyncio.sleep(0.05)
        return self.state.plan_id

    async def async_set_timer(self, minutes: float) -> None:
        """Set the oven's native cook timer on the cook that is running."""
        plan_id = await self._await_running_plan()
        if plan_id is None:
            raise JuneCommandError(
                "The oven has not reported a running cook yet; the timer was not set."
            )
        status = await self._async_send_command(
            MC_SET_TIMER,
            {"plan_id": plan_id, "duration": round(minutes * 60_000)},
        )
        self._require_success(status, "set timer")

    async def async_add_cook_time(self, minutes: float) -> None:
        """Extend a running timer by ``minutes``.

        Sends 11006 with the time left plus the extra time. Whether the oven
        reads ``duration`` as time left or as the step's total is unverified;
        read as a total, this shortens the cook rather than lengthening it.
        """
        remaining = self.state.cook_time_remaining_s
        if not self.state.active or remaining is None:
            raise JuneCommandError("No timer is running")
        plan_id = await self._await_running_plan()
        if plan_id is None:
            raise JuneCommandError(
                "The oven has not reported the running cook yet; no time was added."
            )
        status = await self._async_send_command(
            MC_SET_TIMER,
            {
                "plan_id": plan_id,
                "duration": round(remaining * 1000 + minutes * 60_000),
            },
        )
        self._require_success(status, "add cook time")

    async def async_wake_camera(self) -> bool:
        """Wake the interior camera for a short viewing window (local only).

        The oven only powers the camera while it cooks, so an idle live view
        has to ask the local server to capture frames. Calls inside the wake
        window are throttled; the server drops the camera on its own.
        """
        if not self.endpoints.local:
            return False
        if self.state.active:
            return True
        now = time.monotonic()
        if now - self._last_camera_wake < CAMERA_WAKE_INTERVAL:
            return True
        url = (
            f"{self.endpoints.api_url}/internal/camera/on?seconds={CAMERA_WAKE_SECONDS}"
        )
        try:
            async with asyncio.timeout(COMMAND_TIMEOUT):
                async with self.session.post(url, ssl=self._ssl) as response:
                    if response.status != 200:
                        _LOGGER.debug(
                            "Camera wake failed with HTTP %s", response.status
                        )
                        return False
                    await response.read()
        except (TimeoutError, ClientError) as err:
            _LOGGER.debug("Camera wake failed: %s", err)
            return False
        self._last_camera_wake = now
        return True

    async def async_fetch_camera_image(self, *, wake: bool = False) -> bytes | None:
        """Fetch the most recent trusted camera image."""
        if wake and self.endpoints.local and not self.state.active:
            await self.async_wake_camera()
        url = self._camera_url(self.state.snapshot_url)
        if not url:
            # An idle oven pushes no frames, so no snapshot URL was learned;
            # the local server always serves the last still under this path.
            url = self.endpoints.local_media_url(
                "https://api.junelife.com/media/prod/images/latest.jpg"
            )
        if not url:
            return None
        # Local images come from the configured server; cloud images may come
        # from S3, which must be verified against the system store.
        ssl_option = self._ssl if self.endpoints.local else True
        try:
            async with asyncio.timeout(8):
                async with self.session.get(
                    url, allow_redirects=False, ssl=ssl_option
                ) as response:
                    if response.status != 200:
                        return None
                    try:
                        content_length = int(
                            response.headers.get("Content-Length", "0")
                        )
                    except ValueError:
                        content_length = 0
                    if content_length > 10 * 1024 * 1024:
                        raise JuneError("June camera response is too large")
                    image = await response.read()
                    if len(image) > 10 * 1024 * 1024:
                        raise JuneError("June camera response is too large")
                    return image
        except (TimeoutError, ClientError) as err:
            _LOGGER.debug("Camera image fetch failed: %s", err)
            return None

    async def _websocket_runner(self) -> None:
        attempt = 0
        while not self._stopped:
            try:
                await self._websocket_once()
                attempt = 0
            except asyncio.CancelledError:
                raise
            except WSServerHandshakeError as err:
                if err.status == 401:
                    try:
                        await self.async_refresh_token()
                    except JuneError as refresh_err:
                        _LOGGER.warning("June token renewal failed: %s", refresh_err)
                else:
                    _LOGGER.debug("June WebSocket handshake failed: %s", err)
            except (ClientError, JuneError) as err:
                _LOGGER.debug("June WebSocket disconnected: %s", err)
            finally:
                self._connected.clear()
                self._ws = None
                if self._keepalive_task:
                    self._keepalive_task.cancel()
                    await asyncio.gather(self._keepalive_task, return_exceptions=True)
                    self._keepalive_task = None
            if self._stopped:
                break
            attempt += 1
            delay = min(120, 2 ** min(attempt - 1, 7))
            await asyncio.sleep(delay)

    async def _websocket_once(self) -> None:
        async with self.session.ws_connect(
            self.endpoints.ws_url,
            headers={
                **self._authorization_headers(),
                "User-Agent": JUNE_USER_AGENT,
            },
            heartbeat=20,
            compress=0,
            ssl=self._ssl,
        ) as websocket:
            self._ws = websocket
            self._connected.set()
            self._keepalive_task = asyncio.create_task(
                self._keepalive_loop(), name="june-oven-keepalive"
            )
            async for message in websocket:
                if message.type == WSMsgType.TEXT:
                    self._handle_message(message.data)
                elif message.type in (
                    WSMsgType.CLOSE,
                    WSMsgType.CLOSED,
                    WSMsgType.ERROR,
                ):
                    break

    async def _keepalive_loop(self) -> None:
        while not self._stopped:
            try:
                await self._async_send_frame(MC_KEEPALIVE, {})
            except JuneError:
                return
            await asyncio.sleep(7)

    async def _async_send_frame(
        self,
        code: int,
        data: Mapping[str, Any],
        *,
        expect_ack: bool = False,
    ) -> tuple[int, asyncio.Future[str | None] | None]:
        try:
            async with asyncio.timeout(15):
                await self._connected.wait()
        except TimeoutError as err:
            raise JuneConnectionError("June messaging socket is not connected") from err
        websocket = self._ws
        if websocket is None or websocket.closed:
            raise JuneConnectionError("June messaging socket is not connected")
        order = self._orders.next()
        frame = build_signed_frame(self.identity.as_dict(), code, data, order)
        future: asyncio.Future[str | None] | None = None
        if expect_ack:
            future = asyncio.get_running_loop().create_future()
            self._pending[order] = future
        try:
            await websocket.send_str(frame)
        except Exception:
            self._pending.pop(order, None)
            raise
        return order, future

    async def _async_send_command(
        self, code: int, data: Mapping[str, Any]
    ) -> str | None:
        async with self._command_lock:
            order, future = await self._async_send_frame(code, data, expect_ack=True)
            assert future is not None
            try:
                async with asyncio.timeout(COMMAND_TIMEOUT):
                    return await future
            except TimeoutError:
                return None
            finally:
                self._pending.pop(order, None)

    def _handle_message(self, raw_message: str) -> None:
        try:
            frame = json.loads(raw_message)
        except json.JSONDecodeError:
            return
        if not isinstance(frame, dict):
            return
        code = frame.get("message_code")
        data = frame.get("data")
        if not isinstance(data, dict):
            data = {}

        if code == MC_ACK and isinstance(data.get("request_order"), int):
            future = self._pending.get(data["request_order"])
            if future and not future.done():
                status = data.get("status")
                self.state.last_ack_status = status if isinstance(status, str) else None
                future.set_result(self.state.last_ack_status)
            return

        # Frames are applied in receive order. Their "time" is the oven's clock,
        # which can read 2022 until it syncs, so it is never used for timing.
        if code == MC_TELEMETRY:
            self._apply_telemetry(data)
        elif code == MC_CAMERA:
            candidate = self._camera_url(
                data.get("image_url") or data.get("signed_url")
            )
            if candidate:
                self.state.snapshot_url = candidate
        elif code in (MC_PLAN_STARTED, MC_PLAN, MC_TEMPERATURE):
            self._apply_plan(parse_cook_plan(data), started=code == MC_PLAN_STARTED)
        elif code == MC_NOTIFICATION:
            if self._preheat.notification(data):
                self._start_pulse("ready")
        elif code == MC_CANCELLED:
            if data.get("type") == "cancelled":
                self._last_cancelled = True
        elif code == MC_DEVICE_STATE:
            self._apply_active(data.get("state") == "active")
        else:
            return
        # Every frame handled above comes from the oven, so it is connected.
        self.state.connection_state = "online"
        self._notify()

    def _apply_status(self, payload: Mapping[str, Any]) -> None:
        status = parse_status(payload)
        if status.online is not None:
            self.state.connection_state = "online" if status.online else "offline"
        if status.device_state is not None:
            self._apply_active(status.device_state == "active")
        self._apply_plan(status.cook_plan, polled=True)

    def _apply_plan(
        self, plan: CookPlan | None, *, started: bool = False, polled: bool = False
    ) -> None:
        # june-local keeps serving the last plan after a cook ends.
        if plan is None or not self.state.active:
            return
        if (
            self._start_pending
            and not started
            and (polled or plan.plan_id == self._replaced_plan)
        ):
            # A start is waiting for its plan, and this is (or may be) the cook
            # it replaces: its telemetry comes about every second, and the REST
            # status serves the last plan it knew.  Taken for the new cook's,
            # a timer would name the old plan (the v0.5.16 reboot).
            return
        self._recorder.plan(plan.name, plan.plan_id, plan.session_id)
        if plan.plan_id is not None:
            self.state.plan_id = plan.plan_id
            self._plan_current = True
            self._start_until = 0.0
        if plan.name is not None:
            self.state.cook_mode = plan.name
        if plan.target_millic is not None:
            self.state.target_temp_c = millic_to_celsius(plan.target_millic)
        self.state.probe_target_c = (
            millic_to_celsius(plan.probe_target_millic)
            if plan.probe_target_millic is not None
            else None
        )
        self._presentation = plan.presentation_type
        if self._preheat.plan(plan):
            self._start_pulse("ready")

    def _apply_telemetry(self, data: Mapping[str, Any]) -> None:
        self.state.telemetry_at = utcnow()
        sensor_data = data.get("sensor_data")
        if isinstance(sensor_data, dict):
            cavity = sensor_data.get("cavity")
            if isinstance(cavity, (int, float)):
                self.state.current_temp_c = millic_to_celsius(cavity)
            probe = sensor_data.get("probe")
            if isinstance(probe, list):
                self.state.probe_present = bool(probe)
                reading = next(
                    (
                        entry.get("value")
                        for entry in probe
                        if isinstance(entry, dict)
                        and isinstance(entry.get("value"), (int, float))
                    ),
                    None,
                )
                self.state.probe_temp_c = (
                    millic_to_celsius(reading) if reading is not None else None
                )

        progress = parse_cook_progress(data.get("cook_state_data"))
        if progress is not None and self.state.active:
            self.state.progress_percent = progress.percent
            self.state.cook_elapsed_s = (
                progress.elapsed_ms / 1000 if progress.elapsed_ms is not None else None
            )
            self.state.cook_time_remaining_s = (
                progress.remaining_ms / 1000
                if progress.remaining_ms is not None
                else None
            )
            self._label_type = progress.label_type
        if self.state.active and "eta" in data:
            self.state.eta_status = parse_eta_status(data.get("eta"))
        self._apply_plan(parse_cook_plan(data.get("cook_plan_data")))

    def _apply_active(self, active: bool) -> None:
        was_active = self.state.active
        self.state.active = active
        if active and not was_active:
            self._last_cancelled = False
            self.state.done = False
            self.state.ready = False
            self._recorder.start(utcnow())
        elif not active:
            self._plan_current = False
            self._started_mode = None
            self._recorder.idle()
        if was_active and not active:
            record = self._recorder.finish(
                self.state, utcnow(), cancelled=self._last_cancelled
            )
            if record is not None and self.cook_callback is not None:
                try:
                    self.cook_callback(record)
                except Exception:  # history must never break updates
                    _LOGGER.exception("Could not save the cook to the history")
            if not self._last_cancelled:
                self.state.last_cook_completed = datetime.now(UTC)
                self._start_pulse("done")
            self.state.plan_id = 0
            self.state.progress_percent = None
            self.state.cook_elapsed_s = None
            self.state.cook_time_remaining_s = None
            self.state.eta_status = None
            self.state.probe_target_c = None
            self._presentation = None
            self._label_type = None
            # Oven-screen programs cannot be restarted by name; let the climate
            # entity fall back to its configured defaults.
            if self.state.cook_mode not in DEFAULT_MODES:
                self.state.cook_mode = None
                self.state.target_temp_c = None

    def _start_pulse(self, field: str) -> None:
        if field == "ready":
            self._recorder.ready(utcnow())
        setattr(self.state, field, True)
        existing = self._pulse_tasks.get(field)
        if existing:
            existing.cancel()
        self._pulse_tasks[field] = asyncio.create_task(
            self._reset_pulse(field), name=f"june-oven-{field}-pulse"
        )

    async def _reset_pulse(self, field: str) -> None:
        try:
            await asyncio.sleep(TRIGGER_PULSE_SECONDS)
            setattr(self.state, field, False)
            self._notify()
        except asyncio.CancelledError:
            raise
        finally:
            if self._pulse_tasks.get(field) is asyncio.current_task():
                self._pulse_tasks.pop(field, None)

    def _notify(self) -> None:
        self.state.cook_phase = cook_phase(
            self.state.active, self._presentation, self._label_type
        )
        self._recorder.observe(self.state, utcnow())
        if self.update_callback:
            self.update_callback(self.state)

    def _authorization_headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.identity.access_token}"}

    @staticmethod
    async def _checked_json(response: ClientResponse, operation: str) -> dict[str, Any]:
        if response.status == 401:
            raise JuneAuthenticationError(f"{operation}: unauthorized")
        if response.status < 200 or response.status >= 300:
            await response.read()
            raise JuneError(f"{operation} failed with HTTP {response.status}")
        payload = await response.json(content_type=None)
        if not isinstance(payload, dict):
            raise JuneError(f"{operation} returned invalid JSON")
        return payload

    @staticmethod
    def _require_success(status: str | None, operation: str) -> None:
        if status != "success":
            raise JuneCommandError(
                f"June could not {operation}: {status or 'no acknowledgement'}"
            )

    def _camera_url(self, candidate: Any) -> str | None:
        """Return a camera URL that is safe to fetch, or None."""
        if self.endpoints.local:
            return self.endpoints.local_media_url(candidate)
        if not isinstance(candidate, str):
            return None
        parsed = urlparse(candidate)
        if parsed.scheme == "https" and parsed.hostname in TRUSTED_CAMERA_HOSTS:
            return candidate
        return None


def create_ssl_option(
    verify_ssl: bool, ca_cert: str = "", *, local: bool = False
) -> SSLOption:
    """Build the TLS setting for a server.

    A pasted CA certificate trusts only that CA, such as a Project July
    per-install CA. Without one, a local server is trusted through the system
    store or the Project July installer's default CA, and June's cloud through
    the system store only. This loads certificates, so call it from an
    executor. Raises ssl.SSLError or ValueError for an unusable certificate.
    """
    if not verify_ssl:
        return False
    if ca_cert.strip():
        return ssl.create_default_context(cadata=ca_cert.strip())
    if not local:
        return True
    context = ssl.create_default_context()
    context.load_verify_locations(cadata=PROJECT_JULY_CA)
    return context


async def async_check_local_server(
    session: ClientSession,
    endpoints: JuneEndpoints,
    ssl_option: SSLOption = True,
) -> None:
    """Confirm a local endpoint is a reachable, trusted Project July server."""
    try:
        async with asyncio.timeout(REQUEST_TIMEOUT):
            async with session.get(endpoints.status_url, ssl=ssl_option) as response:
                if response.status != 200:
                    await response.read()
                    raise JuneNotLocalServerError(
                        f"Status check returned HTTP {response.status}"
                    )
                payload = await response.json(content_type=None)
    except JuneError:
        raise
    except ClientSSLError as err:
        raise JuneCertificateError(f"Status check failed: {err}") from err
    except (TimeoutError, ClientError) as err:
        raise JuneConnectionError(f"Status check failed: {err}") from err
    except ValueError as err:
        raise JuneNotLocalServerError("Status check returned invalid JSON") from err
    if not isinstance(payload, dict) or payload.get("server") != "june-local":
        raise JuneNotLocalServerError("The endpoint is not a june-local server")


class JunePairingSession:
    """One self-contained PIN pairing session."""

    def __init__(
        self,
        session: ClientSession,
        device_name: str,
        timezone: str = "UTC",
        *,
        endpoints: JuneEndpoints | None = None,
        ssl_option: SSLOption = True,
    ) -> None:
        self.session = session
        self.device_name = device_name
        self.timezone = timezone
        self.endpoints = endpoints or build_endpoints()
        self._ssl = ssl_option
        self.shown_code: str | None = None
        self.identity: JuneIdentity | None = None
        self.error: JuneError | None = None
        self._registration: dict[str, str] | None = None
        self._server_code: str | None = None
        self._srp: SrpServer | None = None
        self._signing_key: Any = None
        self._encryption_key: Any = None
        self._ws: ClientWebSocketResponse | None = None
        self._listen_task: asyncio.Task[None] | None = None
        self._completion_task: asyncio.Task[None] | None = None
        self._deadline_task: asyncio.Task[None] | None = None
        self._finished = asyncio.Event()

    async def async_begin(self) -> str:
        """Register a companion, open messaging, and return the display PIN."""
        from nacl.public import PrivateKey
        from nacl.signing import SigningKey

        self._registration = await self._async_register_device()
        self._signing_key = SigningKey.generate()
        self._encryption_key = PrivateKey.generate()
        try:
            self._ws = await self.session.ws_connect(
                self.endpoints.ws_url,
                headers={
                    "Authorization": (f"Bearer {self._registration['access_token']}"),
                    "User-Agent": JUNE_USER_AGENT,
                },
                heartbeat=20,
                compress=0,
                ssl=self._ssl,
            )
        except ClientSSLError as err:
            raise JuneCertificateError(
                f"Could not open June pairing socket: {err}"
            ) from err
        except (TimeoutError, ClientError) as err:
            raise JuneConnectionError(
                f"Could not open June pairing socket: {err}"
            ) from err
        self._listen_task = asyncio.create_task(
            self._async_listen(), name="june-oven-pairing-listener"
        )
        try:
            self._server_code = await self._async_request_pairing_code()
            self.shown_code = build_shown_code(self._server_code)
            self._srp = SrpServer(self.shown_code)
            self._deadline_task = asyncio.create_task(
                self._async_deadline(), name="june-oven-pairing-timeout"
            )
        except Exception:
            await self.async_close()
            raise
        return self.shown_code

    async def async_wait_paired(self, wait_seconds: float = 12) -> JuneIdentity:
        """Wait briefly for pairing, allowing a config flow to retry."""
        try:
            async with asyncio.timeout(wait_seconds):
                await self._finished.wait()
        except TimeoutError as err:
            raise JunePairingNotReady("The oven has not finished pairing yet") from err
        if self.error:
            raise self.error
        if not self.identity:
            raise JunePairingNotReady("The oven has not finished pairing yet")
        return self.identity

    async def async_close(self) -> None:
        """Close sockets and background tasks."""
        current = asyncio.current_task()
        tasks = [
            task
            for task in (
                self._listen_task,
                self._completion_task,
                self._deadline_task,
            )
            if task is not None and task is not current
        ]
        for task in tasks:
            task.cancel()
        if self._ws is not None:
            await self._ws.close()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._ws = None

    async def _async_register_device(self) -> dict[str, str]:
        device_id = secrets.token_hex(16)
        password = secrets.token_hex(16)
        body = {
            "password": password,
            "device_id": device_id,
            "client_id": JUNE_CLIENT_ID,
            "client_secret": JUNE_CLIENT_SECRET,
            "device_type": "companion",
            "device_name": self.device_name,
            "platform": "android",
            "version": JUNE_APP_VERSION,
            "platform_version": JUNE_PLATFORM_VERSION,
        }
        try:
            async with asyncio.timeout(REQUEST_TIMEOUT):
                async with self.session.post(
                    f"{self.endpoints.api_url}/2/devices/register",
                    json=body,
                    headers={"User-Agent": JUNE_USER_AGENT},
                    ssl=self._ssl,
                ) as response:
                    payload = await JuneClient._checked_json(
                        response, "Device registration"
                    )
        except JuneError:
            raise
        except ClientSSLError as err:
            raise JuneCertificateError(f"Device registration failed: {err}") from err
        except (TimeoutError, ClientError) as err:
            raise JuneConnectionError(f"Device registration failed: {err}") from err
        token = payload.get("token")
        if not isinstance(token, dict) or not isinstance(
            token.get("access_token"), str
        ):
            raise JuneError("June returned an invalid registration response")
        return {
            "device_id": device_id,
            "password": password,
            "access_token": token["access_token"],
            "refresh_token": str(token.get("refresh_token", "")),
        }

    async def _async_request_pairing_code(self) -> str:
        assert self._registration is not None
        try:
            async with asyncio.timeout(REQUEST_TIMEOUT):
                async with self.session.post(
                    f"{self.endpoints.api_url}/2/devices/pairing",
                    ssl=self._ssl,
                    headers={
                        "Authorization": (
                            f"Bearer {self._registration['access_token']}"
                        ),
                        "User-Agent": JUNE_USER_AGENT,
                    },
                ) as response:
                    payload = await JuneClient._checked_json(
                        response, "Pairing-code request"
                    )
        except JuneError:
            raise
        except (TimeoutError, ClientError) as err:
            raise JuneConnectionError(f"Pairing-code request failed: {err}") from err
        pin = payload.get("pin")
        if not isinstance(pin, dict) or not isinstance(pin.get("code"), str):
            raise JuneError("June returned an invalid pairing code")
        return pin["code"]

    async def _async_listen(self) -> None:
        assert self._ws is not None
        try:
            async for message in self._ws:
                if message.type != WSMsgType.TEXT:
                    continue
                try:
                    frame = json.loads(message.data)
                except json.JSONDecodeError:
                    continue
                if not isinstance(frame, dict):
                    continue
                if frame.get("message_code") == MC_PAIRING_INVALIDATED:
                    self._fail(
                        JuneError(
                            "The oven invalidated pairing. Confirm it is "
                            "idle, closed, online, and retry."
                        )
                    )
                    return
                if (
                    frame.get("message_code") == MC_PAIRING_INFO
                    and self._completion_task is None
                ):
                    public_a = find_long_base64(frame.get("data"))
                    if public_a:
                        self._completion_task = asyncio.create_task(
                            self._async_complete_pairing(public_a),
                            name="june-oven-pairing-completion",
                        )
        except asyncio.CancelledError:
            raise
        except (ClientError, JuneError) as err:
            self._fail(JuneConnectionError(f"Pairing socket failed: {err}"))

    async def _async_complete_pairing(self, public_a: str) -> None:
        from nacl.secret import SecretBox

        assert self._registration is not None
        assert self._server_code is not None
        assert self._srp is not None
        try:
            secret = self._srp.calculate_secret(public_a)
            key = hashlib.blake2b(secret, digest_size=32).digest()
            signing_public = self._signing_key.verify_key.encode()
            encryption_public = bytes(self._encryption_key.public_key)
            companion_info = {
                "companion_id": self._registration["device_id"],
                "companion_name": self.device_name,
                "public_signing_key": base64.b64encode(signing_public).decode(),
                "public_encryption_key": base64.b64encode(encryption_public).decode(),
                "timezone": self.timezone,
                "platform": "Android",
            }
            nonce = secrets.token_bytes(24)
            encrypted = bytes(
                SecretBox(key).encrypt(
                    json.dumps(companion_info, separators=(",", ":")).encode(),
                    nonce,
                )
            )
            body = {
                "key_info": {
                    "salt": self._srp.salt_base64,
                    "B": self._srp.public_base64,
                    "companion_info": base64.b64encode(encrypted).decode(),
                }
            }
            async with asyncio.timeout(REQUEST_TIMEOUT):
                async with self.session.post(
                    (
                        f"{self.endpoints.api_url}/2/devices/pairing/"
                        f"{self._server_code}/companion"
                    ),
                    json=body,
                    ssl=self._ssl,
                    headers={
                        "Authorization": (
                            f"Bearer {self._registration['access_token']}"
                        ),
                        "User-Agent": JUNE_USER_AGENT,
                    },
                ) as response:
                    await JuneClient._checked_json(
                        response, "Companion key registration"
                    )
            await self._async_wait_for_association()
        except asyncio.CancelledError:
            raise
        except JuneError as err:
            self._fail(err)
        except (TimeoutError, ClientError, ValueError) as err:
            self._fail(JuneConnectionError(f"Pairing failed: {err}"))

    async def _async_wait_for_association(self) -> None:
        assert self._registration is not None
        for attempt in range(20):
            await asyncio.sleep(min(30, 3 * (2 ** min(attempt, 4))))
            try:
                async with asyncio.timeout(REQUEST_TIMEOUT):
                    async with self.session.get(
                        (
                            f"{self.endpoints.api_url}/2/devices/"
                            f"{self._registration['device_id']}/associated"
                        ),
                        ssl=self._ssl,
                        headers={
                            "Authorization": (
                                f"Bearer {self._registration['access_token']}"
                            ),
                            "User-Agent": JUNE_USER_AGENT,
                        },
                    ) as response:
                        if response.status >= 500 or response.status == 429:
                            await response.read()
                            continue
                        payload = await JuneClient._checked_json(
                            response, "Association status"
                        )
            except (TimeoutError, ClientError):
                continue
            devices = payload.get("devices")
            if not isinstance(devices, list):
                continue
            oven = next(
                (
                    device
                    for device in devices
                    if isinstance(device, dict)
                    and isinstance(device.get("oven_id"), str)
                ),
                None,
            )
            if not oven:
                continue
            self.identity = JuneIdentity(
                oven_id=oven["oven_id"],
                device_id=self._registration["device_id"],
                device_name=self.device_name,
                password=self._registration["password"],
                ed25519_seed_hex=bytes(self._signing_key).hex(),
                access_token=self._registration["access_token"],
                refresh_token=self._registration["refresh_token"],
            )
            self._finished.set()
            await self.async_close()
            return
        self._fail(
            JunePairingNotReady("Timed out waiting for the oven to finish pairing")
        )

    async def _async_deadline(self) -> None:
        await asyncio.sleep(PAIRING_TIMEOUT)
        self._fail(JunePairingNotReady("Pairing session timed out"))
        await self.async_close()

    def _fail(self, error: JuneError) -> None:
        if self._finished.is_set():
            return
        self.error = error
        self._finished.set()
        asyncio.create_task(self.async_close(), name="june-oven-pairing-cleanup")
