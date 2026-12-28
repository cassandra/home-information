from hi.apps.common.keypad_spec import KeypadSpec


class ConsoleConstants:

    LOCK_PIN_KEYPAD = KeypadSpec(
        alphabet = '1234567890',
        length = 4,
        columns = 3,
    )
    LOCK_PIN_FORMAT_MESSAGE = f'PIN must be exactly {LOCK_PIN_KEYPAD.length} digits.'

    CONSOLE_LOCKED_SESSION_VAR = 'console_locked'
    UNLOCK_FAILURE_COUNT_SESSION_VAR = 'console_unlock_failure_count'
    UNLOCK_LOCKOUT_UNTIL_SESSION_VAR = 'console_unlock_lockout_until'
    CONSOLE_AWAY_LOCK_TIMESTAMP_SESSION_VAR = 'console_away_lock_timestamp'
    CONSOLE_LOCK_SOURCE_SESSION_VAR = 'console_lock_source'
    CONSOLE_LOCK_AWAY_EPISODE_SESSION_VAR = 'console_lock_away_episode'
    AWAY_LOCK_RELEASE_CACHE_KEY = 'hi.console.away.lock_release_timestamp'

    # Fewer than this is a single camera's view, not a multi-stream one.
    MULTI_STREAM_MIN_ENTITIES = 2

    # Many browsers allow only about 6 HTTP/1.1 connections per host, and
    # each MJPEG stream holds one.
    MULTI_STREAM_MAX_ENTITIES = 6

    # More tiles would be too small to make out from across the room.
    AUTO_VIEW_MAX_ENTITIES = 4

    DEVICE_CAPABILITIES_COOKIE_NAME = 'hi_device_capabilities'
    DEVICE_CAPABILITIES_COOKIE_MAX_AGE_SECS = 10 * 365 * 24 * 60 * 60

    SLEEP_MODE_COOKIE_NAME = 'hi_sleep_mode'
