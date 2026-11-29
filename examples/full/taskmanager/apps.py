from django.apps import AppConfig


class TaskmanagerConfig(AppConfig):
    name = "taskmanager"
    verbose_name = "Tasks"

    def ready(self):
        from . import signals  # noqa: F401
