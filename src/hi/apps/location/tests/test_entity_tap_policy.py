import logging

from hi.apps.control.models import Controller
from hi.apps.control.transient_models import ControllerData
from hi.apps.entity.enums import EntityStateRole, EntityStateType, EntityType
from hi.apps.entity.models import Entity, EntityState
from hi.apps.location.entity_tap_policy import EntityTapPolicy
from hi.apps.monitor.status_data import EntityStateStatusData
from hi.testing.base_test_case import BaseTestCase

logging.disable(logging.CRITICAL)


class TestEntityTapPolicy(BaseTestCase):
    """A tap offers an entity's control only when the entity has one and
    has no live view to show instead."""

    def _entity( self, entity_type, controllable = True, **entity_fields ):
        entity = Entity.objects.create(
            name = str( entity_type ), entity_type_str = str( entity_type ), **entity_fields,
        )
        state = EntityState.objects.create(
            entity = entity, entity_state_type_str = str( EntityStateType.ON_OFF ), name = 'Power',
        )
        state.entity_state_role = EntityStateRole.ON_OFF
        state.save()
        controller_data_list = []
        if controllable:
            controller = Controller.objects.create(
                entity_state = state, name = 'Power', controller_type_str = 'DEFAULT',
            )
            controller_data_list = [ ControllerData( controller = controller, latest_sensor_response = None ) ]
        status_data_list = [ EntityStateStatusData(
            entity_state = state,
            sensor_response_list = [],
            controller_data_list = controller_data_list,
            has_sensor = False,
            has_controller = controllable,
        )]
        return entity, status_data_list

    def _tap_control( self, entity, status_data_list ):
        return EntityTapPolicy().get_tap_control(
            entity = entity, entity_state_status_data_list = status_data_list,
        )

    def test_entity_with_simple_control_offers_it(self):
        entity, status_data_list = self._entity( EntityType.LIGHT )
        tap_control = self._tap_control( entity, status_data_list )
        self.assertIsNotNone( tap_control )
        self.assertEqual( tap_control.entity_state.entity, entity )

    def test_entity_without_control_offers_none(self):
        entity, status_data_list = self._entity( EntityType.LIGHT, controllable = False )
        self.assertIsNone( self._tap_control( entity, status_data_list ))

    def test_live_view_wins_over_control_whatever_the_entity_type(self):
        # The capability decides, not the type: a doorbell with video
        # shows it, and a camera without video offers its control.
        for entity_type, video_fields, offers_control in [
                ( EntityType.CAMERA, { 'has_video_stream': True }, False ),
                ( EntityType.CAMERA, { 'has_video_snapshot': True }, False ),
                ( EntityType.DOORBELL, { 'has_video_stream': True }, False ),
                ( EntityType.CAMERA, {}, True ),
        ]:
            with self.subTest( entity_type = entity_type, video_fields = video_fields ):
                entity, status_data_list = self._entity( entity_type, **video_fields )
                tap_control = self._tap_control( entity, status_data_list )
                self.assertEqual( tap_control is not None, offers_control )
