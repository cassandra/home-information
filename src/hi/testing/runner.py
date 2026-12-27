"""
Custom test runner that isolates tests from real Redis.

Replaces the direct Redis client with fakeredis and Django's cache backend
with LocMemCache before any test runs. This ensures no test touches the
real Redis instance regardless of which test base class is used.

The isolation is per-process state, so it is applied in the main process and
again in each parallel worker: workers started with "spawn" (the macOS
default) inherit nothing from the main process.

Configured via TEST_RUNNER in settings/base.py.
"""
import fakeredis

from django.test import override_settings
from django.test.runner import DiscoverRunner, ParallelTestSuite, _init_worker

import hi.apps.common.redis_client as redis_client_module

LOCMEM_CACHE = {
    'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
    }
}


def isolate_process_from_redis() -> override_settings:
    """
    Returns the enabled cache settings override, for callers that need to
    disable it later.
    """
    # Setting the global client directly means the real
    # initialize_global_cache_client() never attempts a connection.
    redis_client_module._g_global_redis_client = fakeredis.FakeRedis( decode_responses = True )

    # Without this, cache.clear() executes FLUSHDB on real Redis.
    cache_override = override_settings( CACHES = LOCMEM_CACHE )
    cache_override.enable()
    return cache_override


def init_isolated_worker( *args, **kwargs ) -> None:
    # Module-level because multiprocessing must be able to pickle it.
    #
    # Django has no public hook that runs after a worker's own setup, hence
    # wrapping its private initializer.
    _init_worker( *args, **kwargs )
    isolate_process_from_redis()
    return


class HiParallelTestSuite( ParallelTestSuite ):

    init_worker = init_isolated_worker


class HiTestRunner( DiscoverRunner ):

    parallel_test_suite = HiParallelTestSuite

    def setup_test_environment( self, **kwargs ):
        super().setup_test_environment( **kwargs )
        self._original_redis_client = redis_client_module._g_global_redis_client
        self._original_last_connect_attempt = redis_client_module._g_last_connect_attempt
        self._cache_override = isolate_process_from_redis()
        return

    def teardown_test_environment( self, **kwargs ):
        self._cache_override.disable()
        redis_client_module._g_global_redis_client = self._original_redis_client
        redis_client_module._g_last_connect_attempt = self._original_last_connect_attempt
        super().teardown_test_environment( **kwargs )
        return
