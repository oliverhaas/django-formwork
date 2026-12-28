"""Changelist exports: the columns and the background job; ``formats`` writes the files."""

import dataclasses
import io
import itertools
import time
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, Any, cast

from django.contrib.admin.utils import lookup_field
from django.core.exceptions import FieldDoesNotExist, ObjectDoesNotExist
from django.core.files.base import ContentFile
from django.db import models
from django.http import HttpRequest, QueryDict
from django.utils import timezone
from django.utils.text import slugify
from django.utils.timesince import timesince
from django.utils.translation import gettext as _

from django_formwork.admin.cells import annotate_rows, display_attr
from django_formwork.admin.formats import FileError, FileFormat

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Iterator
    from datetime import timedelta

    from django_formwork.admin.models import ExportJob

__all__ = [
    "Column",
    "export_filename",
    "export_rows",
    "fail_overdue_jobs",
    "get_columns",
    "run_export_job",
]

#: Rows the database sends per round trip while an export reads the list.
CHUNK_SIZE = 2000


@dataclass(frozen=True, slots=True)
class Column:
    """One column of an export: its header and how a row's value is read."""

    name: str
    get: Callable[[models.Model], Any]
    #: A JSON field: JSON keeps the data, the other formats write it as JSON text.
    structured: bool = False
    #: The ``annotate`` of the column's ``@display`` function, computed for each chunk of rows.
    annotations: dict[str, Any] = dataclasses.field(default_factory=dict)


def get_columns(model_admin: Any, request: HttpRequest) -> list[Column]:
    """The columns of ``model_admin.get_export_fields()``, in their order."""
    opts = model_admin.model._meta
    columns = []
    for entry in model_admin.get_export_fields(request):
        try:
            field = opts.get_field(entry) if isinstance(entry, str) else None
        except FieldDoesNotExist:
            field = None
        if field is None or not (field.concrete or field.many_to_many):
            annotations = getattr(display_attr(entry, model_admin), "admin_annotations", {})
            columns.append(Column(_entry_name(entry), _lookup(entry, model_admin), annotations=annotations))
        elif field.many_to_many:
            columns.append(Column(field.name, _related_pks(field.name)))
        elif field.is_relation:
            columns.append(Column(field.name, _attribute(field.attname)))
        else:
            structured = isinstance(field, models.JSONField)
            columns.append(Column(field.name, field.value_from_object, structured=structured))
    return columns


def _entry_name(entry: str | Callable[..., Any]) -> str:
    return entry if isinstance(entry, str) else getattr(entry, "__name__", str(entry))


def _attribute(attname: str) -> Callable[[models.Model], Any]:
    return lambda obj: getattr(obj, attname)


def _related_pks(name: str) -> Callable[[models.Model], Any]:
    return lambda obj: sorted(related.pk for related in getattr(obj, name).all())


def _lookup(entry: str | Callable[..., Any], model_admin: Any) -> Callable[[models.Model], Any]:
    def get(obj: models.Model) -> Any:
        try:
            _field, _attr, value = lookup_field(entry, obj, model_admin)
        except ObjectDoesNotExist:
            return None
        return value

    return get


def export_rows(
    columns: list[Column],
    queryset: models.QuerySet[Any],
    prepare: Callable[[list[Any]], None] | None = None,
) -> Iterator[list[Any]]:
    """Each row's values, read in chunks, with the many-to-many columns prefetched.

    ``prepare`` gets each chunk's rows before their values are read, as the list's
    ``prepare_rows()`` gets a page.
    """
    opts = queryset.model._meta
    pks = queryset.values_list("pk", flat=True).iterator(chunk_size=CHUNK_SIZE)
    many = [column.name for column in columns if column.name in {field.name for field in opts.many_to_many}]
    if many:
        queryset = queryset.prefetch_related(*many)
    annotations = [column.annotations for column in columns if column.annotations]
    for chunk in itertools.batched(pks, CHUNK_SIZE, strict=False):
        # A read of its own per chunk: the fetch mode loads a relation for the rows of one read. Over a
        # single iterator(), each chunk would go through every row before it.
        rows = list(queryset.in_bulk(chunk).values())
        annotate_rows(rows, annotations)
        if prepare is not None:
            prepare(rows)
        for obj in rows:
            yield [column.get(obj) for column in columns]


