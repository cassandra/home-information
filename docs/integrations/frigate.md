<img src="../../src/hi/static/img/hi-logo-w-tagline-197x96.png" alt="Home Information Logo" width="128">

# <img src="../../src/hi/static/img/integrations/frigate.png" alt="Frigate Logo" width="36"> Frigate

## Overview

[Frigate](https://frigate.video/) is an open-source NVR with built-in
object detection. The Frigate integration imports each Frigate camera
into **Home Information (HI)** as a camera item with an
object-presence sensor, alerting area and live video. **HI** consumes Frigate's HTTP API only (no
MQTT). It best serves users who want their security-camera events to
participate in HI's spatial display and rule-based alarms alongside
other integrations.

Frigate couples motion to object detection — there is no
motion-without-class signal on the events API — so each camera's
state is a single canonical object class (`person` / `car` /
`animal` / `package` / `other` / `none`) rather than a separate
motion bit and label.

## Prerequisites

- Frigate version 0.15 or later (tested against 0.18). Earlier versions
  do not report which objects are alerts, and are refused when you
  configure the integration.
- Recording enabled in Frigate for the cameras whose event clips you want
  to see.
- The Frigate host must be reachable from the **HI** server and, for
  video, from the user's browser. The browser loads video straight from
  Frigate, without credentials (see [Authentication](#authentication)).
- A camera that produces a **browser-playable codec** (H.264 or
  H.265) on the stream Frigate uses for recording. Older cameras
  that only output MPEG-4 produce clips browsers cannot decode. See
  [Event clip will not play](#event-clip-will-not-play) below.
- For live video, an **H.264** stream in Frigate's go2rtc. See
  [Live video shows Snapshot](#live-video-shows-snapshot) below.

## Obtaining credentials

The integration was validated against Frigate with authentication
disabled. No credentials are required in that mode. For installs
that gate Frigate behind authentication, see
[Authentication](#authentication) at the end of this page.

## Configuration values

| Field | What to enter | Notes |
|-------|---------------|-------|
| Base URL | Frigate's API root, e.g. `http://frigate.local:5000` | No trailing slash. |
| Authorization Header | Optional verbatim `Authorization` header value. | See [Authentication](#authentication). |
| Add Alarm Events | On to create an alarm rule for each imported camera. | The rule alarms when a person or car is seen, at levels set by the security mode. Edit it afterwards on the **Rules** settings page. |
| Polling Interval (seconds) | How often **HI** checks Frigate for activity. Default 2. | Lower is more responsive and adds load on Frigate. |

## Setup walkthrough

1. Open **HI**'s integration picker (see
   [Enabling an integration](../Integrations.md#enabling-an-integration))
   and choose **Frigate**.
2. Fill in the fields above and save.
3. Click **CONNECT** to pull each Frigate camera as an **HI** camera
   item and place the imported cameras into a location view or
   collection.

To pick up upstream changes later (new cameras, renames, removals),
click **UPDATE** on the integration's manage page.

## What counts as an event

**HI** follows what Frigate considers an **alert**: an object with one of
the camera's alert labels that enters one of its required zones, as
Frigate's object tracking rates it. Objects that Frigate ranks only as
*detections*, or that never enter the zones you require for alerts, are
ignored. There is nothing to set up in **HI**: choose what matters in
Frigate's own configuration, with `review.alerts.labels` and
`review.alerts.required_zones`.

Frigate's review page usually lists the same alerts, but it may
occasionally differ. For example, an object that only touches a required
zone as it disappears can be rated an alert without getting a review item.
**HI** reports it, and Frigate's review page does not. See
[HI reports an alert that Frigate's review page does not show](#hi-reports-an-alert-that-frigates-review-page-does-not-show).

- All movement on a camera is one event in **HI**, whatever the number of
  objects. It ends a few seconds after movement stops, so Frigate's review
  page and **HI** will not match one to one.
- The camera's state is the most important type of object seen during the
  event: person, then package, animal, car and other. All types seen are
  listed in the event's details.
- Objects that stop moving, such as a parked car, end the event. Moving off
  again is a new event.
- An alert shows the live view while its event is going on, and the recorded
  clip afterwards.

## Live video

Each camera plays live through the go2rtc server bundled with Frigate,
the same way Frigate's own live view does. Video is sent over a
WebSocket rather than a long-lived web request, so all cameras can play
at once, e.g., in a collection of every camera.

- Collection tiles and the camera's pop-up play the camera's sub stream;
  these and row thumbnails show a smaller still image. The single-camera
  view and alerts play the main stream. A camera with only one stream uses
  it everywhere.
- HI works out which of a camera's streams is the main stream and which
  the sub stream from their names in Frigate's `live.streams` (e.g.,
  "Main" and "Sub", or a name ending in `_sub`), in whatever order they
  are listed. When the names don't say, it takes them in listed order and
  the update warns you to check.
- Each camera's attributes show the choice as **Full-size stream** and
  **Preview stream**. To change it, pick another stream there. Updates
  keep whatever the attributes hold, including HI's own guess, so after a
  warning change the attribute; renaming streams in Frigate won't redo
  it. If a chosen stream is removed from Frigate, the next update picks
  again and says so.
- A camera with none of its streams restreamed by go2rtc (Frigate's
  `go2rtc` configuration) shows a still image refreshed every second
  instead. After changing Frigate's go2rtc configuration or a camera's
  streams, click **UPDATE** on the integration's manage page. HI's
  periodic check also notices these changes and flags the integration as
  needing an update.
- Each update warns about a camera with none of its streams restreamed, or
  whose full-size stream isn't restreamed (full-size views then play
  another one). The warning repeats on every update until it is fixed in
  Frigate.
- A camera's video stops while it is scrolled out of view or the browser
  tab is hidden, and starts again when it comes back.
- A badge in the corner shows what you are seeing:

| Badge | Meaning |
|---|---|
| **LIVE** | Live video. |
| **RECONNECTING** | The connection dropped, e.g., Frigate restarted. **HI** retries by itself. |
| **SNAPSHOT** | A still image refreshed every second, instead of live video. Hovering over the camera (or opening it) says why. |

**HI** shows snapshots when the browser can't play the camera's video
format, when the live stream has been unreachable for 20 seconds (it
keeps retrying and switches back on its own), or on a device set to use
snapshots. An older tablet that struggles to play many cameras at once
can be set to use snapshots everywhere: see
[Device Capabilities](../KioskSetup.md#device-capabilities).

## Troubleshooting

### Nothing is reported for a camera

Check that Frigate itself shows alerts, not just detections, for the camera
on its review page. If it does not, adjust the camera's alert labels and
required zones in Frigate.

### HI reports an alert that Frigate's review page does not show

**HI** counts every object Frigate rates as an alert, including one that
reaches a required zone only briefly, e.g., a passing car whose shadow or
bounding box clips the edge of the zone. Frigate's review page may not
list such an object. In Frigate's Explore view, the object's details show
it entering the zone.

To stop these, change the zone in Frigate: move its edge away from where
passing objects are seen (or mask that area), or raise the zone's
`inertia` so an object must stay in the zone for more frames before it
counts.

### A parked car keeps causing events

Frigate sometimes sees a parked object as moving, e.g., because of shadows
or changing light, and raises an alert for it too. Requiring a zone that
excludes the parking spot is the usual fix.

### An event has no clip

A clip becomes available about 20 seconds after an event ends. Frigate must
also be recording that camera, and must not have deleted the footage since.

### Live video, snapshots or event clips will not play (CSP)

Symptom: cameras show "Live View Unavailable", and the browser's
console reports Content Security Policy errors.

Browsers refuse to load video from a different origin unless
the server's Content Security Policy (CSP) explicitly allows it. If
your Frigate host is at a different origin than **HI**, add the
Frigate origin to **HI**'s allowed CSP URLs:

```shell
export HI_EXTRA_CSP_URLS="${SCHEME}://${HOST}:${PORT}"
```

For example, `http://frigate.local:5000`. **HI** also allows the
matching WebSocket address (`ws://frigate.local:5000`) that live video
uses, so there is no need to list it.

Set this in the environment of the running **HI** process (e.g.,
your service unit file or shell profile) and restart **HI**.

### Live video shows Snapshot

Hover over the camera, or open it, to see the reason:

- **"This camera's video format isn't playable in this browser."** The
  camera's main go2rtc stream is most likely H.265, which most browsers
  can't play live. Set the camera to stream H.264, or have go2rtc
  transcode it (see go2rtc's
  [ffmpeg source documentation](https://github.com/AlexxIT/go2rtc#source-ffmpeg)).
  Transcoding costs CPU on the Frigate host.
- **"Live stream unreachable. Retrying."** **HI** could not get live video
  from Frigate for 20 seconds. Check that Frigate is running and that
  Frigate's own live view works. **HI** switches back to live video on
  its own once the stream is back. If you open **HI** over `https://` and
  Frigate's Base URL is `http://`, browsers block the live video
  connection as mixed content: use the same scheme for both.
- **No reason shown:** the device is set to use snapshots
  (`live_video=none`; see
  [Device Capabilities](../KioskSetup.md#device-capabilities)).

### Event clip will not play

Symptom: the event-detail panel shows "*No video with supported
format and MIME type found*" or a similar decode error, even though
the camera and recording are working in Frigate's own UI.

Frigate records and serves event clips in whatever codec the camera
streams. If the camera outputs a codec the browser cannot decode —
most commonly MPEG-4 (the older DivX/Xvid family, not the H.264
that newer cameras default to) — the resulting clip will fail to
play.

Fixes:

- In the camera's admin UI, change the recording stream's codec to
  H.264 if it is not already.
- If the camera cannot produce H.264, configure Frigate to
  transcode the recording — see Frigate's
  [ffmpeg presets documentation](https://docs.frigate.video/configuration/ffmpeg_presets/).

### Connection refused / cannot reach Frigate

The **Base URL** is wrong, or Frigate is not reachable from the **HI**
host. Verify by opening the URL in a browser from the **HI** host
and confirming Frigate's web UI loads.

### Update finds zero cameras

Frigate's `/api/config` returned an empty `cameras` map. Confirm
your `config.yml` defines at least one camera and that Frigate is
serving that config (the web UI lists the cameras Frigate knows
about).

## Known limitations

- No MQTT support. Frigate's MQTT topics are not consumed; all
  detection events are pulled via the HTTP API.
- The per-camera state is the canonical six-value `OBJECT_PRESENCE`
  set. Raw Frigate labels (`dog`, `truck`, …) are bucketed; the
  original label is preserved on each event's detail record but is
  not directly addressable as a sensor state.
- No zone-as-state mapping. Zone names travel as event metadata but
  do not project into per-zone sensors.
- Frigate's audio events, and events created through its API, are not
  reported.
- Objects that become an alert only by staying in a zone (`loitering_time`)
  are not reported if they are no longer moving by then.
- After **HI** restarts, movement from before the restart is not reported.
- Live video has no sound. It is not available over WebRTC.
- No PTZ control.
- No continuous-recording playback. Only event clips are played.
- **HI** does not run any image analysis itself — all detection
  originates from Frigate. Configure detection sensitivity, zones,
  and recording in Frigate's own config.

## Authentication

The integration was validated against Frigate with authentication
disabled — the default on a local network. For installs that gate
Frigate behind auth, the supported options are:

| Your Frigate setup | What to put in **Authorization Header** |
|---|---|
| No auth (LAN default) | Leave blank. |
| Reverse proxy with HTTP Basic auth | `Basic <base64(user:pass)>` |
| Reverse proxy with a long-lived bearer token | `Bearer <token>` |
| Reverse proxy with anonymous backend access (proxy enforces auth, but the **HI** server reaches Frigate on an internal address) | Leave blank. |
| Frigate's built-in username/password login | **Not supported in v1.** Frigate issues short-lived JWTs that require a login flow not implemented here. Workaround: front Frigate with a reverse proxy that handles auth and either expose the unauthenticated backend to **HI** on an internal network, or use one of the static schemes above. |

The value you provide is sent verbatim as the `Authorization` HTTP
header on every request from the **HI** server to Frigate. The
browser does not send it: live video, snapshots and event clips load
straight from Frigate at the **Base URL**, so the browser must be able
to reach that address without authentication, e.g., Frigate's
unauthenticated port 5000 on your local network.

## References

- [Frigate documentation](https://docs.frigate.video/)
- [Frigate HTTP API reference](https://docs.frigate.video/integrations/api/frigate-http-api/)
- [Frigate ffmpeg presets](https://docs.frigate.video/configuration/ffmpeg_presets/)
