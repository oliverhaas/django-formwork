"""Changelist exports: the file in the response and the background job."""

import csv
import io
import json
from datetime import date, timedelta
from decimal import Decimal
from pathlib import PurePosixPath

import pytest
from admin_app.models import Category, Item, Part, Tag
from bs4 import BeautifulSoup
from django.contrib.admin import EmptyFieldListFilter
from django.contrib.auth.base_user import AbstractBaseUser
from django.contrib.auth.models import Permission, User
from django.contrib.contenttypes.models import ContentType
from django.db import connection, models
from django.db.models import Count
from django.test.utils import CaptureQueriesContext, isolate_apps
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from django_formwork.admin import AdminSite, ModelAdmin, display, site
from django_formwork.admin.auth import UserAdmin
from django_formwork.admin.exports import run_export_job
from django_formwork.admin.formats import FORMATS
from django_formwork.admin.models import ExportJob

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def admin_urls(settings, tmp_path):
    settings.ROOT_URLCONF = "admin_app.urls"
    settings.MEDIA_ROOT = tmp_path


@pytest.fixture
def items():
    kitchen = Category.objects.create(name="Kitchen", slug="kitchen")
    sale = Tag.objects.create(name="sale")
    new = Tag.objects.create(name="new")
    kettle = Item.objects.create(
        name="Alpha kettle",
        category=kitchen,
        status=Item.Status.ARCHIVED,
        price=Decimal("19.90"),
        released=date(2026, 1, 10),
        data={"color": "red"},
    )
    kettle.tags.add(sale, new)
    lamp = Item.objects.create(name="Beta lamp", category=kitchen, status=Item.Status.DRAFT, is_featured=True)
    return kettle, lamp


EXPORT_URL = "admin:admin_app_item_export"


def export(client, export_format, query=""):
    return client.post(reverse(EXPORT_URL), {"format": export_format, "query": query})


def csv_rows(response):
    return list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))))


def test_csv_export_holds_the_filtered_rows(admin_client, items):
    kettle, _lamp = items

    response = export(admin_client, "csv", "status=archived")

    assert response["Content-Type"] == "text/csv"
    assert response["Content-Disposition"].startswith('attachment; filename="items-')
    rows = csv_rows(response)
    assert [row["name"] for row in rows] == ["Alpha kettle"]
    assert rows[0]["id"] == str(kettle.pk)
    assert rows[0]["category"] == str(kettle.category_id)
    assert rows[0]["price"] == "19.90"
    assert rows[0]["released"] == "2026-01-10"
    assert rows[0]["is_featured"] == "false"
    assert rows[0]["data"] == '{"color": "red"}'
    assert rows[0]["tags"] == ",".join(str(pk) for pk in sorted(kettle.tags.values_list("pk", flat=True)))


def test_json_export_keeps_lists_and_structures(admin_client, items):
    kettle, _lamp = items

    records = json.loads(export(admin_client, "json", "status=archived").content)

    assert records[0]["tags"] == sorted(kettle.tags.values_list("pk", flat=True))
    assert records[0]["data"] == {"color": "red"}
    assert records[0]["price"] == "19.90"


def test_excel_export_writes_typed_cells(admin_client, items):
    response = export(admin_client, "xlsx", "status=archived")

    sheet = load_workbook(io.BytesIO(response.content)).active
    header, row = sheet.iter_rows(values_only=True)
    assert header[:3] == ("id", "name", "slug")
    record = dict(zip(header, row, strict=True))
    assert record["name"] == "Alpha kettle"
    assert record["quantity"] == 0
    assert record["is_featured"] is False
    assert record["released"].date() == date(2026, 1, 10)


def test_export_fields_take_lookups_and_admin_methods(admin_client, items, monkeypatch):
    model_admin = site.get_model_admin(Item)
    monkeypatch.setattr(model_admin, "export_fields", ["name", "category__name", "tag_names"], raising=False)
    monkeypatch.setattr(
        type(model_admin),
        "tag_names",
        lambda self, obj: " / ".join(tag.name for tag in obj.tags.all()),
        raising=False,
    )

    rows = csv_rows(export(admin_client, "csv", "status=archived"))

    assert rows == [{"name": "Alpha kettle", "category__name": "Kitchen", "tag_names": "new / sale"}]


