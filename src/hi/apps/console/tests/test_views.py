import logging
import re
from typing import Dict, List, Optional, Tuple
from unittest.mock import Mock, patch

from django.urls import reverse
from django.utils import timezone
from django.core.exceptions import BadRequest

from hi.apps.console.console_manager import ConsoleManager
from hi.apps.console.constants import ConsoleConstants
from hi.apps.console.views import (
    EntityVideoView, EntityVideoSensorHistoryView,
    EntityVideoSensorHistoryEarlierView, EntityVideoSensorHistoryLaterView
)
from hi.apps.console.transient_models import EntitySensorHistoryData
from hi.apps.entity.enums import VideoQuality, VideoStreamType
from hi.apps.entity.models import Entity, EntityState
from hi.apps.entity.transient_models import VideoSnapshot, VideoStream
from hi.apps.sense.models import Sensor, SensorHistory
from hi.apps.sense.enums import CorrelationRole
from hi.constants import DIVID
from hi.enums import ViewType
from hi.testing.base_test_case import BaseTestCase
from hi.testing.view_test_base import AsyncViewTestCase

logging.disable(logging.CRITICAL)


class TestEntityVideoView(BaseTestCase):
    """Test EntityVideoView for displaying video streams."""

    def setUp(self):
        super().setUp()
        
        # Create test entity with video stream capability
        self.video_entity = Entity.objects.create(
            integration_id='test.camera.front',
            integration_name='test_integration',
            name='Front Door Camera',
            entity_type_str='camera',
            has_video_stream=True
        )
        
        # Create entity without video stream capability  
        self.non_video_entity = Entity.objects.create(
            integration_id='test.sensor.temp',
            integration_name='test_integration',
            name='Temperature Sensor',
            entity_type_str='sensor', 
            has_video_stream=False
        )

    def test_get_main_template_name_returns_correct_template(self):
        """Test that the view returns the correct template name."""
        view = EntityVideoView()
        template_name = view.get_main_template_name()
        
        self.assertEqual(template_name, 'console/panes/entity_video_pane.html')
        
    def test_view_integration_with_url_routing(self):
        """Test that the view integrates correctly with URL routing."""
        # This tests the actual URL pattern and view integration
        url = reverse('console_entity_video', kwargs={'entity_id': self.video_entity.id})
        
        self.assertIn('/console/entity/video/', url)
        self.assertIn(str(self.video_entity.id), url)
        
    def test_view_inheritance_from_higrideview(self):
        """Test that EntityVideoView correctly inherits from HiGridView."""
        view = EntityVideoView()
        
        # Should have HiGridView methods
        self.assertTrue(hasattr(view, 'get_main_template_name'))
        self.assertTrue(hasattr(view, 'get_main_template_context'))
        self.assertTrue(callable(view.get_main_template_name))
        self.assertTrue(callable(view.get_main_template_context))

    def test_view_class_exists_and_is_importable(self):
        """Test that the EntityVideoView class exists and can be imported."""
        # This is a basic smoke test to ensure the view is properly defined
        from hi.apps.console.views import EntityVideoView
        
        self.assertTrue(EntityVideoView)
        self.assertTrue(hasattr(EntityVideoView, 'get_main_template_name'))
        self.assertTrue(hasattr(EntityVideoView, 'get_main_template_context'))

    def test_video_entity_has_correct_attributes(self):
        """Test that test video entity has correct attributes for testing."""
        self.assertEqual(self.video_entity.name, 'Front Door Camera')
        self.assertTrue(self.video_entity.has_video_stream)
        self.assertEqual(self.video_entity.integration_id, 'test.camera.front')

    def test_non_video_entity_has_correct_attributes(self):
        """Test that test non-video entity has correct attributes for testing."""
        self.assertEqual(self.non_video_entity.name, 'Temperature Sensor')
        self.assertFalse(self.non_video_entity.has_video_stream)
        self.assertEqual(self.non_video_entity.integration_id, 'test.sensor.temp')


