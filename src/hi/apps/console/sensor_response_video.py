import logging
from typing import Optional

from hi.apps.entity.transient_models import VideoStream
from hi.apps.sense.transient_models import SensorResponse

from hi.integrations.integration_manager import IntegrationManager

logger = logging.getLogger(__name__)


def get_sensor_response_video_stream(
        sensor_response : Optional[ SensorResponse ] ) -> Optional[ VideoStream ]:
    """Recorded video stream for a SensorResponse, from the integration that
    owns it. None if there is none, it is not available yet, or on any error."""
    if not sensor_response or not sensor_response.has_event_video_clip:
        return None

    try:
        # Get the entity from the sensor response
        if not sensor_response.sensor:
            logger.debug("SensorResponse has no associated sensor")
            return None

        entity = sensor_response.sensor.entity_state.entity

        gateway = IntegrationManager().get_integration_gateway(entity.integration_id)

        if not gateway:
            logger.warning(f"No integration gateway found for {entity.integration_id}")
            return None

        connector = gateway.get_connector()
        if connector is None:
            return None

        # Get recorded video stream from sensor response
        video_stream = connector.get_sensor_response_video_stream(sensor_response)

        if video_stream:
            return video_stream

        logger.debug("No video stream available for sensor response")
        return None

    except Exception as e:
        logger.error(f"Error getting video stream for sensor response: {e}")
        return None


def get_sensor_response_event_snapshot_url(
        sensor_response : Optional[ SensorResponse ] ) -> Optional[ str ]:
    """Per-event captured-frame URL for a SensorResponse, generated
    fresh by the owning gateway each render. Returns ``None`` when
    the response carries no snapshot (``has_event_video_snapshot``
    False), the integration can't produce one, or any error
    occurs."""
    if not sensor_response or not sensor_response.has_event_video_snapshot:
        return None

    try:
        if not sensor_response.sensor:
            logger.debug("SensorResponse has no associated sensor")
            return None

        entity = sensor_response.sensor.entity_state.entity
        gateway = IntegrationManager().get_integration_gateway(entity.integration_id)
        if not gateway:
            logger.warning(f"No integration gateway found for {entity.integration_id}")
            return None
        connector = gateway.get_connector()
        if connector is None:
            return None
        return connector.get_sensor_response_event_snapshot_url(sensor_response)
    except Exception as e:
        logger.error(f"Error getting event snapshot URL for sensor response: {e}")
        return None