def test_export_reads_its_rows_in_chunks_and_a_relation_once_per_chunk(admin_client, items, monkeypatch):
    monkeypatch.setattr("django_formwork.admin.exports.CHUNK_SIZE", 2)
    monkeypatch.setattr(site.get_model_admin(Item), "export_fields", ["name", "category__name"], raising=False)
    office = Category.objects.create(name="Office", slug="office")
    Item.objects.bulk_create(
        Item(name=name, category=office) for name in ["Gamma desk", "Delta chair", "Epsilon shelf"]
    )

    def load():
        with CaptureQueriesContext(connection) as queries:
            rows = csv_rows(export(admin_client, "csv", "o=-1"))
        return len(queries), [(row["name"], row["category__name"]) for row in rows]

    queries, rows = load()
    Item.objects.create(name="Zeta stool", category=Category.objects.create(name="Workshop", slug="workshop"))

    assert rows == [
        ("Gamma desk", "Office"),
        ("Epsilon shelf", "Office"),
        ("Delta chair", "Office"),
        ("Beta lamp", "Kitchen"),
        ("Alpha kettle", "Kitchen"),
    ]
    assert load()[0] == queries


@display(annotate={"num_parts": Count("parts")})
def part_count(obj):
    return obj.num_parts


def test_export_computes_a_display_annotation_once_per_chunk(admin_client, items, monkeypatch):
    monkeypatch.setattr("django_formwork.admin.exports.CHUNK_SIZE", 2)
    monkeypatch.setattr(site.get_model_admin(Item), "export_fields", ["name", part_count], raising=False)
    Part.objects.bulk_create(Part(item=items[0], name=name) for name in ["Lid", "Handle"])
    Item.objects.create(name="Gamma mug", category=items[0].category)

    def load():
        with CaptureQueriesContext(connection) as queries:
            rows = csv_rows(export(admin_client, "csv", "o=1"))
        return len(queries), [(row["name"], row["part_count"]) for row in rows]

    queries, rows = load()
    Item.objects.create(name="Delta cup", category=items[0].category)

    assert rows == [("Alpha kettle", "2"), ("Beta lamp", "0"), ("Gamma mug", "0")]
    assert load()[0] == queries


@pytest.mark.parametrize(
    ("data", "status"),
    [({"format": "pdf"}, 400), ({}, 400)],
)
def test_export_rejects_an_unknown_format(admin_client, items, data, status):
    assert admin_client.post(reverse(EXPORT_URL), data).status_code == status


def test_export_needs_view_permission(client, django_user_model, items):
    user = django_user_model.objects.create_user("staff", password="pw-12345", is_staff=True)
    client.force_login(user)

    assert export(client, "csv").status_code == 403

    user.user_permissions.add(Permission.objects.get(codename="view_item"))
    assert export(client, "csv").status_code == 200


USER_EXPORT_URL = "admin:auth_user_export"


@pytest.fixture
def user_viewer(client, django_user_model, admin_user):
    """Staff who can only view the users, one of them a superuser with a password."""
    staff = django_user_model.objects.create_user("staff", password="pw-12345", is_staff=True)
    staff.user_permissions.add(Permission.objects.get(codename="view_user"))
    client.force_login(staff)
    return client


@pytest.mark.parametrize("export_format", ["csv", "xlsx", "json"])
def test_user_export_leaves_out_the_password_hash(user_viewer, admin_user, export_format):
    response = user_viewer.post(reverse(USER_EXPORT_URL), {"format": export_format})

    table = FORMATS[export_format].read(io.BytesIO(response.content))
    assert {"id", "username", "last_login", "date_joined", "groups"} <= set(table.headers)
    assert "password" not in table.headers
    assert len(table.rows) == 2
    assert admin_user.password not in str(table.rows)


