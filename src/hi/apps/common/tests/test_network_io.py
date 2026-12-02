import asyncio
import threading

from asgiref.sync import sync_to_async
from django.test import SimpleTestCase

from hi.apps.common.network_io import NETWORK_IO_THREAD_NAME_PREFIX, run_network_io
from hi.apps.common.singleton_manager import SingletonManager


class TestRunNetworkIo( SimpleTestCase ):

    def test_runs_on_the_network_io_pool(self):
        async def thread_names():
            network_io_thread = await run_network_io( lambda: threading.current_thread().name )
            sync_thread = await sync_to_async( lambda: threading.current_thread().name )()
            return network_io_thread, sync_thread

        network_io_thread, sync_thread = asyncio.run( thread_names() )
        self.assertTrue( network_io_thread.startswith( NETWORK_IO_THREAD_NAME_PREFIX ))
        self.assertNotEqual( network_io_thread, sync_thread )

    def test_slow_call_does_not_block_the_single_sync_thread(self):
        """The point of the pool: while a network call waits, work on
        asgiref's single sync thread still runs."""
        release = threading.Event()

        async def scenario():
            slow_call = asyncio.ensure_future( run_network_io( release.wait, 2 ))
            try:
                await asyncio.sleep( 0 )
                return await asyncio.wait_for( sync_to_async( lambda: 'done' )(), timeout = 1 )
            finally:
                release.set()
                await slow_call

        self.assertEqual( asyncio.run( scenario() ), 'done' )


class _RecordingManager( SingletonManager ):

    def __init_singleton__(self):
        super().__init_singleton__()
        self.reload_thread_name = None
        return

    def _reload_implementation(self):
        self.reload_thread_name = threading.current_thread().name
        return


class TestSingletonManagerRunNetworkIo( SimpleTestCase ):

    def setUp(self):
        _RecordingManager._instance = None
        self.addCleanup( setattr, _RecordingManager, '_instance', None )

    def test_initializes_on_the_sync_thread_before_the_pool_call(self):
        """Lazy initialization queries the database, so it must run on
        the sync thread, not be left for the pool call to trigger."""
        manager = _RecordingManager()

        async def scenario():
            call_thread = await manager.run_network_io( lambda: threading.current_thread().name )
            sync_thread = await sync_to_async( lambda: threading.current_thread().name )()
            return call_thread, sync_thread

        call_thread, sync_thread = asyncio.run( scenario() )
        self.assertEqual( manager.reload_thread_name, sync_thread )
        self.assertTrue( call_thread.startswith( NETWORK_IO_THREAD_NAME_PREFIX ))
