# Live Video

How a camera's video gets from an integration to the browser, and how to add a new kind of video stream.

## Streams and Snapshots

An integration provides video through two independent gateway methods on its connector:

- `get_entity_video_stream( entity, video_quality )` returns a `VideoStream` (`hi/apps/entity/transient_models.py`): a `stream_type`, a `source_url` and `metadata`. Only for entities with `has_video_stream`.
- `get_entity_video_snapshot( entity, video_quality )` returns a `VideoSnapshot`: the URL of a still image. Only for entities with `has_video_snapshot`.

An entity may have either, both or neither. The console live view (`console/panes/entity_live_view.html`) chooses by the flags: an entity with `has_video_stream` shows its stream, or the "Live Stream Unavailable" placeholder when the gateway returns none; otherwise it shows the snapshot, refreshed at the entity's `video_snapshot_stream_fps` when that is set, with a fixed "Snapshot · N fps" badge so the polled image isn't mistaken for a broken stream. Falling back to the snapshot at runtime is the live player's job (below).

## Video Quality

`VideoQuality` (`FULL`, the default, or `REDUCED`) says whether a view shows the camera large or as a small preview. It is a preference: an integration with a lower-resolution variant uses it for `REDUCED` (Frigate plays the camera's sub stream and scales its snapshot down), and others ignore it. Views choose a quality, never a stream: integrations do not see view names, and templates do not see stream names.

The quality is decided in Python, by display context: `StatePanelDispatcher.VIDEO_QUALITY_BY_DISPLAY_CONTEXT` maps each `DisplayContext` to a `VideoQuality` and puts it in every state panel's context as `video_quality`. Panel templates pass it to the `entity_video_stream` and `entity_video_snapshot` tags (`video_tags.py`), directly or down the include chain as the optional `video_quality` parameter: `entity_live_view_w_link.html` → `entity_live_view.html` → `entity_video_stream.html` → `video_live_player.html`, covering the stream and every snapshot along the way. Outside a state panel, a view that wants `REDUCED` puts `video_quality` in its own context; when the variable is not set, the tags use `FULL`.

| View | Quality |
|---|---|
| State panels: collection tiles and rows, entity modals | `REDUCED` |
| Multi-stream view (`EntityVideoMultiView`) | `REDUCED` |
| Single-camera live pane, alert live view (not state panels) | `FULL` |

Recorded clips have no quality choice.

## Multi-Stream View

`EntityVideoMultiView` (`console_entity_video_multi`) shows up to `ConsoleConstants.MULTI_STREAM_MAX_ENTITIES` live views at once. Its URL is the only state that defines what is shown, so code that needs the view builds the URL: `reverse( 'console_entity_video_multi', kwargs = { 'entity_ids': [ 3, 7, 12 ] } )`. Ids that are not current cameras are ignored, and tiles follow the side panel's camera order rather than the URL's.

The Select button in the video panes' shared header opens a picker (`EntityVideoMultiPickerView`), pre-checked with what is shown. It goes to this view, or to the single-camera pane when one camera is chosen. A choice of two or more is kept per session (`ViewParameters.multi_stream_entity_ids`) for the side panel's Grid button (`EntityVideoGridView`), which redirects to this view's URL for that set, or for the first cameras when there is none.

## Auto-View

Auto-view temporarily switches idle consoles to the cameras that current alerts refer to, using the same URLs a user could open: the single-camera pane for one, the multi-stream view for more.

The server decides what to show and until when. On every status poll, `StatusView` passes the unacknowledged alerts to `TransientViewManager`:

- **Which cameras**: `AutoViewStreamRanker` takes every entity with a live feed whose own sensor is in any alarm of those alerts. They rank by alert priority, then newest alarm, and the first `ConsoleConstants.AUTO_VIEW_MAX_ENTITIES` are shown. It uses `ConsoleManager`'s cached camera list, so polls add no queries.
- **When and how long**: a new alarm on a selected camera shows the selection for the full Auto View Duration setting, measured from when the server first sees the alarm. Any other change to the selection, such as an acknowledged alert, only updates a view that is still live and keeps its revert time.
- **Delivery**: each console receives a suggestion at most once, with the seconds remaining.

Each console then decides for itself in `auto-view.js`. It ignores suggestions unless it has been idle for 60 seconds and nothing suppresses them (see [Full-Screen Toggle](#full-screen-toggle)). A suggestion for the URL already showing only restarts the revert timer, so streams stay connected; this relies on the server always building the same URL for the same cameras. Any interaction ends the auto-view and leaves the console on the current view.

While an auto-view is showing, an alert banner naming the cameras covers the video header (`video_interface_header.html`). The script only sets a class on the main area; the text is in the template, and CSS shows the banner.

To try it without raising alarms, see [Development Data Injection](../testing/test-data-management.md#development-data-injection).

## Stream Types

`VideoStreamType` (`hi/apps/entity/enums.py`) names the protocol of the endpoint at `source_url`, not how the browser plays it. `console/panes/entity_video_stream.html` dispatches on it:

| Type | Endpoint | Rendered by |
|---|---|---|
| `MJPEG` | `multipart/x-mixed-replace` over HTTP, e.g., ZoneMinder | `<img data-video-stream>`, managed by `VideoConnectionManager` in `video-timeline.js` |
| `MP4` | A recorded clip | `<video>` (event and alert clips, not live views) |
| `GO2RTC` | go2rtc's WebSocket API, e.g., Frigate | The live player below |

An MJPEG stream holds one of the browser's six HTTP/1.1 connections per host for as long as it is shown, which limits how many cameras from one host can play at once. The live player streams over WebSockets, which don't count against that limit. The two paths share no code: live player elements carry `data-video-live`, not `data-video-stream`, so the MJPEG connection manager and error handler never see them.

## The Live Player

Markup comes from `console/panes/video_live_player.html` and behavior from `src/hi/static/js/video-live-player.js`. The script only sets `data-state` (and `data-fallback-reason` in the snapshot state) on the player element. All text is in the template, and CSS in `stream-browser.css` shows the parts that match those attributes. The corner badge is its own partial, `console/panes/video_live_player_badge.html`; the snapshot-polling view above uses `video_snapshot_badge.html`, which shares its CSS classes.

The script has three parts:

- **Transports** play one source URL into the `<video>` element and report `onLive`, `onUnsupported` (the browser can't decode the stream) or `onFailure`. `Go2rtcMseTransport` uses Media Source Extensions: it offers go2rtc the codecs the browser can decode, then appends the fMP4 segments go2rtc sends, keeping playback near the live edge and trimming old buffer.
- **`LivePlayer`**, one per element, runs a transport while the player is active and decides the state shown.
- **`LivePlayerRegistry`** owns lifecycle. It mounts players as content renders and destroys them before antinode removes their elements and on `pagehide`. It also tells them when the page is hidden (`visibilitychange`) or they are out of view. A player is in view if either of two `IntersectionObserver`s sees it: one rooted at its scroll container with a 200px margin, so scrolling near the edge doesn't reconnect it, and a margin-free viewport observer, so a player that leaves its scroll container while still on screen (full screen, fixed positioning) keeps streaming. It maps each `data-stream-type` value to a transport class in `transportsByStreamType`.

### States

| State | Shown | Entered when |
|---|---|---|
| `suspended` | The poster | Page hidden or player out of view. The initial state: a player connects only once in view. |
| `connecting` | Dimmed poster, spinner | Became active. |
| `live` | Video, LIVE badge | Video is playing. |
| `reconnecting` | Dimmed last frame, spinner, RECONNECTING badge | The connection failed or no video arrived for 10 seconds. Retries after 1, 2, 4, 8, then every 15 seconds. |
| `snapshot` | Refreshed snapshot, SNAPSHOT badge | See below. |
| `offline` | "Live View Unavailable" placeholder | Snapshot needed but unavailable or failing. |

The `snapshot` state has three reasons (`FallbackReason`):

- `codec`: the browser can't decode the stream. Permanent for this player: it never retries, though a re-render creates a new player that tries again.
- `unreachable`: reconnecting for 20 seconds. Retries continue, and the player goes live when one succeeds.
- `device`: the device lacks the `live_video` [device capability](device-capabilities.md). It never connects, and no reason text is shown, since the device was set up that way.

Snapshots refresh through `Hi.snapshotStream` (`video-timeline.js`), the same poller used for snapshot-only cameras. The player stops it when it suspends or is destroyed.

## Adding a Stream Type

- **A new endpoint protocol** (e.g., HLS or a WHEP endpoint): add a `VideoStreamType` value, a transport class implementing the interface above, and its entry in `transportsByStreamType`. Make `entity_video_stream.html` render the live player for it. The player, states and lifecycle need no changes.
- **Another way to play an existing endpoint** (e.g., WebRTC, which go2rtc also offers on the same WebSocket): this is a transport choice for the same stream type, not a new type. Nothing chooses between transports yet; that choice would belong with the registry's transport lookup.
- **Cameras without a browser-playable endpoint** (e.g., RTSP or ONVIF cameras): browsers can't play RTSP, so restream them through go2rtc and reuse `GO2RTC`.

## Testing

- QUnit: `src/hi/static/tests/test-video-live-player.js` drives `LivePlayer` through a fake transport and checks the registry's lifecycle.
- Manual: go2rtc lists its current consumers, one per playing browser player, which shows whether connections are closed when they should be:

```shell
curl -s http://<frigate-host>:5000/api/go2rtc/streams
```

Consumers with a `format_name` of `mse/fmp4` are browser players; `rtsp` ones are Frigate's own.

## Full-Screen Toggle

Single-camera live views (`console/panes/entity_video_pane.html`) and event history views (`console/panes/entity_video_sensor_history.html`) opt into an overlaid full-screen toggle (`console/panes/video_fullscreen_button.html`, `src/hi/static/js/video-fullscreen.js`) by marking `.video-container` with `data-video-fullscreen`. While full screen is active, the JS sets `data-video-fullscreen-state` to `native` or `fallback` on the container; CSS keys off that attribute. Other callers of `entity_live_view.html` (alerts, camera tiles, entity modals) and unavailable placeholders do not opt in.

- **Container target**: Full screen targets the `.video-container` wrapper rather than the inner `<video>` or `<img>` so in-player overlays (badge, spinner, fallback reasons) and the clip replay button remain visible.
- **Native vs fallback**: Uses `requestFullscreen()` / `exitFullscreen()` when `document.fullscreenEnabled` is true, and falls back to a fixed CSS viewport fill when element full screen is unavailable (notably iPhone Safari) or rejected. Both modes keep button state synced across `fullscreenchange`, `Escape`, and async antinode content swaps.
- **Auto-view suppression**: Full screen is a brief-look feature, not a long-term monitoring view. While it is active, it counts as user activity: `video-fullscreen.js` registers a suppressor through `Hi.autoView.addSuppressor()`, so auto-view never swaps content out from under a full-screen container.
- **Accepted native full-screen trade-off**: While the native Fullscreen API is active, the browser renders only the full-screen `.video-container` subtree in its top layer, hiding alert banners, alert modals, and the console lock overlay (alert audio still plays). The CSS fallback stacks below alert banners and modals.
- **QUnit tests**: `src/hi/static/tests/test-video-fullscreen.js` covers native vs fallback selection, external `fullscreenchange` synchronization, rejection fallback, `Escape` handling, and antinode swap / detachment cleanup.
