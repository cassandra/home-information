from typing import Iterable, List


class EntityIdListConverter:
    """ Comma-separated entity ids in a URL path, e.g. ``3,7,12``. """

    regex = r'\d+(?:,\d+)*'

    def to_python( self, value : str ) -> List[ int ]:
        return [ int( entity_id ) for entity_id in value.split( ',' ) ]

    def to_url( self, value : Iterable[ int ] ) -> str:
        return ','.join( str( entity_id ) for entity_id in value )
