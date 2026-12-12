"""
Gives existing rules alarm actions for the new Medium security level.

Existing installs start with the Evening (Medium) state in effect for no
time at all, so these actions do not change alerting until the user moves
the Evening start time earlier.

Each High alarm action gets a Medium counterpart:
  - When the rule alarms the same at the Low level, it does not depend on
    the security level, so Medium keeps that alarm level.
  - Otherwise, Medium sits between Low and High as a Warning.
"""
from django.db import migrations


# Inlined (lowercase enum names) since migrations should not depend on app code.
_HIGH_SECURITY_LEVEL_STR = 'high'
_MEDIUM_SECURITY_LEVEL_STR = 'medium'
_LOW_SECURITY_LEVEL_STR = 'low'
_WARNING_ALARM_LEVEL_STR = 'warning'


def add_medium_alarm_actions(apps, schema_editor):
    AlarmAction = apps.get_model('event', 'AlarmAction')

    low_alarm_level_strs_map = dict()
    for low_alarm_action in AlarmAction.objects.filter( security_level_str = _LOW_SECURITY_LEVEL_STR ):
        low_alarm_level_strs_map.setdefault( low_alarm_action.event_definition_id, set() ).add(
            low_alarm_action.alarm_level_str,
        )
        continue

    medium_alarm_action_list = list()
    for high_alarm_action in AlarmAction.objects.filter( security_level_str = _HIGH_SECURITY_LEVEL_STR ):
        low_alarm_level_strs = low_alarm_level_strs_map.get( high_alarm_action.event_definition_id, set() )
        if high_alarm_action.alarm_level_str in low_alarm_level_strs:
            medium_alarm_level_str = high_alarm_action.alarm_level_str
        else:
            medium_alarm_level_str = _WARNING_ALARM_LEVEL_STR
        medium_alarm_action_list.append( AlarmAction(
            event_definition_id = high_alarm_action.event_definition_id,
            security_level_str = _MEDIUM_SECURITY_LEVEL_STR,
            alarm_level_str = medium_alarm_level_str,
            alarm_lifetime_secs = high_alarm_action.alarm_lifetime_secs,
        ))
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
