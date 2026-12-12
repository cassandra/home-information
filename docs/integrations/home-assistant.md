<img src="../../src/hi/static/img/hi-logo-w-tagline-197x96.png" alt="Home Information Logo" width="128">

# <img src="../../src/hi/static/img/integrations/home-assistant.png" alt="Home Assistant Logo" width="36"> Home Assistant

## Overview

Home Assistant (HA) is a general-purpose home-automation platform with
broad device and protocol support. The HA integration imports HA
entities into Home Information (HI) as items and keeps their states
current via polling. For controllable items, HI dispatches control
actions back to HA.

In practice, the integration has been exercised end-to-end with
switches, outlets, open/close sensors, and motion sensors. The
default **Allow Item Types** list also requests other HA domains (lights, cameras,
climate, covers, locks, fans, media players) — the code attempts to
map them, but those types have not been verified against real
devices. See [Known limitations](#known-limitations).

## Prerequisites

- A running Home Assistant instance, network-reachable from the host
  running HI.
- An account in HA with permission to create a long-lived access
  token. Use an **administrator** account if you can: see
  [How HA entities become HI items](#how-ha-entities-become-hi-items).
- HA's default REST API enabled (it is on by default in standard
  installs).

## Obtaining credentials

HI authenticates against HA using a long-lived access token.

1. In Home Assistant, click your user profile (lower-left of the
   sidebar).
2. Open the **Security** tab.
3. Scroll to **Long-lived access tokens** and click **Create
   token**.
4. Give the token a name (e.g., `home-information`) and copy the
   value. HA displays it once — store it before navigating away.

See HA's official guide for screenshots and updates if the UI changes:
[Home Assistant — Long-lived access tokens](https://www.home-assistant.io/docs/authentication/#your-account-profile).

## Configuration values

| Field | What to enter | Notes |
|-------|---------------|-------|
| Server URL | The HA root URL, e.g. `https://hass.local:8123` | No `/api` suffix — HI appends it. Trailing slash is ignored. |
| API Token | The long-lived access token from the previous section. | A token from an HA administrator gives the best grouping; any token works. See [How HA entities become HI items](#how-ha-entities-become-hi-items). |
| Add Alarm Events | Whether to auto-create alarm rules for connectivity, open/close, motion, and battery sensors at import time. | Defaults to enabled. |
| Allowed Item Types | HA domains and device classes to import, one per line. Use `domain` for all classes, or `domain:class` for specific ones. | Defaults to `binary_sensor`, `camera`, `climate`, `cover`, `fan`, `light`, `lock`, `media_player`, `sensor`, `switch`. The default list reflects what the code attempts to map; only a subset (switches, outlets, open/close, motion) has been verified against real devices. Narrow the list to reduce noise from HA installs that expose many irrelevant entities. |

## Setup walkthrough

1. Open HI's integration picker (see
   [Enabling an integration](../Integrations.md#enabling-an-integration))
   and choose **Home Assistant**.
2. Fill in the four fields above and save.
3. Click **CONNECT** to pull HA entities matching the allowlist and
   place the imported items into a location view or collection.
   Capability detection uses heuristics over HA's domain and device
   class metadata.

To pick up changes from HA later (new entities, renames, removals),
click **UPDATE** on the integration's manage page.

## How HA entities become HI items

HA exposes many entities per physical device (a server-health monitor
can have seven). HI imports each device as one item holding all of
its states.

- **With an administrator token**, HI reads HA's own device registry
  and groups exactly as HA does: every entity of an HA device becomes
  a state of one HI item, named after the HA device. HI also learns
  which entities are only another view of a switch (HA's "Change
  device type of a switch" helper, which shows a switch as a light,
  fan, etc.) and imports just one state for that load.
- **With any other token**, HA does not allow reading the device
  registry (HA renders templates only for administrators). HI falls
  back to grouping by entity names: entities sharing a name, an Insteon
  address, or a recognized suffix (`_battery`, `_temperature`, ...)
  are grouped. Devices whose entity names don't follow those patterns
  come in as several items. When a device has both a `switch` and a
  `light` entity, HI imports only the switch.

Items already imported keep their states when the registry cannot be
read (e.g., HA is restarting), so a failed lookup never splits them.
If you switch to an administrator token later, the next update
regroups devices that were split, removing the old items (kept and
detached if you added attributes to them) and adding one item per
device for you to place.

## How HA states are typed, colored and alarmed

HI works from what HA's state list reports for each entity (`device_class`,
`state_class`, `options`, unit, icon and name); no administrator token is
needed for any of this.

- **Device type.** Besides domains and device classes, HI reads the icon an
  integration (or you) gave an entity. Server-like icons (`mdi:server` and its
  variants, `mdi:nas`) import the device as a **Server**.
- **Health states.** An `enum` sensor whose options are all health words, with
  `ok` among them, is a health state, colored green / orange / red by severity:
  - Options that are only a severity scale (`ok`, `warning`, `error`,
    `critical`) are an overall **health status**. With **Add Alarm Events** on,
    importing it adds two alarms: `warning` raises a Warning alarm, `error` or
    `critical` a Critical one, whatever the security level. The alarm details
    show the entity's extra attributes (e.g., the reasons a server is not ok).
  - Wider health words (`degraded`, `rebuilding`, `failing`, `standby`, ...)
    describe one **component** (a RAID array, disks): colored only.
- **Equipment temperatures.** A temperature whose entity id or name mentions a
  CPU (`cpu`, `processor`, `soc`) or a disk (`disk`, `drive`, `hdd`, `ssd`,
  `nvme`) is colored by hardware limits instead of room comfort:

  | Temperature | Warning at | Error at |
  |---|---|---|
  | CPU | 81 °C | 90 °C |
  | Disk | 54 °C | 60 °C |

- **Numbers without a device class.** A sensor with no device class but a
  numeric `state_class` (`measurement`, `total`, `total_increasing`) imports as
  a number with HA's unit; one without is imported as text. Two such numbers
  are colored by health limits:

  | Number | Recognized by | Warning at | Error at |
  |---|---|---|---|
  | CPU load per CPU thread | name mentions `load`, unit `×` | 1.8 | 2.0 |
  | Disk space used | name mentions a disk (`disk`, `drive`, `filesystem`, `fs`, `storage`) and its use (`space`, `used`, `usage`), unit `%` | 85.5 % | 95 % |

Colors and limits are display only; HA and the device's own checks are
unaffected. **UPDATE** brings existing items' health, equipment-temperature,
CPU-load and disk-space coloring up to date. Device type, default alarms and a state's type
(e.g., text to number) are set only at import: to get them for items imported
earlier, delete those items and run **UPDATE** to import them again.

## Troubleshooting

### Connection refused / cannot reach server

The Server URL is wrong, the HA server is not reachable from the HI
host, or HA's default port is not `8123`. Verify by opening the
Server URL in a browser from the HI host and confirming the HA login
page loads.

### 401 Unauthorized

The API Token is invalid, was revoked, or was copied incompletely.
Recreate the token in HA and paste it again — HA only shows the
token value once at creation.

### Self-signed SSL certificate

If HA is served over HTTPS with a self-signed cert, browsers and
Python's TLS layer will reject it by default. Either install a
trusted certificate (e.g., via reverse proxy with Let's Encrypt) or
serve HA over plain HTTP on a trusted local network.

## Known limitations

- **Verified device coverage is narrower than the allowable list
  suggests.** Switches, outlets, open/close sensors, and motion
  sensors have been tested end-to-end. The other defaults (lights,
  cameras, climate, covers, locks, fans, media players) have code
  paths tested through API simulation, but have not been exercised against real devices — capability
  detection or control may not work as expected. If you rely on one
  of those types, expect to file issues and iterate.
- Capability detection is heuristic. HA's API does not always
  declare what an entity can do; HI infers controllability and state
  type from `domain`, `device_class`, and supported feature flags.
  Some entities may be imported as sensors when they are actually
  controllable, or vice versa.
- Without an administrator token, grouping and the switch/light
  deduplication rely on entity names and can be wrong. See
  [How HA entities become HI items](#how-ha-entities-become-hi-items).

