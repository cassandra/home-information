from dataclasses import dataclass
from datetime import datetime
from typing import Dict, List

from hi.apps.alert.alert import Alert

from .console_manager import ConsoleManager


@dataclass( frozen = True )
class AlarmRank:
    """ How strongly current alerts call for attention to something. """

    priority         : int
    latest_datetime  : datetime

    @property
    def sort_key( self ):
        return ( self.priority, self.latest_datetime )

    def merge( self, other : 'AlarmRank' ) -> 'AlarmRank':
        return AlarmRank(
            priority = max( self.priority, other.priority ),
            latest_datetime = max( self.latest_datetime, other.latest_datetime ),
        )


@dataclass( frozen = True )
class AutoViewStream:

    entity_id   : int
    alarm_rank  : AlarmRank


class AutoViewStreamSelector:
    """
    Finds the live feeds that alerts refer to. A feed belongs to the entity
    whose sensor is in an alarm; alarms from anything else are ignored.
    """

    @classmethod
    def get_ranked_streams( cls, alert_list : List[ Alert ] ) -> List[ AutoViewStream ]:
        """
        One per entity, highest priority first, then newest alarm first.
        Runs on every status poll, so relies on the cached camera list
        instead of querying.
        """
        entity_id_to_rank = cls._get_entity_ranks( alert_list )
        if not entity_id_to_rank:
            return []

        stream_list = [
            AutoViewStream( entity_id = entity.id, alarm_rank = entity_id_to_rank[entity.id] )
            for entity in ConsoleManager().get_camera_entities( entity_id_to_rank )
            if entity.has_live_feed
        ]
        stream_list.sort( key = lambda stream : stream.alarm_rank.sort_key, reverse = True )
        return stream_list

    @staticmethod
    def _get_entity_ranks( alert_list : List[ Alert ] ) -> Dict[ int, AlarmRank ]:
        entity_id_to_rank = dict()
        for alert in alert_list:
            for alarm in alert.alarm_list:
                alarm_rank = AlarmRank(
                    priority = alert.alert_priority,
                    latest_datetime = alarm.timestamp,
                )
                for sensor_response in alarm.sensor_response_list:
                    if not sensor_response.sensor:
                        continue
                    entity_id = sensor_response.sensor.entity_state.entity_id
                    existing_rank = entity_id_to_rank.get( entity_id, alarm_rank )
                    entity_id_to_rank[entity_id] = existing_rank.merge( alarm_rank )
                    continue
                continue
            continue
        return entity_id_to_rank
