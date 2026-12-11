import json
from typing import Dict, Optional

from hi.apps.attribute.enums import AttributeType, AttributeValueType
from hi.apps.entity.models import Entity, EntityAttribute

from hi.integrations.connector.sync_result import IntegrationSyncResult

from .enums import FrigateStreamRole
from .frigate_manager import FrigateManager
from .frigate_models import FrigateCamera
from .frigate_stream_roles import FrigateStreamRoles


class FrigateStreamRoleAttributes:
    """The "Full-size stream" and "Preview stream" attributes on a Frigate
    camera entity. Each holds the go2rtc stream HI plays in that role and
    offers the camera's configured streams as choices.

    The sync fills in a role when the attribute is new or its stream has
    left the camera's config, and otherwise keeps the value, whether the
    sync chose it or the user did. Renders read the attributes; they never
    re-run the choice."""

    ATTRIBUTE_NAME_BY_ROLE = {
        FrigateStreamRole.FULL_SIZE: 'Full-size stream',
        FrigateStreamRole.PREVIEW: 'Preview stream',
    }
    INTEGRATION_NAME_PREFIX_BY_ROLE = {
        FrigateStreamRole.FULL_SIZE: 'camera.full_size_stream',
        FrigateStreamRole.PREVIEW: 'camera.preview_stream',
    }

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
        return cls._to_stream_roles( stream_name_by_role = stream_name_by_role )

    @classmethod
    def sync( cls,
              entity  : Entity,
              camera  : FrigateCamera,
              result  : IntegrationSyncResult ) -> FrigateStreamRoles:
        """Create or refresh the camera's attributes and return the roles
        they now hold."""
        configured_stream_names = camera.configured_stream_names
        value_range_str = json.dumps( list( configured_stream_names ))
        recognized_stream_roles = camera.recognized_stream_roles
        attribute_by_role = cls._attribute_by_role( entity = entity, camera_name = camera.name )

        stream_name_by_role = {}
        was_role_chosen = False
        for stream_role in FrigateStreamRole:
            chosen_stream_name = recognized_stream_roles.stream_name_for_role( stream_role )
            attribute = attribute_by_role.get( stream_role )
            if attribute is None:
                attribute = cls._create_attribute(
                    entity = entity,
                    camera_name = camera.name,
                    stream_role = stream_role,
                    stream_name = chosen_stream_name,
                    value_range_str = value_range_str,
                )
                was_role_chosen = True
            elif attribute.value not in configured_stream_names:
                if attribute.value:
                    result.warning_list.append(
                        f"{camera.qualified_name}: '{attribute.value}' is no longer one of its live streams."
                        f" {attribute.name} is now '{chosen_stream_name}'."
                    )
                attribute.value = chosen_stream_name
                attribute.value_range_str = value_range_str
                attribute.save()
                was_role_chosen = True
            elif attribute.value_range_str != value_range_str:
                attribute.value_range_str = value_range_str
                attribute.save( track_history = False )
            stream_name_by_role[ stream_role ] = attribute.value
            continue

        stream_roles = cls._to_stream_roles( stream_name_by_role = stream_name_by_role )
        # Only a guess warns, and only when written. Recognized roles never
        # do, whatever their order: Frigate's first-listed stream is the one
        # its own UI plays by default, so users may list the sub stream first.
        if was_role_chosen and camera.are_stream_roles_guessed:
            result.warning_list.append(
                f'{camera.qualified_name}: could not tell which live stream is full size,'
                f" so full-size views will play '{stream_roles.full_size_stream_name}'"
                f" and previews '{stream_roles.preview_stream_name}', in config order."
                ' Change this in the camera\'s attributes if it is wrong.'
            )
        return stream_roles

    @classmethod
    def _attribute_by_role( cls,
                            entity       : Entity,
                            camera_name  : str ) -> Dict[ FrigateStreamRole, EntityAttribute ]:
        role_by_integration_key_str = {
            str( cls._integration_key( camera_name = camera_name, stream_role = stream_role )): stream_role
            for stream_role in FrigateStreamRole
        }
        attribute_queryset = entity.attributes.filter(
            integration_key_str__in = list( role_by_integration_key_str ),
        )
        return {
            role_by_integration_key_str[ attribute.integration_key_str ]: attribute
            for attribute in attribute_queryset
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

    @staticmethod
    def _to_stream_roles( stream_name_by_role : Dict[ FrigateStreamRole, str ] ) -> FrigateStreamRoles:
        return FrigateStreamRoles(
            full_size_stream_name = stream_name_by_role[ FrigateStreamRole.FULL_SIZE ],
            preview_stream_name = stream_name_by_role[ FrigateStreamRole.PREVIEW ],
        )