def test_background_user_export_leaves_out_the_password_hash(
    user_viewer, admin_user, monkeypatch, django_capture_on_commit_callbacks
):
    monkeypatch.setattr(site.get_model_admin(User), "export_background_threshold", 1)

    with django_capture_on_commit_callbacks(execute=True):
        user_viewer.post(reverse(USER_EXPORT_URL), {"format": "csv"})

    content = ExportJob.objects.get().file.read().decode("utf-8-sig")
    assert "admin" in {row["username"] for row in csv.DictReader(io.StringIO(content))}
    assert admin_user.password not in content


def test_user_export_writes_the_password_hash_that_export_fields_names(user_viewer, admin_user, monkeypatch):
    monkeypatch.setattr(site.get_model_admin(User), "export_fields", ["username", "password"])

    rows = csv_rows(user_viewer.post(reverse(USER_EXPORT_URL), {"format": "csv"}))

    assert {"username": "admin", "password": admin_user.password} in rows


@isolate_apps("admin_app")
@pytest.mark.parametrize("admin_class", [ModelAdmin, UserAdmin])
def test_custom_user_model_keeps_the_password_hash_out_of_the_export_and_the_lookups(rf, admin_class):
    class Member(AbstractBaseUser):
        email = models.EmailField(unique=True)
        password_changed_at = models.DateTimeField(null=True)

        USERNAME_FIELD = "email"

        class Meta:
            app_label = "admin_app"

    model_admin = admin_class(Member, site)
    request = rf.get("/")

    assert model_admin.get_export_fields(request) == ["id", "last_login", "email", "password_changed_at"]
    assert not model_admin.lookup_allowed("password__startswith", "pbkdf2", request)


@isolate_apps("admin_app")
def test_event_model_of_a_user_keeps_the_password_hash_out_of_the_export_and_the_lookups(rf):
    class UserEvent(models.Model):  # noqa: DJ008
        pgh_tracked_model = User  # as pghistory sets it on an event model

        username = models.CharField(max_length=150)
        password = models.CharField(max_length=128)

        class Meta:
            app_label = "admin_app"

    model_admin = ModelAdmin(UserEvent, site)

    assert model_admin.get_export_fields(rf.get("/")) == ["id", "username"]
    assert not model_admin.lookup_allowed("password__startswith", "pbkdf2", rf.get("/"))


def test_relation_filter_on_the_password_hash_allows_no_lookup_on_it(rf, monkeypatch):
    model_admin = ModelAdmin(ExportJob, site)
    monkeypatch.setattr(
        model_admin, "list_filter", [("user__password", EmptyFieldListFilter), ("user__email", EmptyFieldListFilter)]
    )

    assert model_admin.lookup_allowed("user__email__startswith", "a", rf.get("/"))
    assert not model_admin.lookup_allowed("user__password__startswith", "pbkdf2", rf.get("/"))


def test_export_menu_offers_the_formats_and_keeps_the_filters(admin_client, items):
    soup = BeautifulSoup(
        admin_client.get(reverse("admin:admin_app_item_changelist") + "?status__exact=draft&p=1").content, "html.parser"
    )

    form = soup.select_one("form:has(> input[name=query])")
    buttons = soup.select(f"button[form={form['id']}][name=format]")
    assert [button["value"] for button in buttons] == ["csv", "xlsx", "json"]
    assert form.select_one("input[name=query]")["value"] == "status__exact=draft"


def test_export_menu_follows_the_filters_in_a_content_morph(admin_client, items):
    response = admin_client.get(
        reverse("admin:admin_app_item_changelist") + "?status__exact=archived",
        headers={"HX-Request": "true", "HX-Target": "main#content"},
    )

    soup = BeautifulSoup(response.content, "html.parser")
    assert soup.select_one("form:has(> input[name=query]) input[name=query]")["value"] == "status__exact=archived"


def test_export_menu_hides_without_formats(admin_client, items, monkeypatch):
    monkeypatch.setattr(site.get_model_admin(Item), "export_formats", ())

    soup = BeautifulSoup(admin_client.get(reverse("admin:admin_app_item_changelist")).content, "html.parser")

    assert soup.select_one("form:has(> input[name=query])") is None


