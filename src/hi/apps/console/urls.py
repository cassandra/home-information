from django.urls import path, register_converter

from . import views
from .url_converters import EntityIdListConverter

register_converter( EntityIdListConverter, 'entity_id_list' )


urlpatterns = [

    path( 'entity/video-dispatch/<int:entity_id>',
          views.EntityVideoDispatchView.as_view(),
          name='console_entity_video_dispatch'),

    path( 'entity/video/<int:entity_id>',
          views.EntityVideoView.as_view(),
          name='console_entity_video'),

    path( 'entity/video-multi/<entity_id_list:entity_ids>',
          views.EntityVideoMultiView.as_view(),
          name='console_entity_video_multi'),

    path( 'entity/video-grid',
          views.EntityVideoGridView.as_view(),
          name='console_entity_video_grid'),

    path( 'entity/video-multi/picker/<entity_id_list:shown_entity_ids>',
          views.EntityVideoMultiPickerView.as_view(),
          name='console_entity_video_multi_picker'),

    path( 'entity/video-history/<int:entity_id>',
          views.EntityVideoHistoryView.as_view(),
          name='console_entity_sensor_video_history_default'),

    path( 'entity/video-sensor-history/<int:entity_id>/<int:sensor_id>/', 
          views.EntityVideoSensorHistoryView.as_view(), 
          name='console_entity_video_sensor_history'),

    path(
        'entity/video-sensor-history/<int:entity_id>/<int:sensor_id>/<int:sensor_history_id>/',
        views.EntityVideoSensorHistoryView.as_view(),
        name='console_entity_video_sensor_history_detail'),

    path(
        'entity/video-sensor-history/<int:entity_id>/<int:sensor_id>/<int:sensor_history_id>/<int:window_start>/<int:window_end>/',
        views.EntityVideoSensorHistoryView.as_view(),
        name='console_entity_video_sensor_history_detail_with_context'),

    path('entity/video-sensor-history/<int:entity_id>/<int:sensor_id>/earlier/<int:timestamp>/',
         views.EntityVideoSensorHistoryEarlierView.as_view(),
         name='console_entity_video_sensor_history_earlier'),

    path('entity/video-sensor-history/<int:entity_id>/<int:sensor_id>/later/<int:timestamp>/',
         views.EntityVideoSensorHistoryLaterView.as_view(),
         name='console_entity_video_sensor_history_later'),

    path( 'device',
          views.DeviceCapabilitiesView.as_view(),
          name='console_device_capabilities'),

    path( 'device/unavailable',
          views.DeviceCapabilityUnavailableView.as_view(),
          name='console_device_capability_unavailable'),

    path( 'lock', 
          views.ConsoleLockView.as_view(), 
          name='console_lock'),

    path( 'set-lock-pin', 
          views.SetLockPinView.as_view(), 
          name='console_set_lock_pin'),

    path( 'unlock', 
          views.ConsoleUnlockView.as_view(), 
          name='console_unlock'),
]
