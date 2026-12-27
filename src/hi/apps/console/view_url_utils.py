from typing import List

from django.urls import reverse

from .constants import ConsoleConstants


class ViewUrlUtils:

    @staticmethod
    def get_live_view_url( entity_ids : List[ int ] ) -> str:
        """ The view showing these cameras live, for one or several. """
        if not entity_ids:
            raise ValueError( 'No entities to view.' )
        if len( entity_ids ) < ConsoleConstants.MULTI_STREAM_MIN_ENTITIES:
            return reverse( 'console_entity_video', kwargs = { 'entity_id': entity_ids[0] } )
        return reverse( 'console_entity_video_multi', kwargs = { 'entity_ids': entity_ids } )
