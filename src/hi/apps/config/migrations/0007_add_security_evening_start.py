"""
Adds the Security "Evening" start setting to existing installs without
changing their security behavior.

The new setting gets the same time as the existing Night start.  With equal
start times the Night state wins, so Evening is in effect for no time at
all until the user moves its start time earlier.  The post-migrate settings
initializer finds the row already present and leaves its value alone.

Fresh installs have no settings rows yet, so this does nothing and the
initializer creates the setting with its default.
"""
from django.db import migrations


# Setting keys are inlined, since migrations should not depend on app code.
_NIGHT_START_SETTING_KEY = 'hi.apps.security.settings.SecuritySetting.SECURITY_NIGHT_START'
_EVENING_START_SETTING_KEY = 'hi.apps.security.settings.SecuritySetting.SECURITY_EVENING_START'
_EVENING_START_LABEL = 'Security Evening Start'


def add_evening_start(apps, schema_editor):
    SubsystemAttribute = apps.get_model('config', 'SubsystemAttribute')
    for night_attribute in SubsystemAttribute.objects.filter( setting_key = _NIGHT_START_SETTING_KEY ):
        if SubsystemAttribute.objects.filter(
                subsystem_id = night_attribute.subsystem_id,
                setting_key = _EVENING_START_SETTING_KEY ).exists():
            continue
        # Copying the row keeps the value type, range and flags consistent
        # with the other time-of-day settings.
        evening_attribute = night_attribute
        evening_attribute.pk = None
        evening_attribute.setting_key = _EVENING_START_SETTING_KEY
        evening_attribute.name = _EVENING_START_LABEL
        evening_attribute.save()
        continue
    return


def remove_evening_start(apps, schema_editor):
    SubsystemAttribute = apps.get_model('config', 'SubsystemAttribute')
    SubsystemAttribute.objects.filter( setting_key = _EVENING_START_SETTING_KEY ).delete()
    return


class Migration(migrations.Migration):

    dependencies = [
        ('config', '0006_alter_subsystemattribute_options'),
    ]

    operations = [
        migrations.RunPython(
            add_evening_start,
            remove_evening_start,
        ),
    ]
