# Frigate

## Overview

The Frigate integration follows the standard pattern in
`integration-guidelines.md`: a `FrigateGateway` exposes the
framework surface; a singleton `FrigateManager` owns shared client
state and the active `FrigateClient` instance; the synchronizer
imports each Frigate camera as a HI camera entity with a single
object-presence sensor; `FrigateMonitor` polls in the background for
activity.

Frigate communicates over plain HTTP only — there is no MQTT path
(HI doesn't have MQTT plumbing); the API surface is small enough
that HTTP polling delivers a usable experience without sub-second
latency.

User-facing setup lives in
[`docs/integrations/frigate.md`](../../integrations/frigate.md).

## Key modules

- `src/hi/services/frigate/integration.py` — `FrigateGateway`.
  Framework entry point.
- `src/hi/services/frigate/frigate_manager.py` — `FrigateManager`.
  Singleton holding the active `FrigateClient`, integration
  attributes, and change-listener fan-out.
- `src/hi/services/frigate/frigate_client.py` — `FrigateClient`.
  Encapsulated HTTP client wrapping the Frigate REST API.
- `src/hi/services/frigate/frigate_connector.py` —
  `FrigateConnector`. Drives sync; per-camera entity
  creation in `_create_camera_entity`.
- `src/hi/services/frigate/frigate_converter.py` —
  `FrigateConverter`. Wire-format ↔ HI model translation. Owns the
  canonical OBJECT_PRESENCE mapping (Frigate's raw object class →
  one of `person` / `car` / `animal` / `package` / `other` / `none`).
- `src/hi/services/frigate/monitors.py` — `FrigateMonitor`.
  Polls, and emits `SensorResponse` updates for the object-presence
  sensor.
- `src/hi/services/frigate/frigate_object_observer.py` -
  `FrigateObjectObserver`. Determines which alert objects moved since the
  previous poll.
- `src/hi/services/frigate/frigate_activity.py` -
  `FrigateCameraActivityTracker`. Turns a camera's movement into activity
  changes; no I/O.
- `src/hi/services/frigate/frigate_controller.py` —
  `FrigateController`. v1 stub: returns "no control mapping" for
  every input. Frigate's only HTTP-reachable operator-toggle
  (`PUT /api/config/set` on `cameras.<name>.detect.enabled`) is a
  config edit rather than transient state, so no control surface is
  exposed in v1.

## API patterns

Frigate's REST API is the only command/query protocol; live snapshots
are JPEG bytes from `/api/<camera>/latest.jpg`, and live video comes from
Frigate's bundled go2rtc (see [Live video](#live-video)). The integration was
validated only against installs with Frigate's authentication
disabled. An optional verbatim `Authorization` header field is
plumbed through but untested. No login flow, token refresh, or JWT
handling exists.

Per-request timeouts and the polling cadence are defined in
`constants.py` (`FrigateTimeouts`).

## Activity model

Frigate's API describes *tracked objects*: one event per object, open from
first detection until the object is gone, which for a parked car can be
days. HI's model is a state that changes over time. The integration
translates one into the other:

```
Frigate objects (many per camera)
  -> which are alerts, and which of those moved?   FrigateObjectObserver
  -> is the camera active, and with what?          FrigateCameraActivityTracker
  -> OBJECT_PRESENCE state changes                 FrigateMonitor
```

- **Frigate decides what matters.** Only objects whose `data.max_severity`
  is `alert` count. Frigate has by then applied labels, required zones and
  enabled flags; HI evaluates none of these. Objects with `detection`
  severity, or none, are ignored.
  - HI deliberately follows the object's severity, not Frigate's review
    items (`/api/review`). They usually agree, but an object can be rated
    an alert without getting a review item. One observed case: the object
    entered a required zone in the same instant it was gone. HI still
    reports it.
- **An activity belongs to a camera**, not to an object. All movement on a
  camera is one activity until none has been seen for
  `ACTIVITY_HOLD_SECS`. Its start and end are HI's own and need not match
  those of any Frigate event or review item.
- **Stationary objects contribute nothing.** An object's timeline
  (`/api/timeline`) says whether it is moving or stationary. A parked car
  ends its activity when Frigate declares it stationary, and starts a new
  one when it moves again.
- **The state value is the highest-priority object type seen so far** in
  the activity: person, package, animal, car, other. It never falls within
  an activity, so that a rule does not fire for an object that was there
  already.

The design discussion, with replay results from a live install, is in
[issue #444](https://github.com/cassandra/home-information/issues/444).

### What is emitted

| Moment | Value | Correlation role | Clip |
|---|---|---|---|
| Activity starts | object type | START | no |
| Higher-priority type joins | object type | none | no |
| Activity ends | none | END | yes |
| Idle camera, every poll | none | none | no |

The responses of an activity share a correlation id that HI generates. It
is not a Frigate event id; that of the representative object is in the
details. END is stamped at the last movement seen, not when the hold ran
out.

### Polling

Each cycle of the object observer:

1. `/api/events?in_progress=1`: every open object, whenever it started.
2. `/api/events?after=<recent>&in_progress=0`: objects that came and went
   between polls.
3. `/api/events/<id>` for each object that was open and no longer is.
4. `/api/timeline?source_id=<id>` for each open alert object, and for a
   vanished one that was not already moving.

There is no start-time cursor. Frigate lists an object only once saved, but
with its original start time, so a cursor would miss objects saved late.

The camera list comes from `/api/config`, which is large and mostly static,
so polls reuse it until it is `CAMERA_MAP_MAX_AGE_SECS` (60 s) old
(`FrigateManager.get_camera_map()`). Camera names change only with
Frigate's config file, and a sync or sync check refreshes them at once. A
camera's `record.enabled` can be toggled at runtime, so whether an activity
offers a clip follows a toggle within that age.

Between polls, HI remembers each camera's activity, the open objects, and
the recently closed ones already counted. New entries in a known object's
timeline are recognized by Frigate's own timestamps. Elsewhere HI and
Frigate clocks are compared: for an object first seen already stopped, for
the lookback of step 2, and for a clip's time range. A difference of a few
seconds does not matter; much more needs the clocks synchronized.

### Boundaries

- **HI start, or settings change:** remembered state is in-process only.
  Nothing moving means an idle report, which clears any stale value. Only
  objects moving right now count. An activity under way becomes a new one.
- **Gap of more than `MAX_POLL_GAP_SECS` between polls:** the activity
  ends, and what moved meanwhile is not reported.
- **Failed requests:** if a list fails, the poll fails and emits nothing. If
  a request for one object fails, its movement is counted once a later
  request succeeds; one under way during an outage is not. Failed requests
  are reported as a health warning. Activity changes that could not be
  saved are kept and saved with the next poll.
- **Timelines without motion entries:** Frigate writes an object's first
  entries late and discards old ones. An object with none is taken to be
  moving only while younger than an hour.
- **Slow polling:** at intervals of a few minutes, a clip may miss the
  movement, since an activity's time range is bounded by poll times.
- **Frigate older than 0.15** does not report severity. This is checked
  when the integration is configured and when the monitor starts.

### Media

A clip is the camera's footage for the activity's time range, taken from
the END response's details. It is offered only after
`CLIP_READY_DELAY_SECS`, since Frigate writes recordings in segments. Until
then views fall back to the snapshot, and alert details to the live view.

### Live video

Camera entities always have `has_video_snapshot`, and `has_video_stream`
when go2rtc restreams any of the camera's streams: sync checks for their
names among the top-level `go2rtc.streams` of `/api/config`
(`FrigateCamera.has_live_stream`). Other cameras are snapshot-only.
Sync adds a camera to `updated_list` when any of these flags or its role
attributes (below) change, and adds a warning to `warning_list` on every sync unless
`FrigateCamera.live_stream_status()` is `OK`: when nothing is restreamed,
or when the camera's full-size stream isn't. The model decides the status;
the connector words the warning.
`get_entity_video_stream()` returns a `VideoStreamType.GO2RTC` stream: the
WebSocket URL of go2rtc's API, which Frigate's web server proxies at
`/live/mse/api/ws?src=<stream>` on the Base URL's host (`http` maps to
`ws`, `https` to `wss`). The browser player is generic, not
Frigate-specific: see [Live Video](../frontend/live-video.md).

- **Configured streams.** A camera's streams come from its `live.streams`
  (label to go2rtc stream name, in config order; Frigate 0.16+), its
  single `live.stream_name` (0.15, no label), or the camera name when
  there is neither, which is Frigate's default
  (`FrigateCamera.configured_streams`, never empty).
  `FrigateCamera.restreamed_stream_names` keeps those go2rtc restreams.
- **Stream roles.** `FrigateStreamRoles` names the full-size stream,
  played for `FULL`, and the preview stream, played for `REDUCED` (see
  [Video Quality](../frontend/live-video.md#video-quality)); a one-stream
  camera plays its stream in both. Frigate's API reports no resolution,
  and config order only says which stream Frigate's own UI plays by
  default, so `from_configured_streams()` first looks up each stream's
  label in `ROLE_BY_LABEL`, then its name's suffix in
  `ROLE_BY_NAME_SUFFIX` (exact entries, no case folding). Roles nothing
  identifies take the untaken streams in config order; when there were
  several to take from, they are `guessed_roles`. Roles passed in as kept
  stay fixed, and the others avoid their streams; with no stream left, a
  role shares one. HI does not parse `ffmpeg.inputs` or probe streams.
  A stream listed under two labels counts once.
- **Role attributes.** `FrigateStreamRoleAttributes` keeps each camera's
  roles in two `PREDEFINED`, editable ENUM entity attributes, **Full-size
  stream** and **Preview stream**, found by integration key
  (`camera.full_size_stream.<camera>`, `camera.preview_stream.<camera>`),
  not by name. Their choices are the configured stream names. Each sync
  (`sync()`, after the camera entity is created, updated or reconnected):
  - creates a missing attribute with the recognized role;
  - keeps a value whose stream is still configured, whether the sync or
    the user chose it, refreshing only the choices, unless it was set
    with a single choice (nothing was chosen, so a camera that gains a
    stream chooses again);
  - chooses again, with a warning, when the value's stream has left the
    config, keeping the other role's value fixed.

  A guess warns only for the roles the sync writes; recognized roles never
  warn, whatever their order. A kept guess stays until the user changes
  it: relabelling streams in Frigate does not redo it. Detaching a camera drops the attributes with the
  other integration-owned ones, so a reconnect chooses again.

  `sync()` applies `plan()`, which works out what it would write without
  writing; `FrigateStreamRoleAttributePlan.needs_update` is the same plan
  asked whether there is anything to write.
- **Sync check.** `check_needs_sync()` reports a camera on both sides as
  changed (`SyncDelta.changed`) when a sync would update it: its
  `has_video_stream` would flip (`_is_live_video_changed()`, shared with
  `_update_entity()`), or its role attributes' plan `needs_update`
  (missing, chosen again, or new choices). It loads the camera entities
  with their attributes prefetched. A restreaming change that leaves
  `has_video_stream` alone is not a change: renders read the camera map,
  which the check itself refreshes.
- **Stream name.** `get_entity_video_stream()` reads the roles from the
  attributes (one query per camera with a live stream, per render), or
  recognizes them from the config before the first sync.
  `FrigateCamera.live_stream_name()` plays the role's stream if it is
  restreamed, else the other role's, else any restreamed stream. An
  attribute can name a stream that isn't restreamed; the status warning
  covers that, and fixing go2rtc needs no new choice. The camera name is
  played when the map is unavailable or nothing is restreamed.
- **Snapshot size.** For `REDUCED`, `get_camera_snapshot_url()` adds
  `h=<FrigateApi.REDUCED_SNAPSHOT_HEIGHT>` to `latest.jpg`. Frigate takes
  the still from its detect stream whichever stream plays, so `h` only
  scales it; the player's fixed 16:9 box letterboxes poster and video
  alike.
- **No API call per render.** `get_entity_video_stream()` runs for every
  camera with a live stream on every render, so it reads the cached camera map, kept current
  by syncs, sync checks and the monitor's polls (see [Polling](#polling)).
  A render never refreshes a stale map. With none since the client was
  built (e.g., right after startup), the first render fetches it once; if
  that fails, the camera name is used.
- **No credentials.** The browser connects directly, without the
  configured `Authorization` header, as it does for snapshots and clips.
- The snapshot stays: it is the player's poster, and its fallback when the
  stream can't play.

## Implementation notes

- **Object detection mapping.** Frigate's raw object class set is
  model-dependent (default YOLO has ~80 classes; custom models can
  have arbitrary classes). HI maps these onto a canonical 6-value
  `OBJECT_PRESENCE` range — see `FrigateConverter`. Classes that
  don't map to a named bucket land in `other`. The integration is
  the only place this mapping lives; do not duplicate it elsewhere.
- **Single sensor per camera.** Frigate couples motion to object
  detection — there is no motion-without-class signal on the events
  API — so OBJECT_PRESENCE subsumes the "is motion happening"
  signal and a separate MOVEMENT sensor would always mirror it.
- **MQTT is intentionally not supported.** HI doesn't have an MQTT
  client and Frigate's HTTP API is sufficient for the use cases
  HI's spatial-display model requires.
- **Zones and sub-labels travel as event metadata.** HI surfaces both as
  `detail_attrs` without promoting them to typed states. Which zones matter
  is configured in Frigate, with `required_zones`.

## Testing approach

Tests live in `src/hi/services/frigate/tests/`. `FakeFrigate` there plays
out scenes at given times; observer and monitor tests poll it. The activity
tracker does no I/O and is tested directly.

Manual end-to-end testing uses the simulator
(`src/hi/simulator/services/frigate/`). Each camera has two object slots,
each with an object type and whether it is moving, and one severity. A
camera's stream setup picks its `live.streams` and which of them go2rtc
restreams, to exercise stream choice, sync warnings and the live player's
failure paths (the simulator can't serve the streams); live playback
needs a real Frigate. For
the operator workflow and profile descriptions, see
[`docs/dev/testing/test-simulator.md`](../testing/test-simulator.md).

The simulator does not reproduce some of Frigate's timing: the delays before
an object is declared stationary (10 s by default) or gone (5 s), and the
delay before footage is available.

## References

- [Frigate HTTP API documentation](https://docs.frigate.video/integrations/api/frigate-http-api/)
- User-facing setup: [`docs/integrations/frigate.md`](../../integrations/frigate.md)
- Tracking issue: <https://github.com/cassandra/home-information/issues/233>
