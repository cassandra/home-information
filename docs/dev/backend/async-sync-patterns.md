# Async/Sync Patterns

## Dual Interface Pattern

Many manager classes provide both sync and async methods:

```python
class WeatherManager(Singleton):
    def get_current_conditions(self):
        """Synchronous version for Django views"""
        return self._fetch_conditions_sync()
    
    async def get_current_conditions_async(self):
        """Asynchronous version for integrations"""
        return await self._fetch_conditions_async()
```

## Background Process Coordination

### Thread Safety
```python
class AlertManager(Singleton):
    def __init_singleton__(self):
        self._lock = threading.Lock()
        self._alert_queue = deque()
    
    def add_alert(self, alert):
        with self._lock:
            self._alert_queue.append(alert)
```

### Django + AsyncIO Integration
```python
import asyncio
from asgiref.sync import sync_to_async

class IntegrationManager(Singleton):
    async def process_entities_async(self):
        entities = await sync_to_async(list)(
            Entity.objects.select_related('location').all()
        )
        for entity in entities:
            await self._process_entity_async(entity)
```

### Database Work vs Network Calls

Background monitors run on asyncio event loops in background threads, not under an ASGI server. Two consequences:

- **Never make a blocking call directly in a coroutine.** It freezes the whole loop, and every monitor on it. Wrap it as below.
- **`sync_to_async` uses one thread for the whole process.** With its default `thread_sensitive=True` and no ASGI context, every call runs on asgiref's single sync thread. That keeps database access serialized, but anything slow queued there delays everyone else's database work too.

So choose by what the blocking function does:

| The function... | Use | Runs on |
|---|---|---|
| touches the ORM (queries, saves, model attribute access that may query) | `await sync_to_async( func )( ... )` | asgiref's single sync thread |
| makes a network call and does no ORM access (integration APIs, weather APIs) | `await run_network_io( func, ... )` from `hi.apps.common.network_io` | the `hi-network-io` pool (8 threads) |

A function that does both should be split, so the network part doesn't hold the single thread. In-memory work is fine in either: health/API status recording, Redis, and reads from an already-initialized manager (e.g., `SettingsManager.get_setting_value`). Initialization itself queries the database, so it must not first happen on the pool.

Integration managers (`SingletonManager` subclasses) use `self.run_network_io( ... )`, which runs `ensure_initialized_async()` on the sync thread before handing the call to the pool. A client property's lazy initialization then never queries the database from a pool thread.

```python
class ExampleManager( SingletonManager ):
    async def fetch_states_async(self):
        return await self.run_network_io( self.fetch_states_from_api, verbose = False )
```

The pool's threads are named `hi-network-io_N`, so a stack dump (e.g., `py-spy dump --pid <pid>`) shows which upstream a stuck call is waiting on.

## Event Loop Management

### Proper Initialization
```python
class BackgroundService(Singleton):
    def __init_singleton__(self):
        self._event_loop = None
        self._background_task = None
    
    def start_service(self):
        if not self._event_loop:
            self._event_loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self._event_loop)
            self._background_task = self._event_loop.create_task(self._run_background())
```

## Related Documentation
- Backend guidelines: [Backend Guidelines](backend-guidelines.md)
- Testing async patterns: [Testing Patterns](../testing/testing-patterns.md#manager-class-asyncsync-testing)