def test_large_export_runs_as_a_job_and_downloads(
    admin_client, admin_user, items, monkeypatch, django_capture_on_commit_callbacks
):
    monkeypatch.setattr(site.get_model_admin(Item), "export_background_threshold", 1)

    with django_capture_on_commit_callbacks(execute=True):
        response = export(admin_client, "csv", "q=a")

    assert response.status_code == 302
    assert response["Location"] == reverse("admin:admin_app_item_changelist") + "?q=a"
    job = ExportJob.objects.get()
    assert (job.user, job.status, job.row_count) == (admin_user, ExportJob.Status.DONE, 2)

    page = BeautifulSoup(admin_client.get(reverse("admin:exports")).content, "html.parser")
    download = page.select_one(f'a[href="{reverse("admin:export_download", args=[job.pk])}"]')
    assert download is not None

    response = admin_client.get(download["href"])
    assert response["Content-Disposition"].startswith('attachment; filename="items-')
    content = b"".join(response.streaming_content).decode("utf-8-sig")
    assert sorted(row["name"] for row in csv.DictReader(io.StringIO(content))) == ["Alpha kettle", "Beta lamp"]


def make_job(user, **fields):
    fields = {"site_name": site.name, "format": "csv", **fields}
    return ExportJob.objects.create(user=user, content_type=ContentType.objects.get_for_model(Item), **fields)


def test_export_path_changes_for_the_same_job_and_filename(admin_user):
    job = make_job(admin_user)
    field = job._meta.get_field("file")
    first = field.generate_filename(job, "records.csv")
    second = field.generate_filename(job, "records.csv")

    assert first != second
    assert PurePosixPath(first).name == "records.csv"


def test_next_background_export_removes_expired_jobs_and_files(
    admin_user, admin_client, items, monkeypatch, django_capture_on_commit_callbacks
):
    expired = make_job(admin_user)
    run_export_job(expired.pk)
    expired.refresh_from_db()
    ExportJob.objects.filter(pk=expired.pk).update(finished_at=timezone.now() - timedelta(days=8))
    monkeypatch.setattr(site.get_model_admin(Item), "export_background_threshold", 1)

    with django_capture_on_commit_callbacks(execute=True):
        export(admin_client, "csv")

    assert not ExportJob.objects.filter(pk=expired.pk).exists()
    assert not expired.file.storage.exists(expired.file.name)
    assert ExportJob.objects.get().file


def running_job(user, age, **fields):
    job = make_job(user, status=ExportJob.Status.RUNNING, started_at=timezone.now() - age)
    if fields:
        ExportJob.objects.filter(pk=job.pk).update(**fields)
    return job


@pytest.mark.parametrize("started", ["started_at", "before-the-field"])
def test_exports_page_fails_a_job_whose_worker_died(admin_client, admin_user, started):
    age = timedelta(hours=2)
    fields = {} if started == "started_at" else {"started_at": None, "created_at": timezone.now() - age}
    lost = running_job(admin_user, age, **fields)
    fresh = running_job(admin_user, timedelta(minutes=5))
    waiting = make_job(admin_user)
    ExportJob.objects.filter(pk=waiting.pk).update(created_at=timezone.now() - age)

    soup = BeautifulSoup(admin_client.get(reverse("admin:exports")).content, "html.parser")

    assert "The export did not finish within 1\xa0hour." in soup.select_one("#exports").get_text()
    lost.refresh_from_db()
    assert lost.status == ExportJob.Status.FAILED
    assert lost.finished_at is not None
    fresh.refresh_from_db()
    assert fresh.status == ExportJob.Status.RUNNING
    waiting.refresh_from_db()
    assert waiting.status == ExportJob.Status.PENDING


def test_a_site_without_a_maximum_runtime_never_fails_a_job(admin_client, admin_user, monkeypatch):
    monkeypatch.setattr(AdminSite, "export_max_runtime", None)
    job = running_job(admin_user, timedelta(days=30))

    admin_client.get(reverse("admin:exports"))

    job.refresh_from_db()
    assert job.status == ExportJob.Status.RUNNING


