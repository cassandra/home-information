from django.core.management.base import BaseCommand, CommandError

from hi.apps.common.command_utils import CommandLoggerMixin

from hi.services.hass.hass_connector import HassConnector
from hi.services.hass.hass_converter import HassConverter
from hi.services.hass.hass_device_grouper import HassDeviceGrouper
from hi.services.hass.hass_manager import HassManager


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
