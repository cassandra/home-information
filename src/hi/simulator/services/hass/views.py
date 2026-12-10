from django.shortcuts import render
from django.views.generic import View

from hi.simulator.services.hass.simulator import HassSimulator


class HomeView( View ):

    def get(self, request, *args, **kwargs):
        pass


class SetRegistryAvailableView( View ):
    """Operator toggle for whether the simulator answers HI's device
    lookup (``/api/template``). See ``HassSimulator.registry_available``."""

    TEMPLATE_NAME = 'hass/panes/registry_form.html'

    def post(self, request, *args, **kwargs):
        simulator = HassSimulator()
        # An unchecked checkbox is absent from the POST body.
        simulator.set_registry_available( bool( request.POST.get( 'registry_available' )))
        return render(
            request,
            self.TEMPLATE_NAME,
            { 'registry_available': simulator.registry_available },
        )
