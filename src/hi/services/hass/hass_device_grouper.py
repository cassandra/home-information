from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple

from hi.integrations.transient_models import IntegrationKey

from .hass_models import HassApi, HassDevice, HassDeviceInfo, HassEntityRegistry, HassState


class HassStateFilter:
    """
    Decides which HA states are imported at all. When the operator has
    configured an include filter (Allowed Item Types), it is the sole
    authority. Otherwise, states in ``IGNORE_DOMAINS`` are skipped.
    """

    # Typically non-physical entities that don't represent controllable
    # devices or useful sensors.
    IGNORE_DOMAINS = {
        HassApi.AUTOMATION_DOMAIN,
        HassApi.CALENDAR_DOMAIN,
        HassApi.CONVERSATION_DOMAIN,
        HassApi.PERSON_DOMAIN,
        HassApi.SCRIPT_DOMAIN,
        HassApi.TODO_DOMAIN,
        HassApi.TTS_DOMAIN,
        HassApi.ZONE_DOMAIN,
    }

    def __init__( self, include_filter : Optional[ str ] = None ):
        if include_filter:
            self._allowed_domains, self._allowed_domain_classes = self.parse_include_filter( include_filter )
            self._use_allowlist = True
        else:
            self._allowed_domains = set()
            self._allowed_domain_classes = set()
            self._use_allowlist = False
        return

    @staticmethod
    def parse_include_filter( filter_text : str ) -> Tuple[ Set[ str ], Set[ Tuple[ str, str ] ] ]:
        """Parse the include-filter text into domain-only and
        domain:device_class rule sets.

        Returns ``( allowed_domains, allowed_domain_classes )``, where
        ``allowed_domain_classes`` holds ``( domain, device_class )``
        tuples.
        """
        allowed_domains = set()
        allowed_domain_classes = set()
        for line in filter_text.strip().splitlines():
            rule = line.strip()
            if not rule:
                continue
            if ':' in rule:
                domain, device_class = rule.split( ':', 1 )
                allowed_domain_classes.add( ( domain.strip(), device_class.strip() ) )
            else:
                allowed_domains.add( rule )
            continue
        return ( allowed_domains, allowed_domain_classes )

    def is_allowed( self, hass_state : HassState ) -> bool:
        if not self._use_allowlist:
            return bool( hass_state.domain not in self.IGNORE_DOMAINS )
        if hass_state.domain in self._allowed_domains:
            return True
        device_class = hass_state.device_class or ''
        return bool( ( hass_state.domain, device_class ) in self._allowed_domain_classes )


class SwitchWrapperFilter:
    """
    HA's "change device type of a switch" helper (switch_as_x) presents
    a switch as a ``light`` (or fan, cover, ...) too. Importing both
    would give HI two states controlling the same load, so only one is.
    """

    @staticmethod
    def without_registry_wrappers( hass_state_list  : List[ HassState ],
                                   entity_registry  : HassEntityRegistry ) -> List[ HassState ]:
        """
        Drop the wrappers HA's registry names, but only those whose HA
        device also has a switch among ``hass_state_list`` (present and
        allowed): that switch is the load's one state. A wrapper whose
        switch is filtered out (e.g., Allowed Item Types lists ``light``
        but not ``switch``) or disabled in HA is kept, so the load still
        comes in through the wrapper.
        """
        wrapper_entity_ids = { IntegrationKey.normalize( x ) for x in entity_registry.wrapper_entity_ids }
        if not wrapper_entity_ids:
            return hass_state_list
        entity_id_to_device = {
            IntegrationKey.normalize( entity_id ): device_info.ha_device_id
            for entity_id, device_info in entity_registry.entity_id_to_device.items()
        }
        ha_device_ids_with_switch = {
            entity_id_to_device.get( IntegrationKey.normalize( x.entity_id ))
            for x in hass_state_list
            if ( x.domain == HassApi.SWITCH_DOMAIN
                 and IntegrationKey.normalize( x.entity_id ) not in wrapper_entity_ids )
        }
        ha_device_ids_with_switch.discard( None )

        def is_skipped_wrapper( hass_state : HassState ) -> bool:
            entity_id = IntegrationKey.normalize( hass_state.entity_id )
            return bool( entity_id in wrapper_entity_ids
                         and entity_id_to_device.get( entity_id ) in ha_device_ids_with_switch )

        return [ x for x in hass_state_list if not is_skipped_wrapper( x ) ]

    @staticmethod
    def drop_lights_beside_switches( result : 'HassGroupingResult' ):
        """
        Fallback for when HA's registry could not be read, so wrappers
        are unknown: a device with both a ``switch`` and a ``light``
        state is taken to be one switch also presented as a light, and
        its light states are dropped. Lights without a switch (e.g.,
        dimmers) are kept. Not applied when the registry was read: an
        HA device can genuinely have both (a dimmer with a
        configuration switch), and real wrappers are known then.
        """
        for device_id, hass_device in list( result.device_id_to_device.items() ):
            if HassApi.SWITCH_DOMAIN not in hass_device.domain_set:
                continue
            if HassApi.LIGHT_DOMAIN not in hass_device.domain_set:
                continue
            replacement = HassDevice( device_id = device_id, name = hass_device.name )
            for hass_state in hass_device.hass_state_list:
                if hass_state.domain == HassApi.LIGHT_DOMAIN:
                    result.duplicate_entity_ids.add( hass_state.entity_id )
                else:
                    replacement.add_state( hass_state )
                continue
            result.device_id_to_device[ device_id ] = replacement
            continue
        return


