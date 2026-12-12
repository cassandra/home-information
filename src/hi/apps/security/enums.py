from typing import List

from hi.apps.common.enums import LabeledEnum

    
class SecurityLevel( LabeledEnum ):
    """
    This defines the internal systrem security level for determing which
    alerts should be created.  The SecurityState and SecurtyStateActions
    control the transitions between security levels and how alerts will be
    handled.
    """
    
    HIGH      = ( 'High'   , '' )
    MEDIUM    = ( 'Medium' , '' )
    LOW       = ( 'Low'    , '' )
    OFF       = ( 'Off'    , '' )

    @classmethod
    def non_off_choices(cls):
        choice_list = list()
        for security_level in cls:
            if security_level == SecurityLevel.OFF:
                continue
            choice_list.append( ( security_level.name.lower(), security_level.label ) )
            continue
        return choice_list
    
    
class SecurityStateAction( LabeledEnum ):
    """
    The user-selectable ways of changing the security state.  Most select a
    SecurityState directly; SET_AWAY and SNOOZE go through a delayed
    transition.
    """
    
    DISABLE       = ( 'Disable'  , '' )
    SET_DAY       = ( 'Day'      , '' )
    SET_EVENING   = ( 'Evening'  , '' )
    SET_NIGHT     = ( 'Night'    , '' )
    SET_AWAY      = ( 'Away'     , '' )
    SNOOZE        = ( 'Snooze'   , '' )
    RESUME        = ( 'Resume'   , '' )  # Ends an override; selects no state of its own

    @classmethod
    def schedule_actions(cls) -> List[ 'SecurityStateAction' ]:
        """ Select the states the time-of-day schedule normally drives, in display order. """
        return [ cls.SET_DAY, cls.SET_EVENING, cls.SET_NIGHT ]

    @classmethod
    def override_actions(cls) -> List[ 'SecurityStateAction' ]:
        """ Set aside the schedule until the user acts again (or a snooze ends), in display order. """
        return [ cls.SET_AWAY, cls.SNOOZE, cls.DISABLE ]


class SecurityState( LabeledEnum ):
    """
    This is the overall security level setting for security status monitoring
    that dictates what type of security events are relevant.
    """
    
    DISABLED      = ( 'Disabled' , '' , SecurityLevel.OFF    , SecurityStateAction.DISABLE     , False , False )
    DAY           = ( 'Day'      , '' , SecurityLevel.LOW    , SecurityStateAction.SET_DAY     , True  , False )
    EVENING       = ( 'Evening'  , '' , SecurityLevel.MEDIUM , SecurityStateAction.SET_EVENING , True  , False )
    NIGHT         = ( 'Night'    , '' , SecurityLevel.HIGH   , SecurityStateAction.SET_NIGHT   , True  , False )
    AWAY          = ( 'Away'     , '' , SecurityLevel.HIGH   , SecurityStateAction.SET_AWAY    , False , True )

    def __init__( self,
                  label                : str,
                  description          : str,
                  security_level       : SecurityLevel,
                  action               : SecurityStateAction,
                  auto_change_allowed  : bool,
                  uses_notifications   : bool ):
        super().__init__( label, description )
        self.security_level = security_level
        self.action = action  # The user action that selects this state
        self.auto_change_allowed = auto_change_allowed  # Can automated tasks change from this state
        self.uses_notifications = uses_notifications
        return

    @classmethod
    def from_action( cls, security_state_action : SecurityStateAction ) -> 'SecurityState':
        for security_state in cls:
            if security_state.action == security_state_action:
                return security_state
            continue
        raise ValueError( f'No security state for action "{security_state_action}"' )