class TestEntityVideoSensorHistoryView(BaseTestCase):
    """Test EntityVideoSensorHistoryView for timeline preservation functionality."""

    def setUp(self):
        super().setUp()
        
        # Create test entity with video stream capability
        self.video_entity = Entity.objects.create(
            integration_id='test.camera.security',
            integration_name='test_integration',
            name='Security Camera',
            entity_type_str='camera',
            has_video_stream=True
        )
        
        # Create entity state for the video entity
        self.entity_state = EntityState.objects.create(
            entity=self.video_entity,
            entity_state_type_str='motion',
            name='Motion Detection'
        )
        
        # Create sensor with video capability
        self.video_sensor = Sensor.objects.create(
            integration_id='test.sensor.motion',
            integration_name='test_integration',
            name='Motion Sensor',
            entity_state=self.entity_state,
            sensor_type_str='binary',
            provides_event_video_clip=True
        )
        
        # Create sensor history records for testing
        base_time = timezone.now()
        self.sensor_history_records = []
        for i in range(5):
            record = SensorHistory.objects.create(
                sensor=self.video_sensor,
                value='active' if i % 2 == 0 else 'idle',
                response_datetime=base_time - timezone.timedelta(hours=i),
                has_event_video_clip=True,
                correlation_role_str=str(CorrelationRole.END),
                correlation_id='test',
                details='{"test": "data"}'
            )
            self.sensor_history_records.append(record)

    def test_view_requires_sensor_with_video_capability(self):
        """Test that view raises BadRequest for sensor without video stream capability."""
        # Create a sensor that doesn't provide video streams
        non_video_sensor = Sensor.objects.create(
            integration_id='test.sensor.temp',
            integration_name='test_integration',
            name='Temperature Sensor',
            entity_state=self.entity_state,
            sensor_type_str='sensor',
            provides_event_video_clip=False
        )
        
        view = EntityVideoSensorHistoryView()
        request = Mock()
        request.view_parameters = Mock()
        request.view_parameters.to_session = Mock()
        
        with self.assertRaises(BadRequest) as context:
            view.get_main_template_context(
                request,
                entity_id=self.video_entity.id,
                sensor_id=non_video_sensor.id
            )
        self.assertEqual(str(context.exception), 'Sensor does not provide video stream capability.')

    def test_view_returns_correct_context_structure_with_real_data(self):
        """Test that view returns expected context structure with real sensor history data."""
        # Clear any existing sensor history from setUp
        SensorHistory.objects.filter(sensor=self.video_sensor).delete()
        
        # Create real sensor history records for testing
        base_time = timezone.now()
        test_records = []
        for i in range(3):
            record = SensorHistory.objects.create(
                sensor=self.video_sensor,
                value=f'motion_detected_{i}',
                response_datetime=base_time - timezone.timedelta(hours=i),
                has_event_video_clip=True,
                correlation_role_str=str(CorrelationRole.END),
                correlation_id='test',
                details=f'{{"event": "test_{i}", "confidence": 0.9}}'
            )
            test_records.append(record)
        
        view = EntityVideoSensorHistoryView()
        request = Mock()
        request.view_parameters = Mock()
        request.view_parameters.to_session = Mock()
        
        context = view.get_main_template_context(
            request,
            entity_id=self.video_entity.id,
            sensor_id=self.video_sensor.id
        )
        
        # Verify context structure with real data
        self.assertEqual(context['entity'], self.video_entity)
        self.assertEqual(context['sensor'], self.video_sensor)
        
        # Test actual EntitySensorHistoryData content
        sensor_history_data = context['sensor_history_data']
        self.assertIsInstance(sensor_history_data, EntitySensorHistoryData)
        self.assertEqual(len(sensor_history_data.sensor_responses), 3)
        
        # Verify sensor responses contain real data
        first_response = sensor_history_data.sensor_responses[0]
        self.assertTrue(hasattr(first_response, 'sensor_history_id'))
        self.assertIn('motion_detected', first_response.value)
        
        # Verify timeline groups are created
        self.assertIsInstance(sensor_history_data.timeline_groups, list)
        
        # Verify pagination metadata is present
        self.assertIsInstance(sensor_history_data.pagination_metadata, dict)
        self.assertIn('has_older_records', sensor_history_data.pagination_metadata)
        self.assertIn('has_newer_records', sensor_history_data.pagination_metadata)
        
        # Verify view parameters were set
        request.view_parameters.to_session.assert_called_once_with(request)

    def test_view_handles_earlier_pagination_with_real_data(self):
        """Test that view handles 'earlier' pagination with actual sensor history data."""
        # Clear any existing sensor history
        SensorHistory.objects.filter(sensor=self.video_sensor).delete()
        
        # Create real sensor history records across a time range
        base_time = timezone.now()
        older_records = []
        newer_records = []
        
        # Create 10 older records (more than 2 hours ago)
        for i in range(10):
            record = SensorHistory.objects.create(
                sensor=self.video_sensor,
                value=f'older_motion_{i}',
                response_datetime=base_time - timezone.timedelta(hours=3 + i),
                has_event_video_clip=True,
                correlation_role_str=str(CorrelationRole.END),
                correlation_id='test',
                details=f'{{"event": "older_{i}", "confidence": 0.8}}'
            )
            older_records.append(record)
        
        # Create 5 newer records (within last 2 hours)
        for i in range(5):
            record = SensorHistory.objects.create(
                sensor=self.video_sensor,
                value=f'newer_motion_{i}',
                response_datetime=base_time - timezone.timedelta(minutes=30 * i),
                has_event_video_clip=True,
                correlation_role_str=str(CorrelationRole.END),
                correlation_id='test',
                details=f'{{"event": "newer_{i}", "confidence": 0.9}}'
            )
            newer_records.append(record)
        
        # Test pagination to earlier records using timestamp from 2 hours ago
        pivot_time = base_time - timezone.timedelta(hours=2)
        pivot_timestamp = str(int(pivot_time.timestamp()))
        
        view = EntityVideoSensorHistoryEarlierView()
        request = Mock()
        request.view_parameters = Mock()
        request.view_parameters.to_session = Mock()
        
        context = view.get_main_template_context(
            request,
            entity_id=self.video_entity.id,
            sensor_id=self.video_sensor.id,
            timestamp=pivot_timestamp
        )
        
        # Test actual pagination behavior
        sensor_history_data = context['sensor_history_data']
        self.assertIsInstance(sensor_history_data, EntitySensorHistoryData)
        
        # Should return earlier records (from older_records)
        self.assertGreater(len(sensor_history_data.sensor_responses), 0)
        
        # All returned records should be older than pivot time
        for response in sensor_history_data.sensor_responses:
            self.assertLess(response.timestamp, pivot_time)
        
        # Verify pagination metadata indicates more records available
        pagination_meta = sensor_history_data.pagination_metadata
        self.assertIn('has_older_records', pagination_meta)
        self.assertIn('has_newer_records', pagination_meta)
        self.assertTrue(pagination_meta['has_newer_records'])  # Should have newer records available

    def test_view_handles_later_pagination_with_real_data(self):
        """Test that view handles 'later' pagination with actual sensor history data."""
        # Clear any existing sensor history
        SensorHistory.objects.filter(sensor=self.video_sensor).delete()
        
        # Create real sensor history records across a time range
        base_time = timezone.now()
        older_records = []
        newer_records = []
        
        # Create 8 older records (more than 4 hours ago)
        for i in range(8):
            record = SensorHistory.objects.create(
                sensor=self.video_sensor,
                value=f'older_motion_{i}',
                response_datetime=base_time - timezone.timedelta(hours=5 + i),
                has_event_video_clip=True,
                correlation_role_str=str(CorrelationRole.END),
                correlation_id='test',
                details=f'{{"event": "older_{i}", "confidence": 0.7}}'
            )
            older_records.append(record)
        
        # Create 6 newer records (within last 3 hours) with more spacing
        for i in range(6):
            record = SensorHistory.objects.create(
                sensor=self.video_sensor,
                value=f'newer_motion_{i}',
                response_datetime=base_time - timezone.timedelta(hours=2.5) + timezone.timedelta(minutes=15 * i),
                has_event_video_clip=True,
                correlation_role_str=str(CorrelationRole.END),
                correlation_id='test',
                details=f'{{"event": "newer_{i}", "confidence": 0.95}}'
            )
            newer_records.append(record)
        
        # Test pagination to later records using timestamp from 4 hours ago
        pivot_time = base_time - timezone.timedelta(hours=4)
        pivot_timestamp = str(int(pivot_time.timestamp()))
        
        view = EntityVideoSensorHistoryLaterView()
        request = Mock()
        request.view_parameters = Mock()
        request.view_parameters.to_session = Mock()
        
        context = view.get_main_template_context(
            request,
            entity_id=self.video_entity.id,
            sensor_id=self.video_sensor.id,
            timestamp=pivot_timestamp
        )
        
        # Test actual pagination behavior
        sensor_history_data = context['sensor_history_data']
        self.assertIsInstance(sensor_history_data, EntitySensorHistoryData)
        
        # Should return later records (from newer_records)
        self.assertGreater(len(sensor_history_data.sensor_responses), 0)
        
        # All returned records should be newer than pivot time
        for response in sensor_history_data.sensor_responses:
            self.assertGreater(response.timestamp, pivot_time)
        
        # Verify pagination metadata indicates more records available
        pagination_meta = sensor_history_data.pagination_metadata
        self.assertIn('has_older_records', pagination_meta)
        self.assertIn('has_newer_records', pagination_meta)
        self.assertTrue(pagination_meta['has_older_records'])  # Should have older records available
        
        # Test that responses contain expected newer data
        response_values = [r.value for r in sensor_history_data.sensor_responses]
        self.assertTrue(any('newer_motion' in value for value in response_values))

    def test_view_handles_window_context_parameters_with_real_data(self):
        """Test that view handles window context parameters with actual sensor history data."""
        # Clear any existing sensor history
        SensorHistory.objects.filter(sensor=self.video_sensor).delete()
        
        # Create real sensor history records within specific time windows
        base_time = timezone.now()
        
        # Records outside the window (should not appear in results)
        SensorHistory.objects.create(
            sensor=self.video_sensor,
            value='outside_before_window',
            response_datetime=base_time - timezone.timedelta(hours=4),
            has_event_video_clip=True
        )
        
        SensorHistory.objects.create(
            sensor=self.video_sensor,
            value='outside_after_window',
            response_datetime=base_time,
            has_event_video_clip=True
        )
        
        # Records inside the window (should appear in results)
        window_records = []
        for i in range(3):
            record = SensorHistory.objects.create(
                sensor=self.video_sensor,
                value=f'inside_window_{i}',
                response_datetime=base_time - timezone.timedelta(hours=2) + timezone.timedelta(minutes=20 * i),
                has_event_video_clip=True,
                correlation_role_str=str(CorrelationRole.END),
                correlation_id='test',
                details=f'{{"window_test": "record_{i}"}}'
            )
            window_records.append(record)
        
        # Define window boundaries (2.5 hours ago to 1.5 hours ago)
        window_start_time = base_time - timezone.timedelta(hours=2.5)
        window_end_time = base_time - timezone.timedelta(hours=1.5)
        window_start_timestamp = str(int(window_start_time.timestamp()))
        window_end_timestamp = str(int(window_end_time.timestamp()))
        
        # Use the middle record as the target
        target_record = window_records[1]
        
        view = EntityVideoSensorHistoryView()
        request = Mock()
        request.view_parameters = Mock()
        request.view_parameters.to_session = Mock()
        
        context = view.get_main_template_context(
            request,
            entity_id=self.video_entity.id,
            sensor_id=self.video_sensor.id,
            sensor_history_id=target_record.id,
            window_start=window_start_timestamp,
            window_end=window_end_timestamp
        )
        
        # Test actual window preservation behavior
        sensor_history_data = context['sensor_history_data']
        self.assertIsInstance(sensor_history_data, EntitySensorHistoryData)
        
        # Should only return records within the window
        response_values = [r.value for r in sensor_history_data.sensor_responses]
        
        # Verify only window records are included
        self.assertTrue(any('inside_window' in value for value in response_values))
        self.assertNotIn('outside_before_window', response_values)
        self.assertNotIn('outside_after_window', response_values)
        
        # Verify window timestamps are preserved
        self.assertIsNotNone(sensor_history_data.window_start_timestamp)
        self.assertIsNotNone(sensor_history_data.window_end_timestamp)
        
        # Verify current sensor response corresponds to target record
        if sensor_history_data.current_sensor_response:
            self.assertEqual(sensor_history_data.current_sensor_response.sensor_history_id, target_record.id)

    def test_view_integration_with_url_routing_basic(self):
        """Test basic URL routing integration."""
        url = reverse('console_entity_video_sensor_history', kwargs={
            'entity_id': self.video_entity.id,
            'sensor_id': self.video_sensor.id
        })
        
        self.assertIn('/console/entity/video-sensor-history/', url)
        self.assertIn(str(self.video_entity.id), url)
        self.assertIn(str(self.video_sensor.id), url)

    def test_view_integration_with_url_routing_with_history_id(self):
        """Test URL routing integration with sensor history ID."""
        url = reverse('console_entity_video_sensor_history_detail', kwargs={
            'entity_id': self.video_entity.id,
            'sensor_id': self.video_sensor.id,
            'sensor_history_id': 123
        })
        
        self.assertIn('/console/entity/video-sensor-history/', url)
        self.assertIn(str(self.video_entity.id), url)
        self.assertIn(str(self.video_sensor.id), url)
        self.assertIn('123', url)

    def test_view_integration_with_url_routing_with_window_context(self):
        """Test URL routing integration with window context parameters."""
        url = reverse('console_entity_video_sensor_history_detail_with_context', kwargs={
            'entity_id': self.video_entity.id,
            'sensor_id': self.video_sensor.id,
            'sensor_history_id': 123,
            'window_start': '1640995200',  # Example timestamp
            'window_end': '1641081600'
        })
        
        self.assertIn('/console/entity/video-sensor-history/', url)
        self.assertIn(str(self.video_entity.id), url)
        self.assertIn(str(self.video_sensor.id), url)
        self.assertIn('123', url)
        self.assertIn('1640995200', url)
        self.assertIn('1641081600', url)

    def test_view_handles_malformed_sensor_data_gracefully(self):
        """Test error boundary: malformed sensor data with invalid details JSON."""
        # Create sensor history with malformed JSON details
        SensorHistory.objects.create(
            sensor=self.video_sensor,
            value='active',
            response_datetime=timezone.now(),
            has_event_video_clip=True,
            correlation_role_str=str(CorrelationRole.END),
            correlation_id='test',
            details='invalid-json-format{not valid}'
        )
        
        view = EntityVideoSensorHistoryView()
        request = Mock()
        request.view_parameters = Mock()
        request.view_parameters.to_session = Mock()
        
        # Current behavior: malformed JSON causes JSONDecodeError
        # This test documents the current behavior and identifies improvement opportunity
        with self.assertRaises(Exception) as context_manager:
            view.get_main_template_context(
                request,
                entity_id=self.video_entity.id,
                sensor_id=self.video_sensor.id
            )
        
        # Verify it's a JSON decode error as expected
        exception = context_manager.exception
        self.assertTrue(
            'JSON' in str(type(exception)) or 'json' in str(exception).lower(),
            f"Expected JSON-related error, got: {type(exception)} - {exception}"
        )

    def test_view_handles_timezone_conversion_edge_cases(self):
        """Test error boundary: timezone conversion with various timestamp formats."""
        view = EntityVideoSensorHistoryEarlierView()
        request = Mock()
        request.view_parameters = Mock() 
        request.view_parameters.to_session = Mock()
        
        # Test edge case timestamps
        edge_case_timestamps = [
            '0',  # Unix epoch
            '2147483647',  # 32-bit max timestamp
            str(int(timezone.now().timestamp())),  # Current time
        ]
        
        for timestamp in edge_case_timestamps:
            with self.subTest(timestamp=timestamp):
                # Should handle various timestamp formats without errors
                context = view.get_main_template_context(
                    request,
                    entity_id=self.video_entity.id,
                    sensor_id=self.video_sensor.id,
                    timestamp=timestamp
                )
                
                # Should return valid context structure
                self.assertIsInstance(context['sensor_history_data'], EntitySensorHistoryData)
                self.assertIsInstance(context['sensor_history_data'].pagination_metadata, dict)

    def test_view_handles_empty_result_sets_gracefully(self):
        """Test error boundary: empty sensor history with no video records."""
        # Clear all sensor history
        SensorHistory.objects.filter(sensor=self.video_sensor).delete()
        
        view = EntityVideoSensorHistoryView()
        request = Mock()
        request.view_parameters = Mock()
        request.view_parameters.to_session = Mock()
        
        context = view.get_main_template_context(
            request,
            entity_id=self.video_entity.id,
            sensor_id=self.video_sensor.id
        )
        
        # Should handle empty results gracefully
        sensor_history_data = context['sensor_history_data']
        self.assertIsInstance(sensor_history_data, EntitySensorHistoryData)
        self.assertEqual(len(sensor_history_data.sensor_responses), 0)
        self.assertEqual(len(sensor_history_data.timeline_groups), 0)
        self.assertIsNone(sensor_history_data.current_sensor_response)
        
        # Pagination should reflect no data available
        pagination = sensor_history_data.pagination_metadata
        self.assertFalse(pagination.get('has_older_records', True))
        self.assertFalse(pagination.get('has_newer_records', True))

    def test_view_handles_large_dataset_pagination_boundaries(self):
        """Test performance boundary: pagination with large number of records."""
        # Clear existing data and create large dataset
        SensorHistory.objects.filter(sensor=self.video_sensor).delete()
        
        # Create 100+ sensor records to test pagination boundaries
        base_time = timezone.now()
        large_dataset = []
        for i in range(150):
            record = SensorHistory.objects.create(
                sensor=self.video_sensor,
                value=f'large_dataset_record_{i}',
                response_datetime=base_time - timezone.timedelta(minutes=i * 10),
                has_event_video_clip=True,
                correlation_role_str=str(CorrelationRole.END),
                correlation_id='test',
                details=f'{{"large_test": true, "index": {i}}}'
            )
            large_dataset.append(record)
        
        view = EntityVideoSensorHistoryView()
        request = Mock()
        request.view_parameters = Mock()
        request.view_parameters.to_session = Mock()
        
        # Test default pagination handles large dataset
        context = view.get_main_template_context(
            request,
            entity_id=self.video_entity.id,
            sensor_id=self.video_sensor.id
        )
        
        sensor_history_data = context['sensor_history_data']
        
        # Should limit results to reasonable window size (typically 50)
        self.assertLessEqual(len(sensor_history_data.sensor_responses), 50)
        self.assertGreater(len(sensor_history_data.sensor_responses), 0)
        
        # Should indicate more records available
        pagination = sensor_history_data.pagination_metadata
        self.assertTrue(pagination.get('has_older_records', False))
        
        # Timeline groups should be created efficiently
        self.assertIsInstance(sensor_history_data.timeline_groups, list)
        
    def test_view_handles_timeline_grouping_edge_cases(self):
        """Test performance boundary: timeline grouping with edge case date patterns."""
        # Clear existing data
        SensorHistory.objects.filter(sensor=self.video_sensor).delete()
        
        base_time = timezone.now()
        
        # Create edge case scenarios: 
        # 1. Many events at exact same timestamp
        same_timestamp = base_time - timezone.timedelta(hours=1)
        for i in range(5):
            SensorHistory.objects.create(
                sensor=self.video_sensor,
                value=f'same_time_{i}',
                response_datetime=same_timestamp,
                has_event_video_clip=True,
                correlation_role_str=str(CorrelationRole.END),
                correlation_id='test',
                details=f'{{"same_timestamp_test": {i}}}'
            )
        
        # 2. Events spanning midnight boundary
        midnight_boundary = base_time.replace(hour=0, minute=1, second=0, microsecond=0)
        SensorHistory.objects.create(
            sensor=self.video_sensor,
            value='after_midnight',
            response_datetime=midnight_boundary,
            has_event_video_clip=True
        )
        
        before_midnight = midnight_boundary - timezone.timedelta(minutes=2)
        SensorHistory.objects.create(
            sensor=self.video_sensor,
            value='before_midnight',
            response_datetime=before_midnight,
            has_event_video_clip=True
        )
        
        view = EntityVideoSensorHistoryView()
        request = Mock()
        request.view_parameters = Mock()
        request.view_parameters.to_session = Mock()
        
        context = view.get_main_template_context(
            request,
            entity_id=self.video_entity.id,
            sensor_id=self.video_sensor.id
        )
        
        # Should handle edge cases without errors
        sensor_history_data = context['sensor_history_data']
        self.assertIsInstance(sensor_history_data.timeline_groups, list)
        self.assertGreater(len(sensor_history_data.sensor_responses), 0)
        
        # Timeline groups should handle midnight boundary correctly
        for group in sensor_history_data.timeline_groups:
            self.assertIn('label', group)
            self.assertIn('items', group)
            self.assertIsInstance(group['items'], list)


