import logging

from django.apps import apps
from django.urls import path
from django.urls import include, re_path

from hi.apps.common.module_utils import import_module_safe

from . import views

logger = logging.getLogger(__name__)


def get_tests_devtools_urls():
    urlpatterns = []
    for app_config in apps.get_app_configs():
        module_name = f'{app_config.name}.tests.devtools.urls'
        try:
            # Only a missing devtools module is skipped quietly. Other import
            # problems (e.g., an uninstalled development requirement) are
            # logged, and just that app's devtools are left out.
            module = import_module_safe( module_name = module_name )
        except Exception:
            logger.exception( f'Problem loading devtools URLs: {module_name}' )
            module = None
        if module:
            short_name = app_config.name.split('.')[-1]
            urlpatterns.append( re_path( f'{short_name}/', include(module) ))
        continue
    return urlpatterns


urlpatterns = [
    path( '',
          views.DevtoolsHomeView.as_view(), 
          name='testing_devtools_home'),
]

urlpatterns += get_tests_devtools_urls()



