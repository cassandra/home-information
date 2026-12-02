import asyncio
import threading

from asgiref.sync import sync_to_async
from django.test import SimpleTestCase

from hi.apps.common.network_io import NETWORK_IO_THREAD_NAME_PREFIX, run_network_io


class TestRunNetworkIo( SimpleTestCase ):

    def test_runs_on_the_network_io_pool(self):
        async def thread_names():
            network_io_thread = await run_network_io( lambda: threading.current_thread().name )
            sync_thread = await sync_to_async( lambda: threading.current_thread().name )()
            return network_io_thread, sync_thread

        network_io_thread, sync_thread = asyncio.run( thread_names() )
        self.assertTrue( network_io_thread.startswith( NETWORK_IO_THREAD_NAME_PREFIX ))
        self.assertNotEqual( network_io_thread, sync_thread )
        self.assertNotEqual( network_io_thread, threading.current_thread().name )

    def test_passes_arguments_results_and_exceptions(self):
        def divide( numerator, denominator = 1 ):
            return numerator / denominator

        self.assertEqual( asyncio.run( run_network_io( divide, 6, denominator = 3 )), 2 )
        with self.assertRaises( ZeroDivisionError ):
            asyncio.run( run_network_io( divide, 1, denominator = 0 ))

    def test_slow_call_does_not_block_the_single_sync_thread(self):
        """The point of the pool: while a network call waits, work on
        asgiref's single sync thread still runs."""
        release = threading.Event()

        async def scenario():
            slow_call = asyncio.ensure_future( run_network_io( release.wait, 5 ))
            await asyncio.sleep( 0.05 )
            sync_result = await asyncio.wait_for( sync_to_async( lambda: 'done' )(), timeout = 1 )
            release.set()
            await slow_call
            return sync_result

        self.assertEqual( asyncio.run( scenario() ), 'done' )
