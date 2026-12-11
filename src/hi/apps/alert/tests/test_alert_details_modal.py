import logging

from django.template.loader import render_to_string
from django.urls import reverse

from hi.apps.alert.alert_display import AlertDisplayBuilder
from hi.apps.alert.enums import AlarmLevel
from hi.apps.alert.tests.synthetic_data import AlertSyntheticData
from hi.apps.entity.models import Entity, EntityState
from hi.apps.sense.models import Sensor
from hi.testing.base_test_case import BaseTestCase

logging.disable(logging.CRITICAL)


class TestAlertDetailsModal(BaseTestCase):

    def _render( self, alert ) -> str:
        return render_to_string(
            'alert/modals/alert_details.html',
            {
                'alert': alert,
                'alert_display': AlertDisplayBuilder( alert = alert ).build(),
            },
            request = self.create_hi_request(),
        )

    def test_unacknowledged_alert_offers_acknowledge(self):
        alert = AlertSyntheticData.create_single_alarm_alert(
            alarm_level = AlarmLevel.CRITICAL, title = 'Yard Motion',
        )
        html_str = self._render( alert )

        acknowledge_url = reverse( 'alert_acknowledge', kwargs = { 'alert_id': alert.id } )
        self.assertIn( f'action="{acknowledge_url}"', html_str )
        self.assertIn( 'id="hi-alert-acknowledge-button"', html_str )
        self.assertIn( 'name="csrfmiddlewaretoken"', html_str )
        self.assertIn( 'id="hi-modal-done"', html_str )
        return

    def test_acknowledged_alert_offers_only_done(self):
        alert = AlertSyntheticData.create_single_alarm_alert( alarm_level = AlarmLevel.WARNING )
        alert.is_acknowledged = True
        html_str = self._render( alert )

        self.assertNotIn( 'hi-alert-acknowledge-button', html_str )
        self.assertIn( 'id="hi-modal-done"', html_str )
        return

    def test_title_omits_level_prefix(self):
        alert = AlertSyntheticData.create_single_alarm_alert(
            alarm_level = AlarmLevel.CRITICAL, title = 'Yard Motion',
        )
        html_str = self._render( alert )

        self.assertIn( 'Yard Motion', html_str )
        self.assertNotIn( 'Critical: Yard Motion', html_str )
        return

    def test_header_and_badge_use_alert_level_colors(self):
        expected_level_class_by_level = {
            AlarmLevel.CRITICAL: 'hi-alarm-level-critical',
            AlarmLevel.WARNING: 'hi-alarm-level-warning',
            AlarmLevel.INFO: 'hi-alarm-level-info',
        }
        for alarm_level, level_class in expected_level_class_by_level.items():
            with self.subTest( alarm_level = alarm_level ):
                alert = AlertSyntheticData.create_single_alarm_alert( alarm_level = alarm_level )
                html_str = self._render( alert )
                self.assertIn( f'hi-alert-modal-header {level_class}', html_str )
                self.assertIn( f'badge hi-alert-level-badge {level_class}', html_str )
        return

    def _alert_from_sensor( self, provides_event_video_clip = False ):
        entity = Entity.objects.create( name = 'cart', entity_type_str = 'SERVER' )
        entity_state = EntityState.objects.create(
            entity = entity, entity_state_type_str = 'DISCRETE',
        )
        sensor = Sensor.objects.create(
            name = 'cart Status', entity_state = entity_state,
            integration_id = 'hass', integration_name = 'sensor.cart_status',
            provides_event_video_clip = provides_event_video_clip,
        )
        alert = AlertSyntheticData.create_single_alarm_alert( alarm_level = AlarmLevel.WARNING )
        alert.first_alarm.sensor_response_list[ 0 ].sensor = sensor
        return alert, entity, sensor

    def _video_url( self, entity, sensor ) -> str:
        return reverse( 'console_entity_video_sensor_history',
                        kwargs = { 'entity_id': entity.id, 'sensor_id': sensor.id } )

    def test_each_source_links_to_its_entity_current_status(self):
        alert, entity, sensor = self._alert_from_sensor()
        html_str = self._render( alert )

        status_url = reverse( 'entity_status', kwargs = { 'entity_id': entity.id } )
        self.assertIn( f'href="{status_url}"', html_str )
        self.assertNotIn( self._video_url( entity, sensor ), html_str )
        return

    def test_video_source_also_links_to_video_timeline(self):
        alert, entity, sensor = self._alert_from_sensor( provides_event_video_clip = True )
        html_str = self._render( alert )

        status_url = reverse( 'entity_status', kwargs = { 'entity_id': entity.id } )
        self.assertIn( f'href="{status_url}"', html_str )
        self.assertIn( f'href="{self._video_url( entity, sensor )}"', html_str )
        return

    def test_source_without_sensor_has_no_status_link(self):
        alert = AlertSyntheticData.create_single_alarm_alert( alarm_level = AlarmLevel.WARNING )
        html_str = self._render( alert )

        status_url_prefix = reverse( 'entity_status', kwargs = { 'entity_id': 0 } )[ :-1 ]
        self.assertNotIn( status_url_prefix, html_str )
        return