class VideoPaneTestCase( AsyncViewTestCase ):

    TAB_PATTERN = re.compile(
        r'<(?:a href="(?P<href>[^"]*)"|span)\s+class="video-nav-tab ?(?P<state>[^"]*)"'
        r'.*?</svg>\s*(?P<label>[^<]*?)\s*</(?:a|span)>',
        re.DOTALL,
    )

    def _get_alert_banner( self, url : str ) -> str:
        match = re.search( r'<div class="video-alert-banner">(.*?)</div>',
                           self._get_main_html( url ), re.DOTALL )
        self.assertIsNotNone( match )
        return match.group( 1 )

    def _get_main_html( self, url : str ) -> str:
        response = self.async_get( url )
        self.assertSuccessResponse( response )
        return response.json()['insert'][DIVID['MAIN']]

    def _get_tabs( self, url : str ) -> Dict[ str, Tuple[ str, Optional[ str ] ] ]:
        """ Tab label -> ( state class, link URL ) """
        return { match['label']: ( match['state'], match['href'] )
                 for match in self.TAB_PATTERN.finditer( self._get_main_html( url )) }

    def _live_url( self, entity : Entity ) -> str:
        return reverse( 'console_entity_video', kwargs = { 'entity_id': entity.id } )

    def _create_video_sensor( self, entity : Entity ) -> Sensor:
        entity_state = EntityState.objects.create(
            entity = entity,
            entity_state_type_str = 'movement',
            name = 'Motion',
        )
        return Sensor.objects.create(
            name = 'Motion',
            entity_state = entity_state,
            sensor_type_str = 'default',
            provides_event_video_clip = True,
        )

    def _event_history_url( self, entity : Entity, sensor : Sensor ) -> str:
        return reverse( 'console_entity_video_sensor_history',
                        kwargs = { 'entity_id': entity.id, 'sensor_id': sensor.id } )


