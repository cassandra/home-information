"""
Gives existing rules alarm actions for the new Medium security level.

Existing installs start with the Evening (Medium) state in effect for no
time at all, so these actions do not change alerting until the user moves
the Evening start time earlier.

Each High alarm action gets a Medium counterpart:
  - When the rule alarms the same at the Low level, it does not depend on
    the security level, so Medium keeps that alarm level.
  - Otherwise, Medium sits between Low and High: a Warning, but never
    louder than the High alarm.

A rule that alarms only at the Low level gets its Low actions copied as
Medium ones, so a higher security level never alarms less than a lower
one.
"""
from django.db import migrations


# Inlined (lowercase enum names and AlarmLevel priorities) since migrations
# should not depend on app code.
_HIGH_SECURITY_LEVEL_STR = 'high'
_MEDIUM_SECURITY_LEVEL_STR = 'medium'
_LOW_SECURITY_LEVEL_STR = 'low'
_WARNING_ALARM_LEVEL_STR = 'warning'
_ALARM_LEVEL_PRIORITY_MAP = {
    'none': 0,
    'info': 10,
    'warning': 100,
    'critical': 1000,
}


def _medium_alarm_level_str( high_alarm_level_str : str, low_alarm_level_strs : set ) -> str:
    if high_alarm_level_str in low_alarm_level_strs:
        return high_alarm_level_str
    return min(
        high_alarm_level_str,
        _WARNING_ALARM_LEVEL_STR,
        key = lambda alarm_level_str: _ALARM_LEVEL_PRIORITY_MAP.get( alarm_level_str, 0 ),
    )


def add_medium_alarm_actions(apps, schema_editor):
    AlarmAction = apps.get_model('event', 'AlarmAction')

    high_alarm_actions_map = dict()
    low_alarm_actions_map = dict()
    for alarm_action in AlarmAction.objects.filter(
            security_level_str__in = [ _HIGH_SECURITY_LEVEL_STR, _LOW_SECURITY_LEVEL_STR ] ).order_by( 'id' ):
        if alarm_action.security_level_str == _HIGH_SECURITY_LEVEL_STR:
            actions_map = high_alarm_actions_map
        else:
            actions_map = low_alarm_actions_map
        actions_map.setdefault( alarm_action.event_definition_id, list() ).append( alarm_action )
        continue

    medium_alarm_action_list = list()
    for event_definition_id in sorted( set( high_alarm_actions_map ) | set( low_alarm_actions_map )):
        high_alarm_actions = high_alarm_actions_map.get( event_definition_id, list() )
        low_alarm_actions = low_alarm_actions_map.get( event_definition_id, list() )
        low_alarm_level_strs = { x.alarm_level_str for x in low_alarm_actions }

        if high_alarm_actions:
            source_list = [
                ( x, _medium_alarm_level_str( x.alarm_level_str, low_alarm_level_strs ))
                for x in high_alarm_actions
            ]
        else:
            source_list = [ ( x, x.alarm_level_str ) for x in low_alarm_actions ]

        for source_alarm_action, medium_alarm_level_str in source_list:
            medium_alarm_action_list.append( AlarmAction(
                event_definition_id = event_definition_id,
                security_level_str = _MEDIUM_SECURITY_LEVEL_STR,
                alarm_level_str = medium_alarm_level_str,
                alarm_lifetime_secs = source_alarm_action.alarm_lifetime_secs,
            ))
            continue
        continue

    AlarmAction.objects.bulk_create( medium_alarm_action_list )
    return


def remove_medium_alarm_actions(apps, schema_editor):
    AlarmAction = apps.get_model('event', 'AlarmAction')
    AlarmAction.objects.filter( security_level_str = _MEDIUM_SECURITY_LEVEL_STR ).delete()
    return


class Migration(migrations.Migration):

    dependencies = [
        ('event', '0009_alter_eventclause_options_and_more'),
    ]

    operations = [
        migrations.RunPython(
            add_medium_alarm_actions,
            remove_medium_alarm_actions,
        ),
    ]
