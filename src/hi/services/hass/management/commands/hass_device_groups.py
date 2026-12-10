from typing import Set

from django.core.management.base import BaseCommand, CommandError

from hi.apps.common.command_utils import CommandLoggerMixin
from hi.apps.entity.models import Entity
from hi.integrations.connector.user_data_detector import EntityUserDataDetector

from hi.services.hass.hass_connector import HassConnector
from hi.services.hass.hass_converter import HassConverter
from hi.services.hass.hass_device_grouper import HassDeviceGrouper, HassGroupingResult
from hi.services.hass.hass_manager import HassManager
from hi.services.hass.hass_metadata import HassMetaData
from hi.services.hass.hass_models import HassDevice


class Command( BaseCommand, CommandLoggerMixin ):
    """
    Show how the configured Home Assistant integration's states group
    into HI devices. Output is sorted so runs can be diffed, e.g., to
    confirm a grouping refactor changes nothing on real data.
    """

    help = 'Show how Home Assistant states group into HI devices.'

    def add_arguments( self, parser ):
        parser.add_argument(
            '--devices',
            action = 'store_true',
            help = "Instead, show each HA entity's device, and wrapper entities, as read from HA's registries.",
        )
        parser.add_argument(
            '--compare',
            action = 'store_true',
            help = ( 'Instead, compare the grouping with the items already imported into HI:'
                     ' what a sync would create, change and remove. Read-only.' ),
        )
        return

    def handle( self, *args, **options ):
        hass_manager = HassManager()
        hass_manager.ensure_initialized()
        if not hass_manager.hass_client:
            raise CommandError( 'Home Assistant integration is not configured or not enabled.' )
        if options[ 'devices' ]:
            self._show_ha_devices( hass_manager )
            return

        hass_entity_id_to_state = hass_manager.fetch_hass_states_from_api( verbose = False )
        grouping_result = HassDeviceGrouper.group(
            hass_entity_id_to_state = hass_entity_id_to_state,
            include_filter = hass_manager.include_filter,
            imported_entity_id_to_device_id = HassConnector().load_imported_entity_id_to_device_id(),
            entity_registry = hass_manager.fetch_entity_registry(),
        )
        if options[ 'compare' ]:
            self._show_comparison( grouping_result )
            return
        hass_device_id_to_device = grouping_result.device_id_to_device

        for device_id in sorted( hass_device_id_to_device.keys() ):
            hass_device = hass_device_id_to_device[ device_id ]
            entity_name = HassConverter.hass_device_to_entity_name( hass_device )
            entity_type = HassConverter.hass_device_to_entity_type( hass_device )
            self.stdout.write( f'{device_id}  "{entity_name}"  [{entity_type}]' )
            for hass_entity_id in sorted( x.entity_id for x in hass_device.hass_state_list ):
                self.stdout.write( f'    {hass_entity_id}' )
                continue
            continue

        grouped_count = sum( len( x.hass_state_list ) for x in hass_device_id_to_device.values() )
        self.stdout.write( f'\nStates: {len( hass_entity_id_to_state )} total, {grouped_count} grouped' )
        self.stdout.write( f'Devices: {len( hass_device_id_to_device )}' )
        for device_id in sorted( grouping_result.superseded_device_ids ):
            self.stdout.write( f'Superseded (regrouped by HA device): {device_id}' )
            continue
        return

    def _show_ha_devices( self, hass_manager : HassManager ):
        # Raw client call: a failure should show here, not be
        # swallowed by the manager's fallback.
        entity_registry = hass_manager.hass_client.entity_registry()
        entity_id_to_device = entity_registry.entity_id_to_device
        for entity_id, device_info in sorted(
                entity_id_to_device.items(),
                key = lambda item: ( item[1].name or '', item[1].ha_device_id, item[0] ) ):
            wrapper_note = '  (wrapper, not imported)' if entity_id in entity_registry.wrapper_entity_ids else ''
            self.stdout.write( f'{device_info.ha_device_id}  "{device_info.name}"  {entity_id}{wrapper_note}' )
            continue
        device_count = len({ x.ha_device_id for x in entity_id_to_device.values() })
        self.stdout.write( f'\nEntities with a device: {len( entity_id_to_device )}' )
        self.stdout.write( f'Devices: {device_count}' )
        self.stdout.write( f'Wrapper entities: {len( entity_registry.wrapper_entity_ids )}' )
        return

    def _show_comparison( self, grouping_result : HassGroupingResult ):
        """
        What a sync would do to the imported HI items, compared by the
        HA states each claims (as the sync's conflict guard does).
        Conflicts the guard would report are not predicted here.
        """
        connector = HassConnector()
        integration_key_to_entity = {
            entity.integration_key: entity
            for entity in Entity.objects.filter( integration_id = HassMetaData.integration_id )
            if entity.integration_key
        }
        integration_key_to_hass_device = {
            HassConverter.hass_device_to_integration_key( x ): x
            for x in grouping_result.device_id_to_device.values()
        }

        self.stdout.write( 'NEW (created by sync):' )
        for integration_key in sorted( integration_key_to_hass_device.keys() - integration_key_to_entity.keys(),
                                       key = str ):
            hass_device = integration_key_to_hass_device[ integration_key ]
            entity_name = HassConverter.hass_device_to_entity_name( hass_device )
            entity_type = HassConverter.hass_device_to_entity_type( hass_device )
            self.stdout.write( f'  {integration_key.integration_name}  "{entity_name}"  [{entity_type}]' )
            for claim_key in sorted( self._upstream_claim_names( hass_device )):
                self.stdout.write( f'      {claim_key}' )
                continue
            continue

        self.stdout.write( '\nCHANGED (existing HI item, states added or removed):' )
        unchanged_count = 0
        for integration_key in sorted( integration_key_to_hass_device.keys() & integration_key_to_entity.keys(),
                                       key = str ):
            entity = integration_key_to_entity[ integration_key ]
            upstream_names = self._upstream_claim_names( integration_key_to_hass_device[ integration_key ])
            existing_names = self._entity_claim_names( connector, entity )
            if upstream_names == existing_names:
                unchanged_count += 1
                continue
            self.stdout.write( f'  {integration_key.integration_name}  "{entity.name}"' )
            for name in sorted( upstream_names - existing_names ):
                self.stdout.write( f'      + {name}' )
                continue
            for name in sorted( existing_names - upstream_names ):
                self.stdout.write( f'      - {name}' )
                continue
            continue

        self.stdout.write( '\nREMOVED (deleted, or detached when it has user-added attributes):' )
        for integration_key in sorted( integration_key_to_entity.keys() - integration_key_to_hass_device.keys(),
                                       key = str ):
            entity = integration_key_to_entity[ integration_key ]
            action = 'detach' if EntityUserDataDetector.has_user_created_attributes( entity ) else 'delete'
            if integration_key.integration_name in grouping_result.superseded_device_ids:
                reason = 'regrouped by HA device'
            else:
                reason = 'no longer imported from HA'
            self.stdout.write( f'  {integration_key.integration_name}  "{entity.name}"  {action}, {reason}' )
            for name in sorted( self._entity_claim_names( connector, entity )):
                self.stdout.write( f'      {name}' )
                continue
            continue

        self.stdout.write( f'\nUnchanged: {unchanged_count}' )
        return

    @staticmethod
    def _upstream_claim_names( hass_device : HassDevice ) -> Set[ str ]:
        return { x.integration_name for x in HassConverter.hass_device_to_state_integration_keys( hass_device )}

    @staticmethod
    def _entity_claim_names( connector : HassConnector, entity : Entity ) -> Set[ str ]:
        component_key_list = [
            component.integration_key
            for entity_state in entity.states.all()
            for component in list( entity_state.sensors.all() ) + list( entity_state.controllers.all() )
            if component.integration_key
        ]
        return { connector.get_component_claim_key( x ).integration_name for x in component_key_list }