def test_worker_stops_an_export_past_the_maximum_runtime(admin_user, items, monkeypatch):
    monkeypatch.setattr(AdminSite, "export_max_runtime", timedelta(0))
    job = make_job(admin_user)

    run_export_job(job.pk)

    job.refresh_from_db()
    assert job.status == ExportJob.Status.FAILED
    assert "did not finish" in job.error
    assert not job.file


def test_late_worker_leaves_a_failed_job_and_no_file(admin_user, items, monkeypatch, tmp_path):
    job = make_job(admin_user)

    def prepare_rows(request, rows):
        ExportJob.objects.filter(pk=job.pk).update(status=ExportJob.Status.FAILED, error="overdue")

    monkeypatch.setattr(site.get_model_admin(Item), "prepare_rows", prepare_rows)

    run_export_job(job.pk)

    job.refresh_from_db()
    assert (job.status, job.error) == (ExportJob.Status.FAILED, "overdue")
    assert not job.file
    assert not [path for path in tmp_path.rglob("*") if path.is_file()]


def test_a_job_the_queue_delivers_again_starts_over(admin_user, items):
    job = running_job(admin_user, timedelta(minutes=5))

    run_export_job(job.pk)

    job.refresh_from_db()
    assert job.status == ExportJob.Status.DONE
    assert job.started_at > timezone.now() - timedelta(minutes=1)


def test_exports_page_polls_while_a_job_runs(admin_client, admin_user):
    job = make_job(admin_user)

    def polling():
        soup = BeautifulSoup(admin_client.get(reverse("admin:exports")).content, "html.parser")
        return soup.select_one("#exports").has_attr("hx-trigger")

    assert polling()
    job.status = ExportJob.Status.FAILED
    job.save()
    assert not polling()


def test_download_is_for_the_job_owner_only(client, django_user_model, admin_user):
    job = make_job(admin_user, status=ExportJob.Status.DONE)
    other = django_user_model.objects.create_superuser("other", password="pw-12345")
    client.force_login(other)

    assert client.get(reverse("admin:export_download", args=[job.pk])).status_code == 404


def test_job_without_its_admin_fails_with_the_reason(admin_user):
    job = make_job(admin_user, query="", site_name="gone")

    with pytest.raises(LookupError):
        run_export_job(job.pk)

    job.refresh_from_db()
    assert job.status == ExportJob.Status.FAILED
    assert "gone" in job.error


def test_excel_keeps_formula_like_text(admin_client, items):
    item, _ = items
    Item.objects.filter(pk=item.pk).update(notes="=see page 3")

    content = export(admin_client, "xlsx", "status=archived").content
    headers, values = load_workbook(io.BytesIO(content), data_only=True).active.values

    assert dict(zip(headers, values, strict=True))["notes"] == "=see page 3"
    assert csv_rows(export(admin_client, "csv", "status=archived"))[0]["notes"] == "=see page 3"


@pytest.mark.parametrize("notes", ["before\x0bafter", "a" * 32768], ids=["control", "too-long"])
def test_excel_refuses_text_it_cannot_preserve(admin_client, items, notes):
    item, _ = items
    Item.objects.filter(pk=item.pk).update(notes=notes)
    admin_client.raise_request_exception = False

    response = export(admin_client, "xlsx")

    assert response.status_code == 400
    assert b"Excel" in response.content
    assert b"notes" in response.content


@pytest.mark.parametrize("revoked", ["site", "permission", "format"])
def test_worker_rechecks_export_access(admin_user, monkeypatch, revoked):
    job = make_job(admin_user)
    model_admin = site.get_model_admin(Item)
    if revoked == "site":
        admin_user.is_active = False
        admin_user.save()
    elif revoked == "permission":
        monkeypatch.setattr(model_admin, "has_export_permission", lambda request: False)
    else:
        monkeypatch.setattr(model_admin, "export_formats", ())

    run_export_job(job.pk)

    job.refresh_from_db()
    assert job.status == ExportJob.Status.FAILED
    assert not job.file