def export_filename(name: str, export_format: FileFormat) -> str:
    stamp = timezone.localtime().strftime("%Y-%m-%d-%H%M")
    return f"{slugify(name)}-{stamp}.{export_format.extension}"


# The background job


def job_request(job: ExportJob) -> HttpRequest:
    """A GET request for the job's changelist as its user, for ``get_queryset()`` and the filters."""
    request = HttpRequest()
    request.method = "GET"
    request.GET = QueryDict(job.query)
    request.user = job.user
    return request


def _overdue_message(limit: timedelta) -> str:
    now = timezone.now()
    return _("The export did not finish within %(limit)s.") % {"limit": timesince(now - limit, now)}


def fail_overdue_jobs() -> None:
    """Fail the running jobs past their site's ``export_max_runtime``, whose worker was killed."""
    from django_formwork.admin.models import ExportJob
    from django_formwork.admin.sites import AdminSite, get_site

    now = timezone.now()
    for job in ExportJob.objects.filter(status=ExportJob.Status.RUNNING):
        limit = (get_site(job.site_name) or AdminSite).export_max_runtime
        # A job that ran before started_at existed has none.
        if limit is not None and (job.started_at or job.created_at) < now - limit:
            ExportJob.objects.filter(pk=job.pk, status=ExportJob.Status.RUNNING, started_at=job.started_at).update(
                status=ExportJob.Status.FAILED, error=_overdue_message(limit), finished_at=now
            )


def run_export_job(job_id: int) -> None:
    """Write the file of one export job. A task queue calls this with the job's id."""
    from django_formwork.admin.models import ExportJob
    from django_formwork.admin.sites import get_site

    job = ExportJob.objects.select_related("user", "content_type").get(pk=job_id)
    if job.is_finished:
        return
    job.status = ExportJob.Status.RUNNING
    job.started_at = timezone.now()
    job.save(update_fields=["status", "started_at"])
    # Only while this run still holds the job: another one may have failed it as overdue or started it again.
    held = ExportJob.objects.filter(pk=job.pk, status=ExportJob.Status.RUNNING, started_at=job.started_at)
    try:
        site = get_site(job.site_name)
        model = job.content_type.model_class()
        model_admin = site.get_model_admin_or_none(model) if site is not None and model is not None else None
        if model_admin is None:
            msg = f"No admin for {job.content_type} on the site {job.site_name!r}."
            raise LookupError(msg)  # noqa: TRY301
        request = job_request(job)
        request.path = model_admin.changelist_url(request)
        if not model_admin.admin_site.has_permission(request) or not model_admin.has_export_permission(request):
            raise FileError(_("You no longer have permission to export this list."))  # noqa: TRY301
        offered = {fmt.name: fmt for fmt in model_admin.get_export_formats(request)}
        if job.format not in offered:
            raise FileError(_("This export format is no longer available."))  # noqa: TRY301
        export_format = offered[job.format]
        columns = model_admin.get_export_columns(request)
        rows = export_rows(
            columns, model_admin.get_export_queryset(request), partial(model_admin.prepare_rows, request)
        )
        counter = _Counter(rows, model_admin.admin_site.export_max_runtime)
        buffer = io.BytesIO()
        export_format.write(columns, counter, buffer)
        job.file.save(
            export_filename(model_admin.export_name(), export_format), ContentFile(buffer.getvalue()), save=False
        )
    except Exception as exc:
        error = str(exc) if isinstance(exc, FileError) else f"{type(exc).__name__}: {exc}"
        held.update(status=ExportJob.Status.FAILED, error=error, finished_at=timezone.now())
        if isinstance(exc, FileError):
            return
        raise
    if not held.update(
        status=ExportJob.Status.DONE, file=job.file.name, row_count=counter.count, finished_at=timezone.now()
    ):
        job.file.storage.delete(cast("str", job.file.name))


class _Counter:
    """Passes rows through and counts them, up to the time limit."""

    def __init__(self, rows: Iterable[list[Any]], limit: timedelta | None) -> None:
        self.rows = rows
        self.count = 0
        self.limit = limit
        self.start = time.monotonic()

    def __iter__(self) -> Iterator[list[Any]]:
        for row in self.rows:
            if self.limit is not None and time.monotonic() - self.start > self.limit.total_seconds():
                raise FileError(_overdue_message(self.limit))
            self.count += 1
            yield row