class TestVideoInterfaceHeader( VideoPaneTestCase ):
    """ The Live and Event History tabs shared by the video panes. """

    def setUp( self ):
        super().setUp()
        self.entity = self._create_camera( has_video_stream = True )

    def _create_camera( self, **kwargs ) -> Entity:
        return Entity.objects.create(
            name = 'Porch',
            entity_type_str = 'camera',
            **kwargs,
        )

    def test_live_view_links_to_event_history( self ):
        sensor = self._create_video_sensor( self.entity )

        self.assertEqual( self._get_tabs( self._live_url( self.entity )), {
            'Live': ( 'active', None ),
            'Event History': ( '', self._event_history_url( self.entity, sensor )),
        })

    def test_live_view_has_alert_banner_naming_the_camera( self ):
        self.assertIn( self.entity.name, self._get_alert_banner( self._live_url( self.entity )))

    def test_live_view_without_timeline_disables_event_history( self ):
        self.assertEqual( self._get_tabs( self._live_url( self.entity )), {
            'Live': ( 'active', None ),
            'Event History': ( 'disabled', None ),
        })

    def test_snapshot_view_uses_the_same_live_label( self ):
        entity = self._create_camera( has_video_snapshot = True )

        self.assertEqual( self._get_tabs( self._live_url( entity ))['Live'], ( 'active', None ))

    def test_event_history_links_to_live_view( self ):
        sensor = self._create_video_sensor( self.entity )

        self.assertEqual( self._get_tabs( self._event_history_url( self.entity, sensor )), {
            'Live': ( '', self._live_url( self.entity )),
            'Event History': ( 'active', None ),
        })

    def test_live_tab_is_disabled_without_live_view( self ):
        entity = self._create_camera()
        sensor = self._create_video_sensor( entity )

        self.assertEqual( self._get_tabs( self._live_url( entity )), {
            'Live': ( 'disabled', None ),
            'Event History': ( '', self._event_history_url( entity, sensor )),
        })

    def test_event_history_without_live_view_disables_live( self ):
        entity = self._create_camera()
        sensor = self._create_video_sensor( entity )

        self.assertEqual( self._get_tabs( self._event_history_url( entity, sensor )), {
            'Live': ( 'disabled', None ),
            'Event History': ( 'active', None ),
        })


