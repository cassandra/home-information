import datetime
import logging

import pytz

from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.generic import View

from hi.apps.console.console_helper import ConsoleSettingsHelper

from .virtual_clock import VirtualClock

logger = logging.getLogger(__name__)


class ConsoleDevtoolsHomeView( View ):

    # ( key, label, amount )
    VIRTUAL_CLOCK_STEPS = (
        ( '1m', '+1 min', datetime.timedelta( minutes = 1 )),
        ( '15m', '+15 min', datetime.timedelta( minutes = 15 )),
        ( '1h', '+1 hour', datetime.timedelta( hours = 1 )),
        ( '1d', '+1 day', datetime.timedelta( days = 1 )),
    )

    def get( self, request, *args, **kwargs ):
        return self.render_page( request )

    @classmethod
    def render_page( cls, request, error_message : str = None, status : int = 200 ):
        virtual_clock = VirtualClock()
        tz_name = ConsoleSettingsHelper().get_tz_name()
        tz = pytz.timezone( tz_name )
        virtual_now = timezone.now().astimezone( tz )
        context = {
            'tz_name': tz_name,
            'is_active': virtual_clock.is_active,
            'real_now': virtual_clock.real_now.astimezone( tz ),
            'virtual_now': virtual_now,
            'offset_str': cls._offset_str( virtual_clock.offset ),
            'target_initial': virtual_now.strftime( '%Y-%m-%dT%H:%M' ),
            'step_list': [ ( key, label ) for key, label, _ in cls.VIRTUAL_CLOCK_STEPS ],
            'error_message': error_message,
        }
        return render( request, 'console/tests/devtools/home.html', context, status = status )

    @classmethod
    def step_amount( cls, key : str ) -> datetime.timedelta:
        for step_key, _, amount in cls.VIRTUAL_CLOCK_STEPS:
            if step_key == key:
                return amount
            continue
        return None

    @staticmethod
    def _offset_str( offset : datetime.timedelta ) -> str:
        # Whole seconds: the clocks are read a moment apart.
        total_secs = int( round( offset.total_seconds() ))
        sign = '-' if total_secs < 0 else '+'
        days, remainder = divmod( abs( total_secs ), 24 * 60 * 60 )
        hours, remainder = divmod( remainder, 60 * 60 )
        minutes, secs = divmod( remainder, 60 )
        return f'{sign}{days}d {hours:02d}:{minutes:02d}:{secs:02d}'


class VirtualClockSetView( View ):

    def post( self, request, *args, **kwargs ):
        target_str = request.POST.get( 'target', '' )
        try:
            naive_target = datetime.datetime.fromisoformat( target_str )
        except ValueError:
            return ConsoleDevtoolsHomeView.render_page(
                request, error_message = f'Not a valid date and time: "{target_str}"', status = 400,
            )
        tz = pytz.timezone( ConsoleSettingsHelper().get_tz_name() )
        VirtualClock().set( tz.localize( naive_target ))
        return redirect( reverse( 'console_devtools' ))


class VirtualClockStepView( View ):

    def post( self, request, *args, **kwargs ):
        amount = ConsoleDevtoolsHomeView.step_amount( request.POST.get( 'step', '' ))
        if amount is None:
            return ConsoleDevtoolsHomeView.render_page(
                request, error_message = 'Unknown step amount.', status = 400,
            )
        VirtualClock().step( amount )
        return redirect( reverse( 'console_devtools' ))


class VirtualClockResetView( View ):

    def post( self, request, *args, **kwargs ):
        VirtualClock().reset()
        return redirect( reverse( 'console_devtools' ))
