import fakeredis

from django.core.cache import caches
from django.core.cache.backends.locmem import LocMemCache
from django.test import SimpleTestCase

from hi.apps.common.redis_client import get_redis_client


class TestRedisIsolation( SimpleTestCase ):
    """
    Checks the process that runs it, so a parallel run (make test-fast) is
    what verifies the workers.
    """

    def test_redis_client_is_fake( self ):
        self.assertIsInstance( get_redis_client(), fakeredis.FakeRedis )
        return

    def test_django_cache_is_in_memory( self ):
        self.assertIsInstance( caches['default'], LocMemCache )
        return