class CameraListTestCase( VideoPaneTestCase ):

    def setUp( self ):
        super().setUp()
        # The singleton's cache outlives a test. Its invalidation listener
        # runs on commit, which a TestCase transaction never reaches.
        ConsoleManager()._invalidate_camera_control_cache()
        self.addCleanup( ConsoleManager()._invalidate_camera_control_cache )

        self.connector = Mock()
        self.connector.get_entity_video_snapshot.return_value = VideoSnapshot(
            source_url = 'http://test/live.jpg',
        )
        patcher = patch( 'hi.apps.console.templatetags.video_tags.IntegrationManager' )
        gateway = patcher.start().return_value.get_integration_gateway.return_value
        gateway.get_connector.return_value = self.connector
        self.addCleanup( patcher.stop )

        # Created out of display order.
        self.porch, self.attic, self.garage = [
            self._create_camera( name ) for name in [ 'Porch Camera', 'Attic Camera', 'Garage Camera' ]
        ]

    def _create_camera( self, name : str, **kwargs ) -> Entity:
        return Entity.objects.create(
            name = name,
            entity_type_str = 'camera',
            has_video_snapshot = True,
            **kwargs,
        )

    def _multi_url( self, entity_ids : List[ int ] ) -> str:
        return reverse( 'console_entity_video_multi', kwargs = { 'entity_ids': entity_ids } )

    def _save_set( self, *entities : Entity ):
        session = self.client.session
        session['multi_stream_entity_ids'] = [ entity.id for entity in entities ]
        session.save()

    def _assert_saved_set( self, *entities : Entity ):
        self.assertEqual( self.client.session.get( 'multi_stream_entity_ids', [] ),
                          [ entity.id for entity in entities ] )


