import datetime
import logging
from dataclasses import dataclass
from typing import List

from django.apps import apps

from hi.apps.common.module_utils import import_module_safe

logger = logging.getLogger(__name__)


@dataclass( frozen = True )
class TimeWaypoint:
    """ A labeled upcoming time worth jumping the virtual clock to. """
    label              : str
    waypoint_datetime  : datetime.datetime


class TimeWaypointDiscovery:
    """
    Any app can offer waypoints by defining, in its own
    "tests/devtools/time_waypoints.py":

        def get_time_waypoints( now : datetime.datetime ) -> List[ TimeWaypoint ]

    Found the same way as the apps' devtools URLs.
    """

    PROVIDER_MODULE_SUFFIX = 'tests.devtools.time_waypoints'
    PROVIDER_FUNCTION_NAME = 'get_time_waypoints'

    @classmethod
    def get_time_waypoints( cls, now : datetime.datetime ) -> List[ TimeWaypoint ]:
        time_waypoint_list = list()
        for app_config in apps.get_app_configs():
            if not app_config.name.startswith( 'hi' ):
                continue
            module_name = f'{app_config.name}.{cls.PROVIDER_MODULE_SUFFIX}'
            try:
                module = import_module_safe( module_name = module_name )
                if module:
                    provider = getattr( module, cls.PROVIDER_FUNCTION_NAME )
                    time_waypoint_list.extend( provider( now ))
            except Exception:
                logger.exception( f'Problem getting time waypoints from {module_name}.' )
            continue
        time_waypoint_list.sort( key = lambda waypoint: waypoint.waypoint_datetime )
        return time_waypoint_list