@dataclass
class HassGroupingResult:
    """
    What grouping produced: the devices, keyed by device id (each
    becomes one HI entity, the id its integration name), and the ids
    of already-imported devices that a regrouped device replaces.
    The sync removes superseded entities, with the usual
    delete-or-detach handling, before creating their replacement.
    ``duplicate_entity_ids`` are the allowed states left out because
    they duplicate another (see ``SwitchWrapperFilter``).

    Device ids are case-normalized, as integration keys are, so ids
    from different rules (an owning entity's stored key, a
    freshly-built Insteon id) land on one device.
    """

    device_id_to_device    : Dict[ str, HassDevice ] = field( default_factory = dict )
    superseded_device_ids  : Set[ str ]              = field( default_factory = set )
    duplicate_entity_ids   : Set[ str ]              = field( default_factory = set )

    def has_device( self, device_id : str ) -> bool:
        return bool( IntegrationKey.normalize( device_id ) in self.device_id_to_device )

    def add_state( self,
                   device_id   : str,
                   hass_state  : HassState,
                   name        : Optional[ str ] = None ):
        device_id = IntegrationKey.normalize( device_id )
        hass_device = self.device_id_to_device.get( device_id )
        if hass_device is None:
            hass_device = HassDevice( device_id = device_id, name = name )
            self.device_id_to_device[ device_id ] = hass_device
        hass_device.add_state( hass_state )
        return


class HassGroupingRule:
    """
    One step in the grouping cascade. A rule groups the states it
    recognizes into devices and passes the rest on to later rules.
    Rules may add states to devices created by earlier rules.
    """

    def apply( self,
               hass_state_list  : List[ HassState ],
               result           : HassGroupingResult ) -> List[ HassState ]:
        """Add the states this rule groups to ``result`` and return
        the states left ungrouped, in their original order."""
        raise NotImplementedError( 'Subclasses must override this method' )


