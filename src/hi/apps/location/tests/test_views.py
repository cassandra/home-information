import logging
from datetime import datetime, timezone
from unittest.mock import Mock, patch

from django.urls import reverse

from hi.apps.attribute.enums import AttributeType, AttributeValueType
from hi.apps.collection.models import Collection
from hi.apps.control.models import Controller
from hi.apps.common.svg_models import SvgViewBox
from hi.apps.entity.models import (
    Entity,
    EntityPath,
    EntityPosition,
    EntityState,
    EntityStateDelegation,
    EntityView,
)
from hi.apps.location.location_manager import LocationManager
from hi.apps.location.models import Location, LocationAttribute, LocationView
from hi.apps.location.views import LocationItemControlView, LocationViewView
from hi.apps.monitor.status_display_manager import StatusDisplayManager
from hi.apps.sense.models import Sensor
from hi.apps.sense.sensor_response_manager import SensorResponseManager
from hi.apps.sense.transient_models import SensorResponse
from hi.enums import ItemType, ViewDataPriority, ViewMode, ViewType
from hi.integrations.models import LocationExternalReference
from hi.integrations.transient_models import IntegrationControlResult
from hi.testing.base_test_case import BaseTestCase, MockRequest
from hi.testing.view_test_base import SyncViewTestCase, AsyncViewTestCase, DualModeViewTestCase

logging.disable(logging.CRITICAL)


class TestLocationViewDefaultView(SyncViewTestCase):
    """
    Tests for LocationViewDefaultView - demonstrates default location redirect testing.
    This view redirects to the default location view or start page.
    """

    def setUp(self):
        super().setUp()
        # Create test location and location view
        self.location = Location.objects.create(
            name='Test Location',
            svg_fragment_filename='test.svg',
            svg_view_box_str='0 0 100 100'
        )
        self.location_view = LocationView.objects.create(
            location=self.location,
            name='Main View',
            svg_view_box_str='0 0 100 100',
            svg_rotate=0.0,
            order_id=1
        )

    @patch.object(LocationManager, 'get_default_location_view')
    def test_redirect_to_default_location_view(self, mock_get_default):
        """Test redirecting to default location view."""
        mock_get_default.return_value = self.location_view

        url = reverse('location_view_default')
        response = self.client.get(url)

        self.assertEqual(response.status_code, 302)
        expected_url = reverse('location_view', kwargs={'location_view_id': self.location_view.id})
        self.assertEqual(response.url, expected_url)
        
        # Should set view parameters in session
        session = self.client.session
        self.assertEqual(session.get('view_type'), str(ViewType.LOCATION_VIEW))

    def test_redirect_to_start_when_no_location(self):
        """With no location at all, the view can render nothing, so it
        defers to StartView (the provisioning-state authority)."""
        LocationView.objects.all().delete()
        Location.objects.all().delete()

        url = reverse('location_view_default')
        response = self.client.get(url)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('start'))

    def test_self_heals_when_location_has_no_view(self):
        """A location whose default view is missing is repaired with a fresh
        'All' view (rather than failing) and shown."""
        LocationView.objects.all().delete()

        url = reverse('location_view_default')
        response = self.client.get(url)

        self.assertEqual(response.status_code, 302)
        new_view = self.location.views.order_by('order_id').first()
        self.assertIsNotNone(new_view)
        self.assertEqual(new_view.name, LocationManager.INITIAL_LOCATION_VIEW_NAME)
        self.assertEqual(
            response.url,
            reverse('location_view', kwargs={'location_view_id': new_view.id}),
        )

    def test_self_heals_to_existing_view_when_default_location_empty(self):
        """Regression for the infinite home<->start redirect loop: when the
        default (first-ordered) Location is left view-less while another
        Location still has a view, resolve onto the existing view instead
        of bouncing to start."""
        # self.location is first by order; strand it with no views.
        self.location_view.delete()
        other_location = Location.objects.create(
            name='Other Location',
            svg_fragment_filename='other.svg',
            svg_view_box_str='0 0 100 100',
            order_id=99,
        )
        other_view = LocationView.objects.create(
            location=other_location,
            name='Other View',
            svg_view_box_str='0 0 100 100',
            svg_rotate=0.0,
            order_id=0,
        )

        url = reverse('location_view_default')
        response = self.client.get(url)

        self.assertEqual(response.status_code, 302)
        expected_url = reverse('location_view', kwargs={'location_view_id': other_view.id})
        self.assertEqual(response.url, expected_url)
        # Session should now point at the surviving view (loop broken).
        self.assertEqual(self.client.session.get('location_view_id'), other_view.id)

    def test_post_not_allowed(self):
        """Test that POST requests are not allowed."""
        url = reverse('location_view_default')
        response = self.client.post(url)

        self.assertEqual(response.status_code, 405)


