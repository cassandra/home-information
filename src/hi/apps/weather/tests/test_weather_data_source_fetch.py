import logging
from unittest.mock import AsyncMock, Mock, patch

from django.test import override_settings

from hi.apps.common.virtual_clock_status import VirtualClockStatus
from hi.apps.weather.weather_sources.openmeteo import OpenMeteo
from hi.testing.async_task_utils import AsyncTaskFastTestCase

logging.disable(logging.CRITICAL)


@override_settings( DEBUG = True )
class TestWeatherFetchDuringVirtualClock( AsyncTaskFastTestCase ):
    """A moved virtual clock would misfire the wall-clock rate limit, so
    fetching is skipped then, except against a localhost simulator, which
    must not record a (future) poll time either."""

    def setUp(self):
        super().setUp()
        self.addCleanup( VirtualClockStatus.set_active, False )
        self.source = OpenMeteo()
        self.source.polling_started = True
        self.source.get_data = AsyncMock()
        self.source.set_last_poll_time = Mock()
        self.source.can_fetch = Mock( return_value = True )
        return

    async def _fetch( self, is_virtual_clock_active : bool, is_localhost_target : bool ):
        VirtualClockStatus.set_active( is_virtual_clock_active )
        with patch.object( self.source, '_is_localhost_target', return_value = is_localhost_target ):
            await self.source.fetch()
        return

    async def test_skips_fetch_and_poll_time_while_virtual_clock_active(self):
        await self._fetch( is_virtual_clock_active = True, is_localhost_target = False )
        self.source.get_data.assert_not_awaited()
        self.source.set_last_poll_time.assert_not_called()

    async def test_fetches_otherwise_recording_poll_time_only_in_real_time(self):
        cases = [
            # ( name, virtual clock active, localhost target, poll time recorded )
            ( 'real time', False, False, True ),
            ( 'localhost simulator', True, True, False ),
        ]
        for name, is_virtual_clock_active, is_localhost_target, is_recorded in cases:
            with self.subTest( name ):
                self.source.get_data.reset_mock()
                self.source.set_last_poll_time.reset_mock()
                await self._fetch( is_virtual_clock_active, is_localhost_target )
                self.source.get_data.assert_awaited_once()
                self.assertEqual( self.source.set_last_poll_time.called, is_recorded )
            continue