class TestEntityVideoMultiView( CameraListTestCase ):

    TILE_PATTERN = re.compile( r'<a href="([^"]*)"\s+class="hi-multi-stream-tile' )

    def _assert_tiles( self, entity_ids : List[ int ], expected : List[ Entity ] ):
        html = self._get_main_html( self._multi_url( entity_ids ))
        self.assertEqual( self.TILE_PATTERN.findall( html ),
                          [ self._live_url( entity ) for entity in expected ] )

    def test_tiles_follow_display_order_and_link_to_live_view( self ):
        self._assert_tiles( [ self.porch.id, self.garage.id, self.attic.id ],
                            [ self.attic, self.garage, self.porch ] )

    def test_only_requested_cameras_are_shown_once( self ):
        self._assert_tiles( [ self.porch.id, self.attic.id, self.porch.id ],
                            [ self.attic, self.porch ] )

    def test_ids_that_are_not_current_cameras_are_ignored( self ):
        disabled = self._create_camera( 'Barn', is_disabled = True )
        lamp = Entity.objects.create( name = 'Lamp', entity_type_str = 'light' )

        self._assert_tiles( [ disabled.id, lamp.id, 999999, self.attic.id, self.porch.id ],
                            [ self.attic, self.porch ] )

    def test_excess_cameras_are_dropped_in_display_order( self ):
        cameras = [ self._create_camera( f'Yard {idx}' )
                    for idx in range( ConsoleConstants.MULTI_STREAM_MAX_ENTITIES ) ]
        all_in_order = [ self.attic, self.garage, self.porch ] + cameras

        self._assert_tiles( [ entity.id for entity in reversed( all_in_order ) ],
                            all_in_order[ : ConsoleConstants.MULTI_STREAM_MAX_ENTITIES ] )

    def test_no_current_cameras_is_not_found( self ):
        response = self.async_get( self._multi_url( [ 999999 ] ))
        self.assertEqual( response.status_code, 404 )

    def test_malformed_url_is_not_found( self ):
        base_url = self._multi_url( [ self.attic.id ] )
        for suffix in [ ',', ',x', ',,2' ]:
            with self.subTest( suffix = suffix ):
                self.assertEqual( self.async_get( base_url + suffix ).status_code, 404 )

    def test_reduced_quality_is_requested( self ):
        self._get_main_html( self._multi_url( [ self.attic.id, self.porch.id ] ))

        self.assertEqual(
            [ call.kwargs['video_quality']
              for call in self.connector.get_entity_video_snapshot.call_args_list ],
            [ VideoQuality.REDUCED, VideoQuality.REDUCED ],
        )

    def test_alert_banner_names_the_cameras_in_tile_order( self ):
        url = self._multi_url( [ self.porch.id, self.attic.id ] )

        self.assertIn( 'Attic, Porch', self._get_alert_banner( url ))

    def test_header_disables_event_history( self ):
        url = self._multi_url( [ self.attic.id, self.porch.id ] )

        self.assertIn( 'Live Streams', self._get_main_html( url ))
        self.assertEqual( self._get_tabs( url ), {
            'Live': ( 'active', None ),
            'Event History': ( 'disabled', None ),
        })

    def test_camera_buttons_open_live_view_after_leaving_event_history( self ):
        self.setSessionViewType( ViewType.SENSOR_VIDEO_BROWSE )
        self._get_main_html( self._multi_url( [ self.attic.id, self.porch.id ] ))

        response = self.async_get(
            reverse( 'console_entity_video_dispatch', kwargs = { 'entity_id': self.attic.id } ))

        self.assertTemplateRendered( response, 'console/panes/entity_video_pane.html' )

    def test_native_streams_are_requested_at_reduced_quality( self ):
        self.connector.get_entity_video_stream.return_value = VideoStream(
            stream_type = VideoStreamType.MJPEG,
            source_url = 'http://test/stream',
        )
        yard = self._create_camera( 'Yard', has_video_stream = True )

        self._get_main_html( self._multi_url( [ yard.id ] ))

        self.connector.get_entity_video_stream.assert_called_once_with(
            yard, video_quality = VideoQuality.REDUCED )

    def test_one_remaining_camera_is_shown_without_redirecting( self ):
        self._assert_tiles( [ 999999, self.attic.id ], [ self.attic ] )

    def test_full_page_load_shows_the_tiles( self ):
        response = self.client.get( self._multi_url( [ self.attic.id, self.porch.id ] ))

        self.assertSuccessResponse( response )
        self.assertTemplateRendered( response, 'pages/hi_grid.html' )
        self.assertEqual( self.TILE_PATTERN.findall( response.content.decode() ),
                          [ self._live_url( self.attic ), self._live_url( self.porch ) ] )

    def test_viewing_does_not_change_the_saved_set( self ):
        self._save_set( self.garage, self.porch )

        self._get_main_html( self._multi_url( [ self.attic.id, self.porch.id ] ))

        self._assert_saved_set( self.garage, self.porch )


