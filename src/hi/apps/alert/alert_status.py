import logging
from dataclasses import dataclass
from typing import ClassVar

from hi.apps.audio.audio_signal import AudioSignal

logger = logging.getLogger(__name__)


@dataclass
class AlertStatusData:

    max_audio_signal        : AudioSignal
    new_audio_signal        : AudioSignal  # Not seen before (for immediate audio notification)

    NewAudioSignalNameAttr  : ClassVar  = 'newAudioSignalName'
    MaxAudioSignalNameAttr  : ClassVar  = 'maxAudioSignalName'

    def to_dict( self ):
        response_dict = dict()

        if self.max_audio_signal:
            response_dict[self.MaxAudioSignalNameAttr] = self.max_audio_signal.label
            logger.debug(f"Added max_audio_signal: {self.max_audio_signal.label}")

        if self.new_audio_signal:
            response_dict[self.NewAudioSignalNameAttr] = self.new_audio_signal.label
            logger.debug(f"Added new_audio_signal: {self.new_audio_signal.label}")

        return response_dict
