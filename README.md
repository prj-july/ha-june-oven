# June Oven for Home Assistant

[![Release](https://img.shields.io/github/v/release/prj-july/ha-june-oven)](https://github.com/prj-july/ha-june-oven/releases)
[![Validate](https://github.com/prj-july/ha-june-oven/actions/workflows/validate.yml/badge.svg)](https://github.com/prj-july/ha-june-oven/actions/workflows/validate.yml)
[![License: MIT](https://img.shields.io/github/license/prj-july/ha-june-oven)](LICENSE)
[![Home Assistant 2025.1+](https://img.shields.io/badge/Home%20Assistant-2025.1%2B-41BDF5)](https://www.home-assistant.io/)

An unofficial Home Assistant custom integration for pairing with, monitoring,
and controlling June ovens. It pairs as a companion with an oven running the
[Project July](https://project-july.org) local server, or with June's cloud,
with no Homebridge, Apple HomeKit, June account login, or extracted app
credentials required.

This is the [Project July](https://project-july.org) edition of the
integration, maintained by Project July. To put `june-local` on your oven, see
the [Project July setup guide](https://project-july.org/setup/).

<p align="center">
  <a href="https://project-july.org/card/#start"><img src="https://project-july.org/card/img/review.gif" width="640" alt="Animation of the July Oven dashboard card: tapping Bake opens the review at 350 °F; the slider is dragged to 425, then the number is tapped and 400 typed in; Start preheating is pressed and the card switches to Preheating, with the temperature climbing."></a>
</p>
<p align="center">
  <sub>The <b>July Oven</b> dashboard card comes with the integration. <a href="https://project-july.org/card/">See every screen</a> · <a href="https://project-july.org/clients#home-assistant">Other ways to control your oven</a></sub>
</p>

[![Open your Home Assistant instance and add this repository to HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=prj-july&repository=ha-june-oven&category=integration)

> [!WARNING]
> This integration can start a real heating appliance remotely. Begin testing
> at a low temperature with the oven attended and unobstructed. Verify that
> **Turn off** works before creating any automation that starts cooking.

> [!IMPORTANT]
> This project uses an unofficial, reverse-engineered cloud API. June or Weber
> may change or discontinue the service without notice. The software and
> protocol checks pass, but broader physical-oven validation is still needed.

## Contents

- [What you get](#what-you-get)
- [Features](#features)
- [Requirements and limitations](#requirements-and-limitations)
- [Installation](#installation)
- [Pairing the oven](#pairing-the-oven)
- [Project July local server](#project-july-local-server)
- [Configuration](#configuration)
- [Entities and controls](#entities-and-controls)
- [July Oven dashboard card](#july-oven-dashboard-card)
- [Automations](#automations)
- [Troubleshooting](#troubleshooting)
- [Diagnostics, privacy, and security](#diagnostics-privacy-and-security)
- [Removing the integration](#removing-the-integration)
- [Development and contributing](#development-and-contributing)
- [About Project July](#about-project-july)
- [Credits and license](#credits-and-license)

## What you get

A June oven device in Home Assistant, with a climate entity, sensors and the
interior camera, and a dashboard card drawn like the oven's own glass screen.
The pictures below are the card; the
[card guide on project-july.org](https://project-july.org/card/) walks
through every screen.

<table>
<tr>
<td width="50%" valign="top"><a href="https://project-july.org/card/#home"><img src="https://project-july.org/card/img/home.png" alt="The card's home screen while the oven is off: the Kitchen oven's icon and name, the time 6:30, and tiles for Bake, Roast, Broil, Air fry, Toast, Grill, Pizza and Reheat."></a><br><b>Home screen.</b> The oven's clock and cook modes. Tap a mode, set the temperature, start preheating.</td>
<td width="50%" valign="top"><a href="https://project-july.org/card/#cook"><img src="https://project-july.org/card/img/cooking.png" alt="The card while cooking: 12:30 left, a progress bar, Done at 6:42 PM, Bake 400 °F with the food at 128°, the live camera picture, +1, +5 and +10 minute buttons, and a red Stop."></a><br><b>While it cooks.</b> Time left, the live camera, add-time buttons and a Stop that's always in the same place.</td>
</tr>
<tr>
<td colspan="2" valign="top"><a href="https://project-july.org/card/#sizes"><img src="https://project-july.org/card/img/wall-probe.png" alt="The wall tablet layout: the food at 131° against a 145° target, Roast at 350 °F for 21 minutes, the live camera, and a graph of the oven and food temperatures since the cook began."></a><br><b>Wall tablet.</b> Big enough to read across the kitchen, with the oven and food-probe temperatures graphed under the camera.</td>
</tr>
<tr>
<td width="50%" valign="top"><a href="https://project-july.org/card/#camera"><img src="https://project-july.org/card/img/camera.gif" alt="Animation: tapping the small camera picture opens the camera window over the whole card with a red LIVE label; tapping × closes it again."></a><br><b>Camera.</b> Tap the picture for a larger window, up to 15 pictures a second.</td>
<td width="50%" valign="top"><a href="https://project-july.org/card/#history"><img src="https://project-july.org/card/img/history.png" alt="The cook history for the Kitchen oven: six cooks, each with a picture, mode, temperature, time and a Done or Stopped label, with Export and Clear history buttons."></a><br><b>History.</b> Every cook with its last picture, temperature curve and outcome. Export it as a spreadsheet.</td>
</tr>
<tr>
<td width="50%" valign="top"><a href="https://project-july.org/card/#ovens"><img src="https://project-july.org/card/img/multi.png" alt="One card for three ovens: Kitchen cooking in full, Garage preheating to 280° in a row with its own Stop, and Studio off as a small button."></a><br><b>Several ovens.</b> One card for every oven, each with its own icon and its own Stop.</td>
<td width="50%" valign="top"><a href="https://project-july.org/card/#sizes"><img src="https://project-july.org/card/img/light-home.png" alt="The home screen in the light theme: dark text on a white card, with orange-red cook mode tiles."></a><br><b>Light or dark.</b> The oven's dark glass, a light theme, or follow your Home Assistant theme.</td>
</tr>
<tr>
<td colspan="2" valign="top"><a href="https://project-july.org/card/#sizes"><img src="https://project-july.org/card/img/compact-cooking.png" alt="The compact layout in one row: the camera picture, 12:30, Cooking, Done at 6:42 PM, and Stop."></a><br><b>Compact.</b> One row for a busy dashboard.</td>
</tr>
</table>

Home Assistant is one of several ways to use a June oven running Project
July. The [clients page](https://project-july.org/clients) lists the others,
including the Project July app for Android and iPhone.

## Features

- Native Home Assistant config flow with an eight-digit oven pairing code.
- Climate entity with current temperature, target temperature, on/off, and
  cook-mode presets.
- Connectivity, preheat-ready, and cook-done binary sensors.
- Food-probe temperature, cook-progress, cook-phase, and elapsed-time sensors.
- Interior-camera snapshots while the oven is cooking.
- A cook history: every cook's mode or program, times, temperatures, food
  probe, timer, outcome and last camera picture, kept in Home Assistant and
  shown on the card.
- A bundled dashboard card, **July Oven**, styled after the oven's own glass
  screen. It needs no separate install.
- Works with a Project July local server by oven hostname or IP address.
- Live WebSocket telemetry with a periodic status fallback.
- Signed command acknowledgements, automatic token renewal, and reconnects.
- Multiple ovens by adding the integration once per oven.
- Downloadable diagnostics with credentials and camera URLs redacted.

## Requirements and limitations

| Requirement | Details |
| --- | --- |
| Home Assistant | Version 2025.1 or newer |
| Oven | A June oven running the Project July local server, or connected to June's cloud |
| Network | Home Assistant can reach the oven on the LAN (Project July), or has internet access (June cloud) |
| Pairing access | Physical access to the oven's **Connect** screen |
| Distribution | HACS custom repository or manual installation |

With an oven address configured, Home Assistant talks only to the Project
July server on your network; no internet access is needed. Without an oven
address it uses June's cloud, and monitoring and control depend on that
service, the oven's internet connection, and Home Assistant's internet
connection.

Additional behavior to know:

- Target temperatures range from 100 °F to 500 °F in 5 °F steps.
- Supported cook presets are **Bake**, **Roast**, **Broil**, **Air fry**, and
  **Toast**. A program started on the oven's touchscreen, such as **Proof**,
  is shown as the preset while it runs.
- Changing the temperature during an active cook is applied in place. If the
  oven refuses, a cook started from one of the presets above is cancelled and
  restarted at the new temperature; other programs are left running. Changing
  the cook mode always cancels and restarts the cook.
- The camera is June's native still-image feed, approximately one frame per
  second while cooking. It is not continuous video or recording.
- The integration does not expose June's guided recipes or food-recognition
  features.

## Installation

### Option 1: HACS (recommended)

HACS is not bundled with Home Assistant. If needed, install and configure it
using the [official HACS instructions](https://hacs.xyz/docs/use/download/download/).

#### Add this custom repository

Use the button below and follow the prompt:

[![Open your Home Assistant instance and add this repository to HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=prj-july&repository=ha-june-oven&category=integration)

Or add it manually:

1. Open **HACS** in the Home Assistant sidebar.
2. Open the three-dot menu in the upper-right corner.
3. Select **Custom repositories**.
4. Enter `https://github.com/prj-july/ha-june-oven`.
5. Select **Integration** as the category, then select **Add**.
6. Search for **June Oven** and open its details page.
7. Select **Download** and choose the latest release.
8. Restart Home Assistant when HACS reports **Pending restart**.

After restarting, continue with [Pairing the oven](#pairing-the-oven).

### Option 2: Manual installation

1. Download the
   [latest release](https://github.com/prj-july/ha-june-oven/releases/latest).
2. Extract the release archive.
3. Copy the extracted `custom_components/june_oven` directory into the
   `custom_components` directory inside your Home Assistant configuration.
4. Confirm the resulting path is:

   ```text
   config/
   └── custom_components/
       └── june_oven/
           ├── __init__.py
           ├── manifest.json
           └── ...
   ```

5. Restart Home Assistant.

Do not copy the repository's outer directory into `custom_components`; Home
Assistant must see `custom_components/june_oven/manifest.json`.

### Updating

With HACS, install the offered update from **Settings → Updates** or select
**Redownload** from the repository menu, then restart Home Assistant.

For a manual installation, replace the existing
`custom_components/june_oven` directory with the directory from the new
release and restart Home Assistant. Do not delete the integration from
**Devices & services** during a normal update; doing so removes its pairing
credentials.

## Pairing the oven

Pairing creates a private June companion identity for Home Assistant.

1. In Home Assistant, open **Settings → Devices & services**.
2. Select **Add integration** and search for **June Oven**.
3. Enter:

   - **Oven name**: the companion and device name, such as `Kitchen June`.
   - **Oven address**: the oven's name, such as `june.local`, or its IP
     address. Leave empty to use June's cloud. See
     [Project July local server](#project-july-local-server).
   - **Verify TLS certificate** and **CA certificate (PEM)**: how Home
     Assistant trusts the oven's certificate. Leave them as they are for the
     standard install.
   - **Default cook mode**: the mode used when turning the climate entity on.
   - **Default temperature**: the initial target, from 100 °F to 500 °F.

4. On the oven, swipe left twice from the home screen and select **Connect**.
   If connected devices are already listed, select **+**.
5. Enter the eight-digit code shown by Home Assistant.
6. Wait for the oven to accept the pairing.
7. Return to Home Assistant and select **Submit**. If pairing is still being
   processed, wait a few seconds and submit again.

The pairing session expires after approximately five minutes. If it expires,
cancel the Home Assistant flow and start again to receive a new code.

To add another oven, repeat these steps. Each oven receives an independent
companion identity and Home Assistant device.

## Project July local server

[Project July](https://project-july.org) runs `june-local` on the oven itself,
answering the same REST and WebSocket routes June's cloud used. To install it,
follow the [setup guide](https://project-july.org/setup/) or the full
[installer guide](https://project-july.org/installer/); the
[clients page](https://project-july.org/clients#home-assistant) compares Home
Assistant with the other ways to control the oven. The integration derives
every URL from the one **Oven address**, in the same way as the Project July
phone build:

| Purpose | URL |
| --- | --- |
| REST API and messaging | `https://<address>` |
| WebSocket | `wss://<address>/1/messaging/websocket/companion` |
| Server check | `https://<address>/local/status` |
| Camera stills | `https://<address>/media/...` |

Accepted address forms:

| You enter | Home Assistant uses |
| --- | --- |
| `june.local` | `https://june.local` |
| `june2.local`, `june3.local` | `https://june2.local`, `https://june3.local`: more ovens on the standard install |
| `api.junelife.com`, `messaging.junelife.com` | the same names, when your network's DNS sends them to the oven |
| `192.168.1.75` | `https://192.168.1.75` |
| `192.168.1.75:8443` | `https://192.168.1.75:8443` |
| `fe80::1` | `https://[fe80::1]` |
| `http://192.168.1.75` | `http://192.168.1.75`, the oven's plain port 80 |

Before pairing, and whenever the address changes, Home Assistant checks
`/local/status` and continues only if the server reports `june-local`.

### Trusting the oven's certificate

Certificates are optional: any address works over the plain port, and
commands are signed either way.

- **Standard install: nothing to do.** The installer's default certificate
  comes from the Project July CA (`*.junelife.com`), which the integration
  has built in, like the Project July apps. Enter the oven as `june.local`
  (or `june2.local`, `june3.local`), or as `api.junelife.com` or
  `messaging.junelife.com` if your DNS sends those to the oven, and keep
  **Verify TLS certificate** on. The integration trusts this CA only for the
  oven address you enter, never for June's cloud.
- **Custom install** (*Install with your own CA*): paste that install's
  `ca.crt` into **CA certificate (PEM)** and keep **Verify TLS certificate**
  on. Home Assistant then trusts only that CA for the oven.
- **Use the plain port** by entering `http://<oven-ip>`. This needs no
  certificate and is not encrypted. Pairing stays SRP-protected and commands
  stay signed.
- **Turn off Verify TLS certificate.** The connection stays encrypted and
  commands stay signed, but anyone on your network could impersonate the
  oven's server.

With **Verify TLS certificate** on, the address must be a name in the oven's
certificate. The standard certificate names `june.local`, `api.junelife.com`
and `messaging.junelife.com` (or `june2.local`, `june3.local` for further
ovens), and an IP address only if the installer was given one. An IP address
that isn't in the certificate fails the check; use the name, or `http://`.
[Certificates, explained](https://project-july.org/setup/#certificates) on
project-july.org covers both installs.

## Configuration

To change the oven address, certificate settings, default cook mode, default
temperature, or the cook history settings:

1. Open **Settings → Devices & services**.
2. Find **June Oven**.
3. Select **Configure**.
4. Change the settings and select **Submit**.

The integration reloads and reconnects immediately. Changing the address,
for example after the oven gets a new IP address, keeps the existing pairing;
you do not need to pair again. Pointing an existing entry at a different
oven's server does not work; add that oven as a new integration instead.

The defaults are used when a cook does not already have a selected target or
mode. They do not automatically start the oven.

### Cook history

**Keep a cook history** (on by default) records every cook when it ends, in
Home Assistant's storage, so it survives restarts and every browser sees the
same list. Each record has:

- the mode, or the June program or food name the oven reports (for example
  *Proof*), and the June plan number for programs;
- start and end time, length, how long preheating took, and whether it finished
  or was stopped early;
- the target temperature (every change during the cook), the hottest the oven
  got, and a temperature curve (a reading every 30 seconds, thinned for long
  cooks);
- the June food probe's final and highest reading and its target, and the
  timer, when used.

**Save a picture with each cook** (on by default) saves the camera's last
picture of the cook in the media folder, under **Media › june_oven**. The
newest 200 cooks per oven are kept; older ones, and their pictures, are
deleted. Turning history off stops recording but keeps the saved cooks until
you clear them on the card.

None of the captured cooks so far show June identifying the food itself, so
the history records the program name the oven sends. If the oven does name a
recognized food in a cook plan, it shows up there.

Each finished cook also fires a `june_oven_cook_finished` event with the
record (without the temperature curve), plus `config_entry_id`, `device_id`
and `picture_path`. See [Automations](#automations).

## Entities and controls

Entity IDs depend on the name assigned during pairing. Use the entity picker
in Home Assistant instead of relying on the examples below.

| Entity | Type | Purpose |
| --- | --- | --- |
| Oven | Climate | Start or cancel cooking, select a mode, and set target temperature |
| Connectivity | Binary sensor | On while Home Assistant hears from the oven. While it is off, its `last_known` attribute holds what the oven was last doing |
| Preheat ready | Binary sensor | Pulses on for 30 seconds when the oven finishes preheating |
| Cook done | Binary sensor | Pulses on for 30 seconds after a cook ends without cancellation |
| Food probe | Sensor | Latest connected probe temperature |
| Cook progress | Sensor | Progress reported by the oven, 0-100%: preheat progress while preheating |
| Cook phase | Sensor | Idle, preheating, preheated (holding temperature for food), or cooking |
| Cook time elapsed | Sensor | Cooking time reported by the oven; empty while preheating |
| Time remaining | Sensor | Time left on the oven's timer; empty when no timer runs |
| Food probe target | Sensor | The food temperature the current cook step is aiming for |
| Last cook completed | Sensor | When the last cook finished on its own (not cancelled) |
| Interior | Camera | Latest signed interior-camera still |

### Climate entity

The climate entity provides two HVAC modes:

- **Heat** starts the selected cook preset at the selected target temperature.
- **Off** sends a cook-cancellation command.

Changing the target while the oven is active asks the oven to change the
running cook, keeping its timer and progress. If the oven refuses, a cook
started from a preset is cancelled and restarted at the new target, and any
timer or progress associated with the original cook may be lost. Changing the
preset while the oven is active always cancels and restarts the cook.

While a program started on the oven's touchscreen runs, the climate entity
shows it as the preset. **Heat** starts the configured default mode instead
after such a program ends.

### Adding time

The **June Oven: Add cook time** action (`june_oven.add_cook_time`) extends a
running timer by 1-60 minutes. It targets the oven's climate entity:

```yaml
action: june_oven.add_cook_time
target:
  entity_id: climate.kitchen_oven
data:
  minutes: 5
```

It sends the oven's timer command with the time left plus the extra minutes.
The oven's reading of that command has not been verified on every firmware. If
the oven treats it as the cook's total time, the cook gets shorter instead of
longer, never longer than asked. Check the **Time remaining** sensor after the
first use.

### Stopping at a food temperature

The June probe has its own target on the oven. For another thermometer, such
as a Combustion probe, Home Assistant can turn the oven off when the food
reaches a target. Turn it on in the card under **Settings → Food target →
Stop at target**, or with the **June Oven: Set food stop** action:

```yaml
action: june_oven.set_food_stop
target:
  entity_id: climate.kitchen_oven
data:
  enabled: true
  sensor: sensor.combustion_core_temperature
  target: 145
```

It acts while the oven is cooking, not while it preheats, and stays on for
every cook until you turn it off. If the oven doesn't stop, Home Assistant
keeps trying until the cook ends and shows a notification. It needs the
thermometer and the oven to be reachable, so stay nearby.

### Ready and done events

**Preheat ready** turns on when the oven reports that preheating finished and
it is holding temperature until food goes in. It fires once per cook.

**Preheat ready** and **Cook done** are deliberately short-lived binary
sensors. Each remains on for 30 seconds so it can trigger an automation, then
resets automatically.

**Cook done** is not emitted when Home Assistant knows the cook was manually
cancelled.

## July Oven dashboard card

The integration serves a dashboard card, **July Oven**, and loads it on every
dashboard. There is no resource to add and nothing to install from HACS.
After updating the integration, reload the browser tab once.

For a walkthrough with pictures and animations of every screen, see the
[July Oven card guide](docs/card-guide/README.md), also on
[project-july.org/card](https://project-july.org/card/).

Add it from the card picker (search for "July Oven"), or in YAML:

```yaml
type: custom:july-oven-card
entity: climate.kitchen_oven
```

| Option | Default | What it does |
| --- | --- | --- |
| `entity` | required | The oven's climate entity |
| `icon` | `oven` | The oven's icon, which also shows whether it is on: one of `oven`, `kitchen`, `house`, `garage`, `basement`, `apartment`, `cabin`, `patio`, `office`, `camper`, `bread`, `star`, or any `mdi:` icon |
| `entities` | none | More ovens for the same card, as entity IDs or as `{entity, icon, name}`. The oven that is heating gets the full card; other heating ovens get a row with their own Stop; ovens that are off share one row of small buttons |
| `theme` | `dark` | `dark`, the oven's own glass; `light`; or `auto`, which follows your Home Assistant theme |
| `display_mode` | `auto` | `auto` picks the layout from the card's size; or `standard`, `wall` (wall tablets read from across the room), `compact` (one row) |
| `name` | device or area name | The name shown on the card |
| `load_fonts` | `true` | Loads Barlow from Google Fonts; set `false` to use system fonts |
| `camera_fps` | `15` | Pictures per second in the camera window: `1`, `5`, `10` or `15`. `1` is the stock June app's rate |
| `columns` | `auto` | Cook mode columns on the home screen: `auto` or `1`–`7` |
| `rows` | `auto` | Cook mode rows: `auto` or `1`–`3`; modes that don't fit go on more pages |
| `scale` | `100` | Card size in percent, `80`–`150`: text, buttons and spacing |
| `icon_size` | `large` | Cook mode tiles: `small`, `medium`, `large` or `fill` (as big as the layout allows) |
| `hide_name` | `true` | Tucks the oven's name into its icon 5 seconds after the card loads |
| `clock` | `auto` | The idle clock: `auto` follows your language, or `12` / `24` |
| `mode_order` | `oven` | Cook mode tiles in the oven's order, or `used`: most used first, counting the cooks started from the card on that oven in that browser |
| `probe` | none | Another thermometer's temperature sensor to use for food temperature instead of the June probe, for example a [Combustion](https://github.com/legrego/homeassistant-combustion) probe's `Core Temperature` (per oven in `entities`: `probe:`; `food_sensor` is the same for every oven) |
| `food_target` | none | That thermometer's target, in the card's unit. The card shows the food against it |
| `food_auto_stop` | `false` | Turn the oven off when the food reaches `food_target`. Home Assistant does it, so no card needs to be open; see [Stopping at a food temperature](#stopping-at-a-food-temperature) |

`theme`, `camera_fps`, `hide_name`, `clock`, `mode_order`, `columns`, `rows`, `scale`, `icon_size`, `food_target`, `food_auto_stop` and every oven's icon and food probe can also be
changed from the card's own **Settings** tile. Those choices are kept in that
browser; the YAML values are the starting point. The exception is Stop at
target: once it is on, its thermometer and target are kept in Home Assistant,
and every card shows those.

Several ovens, each with its own icon:

```yaml
type: custom:july-oven-card
entity: climate.kitchen_oven
icon: kitchen
entities:
  - entity: climate.garage_oven
    icon: garage
  - entity: climate.studio_oven
    icon: mdi:home-city
    name: Studio
```

The visual editor offers up to four ovens, each with an icon, under **More
ovens**. Tap another oven's row or button to show it in full, or tap the
oven's icon for a menu of every June oven in Home Assistant. The card
remembers the oven you picked in that browser. With more than one oven, Start
and Stop always name the oven they act on.

Sizes on a sections dashboard:

- **Standard:** 12 × 6.
- **Wall tablet:** full width × 8.
- **Panel view:** the card fills the view, down to the bottom of the window.
- **Compact:** 12 × 1. **Start…** opens the cook modes and their review in a
  window.
- **Several ovens:** one extra row per oven.

What the card does:

- **Oven icon:** lights orange while the oven heats and white (the text
  colour) while it is off. On the home screen with the cook modes, the name
  beside it tucks into the icon after 5 seconds and comes back when you hover
  over it; during a cook the name always shows. Tap the icon for the oven
  menu.
- **Status:** shows the oven's state in words, with a mark and colour:
  preheating, ready, cooking, done, or offline. The large number is the
  temperature, or the time left while a timer runs.
- **Stop:** the red **Stop** always sits at the top right and is never
  confirmed.
- **Add time:** **+1 / +5 / +10 min** appear only while a timer runs.
- **Temperature graph (wall tablet):** while the oven heats, a graph under the
  camera shows the oven temperature and, with the probe in, the food
  temperature since the cook began (at most the last hour), with the target as
  a dashed line. Degrees run up the left side, with the target in bold, and
  minutes since the start of the cook along the bottom; the scale never spans
  less than 10 °F, so a steady oven draws a steady line. It fills the space
  under the camera, and the cook history's graphs use the same axes. It stays up on the Done screen until the food is out. It
  reads Home Assistant's history, so it needs the recorder. Tap it for the
  full history. The food line can come from another thermometer, such as a
  Combustion probe: pick its sensor under **Settings › Food probe**.
- **Camera:** the camera picture on the card refreshes once a second while the
  oven is heating; the camera window uses the chosen frame rate (15 per second by
  default). A corner label shows **LIVE**,
  or how old the picture is. Tap it, or the **Camera** tile, to open a larger
  camera window inside the card; **×** or Escape closes it. June's camera is a
  series of still pictures the oven sends while it heats, not a video stream,
  so the window says "Camera off" while the oven is off.
- **Idle:** the card shows the oven's home screen: the clock and the cook
  modes. A mode opens a review where you set the temperature with the slider,
  with − and +, or by tapping the number and typing it. Nothing heats until
  you press **Start preheating**, and the review closes itself after 5 minutes.
  When the modes fill more than one page, the card glides back to the first
  page after 45 seconds without a touch.
  **History** lists the oven's past cooks, newest first, with each one's
  picture, target, time and result. Tap a cook for its picture, its whole
  temperature curve (with the food line from the June probe, or from the
  thermometer chosen under **Settings › Food probe** while Home Assistant's
  history still has it), and its details; a cook or the whole history can be
  deleted there.
  **Settings**, the last tile, opens the card's settings: appearance, camera
  frame rate, the name, cook mode order (the oven's, or most used first), the
  clock, and an icon for every June oven in Home Assistant (one of the 12, or
  any `mdi:` icon typed in), with a link to the oven's device page. The icons
  show next to each oven's name, in the oven menu and in the card's rows.
- **Refusals:** when the oven refuses a command, the card says why in plain
  words. For example: remote start is off, or the door is open.

Remote start must be allowed on the oven itself: on the oven, open
**Settings › App permissions**.

The card's design, the study behind it, and the reasons for each choice are in
[docs/july-oven-card](docs/july-oven-card/README.md).

## Automations

Notification-only automations are the safest place to start. Replace the
example entity and notification IDs using Home Assistant's entity and action
pickers.

### Notify when preheating finishes

```yaml
automation:
  - alias: June oven is ready
    triggers:
      - trigger: state
        entity_id: binary_sensor.kitchen_june_preheat_ready
        to: "on"
    actions:
      - action: notify.mobile_app_your_phone
        data:
          title: June oven
          message: The oven has reached its target temperature.
```

### Notify when cooking finishes

```yaml
automation:
  - alias: June oven cook finished
    triggers:
      - trigger: state
        entity_id: binary_sensor.kitchen_june_cook_done
        to: "on"
    actions:
      - action: notify.mobile_app_your_phone
        data:
          title: June oven
          message: The cook has finished.
```

### Log every cook

```yaml
automation:
  - alias: June oven cook log
    triggers:
      - trigger: event
        event_type: june_oven_cook_finished
    actions:
      - action: notify.mobile_app_your_phone
        data:
          title: June oven
          message: >-
            {{ trigger.event.data.name | title }}
            {{ 'finished' if trigger.event.data.outcome == 'done' else 'was stopped' }}
            after {{ (trigger.event.data.duration_s / 60) | round }} min.
```

> [!CAUTION]
> Avoid unattended automations that turn the oven on. Conditions, schedules,
> and presence checks can fail or become stale and are not substitutes for
> confirming that the oven is empty, unobstructed, and safe to heat.

## Troubleshooting

### June Oven does not appear when adding an integration

- Confirm the path is exactly
  `config/custom_components/june_oven/manifest.json`.
- Restart Home Assistant after installing or updating the files.
- Check **Settings → System → Logs** for `june_oven` or manifest errors.
- If installed with HACS, confirm the repository is downloaded and no longer
  shows **Pending restart**.

### The pairing code is rejected or pairing times out

- Confirm the oven is online, idle, and closed.
- Start pairing from the oven's **Connect** screen before entering the code.
- Enter all eight digits, including any leading zero.
- Use the newest code shown in Home Assistant; codes and pairing sessions
  expire.
- If Home Assistant says the oven has not finished pairing, wait several
  seconds and select **Submit** again.
- If the flow was closed or Home Assistant restarted, begin pairing again.

### Setup reports a connection or certificate problem

- Open `http://<oven-ip>/local` from a device on the same network. It
  should say `june-local` is running.
- **Could not connect**: check the address and that Home Assistant can
  reach the oven, for example that it is not on an isolated VLAN or guest
  network.
- **Not a Project July local server**: something else answered at that
  address. Check for a typo or a changed IP address.
- **Certificate not trusted**: enter the address as a name in the oven's
  certificate, such as `june.local` rather than `192.168.1.75`. After a
  custom install, also paste the CA from that install. Or enter
  `http://<oven-ip>` to use the plain port.

### Entities are unavailable

- Confirm the oven itself reports that it is connected to Wi-Fi.
- With an oven address, confirm the oven's IP address has not changed. If it
  has, update it under **Configure**. Consider a DHCP reservation for the oven.
- Without an oven address, confirm Home Assistant has working internet
  access and check whether June's cloud or API is unavailable.
- Reload the integration from **Settings → Devices & services → June Oven**.
- Download diagnostics and inspect the connection state before opening an
  issue.

### A temperature or mode change restarted cooking

A mode change always restarts the cook. A temperature change restarts it only
when the oven refuses to change the running cook in place.

### The interior camera is blank

- The oven normally publishes camera frames only while actively cooking.
- Signed camera URLs expire and are refreshed through live June messages.
- Confirm the climate entity is active and the oven is online.
- Reload the integration if telemetry is working but the camera remains stale.

### A command timed out

The integration waits for June to acknowledge heating and cancellation
commands. Confirm the oven is online and inspect Home Assistant logs before
retrying. Avoid repeatedly sending a heating command when the oven's state is
uncertain.

## Diagnostics, privacy, and security

Download diagnostics from the June Oven integration page under
**Settings → Devices & services**. Diagnostics redact:

- access and refresh tokens;
- the companion password;
- the command-signing seed;
- the built-in client secret; and
- signed camera URLs.

Diagnostics can still contain state and configuration details. Review the file
before sharing it publicly.

The integration stores a companion password, access tokens, and an Ed25519
signing seed in Home Assistant's config-entry storage. Anyone with these
values may be able to control the oven. Protect Home Assistant backups,
diagnostic downloads, and the `.storage` directory.

Do not post pairing codes, tokens, oven IDs, camera URLs, or unredacted
backups in GitHub issues. Follow [SECURITY.md](SECURITY.md) for vulnerability
reports.

## Removing the integration

1. Open **Settings → Devices & services**.
2. Find **June Oven**, open its menu, and select **Delete**.
3. On the oven, open its connected-devices or companions screen and remove the
   Home Assistant companion.
4. If installed with HACS, remove the repository from HACS and restart Home
   Assistant.
5. For a manual installation, remove
   `config/custom_components/june_oven` and restart Home Assistant.

Deleting the Home Assistant integration does not revoke its companion identity
from June's servers. Removing the companion on the oven is the revocation
step.

## Development and contributing

Clone the repository and install the protocol test dependency and Ruff:

```bash
python3 -m pip install PyNaCl==1.6.2 ruff
```

Run the local checks:

```bash
ruff format --check custom_components tests
ruff check custom_components tests
python3 -m compileall -q custom_components tests
python3 -m unittest discover -s tests -v
```

GitHub Actions additionally runs HACS and Hassfest validation. Full config-flow
and entity tests should run inside a Home Assistant development environment.
Pairing, heating, cancellation, telemetry, and camera changes must state
whether they were verified on a physical oven.

The dashboard card is a single hand-edited file,
`custom_components/june_oven/www/july-oven-card.js`, with no build step. Check
card changes on the test pages in [tests/card](tests/card/README.md) and against
the [design record](docs/july-oven-card/DESIGN.md).

See [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request.

For bugs, use the
[issue tracker](https://github.com/prj-july/ha-june-oven/issues) and attach only
redacted diagnostics. This project is maintained by Project July; do not report
integration bugs to HACS, Home Assistant, June, or the upstream Homebridge
project.

## About Project July

[Project July](https://project-july.org) is a community project that keeps
June ovens working after the June cloud shut down, by running `june-local` on
the oven itself. This integration is one of its clients:

- [Setup guide](https://project-july.org/setup/) and
  [installer guide](https://project-july.org/installer/): put `june-local` on
  your oven.
- [Ways to control the oven](https://project-july.org/clients): Home
  Assistant, and the Project July app for
  [Android](https://project-july.org/android/) and
  [iPhone](https://project-july.org/ios/).
- [July Oven card guide](https://project-july.org/card/).

## Credits and license

This integration is a fork of JC Lima's
[`ha-june-oven`](https://github.com/jclima/ha-june-oven), the first Home
Assistant port of the June protocol. His pairing, message signing, WebSocket
client, and entities are still the core of this integration. Project July
maintains this fork going forward.

Project July added the local path: pairing with and controlling an oven through
the [Project July](https://project-july.org) local server, certificate trust,
cook phases, time left and probe targets, tests replayed from recorded oven
frames, and the July Oven dashboard card.

The protocol work is derived from Keith Herrington's MIT-licensed
[`homebridge-june-oven`](https://github.com/keithah/homebridge-june-oven) and
its
[`JUNE_INTEGRATION_SPEC.md`](https://github.com/keithah/homebridge-june-oven/blob/main/docs/reference/JUNE_INTEGRATION_SPEC.md).
See [NOTICE.md](NOTICE.md) for exact attribution.

This project is licensed under the [MIT License](LICENSE). It is independent
and is not affiliated with or endorsed by June Life, Weber, Home Assistant, or
the upstream Homebridge project.