class HaDeviceRule( HassGroupingRule ):
    """
    Groups by Home Assistant's own device registry. For each HA device,
    looking at its states that passed the filter:

    * None imported: one new device, named after the HA device.
    * Imported states all in one HI entity that holds only this HA
      device's states: every state of the HA device goes to that
      entity, keeping its key (new states join it).
    * Imported states spread over several HI entities that each hold
      only this HA device's states (e.g., Server Health sensors
      imported one entity per state): one regrouped device replaces
      them; the old entities are superseded.
    * Any owning HI entity also holds states of another HA device:
      left to later rules, so a user's entity is never split.

    A new or regrouped device is keyed by its Insteon address when its
    states report exactly one, matching other Insteon devices;
    otherwise by the HA device id.
    """

    DEVICE_ID_PREFIX = 'hadevice:'

    def __init__( self,
                  entity_id_to_ha_device           : Dict[ str, HassDeviceInfo ],
                  imported_entity_id_to_device_id  : Dict[ str, str ] ):
        self._entity_id_to_ha_device = {
            IntegrationKey.normalize( entity_id ): device_info
            for entity_id, device_info in entity_id_to_ha_device.items()
        }
        self._imported_entity_id_to_device_id = imported_entity_id_to_device_id

        # Each owning entity's HA devices, from all the states it
        # owns (including ones filtered out of this pass); None stands
        # for a state with no HA device.
        self._owner_device_id_to_ha_device_ids = defaultdict( set )
        for entity_id, owner_device_id in imported_entity_id_to_device_id.items():
            device_info = self._entity_id_to_ha_device.get( entity_id )
            ha_device_id = device_info.ha_device_id if device_info else None
            self._owner_device_id_to_ha_device_ids[ owner_device_id ].add( ha_device_id )
            continue
        return

    def apply( self,
               hass_state_list  : List[ HassState ],
               result           : HassGroupingResult ) -> List[ HassState ]:
        ha_device_id_to_states = defaultdict( list )
        ha_device_id_to_info = dict()
        for hass_state in hass_state_list:
            device_info = self._entity_id_to_ha_device.get( IntegrationKey.normalize( hass_state.entity_id ))
            if device_info:
                ha_device_id_to_states[ device_info.ha_device_id ].append( hass_state )
                ha_device_id_to_info[ device_info.ha_device_id ] = device_info
            continue

        grouped_entity_ids = set()
        for ha_device_id, device_state_list in ha_device_id_to_states.items():
            if self._group_ha_device( ha_device_id_to_info[ ha_device_id ], device_state_list, result ):
                grouped_entity_ids.update( x.entity_id for x in device_state_list )
            continue
        return [ x for x in hass_state_list if x.entity_id not in grouped_entity_ids ]

    def _group_ha_device( self,
                          device_info        : HassDeviceInfo,
                          device_state_list  : List[ HassState ],
                          result             : HassGroupingResult ) -> bool:
        """Group one HA device's states; False leaves them to later rules."""
        owner_device_ids = {
            self._imported_entity_id_to_device_id[ entity_id ]
            for entity_id in ( IntegrationKey.normalize( x.entity_id ) for x in device_state_list )
            if entity_id in self._imported_entity_id_to_device_id
        }
        for owner_device_id in owner_device_ids:
            if self._owner_device_id_to_ha_device_ids[ owner_device_id ] != { device_info.ha_device_id }:
                return False
            continue

        if len( owner_device_ids ) == 1:
            device_id = next( iter( owner_device_ids ))
        else:
            device_id = self._new_device_id( device_info, device_state_list )
            result.superseded_device_ids.update(
                IntegrationKey.normalize( x ) for x in owner_device_ids
            )
            result.superseded_device_ids.discard( IntegrationKey.normalize( device_id ))

        for hass_state in device_state_list:
            result.add_state( device_id, hass_state, name = device_info.name )
            continue
        return True

    def _new_device_id( self,
                        device_info        : HassDeviceInfo,
                        device_state_list  : List[ HassState ] ) -> str:
        insteon_address_set = {
            IntegrationKey.normalize( x.insteon_address )
            for x in device_state_list if x.insteon_address
        }
        if len( insteon_address_set ) == 1:
            return InsteonAddressRule.device_id_for( next( iter( insteon_address_set )))
        return f'{self.DEVICE_ID_PREFIX}{device_info.ha_device_id}'


class ImportedStateRule( HassGroupingRule ):
    """
    A state already imported stays in the device keyed by the HI
    entity that owns it, whatever later rules would decide. This
    keeps existing integration keys stable regardless of rule order,
    HA's state ordering, or attributes missing from a state HA
    restored while its device is unavailable.
    """

    def __init__( self, imported_entity_id_to_device_id : Dict[ str, str ] ):
        self._imported_entity_id_to_device_id = imported_entity_id_to_device_id
        return

    def apply( self,
               hass_state_list  : List[ HassState ],
               result           : HassGroupingResult ) -> List[ HassState ]:
        remaining_list = list()
        for hass_state in hass_state_list:
            device_id = self._imported_entity_id_to_device_id.get(
                IntegrationKey.normalize( hass_state.entity_id )
            )
            if device_id is None:
                remaining_list.append( hass_state )
                continue
            result.add_state( device_id, hass_state )
            continue
        return remaining_list


