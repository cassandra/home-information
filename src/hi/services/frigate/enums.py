from hi.apps.attribute.enums import AttributeValueType
from hi.apps.common.enums import LabeledEnum

from hi.integrations.enums import IntegrationAttributeType

from .constants import FrigateTimeouts


class FrigateAttributeType( IntegrationAttributeType ):

    BASE_URL = (
        'Base URL',
        'e.g., http://frigate.local:5000',
        AttributeValueType.TEXT,
        None,
        True,
        True,
    )
    AUTH_HEADER = (
        'Authorization Header',
        'Optional. Sent verbatim as the Authorization header '
        '(e.g., "Basic <base64>" or "Bearer <token>").',
        AttributeValueType.SECRET,
        None,
        True,
        False,
    )
    ADD_ALARM_EVENTS = (
        'Add Alarm Events',
        'Create an alarm rule for each camera that fires when a person '
        'or car is seen. The rule can be edited afterwards.',
        AttributeValueType.BOOLEAN,
        None,
        True,
        False,
        True,
    )
    POLLING_INTERVAL_SECS = (
        'Polling Interval (seconds)',
        'How often the monitor polls Frigate for new events. Lower '
        'values are more responsive but increase API load on the '
        'Frigate server.',
        AttributeValueType.INTEGER,
        [ 1, 86400 ],   # 1 second to 24 hours
        True,
        True,
        str( FrigateTimeouts.POLLING_INTERVAL_SECS ),
    )


class FrigateLiveStreamStatus( LabeledEnum ):
    """Whether a camera's live video can play from the stream chosen for
    full-size views (``FrigateStreamRoles``)."""

    OK                        = ( 'OK', 'The full-size stream is restreamed' )
    FULL_SIZE_NOT_RESTREAMED  = ( 'Full-Size Not Restreamed', 'Another stream plays in its place' )
    NONE_RESTREAMED           = ( 'None Restreamed', 'No live video; snapshots only' )


class FrigateStreamRole( LabeledEnum ):
    """What a camera's live stream is used for. Frigate reports no stream
    resolution, so HI recognizes roles from labels and names
    (``FrigateStreamRoles``)."""

    FULL_SIZE  = ( 'Full Size', 'Played in full-size views' )
    PREVIEW    = ( 'Preview', 'Played in previews' )


class FrigateSeverity( LabeledEnum ):
    """Frigate's verdict on a tracked object, after it has applied labels,
    required zones and enabled flags. An object with no verdict has none."""

    ALERT      = ( 'Alert', '' )
    DETECTION  = ( 'Detection', '' )


class FrigateObjectMotion( LabeledEnum ):

    MOVING      = ( 'Moving', '' )
    STATIONARY  = ( 'Stationary', '' )


class FrigateActivityChangeType( LabeledEnum ):

    STARTED    = ( 'Started', '' )
    ESCALATED  = ( 'Escalated', 'A higher-priority object type joined' )
    ENDED      = ( 'Ended', '' )
