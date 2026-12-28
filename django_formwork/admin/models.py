"""The admin's own tables: the history of changes, background exports and the imports that ran."""

from datetime import timedelta
from functools import partial
from secrets import token_urlsafe
from typing import Any

from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.core.files.storage import Storage, default_storage, storages
from django.db import models, transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

__all__ = ["ExportJob", "HistoryEntry", "ImportRun"]


def export_storage() -> Storage:
    return storages["formwork_exports"] if "formwork_exports" in settings.STORAGES else default_storage


def export_path(job: ExportJob, filename: str) -> str:
    return f"formwork_admin/exports/{job.created_at:%Y/%m}/{token_urlsafe()}/{filename}"


class ExportJob(models.Model):
    """One export of a changelist, with the file it produced."""

    class Status(models.TextChoices):
        PENDING = "pending", _("Waiting")
        RUNNING = "running", _("Running")
        DONE = "done", _("Ready")
        FAILED = "failed", _("Failed")

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    site_name = models.CharField(max_length=100)
    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE, related_name="+")
    query = models.TextField(blank=True, help_text=_("The changelist's filters, search and ordering."))
    format = models.CharField(max_length=20)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    file = models.FileField(upload_to=export_path, storage=export_storage, max_length=255, blank=True)
    row_count = models.PositiveIntegerField(null=True, blank=True)
    error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at", "-pk")
        indexes = (models.Index(fields=["user", "-created_at"], name="formwork_admin_export_user"),)
        verbose_name = _("export")
        verbose_name_plural = _("exports")

    def __str__(self) -> str:
        return f"{self.content_type} ({self.format}, {self.created_at:%Y-%m-%d %H:%M})"

    @property
    def is_finished(self) -> bool:
        return self.status in (self.Status.DONE, self.Status.FAILED)

    @classmethod
    def delete_expired(cls) -> None:
        retention = timedelta(days=7)
        cls.objects.filter(finished_at__lt=timezone.now() - retention).delete()


@receiver(post_delete, sender=ExportJob)
def delete_export_file(*, instance: ExportJob, using: str, **kwargs: Any) -> None:
    if instance.file.name:
        transaction.on_commit(partial(instance.file.storage.delete, instance.file.name), using=using)


class ImportRun(models.Model):
    """One import that saved its rows. The preview's token keeps a second post of it from adding them again."""

    token = models.CharField(max_length=64, unique=True)
    # The stubs see settings.AUTH_USER_MODEL as Any, so ty takes the overload for a bool null.
    user = models.ForeignKey(  # ty: ignore[deprecated]
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE, related_name="+")
    file_hash = models.CharField(max_length=64)
    added = models.PositiveIntegerField(default=0)
    changed = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at", "-pk")
        indexes = (models.Index(fields=["content_type", "file_hash"], name="formwork_admin_import_file"),)
        verbose_name = _("import")
        verbose_name_plural = _("imports")

    def __str__(self) -> str:
        return f"{self.content_type} ({self.created_at:%Y-%m-%d %H:%M})"


class HistoryEntry(models.Model):
    """One addition, change or deletion made through the admin.

    ``changes`` holds the list that ``construct_change_message`` returns, with the values before and
    after each field. ``message`` holds a text that an admin passes to ``log_change`` instead.
    """

    class Action(models.TextChoices):
        ADD = "add", _("Added")
        CHANGE = "change", _("Changed")
        DELETE = "delete", _("Deleted")

    time = models.DateTimeField(default=timezone.now, editable=False)
    # A deleted user keeps the entries, which then name no one. The stubs see settings.AUTH_USER_MODEL as Any, so
    # ty takes the overload for a bool null.
    user = models.ForeignKey(  # ty: ignore[deprecated]
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    content_type = models.ForeignKey(ContentType, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    object_id = models.CharField(max_length=255)
    object_repr = models.CharField(max_length=200)
    action = models.CharField(max_length=10, choices=Action.choices)
    changes = models.JSONField(default=list, blank=True)
    message = models.TextField(blank=True)

    class Meta:
        ordering = ("-time", "-pk")
        indexes = (
            models.Index(fields=["content_type", "object_id", "-time"], name="formwork_admin_history_obj"),
            models.Index(fields=["user", "-time"], name="formwork_admin_history_user"),
            # A model's history list, newest first, without sorting all of the model's entries.
            models.Index(fields=["content_type", "-time", "-id"], name="formwork_admin_history_list"),
        )
        verbose_name = _("history entry")
        verbose_name_plural = _("history entries")

    def __str__(self) -> str:
        return f"{self.get_action_display()} {self.object_repr}"
