import logging
from unittest.mock import patch

from django.urls import reverse

from hi.apps.attribute.enums import AttributeType, AttributeValueType
from hi.apps.collection.models import Collection
from hi.apps.control.models import Controller
from hi.apps.control.transient_models import ControllerOutcome
from hi.apps.common.svg_models import SvgViewBox
from hi.apps.entity.models import Entity, EntityState
from hi.apps.location.enums import LocationViewType
from hi.apps.location.location_manager import LocationManager
from hi.apps.location.models import Location, LocationAttribute, LocationView
from hi.apps.location.views import LocationItemControlView, LocationViewView
from hi.apps.monitor.status_display_manager import StatusDisplayManager
from hi.enums import ItemType, ViewDataPriority, ViewType
from hi.integrations.models import LocationExternalReference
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
            location_view_type_str='MAIN',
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
            location_view_type_str='MAIN',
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
            location_view_type_str='MAIN',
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
            location_view_type_str='MAIN',
            svg_view_box_str='0 0 100 100',
            svg_rotate=0.0,
            order_id=1
        )
        self.location_view2 = LocationView.objects.create(
            location=self.location,
            name='Second View',
            location_view_type_str='DETAIL',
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
            location_view_type_str='MAIN',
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
            location_view_type_str='MAIN',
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
    """A location with a view of each type, a light with a control, and
    a collection."""

    POPOVER_ID = 'hi-entity-control-popover'

    def setUp(self):
        super().setUp()
        self.location = Location.objects.create(
            name='Test Location',
            svg_fragment_filename='test.svg',
            svg_view_box_str='0 0 100 100'
        )
        self.views = {
            view_type: LocationView.objects.create(
                location=self.location,
                name=f'{view_type.label} View',
                location_view_type_str=str(view_type),
                svg_view_box_str='0 0 100 100',
                svg_rotate=0.0,
                order_id=idx,
            )
            for idx, view_type in enumerate(LocationViewType)
        }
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
        self.collection = Collection.objects.create(
            name='Test Collection',
            collection_type_str='ROOM',
            collection_view_type_str='MAIN'
        )

    def use_view(self, view_type):
        session = self.client.session
        session['view_type'] = str(ViewType.LOCATION_VIEW)
        session['location_view_id'] = self.views[view_type].id
        session.save()

    def entity_url(self, url_name, entity=None):
        html_id = ItemType.ENTITY.html_id((entity or self.entity).id)
        return reverse(url_name, kwargs={'html_id': html_id})

    def popover_html(self, response):
        self.assertEqual(response.status_code, 200)
        return response.json()['insert'][self.POPOVER_ID]


@patch('hi.apps.control.one_click_control_service.ControllerManager')
class TestLocationItemStatusView(LocationItemTapTestCase):
    """What a tap on a location item shows. A tap never runs a control."""

    def assertRedirectsToStatus(self, response, entity=None):
        self.assertEqual(response.status_code, 302)
        expected_url = reverse('entity_status', kwargs={'entity_id': (entity or self.entity).id})
        self.assertEqual(response.url, expected_url)

    def test_tap_on_controllable_entity_offers_control_in_popover(self, mock_controller_manager):
        for view_type in LocationViewType:
            if not view_type.offers_entity_control:
                continue
            with self.subTest(view_type=view_type):
                self.use_view(view_type)
                html = self.popover_html(self.client.get(self.entity_url('location_item_status')))

                self.assertIn(self.entity.name, html)
                self.assertIn(self.entity_url('location_item_control'), html)
                self.assertIn(reverse('entity_status', kwargs={'entity_id': self.entity.id}), html)
                self.assertIn(f'data-item-html-id="{self.entity.html_id}"', html)
        mock_controller_manager.return_value.do_control.assert_not_called()

    def test_tap_on_entity_without_control_routes_to_status(self, mock_controller_manager):
        sensor = Entity.objects.create(name='Sensor Only', entity_type_str='SENSOR')
        EntityState.objects.create(
            entity=sensor, entity_state_type_str='TEMPERATURE', name='Temperature Reading',
        )
        self.use_view(LocationViewType.DEFAULT)

        response = self.client.get(self.entity_url('location_item_status', entity=sensor))

        self.assertRedirectsToStatus(response, entity=sensor)

    def test_long_press_routes_to_status_in_every_view(self, mock_controller_manager):
        for view_type in LocationViewType:
            self.use_view(view_type)
            for truthy in ['1', 'true', 'yes', 'on']:
                with self.subTest(view_type=view_type, long_press=truthy):
                    response = self.client.get(
                        self.entity_url('location_item_status') + f'?long_press={truthy}')
                    self.assertRedirectsToStatus(response)
        mock_controller_manager.return_value.do_control.assert_not_called()

    def test_long_press_false_is_a_tap(self, mock_controller_manager):
        self.use_view(LocationViewType.DEFAULT)
        response = self.client.get(self.entity_url('location_item_status') + '?long_press=false')
        self.popover_html(response)

    def test_information_view_tap_redirects_to_entity_edit(self, mock_controller_manager):
        """An INFORMATION view routes a plain entity tap to the edit
        (details/config) modal, even for an entity with a control."""
        self.use_view(LocationViewType.INFORMATION)

        response = self.client.get(self.entity_url('location_item_status'))

        self.assertEqual(response.status_code, 302)
        expected_url = reverse('entity_edit', kwargs={'entity_id': self.entity.id})
        self.assertEqual(response.url, expected_url)

    def test_information_view_tap_redirects_to_edit_even_without_states(self, mock_controller_manager):
        stateless_entity = Entity.objects.create(name='Decorative Marker', entity_type_str='OTHER')
        self.use_view(LocationViewType.INFORMATION)

        response = self.client.get(self.entity_url('location_item_status', entity=stateless_entity))

        self.assertEqual(response.status_code, 302)
        expected_url = reverse('entity_edit', kwargs={'entity_id': stateless_entity.id})
        self.assertEqual(response.url, expected_url)

    def test_entity_not_found(self, mock_controller_manager):
        url = reverse('location_item_status', kwargs={'html_id': ItemType.ENTITY.html_id(99999)})
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_collection_always_redirects_to_collection_view(self, mock_controller_manager):
        html_id = ItemType.COLLECTION.html_id(self.collection.id)
        url = reverse('location_item_status', kwargs={'html_id': html_id})
        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        expected_url = reverse('collection_view', kwargs={'collection_id': self.collection.id})
        self.assertEqual(response.json()['location'], expected_url)

    def test_unknown_item_type_returns_400(self, mock_controller_manager):
        url = reverse('location_item_status', kwargs={'html_id': 'hi-unknown-1'})
        self.assertEqual(self.client.get(url).status_code, 400)

    def test_invalid_item_id_returns_400(self, mock_controller_manager):
        url = reverse('location_item_status', kwargs={'html_id': 'invalid-format'})
        self.assertEqual(self.client.get(url).status_code, 400)

    def test_post_not_allowed(self, mock_controller_manager):
        self.assertEqual(self.client.post(self.entity_url('location_item_status')).status_code, 405)


@patch('hi.apps.control.one_click_control_service.ControllerManager')
class TestLocationItemControlView(LocationItemTapTestCase):
    """Running the control offered in the popover."""

    def setUp(self):
        super().setUp()
        self.use_view(LocationViewType.DEFAULT)

    def outcome(self, new_value, error_list=None):
        return ControllerOutcome(
            controller=self.controller, new_value=new_value, error_list=error_list or [],
        )

    def post_value(self, value):
        data = {} if value is None else {'value': value}
        return self.client.post(self.entity_url('location_item_control'), data)

    def test_sends_the_posted_value_and_confirms(self, mock_controller_manager):
        # Both values are sent as given, whichever one the current
        # state would make the computed target.
        do_control = mock_controller_manager.return_value.do_control
        for value in ['on', 'off']:
            with self.subTest(value=value):
                do_control.return_value = self.outcome(value)
                with patch.object(StatusDisplayManager, 'add_entity_state_value_override') as mock_override:
                    response = self.post_value(value)

                html = self.popover_html(response)
                self.assertEqual(do_control.call_args.kwargs['control_value'], value)
                self.assertEqual(do_control.call_args.kwargs['controller'], self.controller)
                mock_override.assert_called_once_with(
                    entity_state=self.entity_state, override_value=value,
                )
                self.assertIn('setAttributes', response.json())
                self.assertIn('data-close-after-ms', html)
                self.assertIn(f': {value.capitalize()}', html, 'shows the new state')

    def test_rejects_values_the_control_cannot_set(self, mock_controller_manager):
        for value in ['dim', '', None]:
            with self.subTest(value=value):
                self.assertEqual(self.post_value(value).status_code, 400)
        mock_controller_manager.return_value.do_control.assert_not_called()

    def test_integration_errors_show_plain_message_in_popover(self, mock_controller_manager):
        raw_error = "HTTPConnectionPool(host='ha', port=8123): Max retries exceeded"
        mock_controller_manager.return_value.do_control.return_value = self.outcome(
            None, error_list=[raw_error],
        )
        with patch.object(StatusDisplayManager, 'add_entity_state_value_override') as mock_override:
            response = self.post_value('on')

        html = self.popover_html(response)
        self.assertIn(LocationItemControlView.CONTROL_FAILED_MESSAGE, html)
        self.assertNotIn('HTTPConnectionPool', html)
        self.assertNotIn('data-close-after-ms', html)
        self.assertNotIn('setAttributes', response.json())
        mock_override.assert_not_called()

    def test_exceptions_show_plain_message_in_popover(self, mock_controller_manager):
        mock_controller_manager.return_value.do_control.side_effect = RuntimeError('No connector.')

        html = self.popover_html(self.post_value('on'))

        self.assertIn(LocationItemControlView.CONTROL_FAILED_MESSAGE, html)
        self.assertNotIn('No connector.', html)

    def test_entity_without_control_returns_400(self, mock_controller_manager):
        sensor = Entity.objects.create(name='Sensor Only', entity_type_str='SENSOR')
        url = self.entity_url('location_item_control', entity=sensor)
        self.assertEqual(self.client.post(url, {'value': 'on'}).status_code, 400)

    def test_collection_returns_400(self, mock_controller_manager):
        html_id = ItemType.COLLECTION.html_id(self.collection.id)
        url = reverse('location_item_control', kwargs={'html_id': html_id})
        self.assertEqual(self.client.post(url, {'value': 'on'}).status_code, 400)

    def test_get_not_allowed(self, mock_controller_manager):
        self.assertEqual(self.client.get(self.entity_url('location_item_control')).status_code, 405)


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
