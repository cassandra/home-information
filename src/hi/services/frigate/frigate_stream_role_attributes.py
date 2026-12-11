from dataclasses import dataclass
import json
from typing import Dict, FrozenSet, Iterable, Optional, Tuple

from django.db.models import Prefetch

from hi.apps.attribute.enums import AttributeType, AttributeValueType
from hi.apps.entity.models import Entity, EntityAttribute

from hi.integrations.connector.sync_result import IntegrationSyncResult

from .enums import FrigateStreamRole
from .frigate_manager import FrigateManager
from .frigate_models import FrigateCamera
from .frigate_stream_roles import FrigateStreamRoles


@dataclass(frozen=True)
class FrigateStreamRoleAttributePlan:
    """What a sync would write to a camera's stream-role attributes,
    worked out before anything is written. The sync writes exactly
    ``roles_to_write`` and the sync check asks whether there are any, so
    the two cannot disagree. The role sets are fixed when the plan is
    made, so they still describe the writes after the sync has changed
    the attributes."""
    stream_roles           : FrigateStreamRoles
    value_range_str        : str
    attribute_by_role      : Dict[ FrigateStreamRole, EntityAttribute ]
    roles_to_write         : FrozenSet[ FrigateStreamRole ]
    value_changed_roles    : FrozenSet[ FrigateStreamRole ]

    @property
    def needs_update(self) -> bool:
        return bool( self.roles_to_write )


