import logging
import time

from django import template

from hi.apps.console.sensor_response_video import (
    get_sensor_response_event_snapshot_url,
    get_sensor_response_video_stream,
)
from hi.apps.entity.enums import VideoQuality

from hi.integrations.integration_manager import IntegrationManager

logger = logging.getLogger(__name__)

register = template.Library()

# Names templates pass to choose a video quality, e.g.,
# ``{% entity_video_stream entity "reduced" as video_stream %}``.
VIDEO_QUALITY_BY_NAME = {
    'full': VideoQuality.FULL,
    'reduced': VideoQuality.REDUCED,
}


def to_video_quality( video_quality_name ) -> VideoQuality:
    """The quality a template asked for. No name (an omitted or unset
    template variable) means ``FULL``, as does an unknown one, which is
    logged as a template mistake."""
    if not video_quality_name:
        return VideoQuality.FULL
    video_quality = VIDEO_QUALITY_BY_NAME.get( video_quality_name )
    if video_quality is None:
        logger.warning( f'Unknown video quality name "{video_quality_name}"; using full quality.' )
        return VideoQuality.FULL
    return video_quality


@register.simple_tag
def sensor_response_video_stream(sensor_response):
    """Recorded ``VideoStream`` of a SensorResponse, or None."""
    return get_sensor_response_video_stream( sensor_response )


@register.simple_tag
def sensor_response_event_snapshot_url(sensor_response):
    """Captured-frame URL of a SensorResponse, or None."""
    return get_sensor_response_event_snapshot_url( sensor_response )


@register.simple_tag
def entity_video_stream(entity, video_quality_name=None):
    """
    Get entity live video stream for an entity object.

    Args:
        entity: Entity object
        video_quality_name: Optional key of ``VIDEO_QUALITY_BY_NAME``

    Returns:
        VideoStream object or None if no video available
    """
    if not entity:
        return None

    try:
        gateway = IntegrationManager().get_integration_gateway(entity.integration_id)

        if not gateway:
            logger.warning(f"No integration gateway found for {entity.integration_id}")
            return None

        connector = gateway.get_connector()
        if connector is None:
            return None

        video_stream = connector.get_entity_video_stream(
            entity,
            video_quality = to_video_quality( video_quality_name ),
        )

        if video_stream:
            return video_stream

        logger.debug(f"No video stream available for entity {entity.id}")
        return None

    except Exception as e:
        logger.error(f"Error getting video stream for entity {entity.id}: {e}")
        return None


@register.simple_tag
def cache_bust_url(url):
    """Append a unique cache-busting query parameter so each template
    render produces a distinct URL. Snapshot URLs are otherwise stable
    enough (ZM uses 1-second resolution; HA's access_token rotates only
    every few minutes) that the browser serves a stale image when an
    async partial-DOM update revisits the same camera."""
    if not url:
        return url
    sep = '&' if '?' in url else '?'
    return f'{url}{sep}_cb={time.time_ns()}'


@register.simple_tag
def entity_video_snapshot(entity, video_quality_name=None):
    """Get the current still-image snapshot for an entity, if available,
    at the quality named by ``video_quality_name`` (a key of
    ``VIDEO_QUALITY_BY_NAME``; omitted means full).

    Returns a ``VideoSnapshot`` (with ``source_url``) or ``None``.
    Parallel to ``entity_video_stream`` but for the snapshot capability.
    """
    if not entity:
        return None

    try:
        gateway = IntegrationManager().get_integration_gateway(entity.integration_id)
        if not gateway:
            logger.warning(f"No integration gateway found for {entity.integration_id}")
            return None
        connector = gateway.get_connector()
        if connector is None:
            return None
        return connector.get_entity_video_snapshot(
            entity,
            video_quality = to_video_quality( video_quality_name ),
        )
    except Exception as e:
        logger.error(f"Error getting video snapshot for entity {entity.id}: {e}")
        return None
