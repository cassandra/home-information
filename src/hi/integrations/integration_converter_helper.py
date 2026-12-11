from typing import Any, Dict, List, Optional

from hi.apps.sense.sensor_response_manager import SensorResponseMixin
from hi.units import UnitQuantity

from .integration_metadata_cache import IntegrationMetadataCache
from .transient_models import IntegrationKey


class IntegrationConverterHelper:
    """Shared classmethod helpers for integration converters (stateless
    containers of related methods).

    The nested ``_Internal`` instance bridges this classmethod facade to
    the instance-method ``SensorResponseMixin`` pattern so manager access
    still goes through the mixin's coordination path. This is a workaround
    for the classmethod-based converter call surface, not the canonical
    pattern.
    """

    class _Internal( SensorResponseMixin ):
        pass

    _internal_instance = None

    # Decimal places kept when an inbound value is converted to the
    # EntityState's stored unit. Conversion arithmetic leaves float
    # artifacts (114.8 °F -> 46.00000000000006 °C) that would otherwise
    # be stored in sensor history and compared by change detection.
    INBOUND_CONVERSION_DECIMALS = 2

    @classmethod
    def _sensor_response_manager(cls):
        if cls._internal_instance is None:
            cls._internal_instance = cls._Internal()
        return cls._internal_instance.sensor_response_manager()

    @classmethod
    def get_latest_state_values(
            cls, integration_keys : List[IntegrationKey],
    ) -> Dict[IntegrationKey, Optional[str]]:
        response_map = cls._sensor_response_manager().get_latest_sensor_response_map(
            integration_keys = integration_keys,
        )
        return {
            integration_key: ( response.value if response else None )
            for integration_key, response in response_map.items()
        }

    @classmethod
    def get_cache_entry(
            cls, integration_key : IntegrationKey,
    ) -> Dict[str, Any]:
        """Cached EntityState metadata for value translation. The dict has a
        ``units`` key holding the EntityState.units string (or None when no
        translation is needed). Backed by ``IntegrationMetadataCache``
        (process-wide, lazy-warmed)."""
        return IntegrationMetadataCache().get_entry( integration_key )

    @classmethod
    async def get_cache_entry_async(
            cls, integration_key : IntegrationKey,
    ) -> Dict[str, Any]:
        """Async variant of ``get_cache_entry``."""
        return await IntegrationMetadataCache().get_entry_async( integration_key )

    @classmethod
    def to_entity_state_value(
            cls,
            external_value   : float,
            external_unit    : str,
            integration_key  : IntegrationKey,
    ) -> float:
        """Inbound boundary: translate a value from the integration's external
        unit (e.g., HA's reported ``unit_of_measurement``) to the EntityState's
        stored unit, read from the IntegrationMetadataCache. Pass-through when
        the EntityState has no units or the units already match; a converted
        value is rounded to ``INBOUND_CONVERSION_DECIMALS``."""
        target_unit = cls.get_cache_entry(
            integration_key,
        ).get( 'units' )
        return cls._convert_inbound(
            value = external_value,
            from_unit = external_unit,
            to_unit = target_unit,
        )

    @classmethod
    async def to_entity_state_value_async(
            cls,
            external_value   : float,
            external_unit    : str,
            integration_key  : IntegrationKey,
    ) -> float:
        """Async variant of ``to_entity_state_value``. Cache lookup goes
        through sync_to_async; conversion arithmetic is pure-Python."""
        entry = await cls.get_cache_entry_async( integration_key )
        return cls._convert_inbound(
            value = external_value,
            from_unit = external_unit,
            to_unit = entry.get( 'units' ),
        )

    @classmethod
    def from_entity_state_value(
            cls,
            entity_state_value : float,
            external_unit      : str,
            integration_key    : IntegrationKey,
    ) -> float:
        """Outbound boundary: translate a value in the EntityState's stored
        unit (read from the IntegrationMetadataCache) to the integration's
        external unit (e.g., HA's currently-reported native unit).
        Pass-through when the EntityState has no units or the units already
        match."""
        source_unit = cls.get_cache_entry(
            integration_key,
        ).get( 'units' )
        return cls._convert_between_units(
            value = entity_state_value,
            from_unit = source_unit,
            to_unit = external_unit,
        )

    @classmethod
    async def from_entity_state_value_async(
            cls,
            entity_state_value : float,
            external_unit      : str,
            integration_key    : IntegrationKey,
    ) -> float:
        """Async variant of ``from_entity_state_value``."""
        entry = await cls.get_cache_entry_async( integration_key )
        return cls._convert_between_units(
            value = entity_state_value,
            from_unit = entry.get( 'units' ),
            to_unit = external_unit,
        )

    @classmethod
    def _convert_inbound(
            cls,
            value     : float,
            from_unit : Optional[str],
            to_unit   : Optional[str],
    ) -> float:
        if not cls._needs_conversion( from_unit = from_unit, to_unit = to_unit ):
            return value
        converted = cls._convert_between_units(
            value = value,
            from_unit = from_unit,
            to_unit = to_unit,
        )
        return round( converted, cls.INBOUND_CONVERSION_DECIMALS )

    @staticmethod
    def _needs_conversion( from_unit : Optional[str], to_unit : Optional[str] ) -> bool:
        return bool( from_unit and to_unit and from_unit != to_unit )

    @classmethod
    def _convert_between_units(
            cls,
            value     : float,
            from_unit : Optional[str],
            to_unit   : Optional[str],
    ) -> float:
        """Pure-Python Pint conversion between unit strings. Pass-through
        when either side is missing or the units already match. Defensive on
        parse failures so a malformed unit string never raises."""
        if not cls._needs_conversion( from_unit = from_unit, to_unit = to_unit ):
            return value
        try:
            return UnitQuantity( value, from_unit ).to( to_unit ).magnitude
        except Exception:
            return value
