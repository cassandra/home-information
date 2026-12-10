from django.urls import path
from django.urls import include

from . import views

urlpatterns = [

    path( '',
          views.HomeView.as_view(),
          name = 'hass_home' ),

    path( 'registry/set/',
          views.SetRegistryAvailableView.as_view(),
          name = 'hass_registry_set' ),

    path( 'api/', include('hi.simulator.services.hass.api.urls' )),
]
