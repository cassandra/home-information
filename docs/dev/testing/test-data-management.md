# Test Data Management

## Visual Testing Page

Visit: [http://127.0.0.1:8411/testing/ui](http://127.0.0.1:8411/testing/ui)

These tests/ui views are only available in the development environment when `DEBUG=True`. They are conditionally loaded in the root `urls.py`.

## UI Testing Framework

For comprehensive UI testing framework guidelines, visual testing setup, component testing patterns, and system state isolation principles, see [UI Testing](../frontend/ui-testing.md).

## Email Testing

There are helper base classes to test viewing email formatting and sending emails:
```
hi.tests.ui.email_test_views.py
```

This requires the email templates follow the naming patterns expected in view classes.

## Synthetic Data Classes

We have another pattern that we use for generating mock/synthetic data since the need for this comes up in testing scenarios too, so we like to create it once and reuse it rather than later deleting it when it is replaced.  The pattern is to put these methods like `_create_mock_sensor_history()` into a file in the tests directory and since this data is related to the sense module, it would be `src/hi/apps/sense/tests/synthetic_data.py`.  This supports our principle of not using mocked DB models.

Create centralized synthetic data generators for consistent test data:

```python
class EntitySyntheticData:
    @staticmethod
    def create_test_entity(location=None, **kwargs):
        defaults = {
            'name': 'Test Entity',
            'integration_id': 'test.entity',
            'integration_name': 'test_integration',
            'location': location or LocationSyntheticData.create_test_location()
        }
        defaults.update(kwargs)
        return Entity.objects.create(**defaults)
    
    @staticmethod
    def create_entity_with_state(state_type, state_value):
        entity = create_test_entity()
        # Create associated state and sensor
        return entity
```

## Development Data Injection

The `dev_inject` command puts test data into the running dev server's responses without changing backend state or restarting it. Its one injection type, `transient_view`, replaces the auto-view suggestion in the `/api/status` response.

Set `DEBUG_FORCE_TRANSIENT_VIEW_OVERRIDE = True` in `settings/development.py` (do not commit this), then from `src/`, with entity ids from your own database:

```bash
# One camera
./manage.py dev_inject transient_view '{"url": "/console/entity/video/3", "durationSeconds": 20}'

# Several cameras
./manage.py dev_inject transient_view '{"url": "/console/entity/video-multi/3,7,12", "durationSeconds": 20}'

# Send on every poll until cleared
./manage.py dev_inject transient_view '{"url": "/console/entity/video/3", "durationSeconds": 20}' --persistent

# The data argument is required, but ignored, for these
./manage.py dev_inject transient_view '{}' --list
./manage.py dev_inject transient_view '{}' --clear
```

- **One console**: a one-time injection goes to the first console that polls, so close the others.
- **Idle**: a console ignores suggestions until it has been idle for 60 seconds. To shorten that, run `Hi.autoView.IDLE_TIMEOUT_SECONDS = 2` in the browser's developer tools.
- **Not covered**: the injected data bypasses the server's choice of cameras and timing. Test those with real alarms, such as from the [simulator](test-simulator.md), and with no override active.

See `hi.testing.dev_injection.DevInjectionManager` for adding other injection types.

## Test Data Cleanup

Always ensure proper cleanup in test tearDown:

```python
def tearDown(self):
    # Clear any singleton state
    if hasattr(ManagerClass, '_instances'):
        ManagerClass._instances = {}
    
    # Clear cached data
    cache.clear()
    
    # Call parent tearDown
    super().tearDown()
```

## Related Documentation
- Testing guidelines: [Testing Guidelines](testing-guidelines.md)
- Testing patterns: [Testing Patterns](testing-patterns.md)
- UI development: [Frontend Guidelines](../frontend/frontend-guidelines.md)