class TestEntityVideoMultiPickerView( CameraListTestCase ):

    def _picker_url( self, *shown : Entity ) -> str:
        return reverse( 'console_entity_video_multi_picker',
                        kwargs = { 'shown_entity_ids': [ entity.id for entity in shown ] } )

    def _apply( self, *entities : Entity ):
        return self.async_post( self._picker_url( self.attic ),
                                { 'entity_id': [ entity.id for entity in entities ] } )

    def _assert_checked( self, shown : List[ Entity ], expected : List[ Entity ] ):
        response = self.async_get( self._picker_url( *shown ))
        self.assertSuccessResponse( response )
        checked_ids = re.findall( r'value="(\d+)"\s+checked', response.json()['modal'] )
        self.assertEqual( checked_ids, [ str( entity.id ) for entity in expected ] )

    def test_lists_side_panel_cameras_in_order( self ):
        response = self.async_get( self._picker_url( self.attic ))

        self.assertEqual( re.findall( r'<span>([^<]*)</span>', response.json()['modal'] ),
                          [ 'Attic', 'Garage', 'Porch' ] )

    def test_script_receives_the_selection_limit( self ):
        response = self.async_get( self._picker_url( self.attic ))

        self.assertIn(
            f'{DIVID["VIDEO_GRID_PICKER_MAX_ATTR"]}="{ConsoleConstants.MULTI_STREAM_MAX_ENTITIES}"',
            response.json()['modal'] )

    def test_shown_cameras_are_checked( self ):
        self._assert_checked( shown = [ self.porch ], expected = [ self.porch ] )
        self._assert_checked( shown = [ self.porch, self.attic ],
                              expected = [ self.attic, self.porch ] )

    def test_saved_set_does_not_affect_what_is_checked( self ):
        self._apply( self.garage, self.attic )

        self._assert_checked( shown = [ self.porch ], expected = [ self.porch ] )

    def test_applying_several_opens_multi_stream_view( self ):
        response = self._apply( self.porch, self.attic )

        self.assertEqual( response.json(),
                          { 'location': self._multi_url( [ self.attic.id, self.porch.id ] ) } )
        self.assertEqual( self.client.session['multi_stream_entity_ids'],
                          [ self.attic.id, self.porch.id ] )

    def test_applying_one_opens_single_view_and_keeps_saved_set( self ):
        self._apply( self.garage, self.attic )

        response = self._apply( self.porch )

        self.assertEqual( response.json(), { 'location': self._live_url( self.porch ) } )
        self.assertEqual( self.client.session['multi_stream_entity_ids'],
                          [ self.attic.id, self.garage.id ] )

    def test_selection_limits_are_enforced( self ):
        cameras = [ self._create_camera( f'Yard {idx}' )
                    for idx in range( ConsoleConstants.MULTI_STREAM_MAX_ENTITIES + 1 ) ]

        self.assertEqual( self._apply().status_code, 400 )
        self.assertEqual( self._apply( *cameras ).status_code, 400 )
        self._assert_saved_set()

        self.assertSuccessResponse( self._apply( *cameras[ 1 : ] ))

    def test_malformed_selection_is_rejected( self ):
        response = self.async_post( self._picker_url( self.attic ), { 'entity_id': [ 'x' ] } )

        self.assertEqual( response.status_code, 400 )
        self._assert_saved_set()

    def test_opening_the_picker_does_not_change_the_saved_set( self ):
        self._save_set( self.garage, self.porch )

        self.assertSuccessResponse( self.async_get( self._picker_url( self.attic )))

        self._assert_saved_set( self.garage, self.porch )

    def test_every_video_pane_opens_the_picker_for_what_it_shows( self ):
        sensor = self._create_video_sensor( self.attic )

        for url, shown in [
                ( self._live_url( self.attic ), [ self.attic ] ),
                ( self._event_history_url( self.attic, sensor ), [ self.attic ] ),
                ( self._multi_url( [ self.attic.id, self.porch.id ] ), [ self.attic, self.porch ] ),
        ]:
            with self.subTest( url = url ):
                self.assertIn( f'href="{self._picker_url( *shown )}"', self._get_main_html( url ))