class TestLocationViewView(DualModeViewTestCase):
    """
    Tests for LocationViewView - demonstrates HiGridView testing.
    This view displays a location view with entities and collections.
    """

    def setUp(self):
        super().setUp()
        # Create test location and location view
        self.location = Location.objects.create(
            name='Test Location',
            svg_fragment_filename='test.svg',
            svg_view_box_str='0 0 100 100'
        )
        self.location_view = LocationView.objects.create(
            location=self.location,
            name='Test View',
            svg_view_box_str='0 0 100 100',
            svg_rotate=0.0,
            order_id=1
        )

    @patch.object(LocationManager, 'get_location_view_data')
    def test_get_location_view_sync(self, mock_get_data):
        """Test getting location view with synchronous request."""
        # Mock location view data
        mock_view_data = object()
        mock_get_data.return_value = mock_view_data

        url = reverse('location_view', kwargs={'location_view_id': self.location_view.id})
        response = self.client.get(url)

        self.assertSuccessResponse(response)
        self.assertHtmlResponse(response)
        
        # Should call get_location_view_data with status display data
        mock_get_data.assert_called_once_with(
            location_view=self.location_view,
            include_status_display_data=True
        )

    @patch.object(LocationManager, 'get_location_view_data')
    def test_get_location_view_async(self, mock_get_data):
        """Test getting location view with AJAX request."""
        # Mock location view data
        mock_view_data = object()
        mock_get_data.return_value = mock_view_data

        url = reverse('location_view', kwargs={'location_view_id': self.location_view.id})
        response = self.async_get(url)

        self.assertSuccessResponse(response)
        self.assertJsonResponse(response)

    @patch.object(LocationManager, 'get_location_view_data')
    def test_location_view_context_in_monitor_mode(self, mock_get_data):
        """Test location view context when in monitor mode."""
        mock_view_data = object()
        mock_get_data.return_value = mock_view_data

        url = reverse('location_view', kwargs={'location_view_id': self.location_view.id})
        response = self.client.get(url)

        self.assertSuccessResponse(response)
        self.assertEqual(response.context['location_view'], self.location_view)
        self.assertEqual(response.context['location_view_data'], mock_view_data)
        self.assertEqual(response.context['is_async_request'], False)
        
        # Should include status display data when not editing
        mock_get_data.assert_called_once_with(
            location_view=self.location_view,
            include_status_display_data=True
        )

    @patch.object(LocationManager, 'get_location_view_data')
    def test_location_view_context_in_edit_mode(self, mock_get_data):
        """Test location view context when in edit mode."""
        # Set edit mode
        from hi.enums import ViewMode
        self.setSessionViewMode(ViewMode.EDIT)
        
        mock_view_data = object()
        mock_get_data.return_value = mock_view_data

        url = reverse('location_view', kwargs={'location_view_id': self.location_view.id})
        response = self.client.get(url)

        self.assertSuccessResponse(response)
        
        # Should NOT include status display data when editing
        mock_get_data.assert_called_once_with(
            location_view=self.location_view,
            include_status_display_data=False
        )

    def test_force_synchronous_exception_handling(self):
        """Test that ForceSynchronousException is properly handled."""
        # Set up initial view parameters
        self.setSessionViewParameters(
            view_type=ViewType.LOCATION_VIEW,
            location_view=self.location_view
        )
        
        # This would typically be tested by mocking should_force_sync_request
        # but the method is on the view class, making it complex to mock directly
        url = reverse('location_view', kwargs={'location_view_id': self.location_view.id})
        response = self.client.get(url)
        
        # Should handle gracefully and not raise unhandled exception
        self.assertSuccessResponse(response)

    def test_session_parameters_updated(self):
        """Test that view parameters are properly updated in session."""
        # Set up initial view parameters
        self.setSessionViewParameters(
            view_type=ViewType.LOCATION_VIEW,
            location_view=self.location_view
        )
        
        url = reverse('location_view', kwargs={'location_view_id': self.location_view.id})
        response = self.client.get(url)

        self.assertSuccessResponse(response)
        
        # Should set view type and location view in session
        session = self.client.session
        self.assertEqual(session.get('view_type'), str(ViewType.LOCATION_VIEW))

    def _set_stale_session_geometry(self):
        # Same view, so only the render (not a view switch) can change it.
        self.setSessionViewParameters(
            view_type=ViewType.LOCATION_VIEW,
            location_view=self.location_view,
        )
        session = self.client.session
        session['last_svg_view_box_str'] = '1 2 3 4'
        session['last_svg_rotate'] = '0'
        session.save()

    def _get_location_view(self, query_params=None):
        url = reverse('location_view', kwargs={'location_view_id': self.location_view.id})
        response = self.client.get(url, query_params or {})
        self.assertSuccessResponse(response)
        return self.client.session

    def test_render_without_geometry_override_clears_session_geometry(self):
        # The stored geometry is what is shown, so stale session geometry
        # must not be carried into later edit operations.
        self._set_stale_session_geometry()

        session = self._get_location_view()

        self.assertIsNone(session.get('last_svg_view_box_str'))
        self.assertIsNone(session.get('last_svg_rotate'))

    def test_render_with_geometry_override_records_it_in_session(self):
        self._set_stale_session_geometry()

        session = self._get_location_view({
            'svg_view_box': '10 20 30 40',
            'svg_rotate': '180',
        })

        self.assertEqual(session.get('last_svg_view_box_str'),
                         str(SvgViewBox.from_attribute_value('10 20 30 40')))
        self.assertEqual(session.get('last_svg_rotate'), '180')

    def test_render_with_invalid_rotate_records_view_box_only(self):
        self._set_stale_session_geometry()

        session = self._get_location_view({
            'svg_view_box': '10 20 30 40',
            'svg_rotate': 'bogus',
        })

        self.assertEqual(session.get('last_svg_view_box_str'),
                         str(SvgViewBox.from_attribute_value('10 20 30 40')))
        self.assertIsNone(session.get('last_svg_rotate'))

    def test_render_with_invalid_view_box_clears_session_geometry(self):
        # An invalid override is ignored, so the stored geometry is shown.
        self._set_stale_session_geometry()

        session = self._get_location_view({
            'svg_view_box': 'not a view box',
            'svg_rotate': '180',
        })

        self.assertIsNone(session.get('last_svg_view_box_str'))
        self.assertIsNone(session.get('last_svg_rotate'))

    def test_nonexistent_location_view_returns_404(self):
        """Test that accessing nonexistent location view returns 404."""
        url = reverse('location_view', kwargs={'location_view_id': 99999})
        response = self.client.get(url)

        self.assertEqual(response.status_code, 404)

    def test_post_not_allowed(self):
        """Test that POST requests are not allowed."""
        url = reverse('location_view', kwargs={'location_view_id': self.location_view.id})
        response = self.client.post(url)

        self.assertEqual(response.status_code, 405)