class InsteonAddressRule( HassGroupingRule ):
    """All states reporting the same Insteon address are one device."""

    DEVICE_ID_PREFIX = 'insteon:'

    @classmethod
    def device_id_for( cls, insteon_address : str ) -> str:
        return f'{cls.DEVICE_ID_PREFIX}{insteon_address}'

    def apply( self,
               hass_state_list  : List[ HassState ],
               result           : HassGroupingResult ) -> List[ HassState ]:
        remaining_list = list()
        for hass_state in hass_state_list:
            if not hass_state.insteon_address:
                remaining_list.append( hass_state )
                continue
            result.add_state( self.device_id_for( hass_state.insteon_address ), hass_state )
            continue
        return remaining_list


class EntityNameRule( HassGroupingRule ):
    """
    Groups states by their HA entity name: the same name in different
    domains, or a name that matches another state's name once a known
    suffix (``_temperature``, ``_status``, ...) is stripped. This
    takes every remaining state, so it must be last.

    Pairing happens only across states present in the current sync
    pass. If the operator excludes a domain (e.g. ``camera``) on one
    sync and re-enables it on a later sync, the previously-orphaned
    partner (e.g. ``binary_sensor.X_motion``) is already a standalone
    HI entity and will not be absorbed into the newly-arriving camera
    entity. Workaround: delete the orphan and re-sync.
    """

    def apply( self,
               hass_state_list  : List[ HassState ],
               result           : HassGroupingResult ) -> List[ HassState ]:
        for hass_state in hass_state_list:
            full_name = hass_state.entity_name_sans_prefix
            short_name = hass_state.entity_name_sans_suffix
            device_id = full_name if result.has_device( full_name ) else short_name
            result.add_state( device_id, hass_state )
            continue
        return list()


class HassDeviceGrouper:
    """
    The single place HA states are grouped into HassDevices, each of
    which becomes one HI entity. The states go through an ordered
    cascade of rules; each rule groups what it recognizes and passes
    the rest on:

    1. ``HaDeviceRule``: HA's device registry, when it could be read.
    2. ``ImportedStateRule``: already-imported states stay with their
       entity.
    3. ``InsteonAddressRule``
    4. ``EntityNameRule``: the name heuristics.

    The resulting device ids are the HI entities' integration keys,
    so changes here can regroup already-imported entities; only
    ``HaDeviceRule`` does so, and reports what it replaces.
    """

    @classmethod
    def group( cls,
               hass_entity_id_to_state          : Dict[ str, HassState ],
               include_filter                   : Optional[ str ]                         = None,
               imported_entity_id_to_device_id  : Optional[ Dict[ str, str ] ]      = None,
               entity_registry                  : Optional[ HassEntityRegistry ]    = None,
               ) -> HassGroupingResult:
        """
        ``imported_entity_id_to_device_id`` maps each already-imported
        HA entity_id to the integration name of the HI entity owning
        it (see ``HassConnector.load_imported_entity_id_to_device_id``).
        ``entity_registry`` is what HA's registries say (see
        ``HassManager.fetch_entity_registry``); when it could not be
        read, grouping is left to the other rules.

        One HA switch can show up twice: as itself and as a ``light``
        (HA's switch_as_x helper), which would give HI two states
        controlling one load. Only one is imported: see
        ``SwitchWrapperFilter``.
        """
        if entity_registry is None:
            entity_registry = HassEntityRegistry()
        imported_entity_id_to_device_id = {
            IntegrationKey.normalize( entity_id ): device_id
            for entity_id, device_id in ( imported_entity_id_to_device_id or dict() ).items()
        }
        state_filter = HassStateFilter( include_filter = include_filter )
        hass_state_list = [
            hass_state for hass_state in hass_entity_id_to_state.values()
            if state_filter.is_allowed( hass_state )
        ]
        result = HassGroupingResult()
        allowed_state_list = hass_state_list
        hass_state_list = SwitchWrapperFilter.without_registry_wrappers(
            hass_state_list = allowed_state_list,
            entity_registry = entity_registry,
        )
        result.duplicate_entity_ids.update(
            { x.entity_id for x in allowed_state_list } - { x.entity_id for x in hass_state_list }
        )
        rule_list = [
            HaDeviceRule( entity_registry.entity_id_to_device, imported_entity_id_to_device_id ),
            ImportedStateRule( imported_entity_id_to_device_id ),
            InsteonAddressRule(),
            EntityNameRule(),
        ]
        for rule in rule_list:
            hass_state_list = rule.apply( hass_state_list, result )
            continue
        if not entity_registry.is_available:
            SwitchWrapperFilter.drop_lights_beside_switches( result )
        return result
