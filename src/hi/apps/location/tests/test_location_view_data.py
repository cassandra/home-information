import logging
from datetime import datetime, timezone

from django.template.loader import render_to_string

from hi.apps.common.svg_models import SvgControlCue
from hi.apps.control.models import Controller
from hi.apps.control.transient_models import ControllerData
from hi.apps.entity.enums import EntityStateRole, EntityStateType, EntityType
from hi.apps.entity.models import (
    Entity,
    EntityPath,
    EntityPosition,
    EntityState,
    EntityStateDelegation,
)
from hi.apps.location.enums import LocationViewType
from hi.apps.location.location_view_data import LocationViewData
from hi.apps.location.models import Location, LocationView
from hi.apps.location.position_geometry import PositionGeometry
from hi.apps.location.svg_item_factory import SvgItemFactory
from hi.apps.monitor.status_data import EntityStateStatusData
from hi.apps.sense.transient_models import SensorResponse
from hi.integrations.transient_models import IntegrationKey
from hi.testing.base_test_case import BaseTestCase

logging.disable(logging.CRITICAL)


def _make_status_data( entity_state : EntityState, value : str, timestamp : datetime ):
    response = SensorResponse(
        integration_key = IntegrationKey( integration_id='test', integration_name='test' ),
        value = value,
        timestamp = timestamp,
    )
    return EntityStateStatusData(
        entity_state = entity_state,
        sensor_response_list = [ response ],
        controller_data_list = [],
        has_sensor = True,
    )


class TestLatestEntityStateStatusDataPicker(BaseTestCase):

    def _make_location_view_data( self, entity_to_list ):
        # Minimal construction — only the picker path needs the
        # entity-to-status-data map; other fields can be empty.
        return LocationViewData(
            location_view = None,
            entity_positions = [],
            entity_paths = [],
            collection_positions = [],
            collection_paths = [],
            unpositioned_collections = [],
            orphan_entities = set(),
            entity_to_entity_state_status_data_list = entity_to_list,
        )

    def test_role_priority_picks_primary_regardless_of_timestamp(self):
        # The picker selects the state whose role ranks highest in
        # ENTITY_PRIMARY_STATE_ORDERING for the entity's type, NOT
        # the most-recently-timestamped state. For a ceiling fan,
        # FAN_SPEED is the configured primary and must win even when
        # another state's response is more recent.
        fan = Entity.objects.create(
            name = 'Test Fan',
            entity_type_str = str( EntityType.CEILING_FAN ),
        )
        speed_state = EntityState.objects.create(
            entity = fan,
            entity_state_type_str = str( EntityStateType.POWER_LEVEL ),
            name = 'Speed',
        )
        speed_state.entity_state_role = EntityStateRole.FAN_SPEED
        speed_state.save()

        oscillation_state = EntityState.objects.create(
            entity = fan,
            entity_state_type_str = str( EntityStateType.ON_OFF ),
            name = 'Oscillation',
        )
        oscillation_state.entity_state_role = EntityStateRole.FAN_OSCILLATION
        oscillation_state.save()

        older = datetime( 2026, 1, 1, 10, 0, 0, tzinfo = timezone.utc )
        newer = datetime( 2026, 1, 1, 11, 0, 0, tzinfo = timezone.utc )
        status_list = [
            # Oscillation has the newer timestamp; the old picker
            # would have selected it. The role-based picker selects
            # FAN_SPEED.
            _make_status_data( oscillation_state, 'on', newer ),
            _make_status_data( speed_state, '75', older ),
        ]

        data = self._make_location_view_data({ fan: status_list })
        picked = data._latest_entity_state_status_data_map[ fan ]
        self.assertEqual( picked.entity_state, speed_state )

    def test_states_without_responses_are_skipped(self):
        # Locks in the "must have a response to be picked" guard.
        fan = Entity.objects.create(
            name = 'Test Fan',
            entity_type_str = str( EntityType.CEILING_FAN ),
        )
        speed_state = EntityState.objects.create(
            entity = fan,
            entity_state_type_str = str( EntityStateType.POWER_LEVEL ),
            name = 'Speed',
        )
        # No response — should be filtered out, leaving nothing
        # for the picker to choose.
        status_list = [
            EntityStateStatusData(
                entity_state = speed_state,
                sensor_response_list = [],
                controller_data_list = [],
                has_sensor = True,
            ),
        ]
        data = self._make_location_view_data({ fan: status_list })
        self.assertNotIn( fan, data._latest_entity_state_status_data_map )


