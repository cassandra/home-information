from typing import Dict, List, Optional, Set, Tuple

from hi.integrations.transient_models import IntegrationKey

from .hass_models import HassApi, HassDevice, HassState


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


class HassGroupingRule:
    """
    One step in the grouping cascade. A rule groups the states it
    recognizes into devices and passes the rest on to later rules.
    Rules may add states to devices created by earlier rules.
    """

    def apply( self,
               hass_state_list     : List[ HassState ],
               device_id_to_device : Dict[ str, HassDevice ] ) -> List[ HassState ]:
        """Add the states this rule groups to ``device_id_to_device``
        and return the states left ungrouped, in their original order."""
        raise NotImplementedError( 'Subclasses must override this method' )

    @staticmethod
    def _add_to_device( device_id_to_device : Dict[ str, HassDevice ],
                        device_id           : str,
                        hass_state          : HassState ):
        # Device ids become integration keys, which are case-normalized;
        # normalizing here keeps ids from different rules (e.g., an
        # owning entity's stored key and a freshly-built Insteon id)
        # landing on one device.
        device_id = IntegrationKey.normalize( device_id )
        hass_device = device_id_to_device.get( device_id )
        if hass_device is None:
            hass_device = HassDevice( device_id = device_id )
            device_id_to_device[ device_id ] = hass_device
        hass_device.add_state( hass_state )
        return


class ImportedStateRule( HassGroupingRule ):
    """
    A state already imported stays in the device keyed by the HI
    entity that owns it, whatever later rules would decide. This
    keeps existing integration keys stable regardless of rule order,
    HA's state ordering, or attributes missing from a state HA
    restored while its device is unavailable.
    """

    def __init__( self, imported_entity_id_to_device_id : Dict[ str, str ] ):
        self._imported_entity_id_to_device_id = {
            IntegrationKey.normalize( entity_id ): device_id
            for entity_id, device_id in imported_entity_id_to_device_id.items()
        }
        return

    def apply( self,
               hass_state_list     : List[ HassState ],
               device_id_to_device : Dict[ str, HassDevice ] ) -> List[ HassState ]:
        remaining_list = list()
        for hass_state in hass_state_list:
            device_id = self._imported_entity_id_to_device_id.get(
                IntegrationKey.normalize( hass_state.entity_id )
            )
            if device_id is None:
                remaining_list.append( hass_state )
                continue
            self._add_to_device( device_id_to_device, device_id, hass_state )
            continue
        return remaining_list


class InsteonAddressRule( HassGroupingRule ):
    """All states reporting the same Insteon address are one device."""

    DEVICE_ID_PREFIX = 'insteon:'

    def apply( self,
               hass_state_list     : List[ HassState ],
               device_id_to_device : Dict[ str, HassDevice ] ) -> List[ HassState ]:
        remaining_list = list()
        for hass_state in hass_state_list:
            if not hass_state.insteon_address:
                remaining_list.append( hass_state )
                continue
            device_id = f'{self.DEVICE_ID_PREFIX}{hass_state.insteon_address}'
            self._add_to_device( device_id_to_device, device_id, hass_state )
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
               hass_state_list     : List[ HassState ],
               device_id_to_device : Dict[ str, HassDevice ] ) -> List[ HassState ]:
        for hass_state in hass_state_list:
            full_name = hass_state.entity_name_sans_prefix
            short_name = hass_state.entity_name_sans_suffix
            if full_name in device_id_to_device:
                device_id = full_name
            else:
                device_id = short_name
            self._add_to_device( device_id_to_device, device_id, hass_state )
            continue
        return list()


class HassDeviceGrouper:
    """
    The single place HA states are grouped into HassDevices, each of
    which becomes one HI entity. HA's ``/api/states`` does not say
    which states belong to one physical device, so the states go
    through an ordered cascade of rules; each rule groups what it
    recognizes and passes the rest on. The resulting device ids are
    the HI entities' integration keys, so changes here can regroup
    already-imported entities: the first rule keeps every
    already-imported state with the entity that owns it.

    Device ids are case-normalized, as integration keys are.
    """

    @classmethod
    def group( cls,
               hass_entity_id_to_state          : Dict[ str, HassState ],
               include_filter                   : Optional[ str ]              = None,
               imported_entity_id_to_device_id  : Optional[ Dict[ str, str ] ] = None,
               ) -> Dict[ str, HassDevice ]:
        """
        ``imported_entity_id_to_device_id`` maps each already-imported
        HA entity_id to the integration name of the HI entity owning
        it (see ``HassConnector.load_imported_entity_id_to_device_id``).
        """
        state_filter = HassStateFilter( include_filter = include_filter )
        hass_state_list = [
            hass_state for hass_state in hass_entity_id_to_state.values()
            if state_filter.is_allowed( hass_state )
        ]
        rule_list = [
            ImportedStateRule( imported_entity_id_to_device_id or dict() ),
            InsteonAddressRule(),
            EntityNameRule(),
        ]
        device_id_to_device = dict()
        for rule in rule_list:
            hass_state_list = rule.apply( hass_state_list, device_id_to_device )
            continue
        return device_id_to_device