class FrigateStreamRoleAttributes:
    """The "Full-size stream" and "Preview stream" attributes on a Frigate
    camera entity. Each holds the go2rtc stream HI plays in that role and
    offers the camera's configured streams as choices.

    The sync keeps a role's value while its stream is configured, whether
    the sync chose it or the user did, unless there was nothing to choose
    when it was set (one stream). It chooses a role when the attribute is
    new, its stream has left the config, or the camera had one stream.
    Renders read the attributes; they never re-run the choice."""

    ATTRIBUTE_NAME_BY_ROLE = {
        FrigateStreamRole.FULL_SIZE: 'Full-size stream',
        FrigateStreamRole.PREVIEW: 'Preview stream',
    }
    INTEGRATION_NAME_PREFIX_BY_ROLE = {
        FrigateStreamRole.FULL_SIZE: FrigateManager.FULL_SIZE_STREAM_ATTRIBUTE_PREFIX,
        FrigateStreamRole.PREVIEW: FrigateManager.PREVIEW_STREAM_ATTRIBUTE_PREFIX,
    }
    VIEWS_PHRASE_BY_ROLE = {
        FrigateStreamRole.FULL_SIZE: 'full-size views',
        FrigateStreamRole.PREVIEW: 'previews',
    }
    PREFETCH_TO_ATTR = 'frigate_stream_role_attributes'

    @classmethod
    def read_stream_roles( cls,
                           entity       : Entity,
                           camera_name  : str ) -> Optional[ FrigateStreamRoles ]:
        """The roles the camera's attributes hold; None until a sync has
        set both."""
        attribute_by_role = cls._attribute_by_role( entity = entity, camera_name = camera_name )
        stream_name_by_role = {
            stream_role: attribute.value
            for stream_role, attribute in attribute_by_role.items()
            if attribute.value
        }
        if len( stream_name_by_role ) < len( FrigateStreamRole ):
            return None
        return FrigateStreamRoles.from_stream_name_by_role( stream_name_by_role = stream_name_by_role )

    @classmethod
    def sync( cls,
              entity  : Entity,
              camera  : FrigateCamera,
              result  : IntegrationSyncResult ) -> FrigateStreamRoleAttributePlan:
        """Create or refresh the camera's attributes. Returns the plan it
        applied: ``stream_roles`` are the roles the attributes now hold,
        and ``needs_update`` says whether anything was written."""
        plan = cls.plan( entity = entity, camera = camera )
        stream_roles = plan.stream_roles

        for stream_role in FrigateStreamRole:
            if stream_role not in plan.roles_to_write:
                continue
            stream_name = stream_roles.stream_name_for_role( stream_role )
            attribute = plan.attribute_by_role.get( stream_role )
            if attribute is None:
                cls._create_attribute(
                    entity = entity,
                    camera_name = camera.name,
                    stream_role = stream_role,
                    stream_name = stream_name,
                    value_range_str = plan.value_range_str,
                )
                continue
            if attribute.value and ( attribute.value not in camera.configured_stream_names ):
                result.warning_list.append(
                    f"{camera.qualified_name}: '{attribute.value}' is no longer one of its live streams."
                    f" {attribute.name} is now '{stream_name}'."
                )
            attribute.value = stream_name
            attribute.value_range_str = plan.value_range_str
            attribute.save( track_history = bool( stream_role in plan.value_changed_roles ))
            continue

        # Only a guess warns, and only when written. Recognized roles never
        # do, whatever their order: Frigate's first-listed stream is the one
        # its own UI plays by default, so users may list the sub stream first.
        written_guessed_roles = [ stream_role for stream_role in FrigateStreamRole
                                  if stream_role in plan.roles_to_write
                                  and stream_role in stream_roles.guessed_roles ]
        if written_guessed_roles:
            plays = ' and '.join(
                f"{cls.VIEWS_PHRASE_BY_ROLE[ stream_role ]} will play '{stream_roles.stream_name_for_role( stream_role )}'"
                for stream_role in written_guessed_roles
            )
            result.warning_list.append(
                f'{camera.qualified_name}: could not tell its live streams apart by label or name,'
                f' so {plays}, by their order in live.streams.'
                " Change this in the camera's attributes if it is wrong."
            )
        return plan

    @classmethod
    def plan( cls,
              entity  : Entity,
              camera  : FrigateCamera ) -> FrigateStreamRoleAttributePlan:
        """What ``sync`` would write for this camera. Reads the entity's
        attributes from ``prefetch()`` when it was used."""
        configured_stream_names = camera.configured_stream_names
        attribute_by_role = cls._attribute_by_role( entity = entity, camera_name = camera.name )
        kept_stream_name_by_role = {
            stream_role: attribute.value
            for stream_role, attribute in attribute_by_role.items()
            if cls._is_kept( attribute = attribute, configured_stream_names = configured_stream_names )
        }
        stream_roles = FrigateStreamRoles.from_configured_streams(
            configured_streams = camera.configured_streams,
            kept_stream_name_by_role = kept_stream_name_by_role,
        )
        value_range_str = json.dumps( list( configured_stream_names ))
        # A kept role's value is fixed, so only its choices can change.
        value_changed_roles = frozenset(
            stream_role for stream_role, attribute in attribute_by_role.items()
            if attribute.value != stream_roles.stream_name_for_role( stream_role )
        )
        choices_changed_roles = frozenset(
            stream_role for stream_role, attribute in attribute_by_role.items()
            if attribute.value_range_str != value_range_str
        )
        missing_roles = frozenset( FrigateStreamRole ) - frozenset( attribute_by_role )
        return FrigateStreamRoleAttributePlan(
            stream_roles = stream_roles,
            value_range_str = value_range_str,
            attribute_by_role = attribute_by_role,
            roles_to_write = missing_roles | value_changed_roles | choices_changed_roles,
            value_changed_roles = value_changed_roles,
        )

    @classmethod
    def prefetch( cls, camera_names : Iterable[ str ] ) -> Prefetch:
        """Loads only these cameras' stream-role attributes with their
        entities, for ``plan()`` to read without a query per camera. For
        read-only use: the sync queries instead, so its own writes are
        never hidden by a stale prefetch."""
        integration_key_strs = [
            str( cls._integration_key( camera_name = camera_name, stream_role = stream_role ))
            for camera_name in camera_names
            for stream_role in FrigateStreamRole
        ]
        return Prefetch(
            'attributes',
            queryset = EntityAttribute.objects.filter( integration_key_str__in = integration_key_strs ),
            to_attr = cls.PREFETCH_TO_ATTR,
        )

    @staticmethod
    def _is_kept( attribute                : EntityAttribute,
                  configured_stream_names  : Tuple[ str, ... ] ) -> bool:
        """A value set when there was only one stream to choose from was
        no choice, so a camera that gains streams chooses again."""
        return bool( attribute.value in configured_stream_names
                     and len( attribute.choices() ) > 1 )

    @classmethod
    def _attribute_by_role( cls,
                            entity       : Entity,
                            camera_name  : str ) -> Dict[ FrigateStreamRole, EntityAttribute ]:
        role_by_integration_key_str = {
            str( cls._integration_key( camera_name = camera_name, stream_role = stream_role )): stream_role
            for stream_role in FrigateStreamRole
        }
        attributes = getattr( entity, cls.PREFETCH_TO_ATTR, None )
        if attributes is None:
            attributes = entity.attributes.filter(
                integration_key_str__in = list( role_by_integration_key_str ),
            )
        return {
            role_by_integration_key_str[ attribute.integration_key_str ]: attribute
            for attribute in attributes
            if attribute.integration_key_str in role_by_integration_key_str
        }

    @classmethod
    def _create_attribute( cls,
                           entity           : Entity,
                           camera_name      : str,
                           stream_role      : FrigateStreamRole,
                           stream_name      : str,
                           value_range_str  : str ) -> EntityAttribute:
        attribute = EntityAttribute(
            entity = entity,
            name = cls.ATTRIBUTE_NAME_BY_ROLE[ stream_role ],
            value = stream_name,
            value_type_str = str( AttributeValueType.ENUM ),
            value_range_str = value_range_str,
            attribute_type_str = str( AttributeType.PREDEFINED ),
            is_editable = True,
            is_required = True,
        )
        attribute.integration_key = cls._integration_key( camera_name = camera_name, stream_role = stream_role )
        attribute.save()
        return attribute

    @classmethod
    def _integration_key( cls, camera_name : str, stream_role : FrigateStreamRole ):
        return FrigateManager._to_integration_key(
            prefix = cls.INTEGRATION_NAME_PREFIX_BY_ROLE[ stream_role ],
            camera_name = camera_name,
        )
