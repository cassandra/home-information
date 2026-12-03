from hi.apps.common.enums import LabeledEnum


class Theme(LabeledEnum):

    DEFAULT  = ( 'Default', '' )


class DisplayUnits(LabeledEnum):

    IMPERIAL  = ( 'Imperial', '' )
    METRIC    = ( 'Metric', '' )


class ConsoleLockSource(LabeledEnum):
    """
    Why a console is locked. LOCAL is first, so the default, which keeps
    any lock of unknown source (e.g., from before sources were recorded)
    until a PIN is entered on that console.
    """

    LOCAL  = ( 'Local', 'Locked on this console; only its own PIN entry unlocks it.' )
    AWAY   = ( 'Away', 'Locked by the AWAY auto-lock; a PIN entry on any console unlocks it.' )


class DeviceCapability(LabeledEnum):
    """
    Independent capabilities of the client device. Each describes the
    device; none instructs the server. The description is the
    user-facing reason shown when an action needs a missing capability.
    """

    KEYBOARD     = ( 'Keyboard',
                     'This device has no keyboard for typing.' )
    BROWSER_NAV  = ( 'Browser Navigation',
                     'This device cannot open or return from other browser pages or tabs.' )
    LOCAL_FILES  = ( 'Local Files',
                     'This device has no user files to choose from or save to.' )
    LIVE_VIDEO   = ( 'Live Video',
                     'This device is set to show camera snapshots instead of live video.' )


class DeviceRequirementHandler(LabeledEnum):
    """
    In-app substitutes for a missing device capability. Markup names the
    handlers an element supports; a handler loaded on the client meets
    the requirement instead of the action being blocked.
    """

    ON_SCREEN_KEYBOARD  = ( 'On-Screen Keyboard',
                            'Types into the field with an in-app keyboard.' )


class VideoDispatchType(LabeledEnum):
    """
    Enum for video dispatch navigation types.
    Used to determine which view to route to when navigating between cameras.
    """
    
    LIVE_STREAM = ('Live Stream', 'Display current live video stream')
    HISTORY_DEFAULT = ('History Default', 'Display most recent history events')
    HISTORY_EARLIER = ('History Earlier', 'Display earlier history events from timestamp')
    HISTORY_LATER = ('History Later', 'Display later history events from timestamp')