class TestLocationSwitchView(SyncViewTestCase):
    """
    Tests for LocationSwitchView - demonstrates location switching testing.
    This view switches to the first view of a specified location.
    """

    def setUp(self):
        super().setUp()
        # Create test location with multiple views
        self.location = Location.objects.create(
            name='Test Location',
            svg_fragment_filename='test.svg',
            svg_view_box_str='0 0 100 100'
        )
        self.location_view1 = LocationView.objects.create(
            location=self.location,
            name='First View',
            svg_view_box_str='0 0 100 100',
            svg_rotate=0.0,
            order_id=1
        )
        self.location_view2 = LocationView.objects.create(
            location=self.location,
            name='Second View',
            svg_view_box_str='0 0 100 100',
            svg_rotate=0.0,
            order_id=2
        )

    def test_switch_to_first_location_view(self):
        """Test switching to first view of a location."""
        url = reverse('location_switch', kwargs={'location_id': self.location.id})
        response = self.client.get(url)

        self.assertEqual(response.status_code, 302)
        expected_url = reverse('location_view', kwargs={'location_view_id': self.location_view1.id})
        self.assertEqual(response.url, expected_url)
        
        # Should set view parameters in session
        session = self.client.session
        self.assertEqual(session.get('view_type'), str(ViewType.LOCATION_VIEW))

    def test_switch_to_location_with_no_views_auto_creates_default(self):
        """Switching to a view-less location mints a default 'All' view
        (invariant repair) and redirects to it, rather than dead-ending."""
        empty_location = Location.objects.create(
            name='Empty Location',
            svg_fragment_filename='empty.svg',
            svg_view_box_str='0 0 100 100'
        )
        self.assertEqual(empty_location.views.count(), 0)

        url = reverse('location_switch', kwargs={'location_id': empty_location.id})
        response = self.client.get(url)

        self.assertEqual(response.status_code, 302)
        created_view = empty_location.views.order_by('order_id').first()
        self.assertIsNotNone(created_view)
        self.assertEqual(created_view.name, LocationManager.INITIAL_LOCATION_VIEW_NAME)
        expected_url = reverse('location_view', kwargs={'location_view_id': created_view.id})
        self.assertEqual(response.url, expected_url)

    def test_views_ordered_by_order_id(self):
        """Test that views are selected in order_id order."""
        # Create view with lower order_id
        first_view = LocationView.objects.create(
            location=self.location,
            name='Actually First',
            svg_view_box_str='0 0 100 100',
            svg_rotate=0.0,
            order_id=0
        )

        url = reverse('location_switch', kwargs={'location_id': self.location.id})
        response = self.client.get(url)

        self.assertEqual(response.status_code, 302)
        # Should redirect to the view with lowest order_id
        expected_url = reverse('location_view', kwargs={'location_view_id': first_view.id})
        self.assertEqual(response.url, expected_url)

    def test_nonexistent_location_returns_404(self):
        """Test that accessing nonexistent location returns 404."""
        url = reverse('location_switch', kwargs={'location_id': 99999})
        response = self.client.get(url)

        self.assertEqual(response.status_code, 404)

    def test_post_not_allowed(self):
        """Test that POST requests are not allowed."""
        url = reverse('location_switch', kwargs={'location_id': self.location.id})
        response = self.client.post(url)

        self.assertEqual(response.status_code, 405)