class TestControlCue(BaseTestCase):
    """Which items carry the control cue: entities with a simple
    control, in views that offer entity control, and only when status
    data is loaded (never in edit mode)."""

    AREA_PATH = 'M 10 10 L 60 10 L 60 60 L 10 60 Z'

    def setUp(self):
        super().setUp()
        self.location = Location.objects.create(
            name = 'Home', svg_fragment_filename = 'home.svg', svg_view_box_str = '0 0 400 200',
        )

    def _location_view( self, location_view_type = LocationViewType.DEFAULT ):
        return LocationView.objects.create(
            location = self.location,
            name = str( location_view_type ),
            location_view_type_str = str( location_view_type ),
            svg_view_box_str = '0 0 400 200',
            svg_rotate = 0,
            svg_style_name_str = 'COLOR',
        )

    def _switch( self, name, controllable = True ):
        entity = Entity.objects.create( name = name, entity_type_str = str( EntityType.WALL_SWITCH ))
        state = EntityState.objects.create(
            entity = entity, entity_state_type_str = str( EntityStateType.ON_OFF ), name = 'Power',
        )
        state.entity_state_role = EntityStateRole.ON_OFF
        state.save()
        controller = None
        if controllable:
            controller = Controller.objects.create(
                entity_state = state, name = 'Power', controller_type_str = 'DEFAULT',
            )
        EntityPosition.objects.create(
            location = self.location, entity = entity, svg_x = 100, svg_y = 100,
        )
        return entity, state, controller

    def _status_data( self, state, controller ):
        controller_data_list = []
        if controller:
            controller_data_list = [ ControllerData( controller = controller, latest_sensor_response = None ) ]
        return EntityStateStatusData(
            entity_state = state,
            sensor_response_list = [],
            controller_data_list = controller_data_list,
            has_sensor = False,
            has_controller = bool( controller ),
        )

    def _view_data( self, location_view, entity_to_status_data_list ):
        return LocationViewData(
            location_view = location_view,
            entity_positions = list( EntityPosition.objects.filter( location = self.location )
                                     .select_related( 'entity' )),
            entity_paths = list( EntityPath.objects.filter( location = self.location )
                                 .select_related( 'entity' )),
            collection_positions = [],
            collection_paths = [],
            unpositioned_collections = [],
            orphan_entities = set(),
            entity_to_entity_state_status_data_list = entity_to_status_data_list,
        )

    def _icon_controls( self, view_data ):
        return { item.html_id: item.has_control for item in view_data.svg_icon_items() }

    def test_cue_only_on_icons_with_a_simple_control(self):
        light, light_state, light_controller = self._switch( 'Light' )
        sensor, sensor_state, _ = self._switch( 'Sensor', controllable = False )

        view_data = self._view_data( self._location_view(), {
            light: [ self._status_data( light_state, light_controller ) ],
            sensor: [ self._status_data( sensor_state, None ) ],
        })

        self.assertEqual( self._icon_controls( view_data ), {
            light.html_id: True,
            sensor.html_id: False,
        })

    def test_delegated_area_gets_badge_sized_as_default_icon(self):
        _, state, controller = self._switch( 'Sprinkler Controller' )
        lawn = Entity.objects.create( name = 'Lawn', entity_type_str = str( EntityType.AREA ))
        EntityStateDelegation.objects.create( entity_state = state, delegate_entity = lawn )
        EntityPath.objects.create( location = self.location, entity = lawn, svg_path = self.AREA_PATH )
        location_view = self._location_view()

        view_data = self._view_data( location_view, {
            lawn: [ self._status_data( state, controller ) ],
        })

        path_item = next( view_data.svg_path_items() )
        self.assertTrue( path_item.has_control )
        expected_size = PositionGeometry.default_icon_size( location_view.svg_view_box )
        badge = path_item.control_badge
        self.assertAlmostEqual( badge.radius, expected_size * SvgControlCue.BADGE_RADIUS_FRACTION )
        self.assertAlmostEqual( badge.center_x, 35.0 )
        self.assertAlmostEqual( badge.center_y, 35.0 )

    def test_no_cue_in_information_views(self):
        light, state, controller = self._switch( 'Light' )
        view_data = self._view_data( self._location_view( LocationViewType.INFORMATION ), {
            light: [ self._status_data( state, controller ) ],
        })
        self.assertEqual( self._icon_controls( view_data ), { light.html_id: False })

    def test_no_cue_without_status_data_as_in_edit_mode(self):
        light, _, _ = self._switch( 'Light' )
        view_data = self._view_data( self._location_view(), {} )
        self.assertEqual( self._icon_controls( view_data ), { light.html_id: False })

    def test_cue_adds_no_queries(self):
        entity_to_status_data_list = dict()
        for idx in range( 3 ):
            entity, state, controller = self._switch( f'Light {idx}' )
            entity_to_status_data_list[ entity ] = [ self._status_data( state, controller ) ]
        location_view = self._location_view()
        view_data = self._view_data( location_view, entity_to_status_data_list )
        _ = location_view.svg_view_box

        with self.assertNumQueries( 0 ):
            controls = self._icon_controls( view_data )
        self.assertTrue( all( controls.values() ))


