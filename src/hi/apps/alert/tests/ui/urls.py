from django.urls import path
from django.urls import re_path

from . import views


urlpatterns = [

    path( '',
          views.TestUiAlertHomeView.as_view(), 
          name='alert_tests_ui'),

    re_path( r'^details/(?P<alert_type>\w+)$',
             views.TestUiAlertDetailsView.as_view(), 
             name='alert_tests_ui_alert_details'),

    re_path( r'^banner/(?P<scenario>\w+)$',
             views.TestUiAlertBannerView.as_view(), 
             name='alert_tests_ui_alert_banner'),
]