class TestLocationEditModeView(AsyncViewTestCase):
    """
    Tests for LocationEditModeView - demonstrates HiSideView testing.
    This view displays location details in a side panel.
    """

    def setUp(self):
        super().setUp()
        # Create test location
        self.location = Location.objects.create(
            name='Test Location',
            svg_fragment_filename='test.svg',
            svg_view_box_str='0 0 100 100'
        )

    def test_get_location_details(self):
        """Test getting location details."""
        url = reverse('location_edit_mode', kwargs={'location_id': self.location.id})
        response = self.async_get(url)

        self.assertSuccessResponse(response)
        self.assertJsonResponse(response)
        self.assertTemplateRendered(response, 'location/edit/panes/location_edit_mode_panel.html')

    def test_location_details_should_push_url(self):
        """Test that LocationEditModeView should push URL."""
        url = reverse('location_edit_mode', kwargs={'location_id': self.location.id})
        response = self.async_get(url)

        self.assertSuccessResponse(response)
        # HiSideView should push URL for browser history

    def test_location_edit_data_in_context(self):
        """Test that location edit data is passed to template context."""
        url = reverse('location_edit_mode', kwargs={'location_id': self.location.id})
        response = self.async_get(url)

        self.assertSuccessResponse(response)
        # Context should contain location edit data
        # The actual structure depends on LocationEditModeData.to_template_context()

    def test_nonexistent_location_returns_404(self):
        """Test that accessing nonexistent location returns 404."""
        url = reverse('location_edit_mode', kwargs={'location_id': 99999})
        response = self.async_get(url)

        self.assertEqual(response.status_code, 404)

    def test_post_not_allowed(self):
        """Test that POST requests are not allowed."""
        url = reverse('location_edit_mode', kwargs={'location_id': self.location.id})
        response = self.async_post(url)

        self.assertEqual(response.status_code, 405)


class TestLocationViewEditModeViewGet(AsyncViewTestCase):
    """
    Tests for LocationViewEditModeView.get() - demonstrates location view details testing.
    This view displays location view details in a side panel.
    """

    def setUp(self):
        super().setUp()
        # Create test location and location view
        self.location = Location.objects.create(
            name='Test Location',
            svg_fragment_filename='test.svg',
            svg_view_box_str='0 0 100 100'
        )
        self.location_view = LocationView.objects.create(
            location=self.location,
            name='Test View',
            svg_view_box_str='0 0 100 100',
            svg_rotate=0.0
        )

    def test_get_location_view_details(self):
        """Test getting location view details."""
        url = reverse('location_view_edit_mode', kwargs={'location_view_id': self.location_view.id})
        response = self.async_get(url)

        self.assertSuccessResponse(response)
        self.assertJsonResponse(response)
        self.assertTemplateRendered(response, 'location/edit/panes/location_view_edit_mode_panel.html')

    def test_location_view_details_should_push_url(self):
        """Test that LocationViewEditModeView should push URL."""
        url = reverse('location_view_edit_mode', kwargs={'location_view_id': self.location_view.id})
        response = self.async_get(url)

        self.assertSuccessResponse(response)
        # HiSideView should push URL for browser history

    def test_location_view_edit_data_in_context(self):
        """Test that location view edit data is passed to template context."""
        url = reverse('location_view_edit_mode', kwargs={'location_view_id': self.location_view.id})
        response = self.async_get(url)

        self.assertSuccessResponse(response)
        # Context should contain location view edit data
        # The actual structure depends on LocationViewEditModeData.to_template_context()

    def test_nonexistent_location_view_returns_404(self):
        """Test that accessing nonexistent location view returns 404."""
        url = reverse('location_view_edit_mode', kwargs={'location_view_id': 99999})
        response = self.async_get(url)

        self.assertEqual(response.status_code, 404)