class TestControlCueMarkup(BaseTestCase):
    """The icon's plate, icon and badge render as one unit inside the
    item's group, and the inner icon group carries the state markers
    so status updates reach it."""

    def _render_icon( self, has_control ):
        location = Location.objects.create(
            name = 'Home', svg_fragment_filename = 'home.svg', svg_view_box_str = '0 0 400 200',
        )
        light = Entity.objects.create( name = 'Light', entity_type_str = str( EntityType.LIGHT ))
        state = EntityState.objects.create(
            entity = light, entity_state_type_str = str( EntityStateType.ON_OFF ), name = 'Power',
        )
        position = EntityPosition.objects.create(
            location = location, entity = light, svg_x = 100, svg_y = 100,
        )
        svg_icon_item = SvgItemFactory().create_svg_icon_item(
            item = light, position = position, state_id = state.id, has_control = has_control,
        )
        return state, render_to_string(
            'location/panes/svg_icon_item.html', { 'svg_icon_item': svg_icon_item },
        )

    def test_controllable_icon_renders_plate_icon_and_badge_in_item_group(self):
        state, html = self._render_icon( has_control = True )
        self.assertEqual( html.count( 'data-type="svg-icon"' ), 1 )
        self.assertEqual( html.count( f'data-state-id="{state.id}" data-status' ), 2 )
        plate_at = html.index( 'class="hi-control-plate"' )
        icon_at = html.index( 'class="hi-control-icon"' )
        badge_at = html.index( 'class="hi-control-badge"' )
        self.assertLess( plate_at, icon_at )
        self.assertLess( icon_at, badge_at )
        self.assertTrue( html.rstrip().endswith( '</g>' ))

    def test_icon_without_control_is_unchanged(self):
        state, html = self._render_icon( has_control = False )
        self.assertNotIn( 'hi-control', html )
        self.assertEqual( html.count( f'data-state-id="{state.id}" data-status' ), 1 )
