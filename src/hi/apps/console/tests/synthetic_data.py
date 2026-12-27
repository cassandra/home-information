from datetime import datetime
from typing import List

from hi.apps.alert.alarm import Alarm
from hi.apps.alert.enums import AlarmLevel, AlarmSource
from hi.apps.entity.enums import EntityStateType, EntityType
from hi.apps.entity.models import Entity, EntityState
from hi.apps.security.enums import SecurityLevel
from hi.apps.sense.models import Sensor
from hi.apps.sense.transient_models import SensorResponse
from hi.integrations.transient_models import IntegrationKey


class AutoViewSyntheticData:
    """ Cameras, and alarms raised by their motion sensors. """

    @classmethod
    def create_motion_sensor( cls, name : str, **entity_kwargs ) -> Sensor:
        """ On a new camera with a video stream, unless overridden. """
        entity_fields = {
            'name': name,
            'integration_id': f'test.camera.{name}',
            'integration_name': 'test_integration',
            'entity_type_str': str( EntityType.CAMERA ),
            'has_video_stream': True,
        }
        entity_fields.update( entity_kwargs )
        entity = Entity.objects.create( **entity_fields )
        return cls.add_motion_sensor( entity = entity )

    @classmethod
    def add_motion_sensor( cls, entity : Entity ) -> Sensor:
        entity_state = EntityState.objects.create(
            entity = entity,
            entity_state_type_str = str( EntityStateType.MOVEMENT ),
            name = 'motion',
        )
        return Sensor.objects.create(
            entity_state = entity_state,
            integration_id = f'test.motion.{entity_state.id}',
            integration_name = 'test_integration',
            name = 'motion',
        )

    @classmethod
    def create_alarm( cls,
                      sensors      : List[ Sensor ],
                      timestamp    : datetime,
                      alarm_level  : AlarmLevel      = AlarmLevel.WARNING,
                      alarm_type   : str             = 'motion' ) -> Alarm:
        return Alarm(
            alarm_source = AlarmSource.EVENT,
            alarm_type = alarm_type,
            alarm_level = alarm_level,
            title = 'Motion',
            sensor_response_list = [
                SensorResponse(
                    integration_key = IntegrationKey( 'test', 'motion' ),
                    value = 'active',
                    timestamp = timestamp,
                    sensor = sensor,
                )
                for sensor in sensors
            ],
            security_level = SecurityLevel.OFF,
            alarm_lifetime_secs = 600,
            timestamp = timestamp,
        )