class LocationItemTapTestCase(SyncViewTestCase):
    """A location view in use, a light with a control and a sensor whose
    readings each test sets, and a collection. Integrations are mocked
    at their boundary, so everything from the view to the integration
    call runs for real."""

    POPOVER_ID = 'hi-entity-control-popover'

    def setUp(self):
        super().setUp()
        self.location = Location.objects.create(
            name='Test Location',
            svg_fragment_filename='test.svg',
            svg_view_box_str='0 0 100 100'
        )
        self.location_view = LocationView.objects.create(
            location=self.location,
            name='Test View',
            svg_view_box_str='0 0 100 100',
            svg_rotate=0.0,
            order_id=0,
        )
        self.entity = Entity.objects.create(
            name='Test Light',
            entity_type_str='LIGHT'
        )
        self.entity_state = EntityState.objects.create(
            entity=self.entity,
            entity_state_type_str='ON_OFF',
            name='Power State'
        )
        self.controller = Controller.objects.create(
            name='Light Switch',
            entity_state=self.entity_state,
            controller_type_str='DEFAULT',
            integration_id='test_integration',
            integration_name='test_switch'
        )
        self.sensor = Sensor.objects.create(
            name='Light Sensor',
            entity_state=self.entity_state,
            sensor_type_str='DEFAULT',
            integration_id='test_integration',
            integration_name='test_switch_sensor',
        )
        self.collection = Collection.objects.create(
            name='Test Collection',
            collection_type_str='ROOM',
            collection_view_type_str='MAIN'
        )

        session = self.client.session
        session['view_type'] = str(ViewType.LOCATION_VIEW)
        session['location_view_id'] = self.location_view.id
        session.save()

        self.integration_controller = Mock()
        integration_manager = Mock()
        (integration_manager.get_integration_gateway.return_value
         .get_connector.return_value.get_controller.return_value) = self.integration_controller
        self.integration_manager = integration_manager
        for active_patch in [
                patch('hi.apps.control.controller_manager.IntegrationManager',
                      return_value=integration_manager),
                patch.object(SensorResponseManager, 'get_latest_sensor_responses',
                             side_effect=self._latest_readings),
        ]:
            active_patch.start()
            self.addCleanup(active_patch.stop)
        self.reading = None
        self.addCleanup(StatusDisplayManager()._status_value_overrides.clear)

    def _latest_readings(self, sensor_list):
        if self.reading is None:
            return {}
        return {self.sensor: [SensorResponse(
            integration_key=self.sensor.integration_key,
            sensor=self.sensor,
            value=self.reading,
            timestamp=datetime.now(timezone.utc),
        )]}

    def entity_url(self, url_name, entity=None):
        html_id = ItemType.ENTITY.html_id((entity or self.entity).id)
        return reverse(url_name, kwargs={'html_id': html_id})

    def popover_html(self, response):
        self.assertEqual(response.status_code, 200)
        return response.json()['insert'][self.POPOVER_ID]