class TestEntityVideoGridView( CameraListTestCase ):

    def _assert_goes_to( self, expected : List[ Entity ] ):
        response = self.async_get( reverse( 'console_entity_video_grid' ))
        self.assertRedirects( response,
                              self._multi_url( [ entity.id for entity in expected ] ),
                              fetch_redirect_response = False )

    def test_goes_to_saved_set( self ):
        self._save_set( self.porch, self.attic )

        self._assert_goes_to( [ self.attic, self.porch ] )

    def test_goes_to_first_cameras_when_nothing_is_saved( self ):
        cameras = [ self._create_camera( f'Yard {idx}' )
                    for idx in range( ConsoleConstants.MULTI_STREAM_MAX_ENTITIES ) ]
        all_in_order = [ self.attic, self.garage, self.porch ] + cameras

        self._assert_goes_to( all_in_order[ : ConsoleConstants.MULTI_STREAM_MAX_ENTITIES ] )

    def test_removed_cameras_are_dropped_while_two_remain( self ):
        barn = self._create_camera( 'Barn', is_disabled = True )

        self._save_set( barn, self.porch, self.attic )
        self._assert_goes_to( [ self.attic, self.porch ] )

        self._save_set( barn, self.porch )
        self._assert_goes_to( [ self.attic, self.garage, self.porch ] )

    def test_no_cameras_is_not_found( self ):
        Entity.objects.all().delete()

        self.assertEqual( self.async_get( reverse( 'console_entity_video_grid' )).status_code, 404 )

    def test_button_needs_at_least_two_cameras( self ):
        grid_link = f'href="{reverse( "console_entity_video_grid" )}"'
        self.garage.delete()
        ConsoleManager()._invalidate_camera_control_cache()
        self.assertContains( self.client.get( self._live_url( self.attic )), grid_link )

        self.porch.delete()
        ConsoleManager()._invalidate_camera_control_cache()
        self.assertNotContains( self.client.get( self._live_url( self.attic )), grid_link )
