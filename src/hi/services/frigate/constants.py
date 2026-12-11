class FrigateApi:
    """Centralized Frigate wire-format strings (endpoint paths,
    response field names, object-class constants). All wire-side
    string literals for the Frigate integration MUST be declared
    here — see ``docs/dev/integrations/integration-guidelines.md``.

    Filled out incrementally as each capability is implemented.
    """

    # --- Endpoints (paths under the configured BASE_URL) ---
    EVENTS_PATH = '/api/events'
    STATS_PATH = '/api/stats'
    CONFIG_PATH = '/api/config'
    TIMELINE_PATH = '/api/timeline'

    CAMERA_SNAPSHOT_PATH_TEMPLATE = '/api/{camera_name}/latest.jpg'
    SNAPSHOT_HEIGHT_PARAM = 'h'      # latest.jpg scales the image to this height
    # Height for a REDUCED snapshot: about that of a 640-wide sub stream,
    # so a preview's poster matches its live video.
    REDUCED_SNAPSHOT_HEIGHT = 360
    CACHE_BUST_PARAM = '_t'
    EVENT_SNAPSHOT_PATH_TEMPLATE = '/api/events/{event_id}/snapshot.jpg'
    RECORDING_CLIP_PATH_TEMPLATE = (
        '/api/{camera_name}/start/{start_epoch}/end/{end_epoch}/clip.mp4'
    )

    # go2rtc's WebSocket API, proxied by Frigate's web server. The
    # browser connects directly, so the scheme follows the base URL's.
    GO2RTC_WS_PATH = '/live/mse/api/ws'
    GO2RTC_SOURCE_PARAM = 'src'
    WEBSOCKET_SCHEME_MAP = {
        'http': 'ws',
        'https': 'wss',
    }

    # --- /api/events query parameters and response fields ---
    AFTER_PARAM = 'after'
    IN_PROGRESS_PARAM = 'in_progress'
    INCLUDE_THUMBNAILS_PARAM = 'include_thumbnails'
    LIMIT_PARAM = 'limit'
    DATA_FIELD = 'data'
    MAX_SEVERITY_FIELD = 'max_severity'
    TOP_SCORE_FIELD = 'top_score'

    # --- data.max_severity wire values ---
    SEVERITY_ALERT = 'alert'
    SEVERITY_DETECTION = 'detection'

    # --- /api/timeline query parameters, fields and class_type values ---
    SOURCE_ID_PARAM = 'source_id'
    TIMESTAMP_FIELD = 'timestamp'
    CLASS_TYPE_FIELD = 'class_type'
    CLASS_TYPE_ACTIVE = 'active'
    CLASS_TYPE_STATIONARY = 'stationary'

    # --- /api/config per-camera fields ---
    RECORD_FIELD = 'record'
    ENABLED_FIELD = 'enabled'
    FRIENDLY_NAME_FIELD = 'friendly_name'
    LIVE_FIELD = 'live'
    STREAMS_FIELD = 'streams'          # 0.16+: label -> go2rtc stream name; first is the main stream
    LIVE_STREAM_NAME_FIELD = 'stream_name'  # 0.15: the one go2rtc stream name

    # --- /api/config top-level go2rtc fields ---
    GO2RTC_FIELD = 'go2rtc'    # Its STREAMS_FIELD maps stream name -> sources

    # --- /api/stats fields ---
    SERVICE_FIELD = 'service'
    VERSION_FIELD = 'version'

    # Frigate defaults both limits to 100. Its timeline is oldest-first, so
    # truncation would drop the newest entries, which are the ones HI needs.
    EVENTS_LIMIT = 500
    TIMELINE_LIMIT = 10000

    # --- Frigate object-class wire values (subset; extended as needed) ---
    OBJECT_CLASS_PERSON = 'person'
    OBJECT_CLASS_CAR = 'car'
    OBJECT_CLASS_DOG = 'dog'
    OBJECT_CLASS_CAT = 'cat'
    OBJECT_CLASS_PACKAGE = 'package'


class FrigateCameraDictKeys:
    """Keys of each ``FrigateClient.get_cameras()`` entry, which
    ``FrigateCamera.from_api_dict()`` parses."""
    NAME = 'name'
    CONFIG = 'config'                            # The camera's own config
    GO2RTC_STREAM_NAMES = 'go2rtc_stream_names'  # Streams go2rtc restreams


class FrigateDetailKeys:
    """``SensorResponse.detail_attrs`` keys used by the Frigate
    integration.

    WARNING: These keys are persisted in the database and surfaced in
    the event-detail UI. Changing them breaks historical data and
    requires a migration. Add new keys; do not rename.
    """
    EVENT_ID = 'Event Id'
    START_TIME = 'Start Time'
    OBJECT_CLASS = 'Object Class'
    SCORE = 'Score'
    SUB_LABEL = 'Sub Label'
    ZONES = 'Zones'
    DURATION_SECS = 'Duration (secs)'
    OBJECTS_SEEN = 'Objects Seen'


class FrigateTimeouts:
    """Centralized timing knobs."""

    # A poll is a few small ``/api/events`` requests plus a timeline per
    # moving alert object; its cost does not grow with the number of
    # cameras, so a short default is affordable.
    POLLING_INTERVAL_SECS = 2
    API_TIMEOUT_SECS = 10.0

    # How long polls reuse the camera list from ``/api/config``. Camera
    # names change only with Frigate's config file (restart, then sync),
    # but ``record.enabled`` can be toggled at runtime and decides whether
    # an activity offers a clip, so it is re-read this often.
    CAMERA_MAP_MAX_AGE_SECS = 60

    HEALTH_CHECK_INTERVAL_SECS = 30
    MONITOR_HEARTBEAT_TIMEOUT_SECS = 20

    # How long a camera must see no movement before its activity is over.
    # This is HI's choice and unrelated to when Frigate closes its events or
    # review items. Long enough to bridge Frigate briefly losing an object, or
    # one request for it failing; short enough that the camera's state tells
    # whether anything is moving now.
    ACTIVITY_HOLD_SECS = 5

    # With no successful poll for longer than this, what happened meanwhile
    # is unknown: movement is not assumed continuous nor reported late.
    MAX_POLL_GAP_SECS = 40

    # Footage included before and after an activity's movement. Its last
    # movement may be up to one poll later than HI saw.
    CLIP_PADDING_SECS = 5

    # Frigate writes recordings in segments, so footage only becomes
    # available some time after it was taken.
    CLIP_READY_DELAY_SECS = 15

    # Furthest an activity's start may precede the poll that first saw it.
    # An object can be in view long before it becomes an alert.
    MAX_ACTIVITY_LEAD_SECS = 30