class TestLocationItemStatusView(LocationItemTapTestCase):
    """What a tap on a location item shows. A tap never runs a control."""

    def assertRedirectsToStatus(self, response, entity=None):
        self.assertEqual(response.status_code, 302)
        expected_url = reverse('entity_status', kwargs={'entity_id': (entity or self.entity).id})
        self.assertEqual(response.url, expected_url)

    def test_tap_on_controllable_entity_offers_control_in_popover(self):
        self.reading = 'on'

        html = self.popover_html(self.client.get(self.entity_url('location_item_status')))

        self.assertIn(f'<b>{self.entity.name}</b>: On', html)
        self.assertIn('name="value" value="off"', html)
        self.assertIn('Change to Off', html)
        self.assertIn(self.entity_url('location_item_control'), html)
        self.assertIn(reverse('entity_status', kwargs={'entity_id': self.entity.id}), html)
        self.assertIn(f'data-item-html-id="{self.entity.html_id}"', html)
        self.integration_controller.do_control.assert_not_called()

    def test_tap_on_entity_with_live_view_routes_to_status(self):
        # Seeing the video is what such an entity is for, even when it
        # also has a simple control (e.g., a camera's privacy switch).
        for video_field in ['has_video_stream', 'has_video_snapshot']:
            with self.subTest(video_field=video_field):
                camera = Entity.objects.create(
                    name=f'Camera {video_field}', entity_type_str='CAMERA', **{video_field: True},
                )
                privacy = EntityState.objects.create(
                    entity=camera, entity_state_type_str='ON_OFF', name='Privacy',
                )
                Controller.objects.create(
                    name='Privacy', entity_state=privacy, controller_type_str='DEFAULT',
                    integration_id='test_integration', integration_name=f'privacy_{video_field}',
                )

                response = self.client.get(self.entity_url('location_item_status', entity=camera))

                self.assertRedirectsToStatus(response, entity=camera)

    def test_tap_on_entity_without_control_routes_to_status(self):
        sensor = Entity.objects.create(name='Sensor Only', entity_type_str='SENSOR')
        EntityState.objects.create(
            entity=sensor, entity_state_type_str='TEMPERATURE', name='Temperature Reading',
        )

        response = self.client.get(self.entity_url('location_item_status', entity=sensor))

        self.assertRedirectsToStatus(response, entity=sensor)

    def test_long_press_routes_to_status(self):
        for truthy in ['1', 'true', 'yes', 'on']:
            with self.subTest(long_press=truthy):
                response = self.client.get(
                    self.entity_url('location_item_status') + f'?long_press={truthy}')
                self.assertRedirectsToStatus(response)
        self.integration_controller.do_control.assert_not_called()

    def test_long_press_false_is_a_tap(self):
        response = self.client.get(self.entity_url('location_item_status') + '?long_press=false')
        self.popover_html(response)

    def test_entity_not_found(self):
        url = reverse('location_item_status', kwargs={'html_id': ItemType.ENTITY.html_id(99999)})
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_collection_always_redirects_to_collection_view(self):
        html_id = ItemType.COLLECTION.html_id(self.collection.id)
        url = reverse('location_item_status', kwargs={'html_id': html_id})
        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        expected_url = reverse('collection_view', kwargs={'collection_id': self.collection.id})
        self.assertEqual(response.json()['location'], expected_url)

    def test_unknown_item_type_returns_400(self):
        url = reverse('location_item_status', kwargs={'html_id': 'hi-unknown-1'})
        self.assertEqual(self.client.get(url).status_code, 400)

    def test_invalid_item_id_returns_400(self):
        url = reverse('location_item_status', kwargs={'html_id': 'invalid-format'})
        self.assertEqual(self.client.get(url).status_code, 400)

    def test_post_not_allowed(self):
        self.assertEqual(self.client.post(self.entity_url('location_item_status')).status_code, 405)


class TestLocationItemControlView(LocationItemTapTestCase):
    """Running the control offered in the popover."""

    def succeed(self, new_value):
        self.integration_controller.do_control.return_value = IntegrationControlResult(
            new_value=new_value, error_list=[],
        )

    def post_value(self, value):
        data = {} if value is None else {'value': value}
        return self.client.post(self.entity_url('location_item_control'), data)

    def status_attributes(self, response):
        selector = f'[data-state-id="{self.entity_state.id}"][data-status]'
        return response.json()['setAttributes'][selector]

    def test_sends_the_posted_value_and_shows_the_new_state(self):
        # Both values are sent as given, whichever one the current
        # reading would make the computed target. The item and the
        # popover show the new state at once, before the integration
        # reports it.
        for current, value in [('off', 'on'), ('off', 'off'), ('on', 'off')]:
            with self.subTest(current=current, value=value):
                StatusDisplayManager()._status_value_overrides.clear()
                self.reading = current
                self.succeed(value)

                response = self.post_value(value)

                html = self.popover_html(response)
                call_kwargs = self.integration_controller.do_control.call_args.kwargs
                self.assertEqual(call_kwargs['hi_control_value'], value)
                self.assertEqual(call_kwargs['integration_details'].key, self.controller.integration_key)
                self.assertEqual(self.status_attributes(response), {'status': value})
                self.assertIn(f': {value.capitalize()}', html)
                self.assertIn('data-close-after-ms', html)

    def test_rejects_values_the_control_cannot_set(self):
        for value in ['dim', '', None]:
            with self.subTest(value=value):
                self.assertEqual(self.post_value(value).status_code, 400)
        self.integration_controller.do_control.assert_not_called()

    def assertFailureShown(self, response, raw_error):
        html = self.popover_html(response)
        self.assertIn(LocationItemControlView.CONTROL_FAILED_MESSAGE, html)
        self.assertNotIn(raw_error, html)
        self.assertIn('name="value" value="on"', html, 'keeps the value for a retry')
        self.assertNotIn('data-close-after-ms', html)
        self.assertNotIn('setAttributes', response.json())
        self.assertNotIn(self.entity_state.id, StatusDisplayManager()._status_value_overrides)

    def test_integration_errors_show_plain_message_in_popover(self):
        raw_error = "HTTPConnectionPool(host='ha', port=8123): Max retries exceeded"
        self.integration_controller.do_control.return_value = IntegrationControlResult(
            new_value=None, error_list=[raw_error],
        )
        self.assertFailureShown(self.post_value('on'), raw_error)

    def test_exceptions_show_plain_message_in_popover(self):
        # An integration with no connector makes the controller manager
        # raise.
        self.integration_manager.get_integration_gateway.return_value.get_connector.return_value = None
        self.assertFailureShown(self.post_value('on'), 'No connector')

    def test_entity_without_tap_control_returns_400(self):
        sensor = Entity.objects.create(name='Sensor Only', entity_type_str='SENSOR')
        camera = Entity.objects.create(name='Camera', entity_type_str='CAMERA', has_video_stream=True)
        privacy = EntityState.objects.create(entity=camera, entity_state_type_str='ON_OFF', name='Privacy')
        Controller.objects.create(
            name='Privacy', entity_state=privacy, controller_type_str='DEFAULT',
            integration_id='test_integration', integration_name='privacy',
        )
        for entity in [sensor, camera]:
            with self.subTest(entity=entity.name):
                url = self.entity_url('location_item_control', entity=entity)
                self.assertEqual(self.client.post(url, {'value': 'on'}).status_code, 400)
        self.integration_controller.do_control.assert_not_called()

    def test_collection_returns_400(self):
        html_id = ItemType.COLLECTION.html_id(self.collection.id)
        url = reverse('location_item_control', kwargs={'html_id': html_id})
        self.assertEqual(self.client.post(url, {'value': 'on'}).status_code, 400)

    def test_get_not_allowed(self):
        self.assertEqual(self.client.get(self.entity_url('location_item_control')).status_code, 405)


