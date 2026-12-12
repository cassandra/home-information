from django.apps import AppConfig


class EventConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "hi.apps.event"

    def ready(self):
        # Registers its signal receivers in every process (web server,
        # management commands), whatever else gets imported. Inside
        # ready() because models must be loaded first.
        import hi.apps.event.entity_state_removal  # noqa: F401
        import hi.apps.event.rule_change_signals  # noqa: F401
        return
