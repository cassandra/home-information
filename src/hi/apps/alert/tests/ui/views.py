from datetime import timedelta

from django.core.exceptions import BadRequest
from django.shortcuts import render
from django.views.generic import View

import hi.apps.common.antinode as antinode
import hi.apps.common.datetimeproxy as datetimeproxy
from hi.apps.alert.alert_display import AlertDisplayBuilder
from hi.apps.alert.alert_helpers import AlertHelpers
from hi.apps.alert.enums import AlarmLevel
from hi.apps.alert.tests.synthetic_data import AlertSyntheticData
from hi.constants import DIVID


class TestUiAlertHomeView( View ):

    def get(self, request, *args, **kwargs):
        context = {
            'banner_scenarios': TestUiAlertBannerView.SCENARIOS,
        }
        return render(request, "alert/tests/ui/home.html", context )

    
class TestUiAlertDetailsView( View ):
    """
    View for testing alert details dialogs with various synthetic data scenarios.
    Uses the centralized AlertSyntheticData class for consistent test data generation.
    Renders the template directly without modifying system state.
    """

    def get( self, request, *args, **kwargs ):
        alert_type = kwargs.get('alert_type')
        
        # Create synthetic alert based on type using centralized synthetic data
        alert = self._create_synthetic_alert( alert_type )
        
        # Render template directly with synthetic data
        context = {
            'alert': alert,
            'alert_display': AlertDisplayBuilder( alert = alert ).build(),
        }
        return render( request, 'alert/modals/alert_details.html', context )

    def _create_synthetic_alert( self, alert_type ):
        """Create different types of synthetic alerts for testing using AlertSyntheticData."""
        
        if alert_type == 'single_info':
            return AlertSyntheticData.create_single_alarm_alert(
                alarm_level = AlarmLevel.INFO,
                has_image = False
            )
        elif alert_type == 'single_warning_image':
            return AlertSyntheticData.create_single_alarm_alert(
                alarm_level = AlarmLevel.WARNING,
                has_image = True,
                detail_attrs = {'Location': 'Kitchen', 'Sensor': 'Motion-01', 'Image': 'Captured'}
            )
        elif alert_type == 'single_critical_video':
            return AlertSyntheticData.create_single_alarm_alert(
                alarm_level = AlarmLevel.CRITICAL,
                has_image = True,
                detail_attrs = {
                    'Location': 'Kitchen', 
                    'Camera': 'Kitchen Camera',
                    'Motion Detected': 'Yes',
                    'Video Stream': 'Available'
                }
            )
        elif alert_type == 'multiple_alarms':
            return AlertSyntheticData.create_multiple_alarm_alert(
                alarm_count = 3,
                has_image = True
            )
        elif alert_type == 'event_based':
            return AlertSyntheticData.create_event_based_alert(
                has_image = True
            )
        elif alert_type == 'weather_alert':
            return AlertSyntheticData.create_weather_alert(
                has_image = False
            )
        else:
            raise BadRequest( f'Unknown alert type: {alert_type}' )


class TestUiAlertBannerView( View ):
    """
    Renders a synthetic alert list into the live alert banner, the same way
    the status poll and the acknowledge response do. Does not modify system
    state, so the banner's View/Acknowledge actions refer to alerts the
    server does not know about.
    """

    SCENARIOS = [
        ( 'single_critical', 'Single Alert (CRITICAL)' ),
        ( 'single_warning', 'Single Alert (WARNING)' ),
        ( 'single_info', 'Single Alert (INFO)' ),
        ( 'multiple', 'Multiple Alerts (critical + warning + info)' ),
        ( 'grouped', 'Grouped Alarms (CRITICAL x 4)' ),
        ( 'long_title', 'Long Title (+1 more)' ),
        ( 'none', 'No Alerts (clears banner)' ),
    ]

    def get( self, request, *args, **kwargs ):
        alert_list = self._create_synthetic_alert_list( kwargs.get( 'scenario' ))
        alert_list_html_str = AlertHelpers.alert_list_to_html_str(
            request = request,
            alert_list = alert_list,
        )
        return antinode.response(
            replace_map = {
                DIVID['ALERT_BANNER_CONTENT']: alert_list_html_str,
            },
        )

    def _create_synthetic_alert_list( self, scenario ):
        now = datetimeproxy.now()

        if scenario == 'single_critical':
            return [
                AlertSyntheticData.create_single_alarm_alert(
                    alarm_level = AlarmLevel.CRITICAL,
                    title = 'YardCamera Motion Alarm',
                ),
            ]
        elif scenario == 'single_warning':
            return [
                AlertSyntheticData.create_single_alarm_alert(
                    alarm_level = AlarmLevel.WARNING,
                    title = 'Garage Door Left Open',
                    timestamp = now - timedelta( minutes = 5 ),
                ),
            ]
        elif scenario == 'single_info':
            return [
                AlertSyntheticData.create_single_alarm_alert(
                    alarm_level = AlarmLevel.INFO,
                    title = 'Front Door Unlocked',
                    timestamp = now - timedelta( minutes = 15 ),
                ),
            ]
        elif scenario == 'multiple':
            # Deliberately not in priority order: the banner sorts for display.
            return [
                AlertSyntheticData.create_single_alarm_alert(
                    alarm_level = AlarmLevel.INFO,
                    title = 'Front Door Unlocked',
                    timestamp = now - timedelta( minutes = 15 ),
                ),
                AlertSyntheticData.create_single_alarm_alert(
                    alarm_level = AlarmLevel.CRITICAL,
                    title = 'YardCamera Motion Alarm',
                ),
                AlertSyntheticData.create_single_alarm_alert(
                    alarm_level = AlarmLevel.WARNING,
                    title = 'Garage Door Left Open',
                    timestamp = now - timedelta( minutes = 5 ),
                ),
            ]
        elif scenario == 'grouped':
            return [ self._create_grouped_alert( title = 'DriveCamera Person Detected',
                                                 alarm_count = 4 ) ]
        elif scenario == 'long_title':
            return [
                AlertSyntheticData.create_single_alarm_alert(
                    alarm_level = AlarmLevel.CRITICAL,
                    title = 'Back Patio Camera Person Detected While Security State Is Night',
                ),
                AlertSyntheticData.create_single_alarm_alert(
                    alarm_level = AlarmLevel.WARNING,
                    title = 'Basement Water Leak Sensor Battery Low',
                    timestamp = now - timedelta( hours = 1 ),
                ),
            ]
        elif scenario == 'none':
            return []
        else:
            raise BadRequest( f'Unknown banner scenario: {scenario}' )

    def _create_grouped_alert( self, title : str, alarm_count : int ):
        # Built from same-titled alarms, as real repeats are; the synthetic
        # multi-alarm factory prefixes its titles with the alarm level.
        alert = AlertSyntheticData.create_single_alarm_alert(
            alarm_level = AlarmLevel.CRITICAL,
            title = title,
            timestamp = datetimeproxy.now() - timedelta( minutes = 3 ),
        )
        for _ in range( alarm_count - 1 ):
            alert.upsert_alarm( AlertSyntheticData.create_single_alarm_alert(
                alarm_level = AlarmLevel.CRITICAL,
                title = title,
            ).first_alarm )
            continue
        return alert