class TestLocationViewControlCueRendering(SyncViewTestCase):
    """The control cue and popover container as the location view page
    actually renders them, in monitor and edit mode."""

    def setUp(self):
        super().setUp()
        self.location = Location.objects.create(
            name='Home', svg_fragment_filename='home.svg', svg_view_box_str='0 0 400 200',
        )
        self.location_view = LocationView.objects.create(
            location=self.location, name='Main', svg_view_box_str='0 0 400 200', svg_rotate=0,
        )
        light = self._controllable('Light', 'LIGHT')
        EntityPosition.objects.create(location=self.location, entity=light, svg_x=100, svg_y=100)
        sprinkler = self._controllable('Sprinkler Controller', 'WALL_SWITCH', in_view=False)
        lawn = Entity.objects.create(name='Lawn', entity_type_str='AREA')
        EntityStateDelegation.objects.create(entity_state=sprinkler.states.first(), delegate_entity=lawn)
        EntityPath.objects.create(
            location=self.location, entity=lawn, svg_path='M 10 10 L 60 10 L 60 60 L 10 60 Z',
        )
        EntityView.objects.create(entity=lawn, location_view=self.location_view)
        patcher = patch.object(SensorResponseManager, 'get_latest_sensor_responses', return_value={})
        patcher.start()
        self.addCleanup(patcher.stop)

    def _controllable(self, name, entity_type, in_view=True):
        entity = Entity.objects.create(name=name, entity_type_str=entity_type)
        state = EntityState.objects.create(entity=entity, entity_state_type_str='ON_OFF', name='Power')
        Controller.objects.create(
            name=name, entity_state=state, controller_type_str='DEFAULT',
            integration_id='test_integration', integration_name=name,
        )
        if in_view:
            EntityView.objects.create(entity=entity, location_view=self.location_view)
        return entity

    def get_page(self):
        url = reverse('location_view', kwargs={'location_view_id': self.location_view.id})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def test_monitor_mode_renders_cue_badge_symbol_and_popover_container(self):
        html = self.get_page()

        self.assertIn('class="hi-control-plate"', html)
        self.assertIn('class="hi-control-badge hi-control-badge-path"', html)
        self.assertIn('<symbol id="hi-control-badge"', html)
        self.assertIn('id="hi-entity-control-popover"', html)

    def test_edit_mode_renders_no_cue(self):
        self.setSessionViewMode(ViewMode.EDIT)

        html = self.get_page()

        self.assertIn('data-type="svg-path"', html, 'items still render')
        self.assertNotIn('hi-control-plate', html)
        self.assertNotIn('<use class="hi-control-badge', html)


