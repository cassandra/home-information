from django.urls import path

from . import views


urlpatterns = [

    path( '',
          views.ConsoleDevtoolsHomeView.as_view(),
          name='console_devtools' ),

    path( 'virtual-clock/set',
          views.VirtualClockSetView.as_view(),
          name='console_devtools_virtual_clock_set' ),

    path( 'virtual-clock/step',
          views.VirtualClockStepView.as_view(),
          name='console_devtools_virtual_clock_step' ),

    path( 'virtual-clock/waypoint',
          views.VirtualClockWaypointView.as_view(),
          name='console_devtools_virtual_clock_waypoint' ),

    path( 'virtual-clock/reset',
          views.VirtualClockResetView.as_view(),
          name='console_devtools_virtual_clock_reset' ),
]