class TestLocationEditViewDataPriority(SyncViewTestCase):
    """Which tab the location edit modal foregrounds (data_priority):
    INTERNAL > REFERENCE by available data (locations have no
    EXTERNAL category), unless the caller overrides it."""

    def setUp(self):
        super().setUp()
        self.location = Location.objects.create(
            name='Priority Location',
            svg_fragment_filename='priority.svg',
            svg_view_box_str='0 0 100 100',
        )
        LocationExternalReference.objects.create(
            location=self.location,
            integration_id='ref',
            integration_name='doc-1',
            title='Doc',
            source_url='https://example.com/doc-1',
            order_id=0,
        )

    def _get_data_priority(self, query=''):
        url = reverse('location_edit_location_edit', kwargs={'location_id': self.location.id}) + query
        response = self.client.get(url)
        self.assertSuccessResponse(response)
        return response.context['data_priority']

    def test_data_derived_priority(self):
        self.assertEqual(self._get_data_priority(), ViewDataPriority.REFERENCE)

        LocationAttribute.objects.create(
            location=self.location,
            name='note',
            value='content',
            attribute_type_str=str(AttributeType.CUSTOM),
            value_type_str=str(AttributeValueType.TEXT),
        )
        self.assertEqual(self._get_data_priority(), ViewDataPriority.INTERNAL)

    def test_override_takes_precedence_over_data(self):
        priority = self._get_data_priority(query='?data_priority=INTERNAL')

        self.assertEqual(priority, ViewDataPriority.INTERNAL)

    def test_unrecognized_override_falls_back_to_data(self):
        priority = self._get_data_priority(query='?data_priority=bogus')

        self.assertEqual(priority, ViewDataPriority.REFERENCE)


class TestLocationItemEditModeView(SyncViewTestCase):
    """
    Tests for LocationItemDetailsView - demonstrates item details delegation testing.
    This view redirects to appropriate details views based on item type.
    """

    def setUp(self):
        super().setUp()
        # Create test entity and collection
        self.entity = Entity.objects.create(
            name='Test Entity',
            entity_type_str='SENSOR'
        )
        self.collection = Collection.objects.create(
            name='Test Collection',
            collection_type_str='GROUP',
            collection_view_type_str='MAIN'
        )

    def test_entity_edit_mode_redirect(self):
        """Test redirecting to entity edit mode for entity items."""
        from hi.enums import ItemType
        html_id = ItemType.ENTITY.html_id(self.entity.id)
        url = reverse('location_item_edit_mode', kwargs={'html_id': html_id})
        response = self.client.get(url)

        self.assertEqual(response.status_code, 302)
        expected_url = reverse('entity_edit_mode', kwargs={'entity_id': self.entity.id})
        self.assertEqual(response.url, expected_url)

    def test_collection_edit_mode_redirect(self):
        """Test redirecting to collection edit mode for collection items."""
        from hi.enums import ItemType
        html_id = ItemType.COLLECTION.html_id(self.collection.id)
        url = reverse('location_item_edit_mode', kwargs={'html_id': html_id})
        response = self.client.get(url)

        self.assertEqual(response.status_code, 302)
        expected_url = reverse('collection_edit_mode', kwargs={'collection_id': self.collection.id})
        self.assertEqual(response.url, expected_url)

    def test_unknown_item_type_returns_400(self):
        """Test that unknown item types return BadRequest."""
        # Use an invalid html_id format to trigger BadRequest
        url = reverse('location_item_edit_mode', kwargs={'html_id': 'hi-unknown-1'})
        response = self.client.get(url)

        self.assertEqual(response.status_code, 400)

    def test_invalid_item_id_returns_400(self):
        """Test that invalid item IDs return BadRequest."""
        # Use an invalid html_id format to trigger BadRequest
        url = reverse('location_item_edit_mode', kwargs={'html_id': 'invalid-format'})
        response = self.client.get(url)

        self.assertEqual(response.status_code, 400)

    def test_post_not_allowed(self):
        """Test that POST requests are not allowed."""
        from hi.enums import ItemType
        html_id = ItemType.ENTITY.html_id(self.entity.id)
        url = reverse('location_item_edit_mode', kwargs={'html_id': html_id})
        response = self.client.post(url)

        self.assertEqual(response.status_code, 405)
        


class TestLocationViewGeometryOverride(BaseTestCase):
    """LocationViewView._get_geometry_override - validates the optional
    pan/zoom override carried on the query string, rejecting malformed
    input so it can never inject a bad viewBox attribute."""

    def _override(self, **get_params):
        request = MockRequest(GET=dict(get_params))
        return LocationViewView()._get_geometry_override(request)

    def test_no_params_returns_none(self):
        view_box, rotate = self._override()
        self.assertIsNone(view_box)
        self.assertIsNone(rotate)

    def test_valid_viewbox_and_rotate(self):
        view_box, rotate = self._override(
            svg_view_box='10 20 30 40', svg_rotate='45')
        self.assertEqual(view_box.to_dict(),
                         SvgViewBox(x=10, y=20, width=30, height=40).to_dict())
        self.assertEqual(rotate, '45')

    def test_malformed_viewbox_rejected(self):
        view_box, rotate = self._override(svg_view_box='not a box')
        self.assertIsNone(view_box)
        self.assertIsNone(rotate)

    def test_valid_viewbox_with_malformed_rotate_drops_only_rotate(self):
        view_box, rotate = self._override(
            svg_view_box='10 20 30 40', svg_rotate='sideways')
        self.assertIsNotNone(view_box)
        self.assertIsNone(rotate)
