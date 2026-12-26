"""Tests for async form support on FormworkForm and FormworkModelForm."""

from __future__ import annotations

import pytest
from admin_app.models import Category, Item, Tag
from asgiref.sync import async_to_sync
from django import forms
from django.core.exceptions import ValidationError
from django.test import override_settings
from e2e.models import BasicFormData, City, DirtyTrackedData, Region

from django_formwork import DisplayField, formwork_modelformset_factory
from django_formwork.forms import UNCHANGED_INPUT_NAME, FormworkForm, FormworkModelForm

pytestmark = pytest.mark.django_db


# ---------------------------------------------------------------------------
# Test forms
# ---------------------------------------------------------------------------


class SyncCleanForm(FormworkForm):
    """All clean methods are sync."""

    name = forms.CharField()
    email = forms.EmailField()

    def clean_name(self):
        val = self.cleaned_data["name"]
        if val == "bad":
            raise ValidationError("Bad name")
        return val.upper()


class AsyncCleanForm(FormworkForm):
    """Async clean_<field> method."""

    name = forms.CharField()
    email = forms.EmailField()

    async def clean_name(self):
        val = self.cleaned_data["name"]
        if val == "bad":
            raise ValidationError("Bad name")
        return val.upper()


class MixedCleanForm(FormworkForm):
    """Mix of sync and async clean methods."""

    name = forms.CharField()
    email = forms.EmailField()

    def clean_name(self):
        return self.cleaned_data["name"].upper()

    async def clean_email(self):
        val = self.cleaned_data["email"]
        if val == "taken@example.com":
            raise ValidationError("Email taken")
        return val


class AsyncFormCleanForm(FormworkForm):
    """Async form-wide clean()."""

    name = forms.CharField()
    email = forms.EmailField()

    async def clean(self):
        cleaned = super().clean()
        if self.cleaned_data.get("name") == self.cleaned_data.get("email"):
            raise ValidationError("Name and email must differ")
        return cleaned


class SyncOrmCleanFieldForm(FormworkForm):
    name = forms.CharField()

    def clean_name(self):
        if Region.objects.filter(name=self.cleaned_data["name"]).exists():
            raise ValidationError("Taken")
        return self.cleaned_data["name"]


class SyncOrmCleanForm(FormworkForm):
    name = forms.CharField()

    def clean(self):
        if Region.objects.filter(name=self.cleaned_data.get("name")).exists():
            raise ValidationError("Taken")
        return self.cleaned_data


class BasicModelForm(FormworkModelForm):
    class Meta:
        model = BasicFormData
        fields = ["name", "email", "message"]


class AsyncModelForm(FormworkModelForm):
    class Meta:
        model = BasicFormData
        fields = ["name", "email", "message"]

    async def clean_name(self):
        val = self.cleaned_data["name"]
        if val == "taken":
            raise ValidationError("Name taken")
        return val


class ConstraintModelForm(FormworkModelForm):
    class Meta:
        model = DirtyTrackedData
        fields = ["name", "email"]


class CityModelForm(FormworkModelForm):
    """Model form with a ForeignKey field (region -> ModelChoiceField)."""

    class Meta:
        model = City
        fields = ["name", "region"]


class DirtyRegionModelForm(FormworkModelForm):
    """Dirty-trackable model form whose FK (region) can be changed in isolation."""

    class Meta:
        model = DirtyTrackedData
        fields = ["name", "email", "region"]


# ---------------------------------------------------------------------------
# Async form tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio(loop_scope="class")
class TestAisValid:
    async def test_unbound_form_is_not_valid(self):
        form = SyncCleanForm()
        assert await form.ais_valid() is False

    async def test_valid_form(self):
        form = SyncCleanForm(data={"name": "alice", "email": "a@b.com"})
        assert await form.ais_valid() is True
        assert form.cleaned_data["name"] == "ALICE"

    async def test_invalid_form(self):
        form = SyncCleanForm(data={"name": "", "email": "a@b.com"})
        assert await form.ais_valid() is False
        assert "name" in form.errors

    async def test_populates_errors_and_cleaned_data(self):
        form = SyncCleanForm(data={"name": "alice", "email": "a@b.com"})
        assert await form.ais_valid() is True
        assert form.errors == {}
        assert form.cleaned_data == {"name": "ALICE", "email": "a@b.com"}


@pytest.mark.asyncio(loop_scope="class")
class TestAsyncCleanFields:
    async def test_async_clean_field_called(self):
        form = AsyncCleanForm(data={"name": "alice", "email": "a@b.com"})
        assert await form.ais_valid() is True
        assert form.cleaned_data["name"] == "ALICE"

    async def test_async_clean_field_validation_error(self):
        form = AsyncCleanForm(data={"name": "bad", "email": "a@b.com"})
        assert await form.ais_valid() is False
        assert "name" in form.errors
        assert "Bad name" in form.errors["name"][0]

    async def test_mixed_sync_async_clean_methods(self):
        form = MixedCleanForm(data={"name": "alice", "email": "a@b.com"})
        assert await form.ais_valid() is True
        assert form.cleaned_data["name"] == "ALICE"
        assert form.cleaned_data["email"] == "a@b.com"

    async def test_mixed_async_validation_error(self):
        form = MixedCleanForm(
            data={"name": "alice", "email": "taken@example.com"},
        )
        assert await form.ais_valid() is False
        assert "email" in form.errors
        assert "Email taken" in form.errors["email"][0]


@pytest.mark.asyncio(loop_scope="class")
class TestAsyncFormClean:
    async def test_async_clean_called(self):
        form = AsyncFormCleanForm(data={"name": "alice", "email": "a@b.com"})
        assert await form.ais_valid() is True

    async def test_async_clean_validation_error(self):
        form = AsyncFormCleanForm(data={"name": "x@y.com", "email": "x@y.com"})
        assert await form.ais_valid() is False
        assert "__all__" in form.errors
        assert "Name and email must differ" in form.errors["__all__"][0]


@pytest.mark.asyncio(loop_scope="class")
class TestAfullClean:
    async def test_sets_errors_and_cleaned_data(self):
        form = SyncCleanForm(data={"name": "alice", "email": "a@b.com"})
        await form.afull_clean()
        assert form.errors == {}
        assert form.cleaned_data == {"name": "ALICE", "email": "a@b.com"}

    async def test_unbound_form(self):
        form = SyncCleanForm()
        await form.afull_clean()
        assert form.errors == {}
        assert not hasattr(form, "cleaned_data")


# ---------------------------------------------------------------------------
# Async model form tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio(loop_scope="class")
class TestAsave:
    async def test_save_creates_instance(self):
        form = BasicModelForm(data={"name": "alice", "email": "a@b.com", "message": "hi"})
        assert await form.ais_valid() is True
        instance = await form.asave()
        assert instance.pk is not None
        assert instance.name == "alice"

    async def test_save_updates_instance(self):
        form = BasicModelForm(data={"name": "alice", "email": "a@b.com", "message": "hi"})
        assert await form.ais_valid() is True
        instance = await form.asave()

        form2 = BasicModelForm(
            data={"name": "bob", "email": "b@c.com", "message": "bye"},
            instance=instance,
        )
        assert await form2.ais_valid() is True
        updated = await form2.asave()
        assert updated.pk == instance.pk
        assert updated.name == "bob"

    async def test_save_commit_false(self):
        form = BasicModelForm(data={"name": "alice", "email": "a@b.com", "message": "hi"})
        assert await form.ais_valid() is True
        instance = await form.asave(commit=False)
        assert instance.pk is None
        assert instance.name == "alice"

    async def test_save_raises_on_errors(self):
        form = BasicModelForm(data={"name": "", "email": "bad", "message": ""})
        assert await form.ais_valid() is False
        with pytest.raises(ValueError, match="could not be created"):
            await form.asave()


@pytest.mark.asyncio(loop_scope="class")
class TestAsyncModelFormClean:
    async def test_async_clean_on_model_form(self):
        form = AsyncModelForm(data={"name": "alice", "email": "a@b.com", "message": "hi"})
        assert await form.ais_valid() is True
        assert form.cleaned_data["name"] == "alice"

    async def test_async_clean_validation_error_on_model_form(self):
        form = AsyncModelForm(data={"name": "taken", "email": "a@b.com", "message": "hi"})
        assert await form.ais_valid() is False
        assert "name" in form.errors


@pytest.mark.asyncio(loop_scope="class")
class TestAsyncConstraintValidation:
    """The async path runs model constraint validation (avalidate_constraints).

    DirtyTrackedData has a CheckConstraint forbidding name="LEGACY_BAD_CONSTRAINT".
    A violation must surface as a form error, not a DB IntegrityError at asave().
    """

    async def test_constraint_violation_surfaces_as_form_error(self):
        form = ConstraintModelForm(data={"name": "LEGACY_BAD_CONSTRAINT", "email": "a@b.com"})
        assert await form.ais_valid() is False
        assert form.errors

    async def test_valid_data_passes_and_saves(self):
        form = ConstraintModelForm(data={"name": "fine", "email": "a@b.com"})
        assert await form.ais_valid() is True
        instance = await form.asave()
        assert instance.pk is not None


@pytest.mark.asyncio(loop_scope="class")
class TestAsyncModelFormRelational:
    """A relational field's clean() hits the ORM; the async path must not run it
    synchronously inside the event loop (SynchronousOnlyOperation)."""

    async def test_fk_field_validates(self):
        region = await Region.objects.acreate(name="North")
        form = CityModelForm(data={"name": "Springfield", "region": str(region.pk)})
        assert await form.ais_valid() is True, form.errors
        assert form.cleaned_data["region"] == region

    async def test_dirty_only_changed_fk_validates(self):
        north = await Region.objects.acreate(name="North")
        south = await Region.objects.acreate(name="South")
        instance = await DirtyTrackedData.objects.acreate(name="Alice", email="a@b.com", region=north)
        form = DirtyRegionModelForm(
            data={"name": "Alice", "email": "a@b.com", "region": str(south.pk)},
            instance=instance,
            validate_dirty_only=True,
        )
        assert await form.ais_valid() is True, form.errors
        assert form.cleaned_data["region"] == south


class SouthOnlyRowForm(CityModelForm):
    region = forms.ModelChoiceField(Region.objects.filter(name="South"))


class TrustingRowForm(SouthOnlyRowForm):
    class Meta(CityModelForm.Meta):
        unchanged_cells = "trust"

    def clean_region(self):
        self.cleaned_data["name"] += f", {self.cleaned_data['region'].name}"
        return self.cleaned_data["region"]


class MovingRowForm(CityModelForm):
    def clean_region(self):
        return Region.objects.filter(name="South").first()


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("form_cls", "errors", "stored"),
    [
        (CityModelForm, [], ("Leeds", "North")),
        (SouthOnlyRowForm, ["region"], ("York", "North")),
        (TrustingRowForm, [], ("Leeds, North", "North")),
        (MovingRowForm, [], ("Leeds", "South")),
    ],
)
def test_a_row_cleans_its_unchanged_cells_the_same_way_in_ais_valid(form_cls, errors, stored):
    north = Region.objects.create(name="North")
    Region.objects.create(name="South")
    city = City.objects.create(name="York", region=north)
    formset_cls = formwork_modelformset_factory(City, form=form_cls, extra=0)
    data = {
        "form-TOTAL_FORMS": "1",
        "form-INITIAL_FORMS": "1",
        "form-0-id": city.pk,
        "form-0-name": "Leeds",
        f"form-0-{UNCHANGED_INPUT_NAME}": "region",
    }
    rows = [formset_cls(data, queryset=City.objects.filter(pk=city.pk)).forms[0] for _ in range(2)]

    assert rows[0].is_valid() is async_to_sync(rows[1].ais_valid)()

    assert list(rows[1].errors) == errors
    assert rows[0].errors.get_json_data() == rows[1].errors.get_json_data()
    assert rows[0].cleaned_data == rows[1].cleaned_data
    if not errors:
        assert rows[1].cleaned_data["region"].name == stored[1]
        async_to_sync(rows[1].asave)()
    saved = City.objects.select_related("region").get(pk=city.pk)
    assert (saved.name, saved.region.name) == stored


@pytest.mark.django_db
def test_asave_writes_an_unchanged_many_to_many_cell_that_the_view_replaced():
    category = Category.objects.create(name="Kitchen", slug="kitchen")
    item = Item.objects.create(name="Kettle", category=category)
    eco = Tag.objects.create(name="eco")
    formset_cls = formwork_modelformset_factory(Item, fields=["name", "tags"], extra=0)
    data = {
        "form-TOTAL_FORMS": "1",
        "form-INITIAL_FORMS": "1",
        "form-0-id": item.pk,
        "form-0-name": "Pot",
        f"form-0-{UNCHANGED_INPUT_NAME}": "tags",
    }
    form = formset_cls(data, queryset=Item.objects.all()).forms[0]

    assert async_to_sync(form.ais_valid)()
    form.cleaned_data["tags"] = Tag.objects.filter(name="eco")
    async_to_sync(form.asave)()

    assert list(item.tags.all()) == [eco]


# ---------------------------------------------------------------------------
# Validation caching and asave hook tests
# ---------------------------------------------------------------------------


class CountingCleanForm(FormworkForm):
    """Counts clean_name invocations to detect duplicate validation runs."""

    name = forms.CharField()

    clean_calls = 0

    async def clean_name(self):
        type(self).clean_calls += 1
        return self.cleaned_data["name"]


@pytest.mark.asyncio
@pytest.mark.parametrize("form_cls", [SyncOrmCleanFieldForm, SyncOrmCleanForm])
async def test_sync_clean_methods_may_query_in_ais_valid(form_cls, monkeypatch):
    monkeypatch.delenv("DJANGO_ALLOW_ASYNC_UNSAFE", raising=False)
    await Region.objects.acreate(name="North")
    form = form_cls(data={"name": "North"})
    assert await form.ais_valid() is False
    assert "Taken" in str(form.errors)


@pytest.mark.asyncio
async def test_ais_valid_twice_runs_clean_methods_once():
    """A second ais_valid() call reuses cached errors instead of re-cleaning."""
    CountingCleanForm.clean_calls = 0
    form = CountingCleanForm(data={"name": "alice"})
    assert await form.ais_valid() is True
    assert await form.ais_valid() is True
    assert CountingCleanForm.clean_calls == 1


@pytest.mark.asyncio
async def test_add_error_before_ais_valid_survives():
    """An error added via add_error() is not wiped by a later ais_valid() call."""
    form = SyncCleanForm(data={"name": "alice", "email": "a@b.com"})
    form.add_error("name", "Rejected")
    assert await form.ais_valid() is False
    assert "Rejected" in form.errors["name"]


@pytest.mark.asyncio
async def test_add_error_after_ais_valid_survives():
    """An error added after a passing ais_valid() flips the next call to False."""
    form = SyncCleanForm(data={"name": "alice", "email": "a@b.com"})
    assert await form.ais_valid() is True
    form.add_error("name", "Rejected")
    assert await form.ais_valid() is False
    assert "Rejected" in form.errors["name"]


@pytest.mark.asyncio
async def test_asave_unvalidated_valid_form_validates_and_saves():
    """asave() on a not-yet-validated form runs async validation, then saves."""
    form = ConstraintModelForm(data={"name": "fine", "email": "a@b.com"})
    instance = await form.asave()
    assert instance.pk is not None
    assert form.errors == {}


@pytest.mark.asyncio
async def test_asave_unvalidated_invalid_form_raises_value_error():
    """asave() on a not-yet-validated invalid form raises ValueError."""
    form = ConstraintModelForm(data={"name": "LEGACY_BAD_CONSTRAINT", "email": "a@b.com"})
    with pytest.raises(ValueError, match="could not be created"):
        await form.asave()


@pytest.mark.asyncio
async def test_asave_commit_false_exposes_asave_m2m():
    """asave(commit=False) binds the async M2M hook under the asave_m2m name."""
    form = BasicModelForm(data={"name": "alice", "email": "a@b.com", "message": "hi"})
    await form.asave(commit=False)
    instance = await form.asave(commit=False)
    assert instance.pk is None
    await instance.asave()
    await form.asave_m2m()


@pytest.mark.asyncio
async def test_sync_save_m2m_after_asave_commit_false_raises():
    """Calling the sync save_m2m hook after asave(commit=False) fails loudly."""
    form = BasicModelForm(data={"name": "alice", "email": "a@b.com", "message": "hi"})
    await form.asave(commit=False)
    with pytest.raises(RuntimeError, match="asave_m2m"):
        form.save_m2m()


class OwnRulesForm(FormworkModelForm):
    class Meta:
        model = Item
        fields = ["name", "category", "tags"]

    def validate_unique(self):
        self.add_error("name", "Own uniqueness.")
        super().validate_unique()

    def validate_constraints(self):
        self.add_error("name", "Own constraint.")
        super().validate_constraints()


@pytest.fixture
def item_data(db):
    return {"name": "Lamp", "category": Category.objects.create(name="Light").pk, "tags": [Tag.objects.create().pk]}


@pytest.mark.parametrize("force_async", [False, True])
def test_ais_valid_runs_the_uniqueness_and_constraint_checks_of_the_form(item_data, settings, force_async):
    settings.FORMWORK_FORCE_ASYNC = force_async
    form = OwnRulesForm(item_data)

    assert not async_to_sync(form.ais_valid)()

    assert form.errors == {"name": ["Own uniqueness.", "Own constraint."]}


class OwnSaveForm(FormworkModelForm):
    class Meta:
        model = Item
        fields = ["name", "category", "tags"]

    def save(self, *, commit=True):
        item = super().save(commit=False)
        item.name += " (new)"
        save_tags = self.save_m2m

        def save_m2m():
            save_tags()
            item.tags.add(Tag.objects.create(name="added on save"))

        self.save_m2m = save_m2m
        if commit:
            item.save()
            self.save_m2m()
        return item


@pytest.mark.parametrize("commit", [False, True])
@pytest.mark.parametrize("force_async", [False, True])
def test_asave_runs_the_save_of_the_form(item_data, settings, commit, force_async):
    settings.FORMWORK_FORCE_ASYNC = force_async
    form = OwnSaveForm(item_data)

    async def save():
        item = await form.asave(commit=commit)
        if not commit:
            assert item.pk is None
            await item.asave()
            await form.asave_m2m()
        return item

    item = async_to_sync(save)()

    item.refresh_from_db()
    assert item.name == "Lamp (new)"
    assert item.tags.count() == 2


def test_a_form_that_overrides_save_and_asave_runs_only_its_asave(item_data):
    class BothForm(OwnSaveForm):
        async def asave(self, *, commit=True):
            item = await super().asave(commit=commit)
            item.name += " (async)"
            return item

    item = async_to_sync(BothForm(item_data).asave)()

    assert item.name == "Lamp (async)"


# ---------------------------------------------------------------------------
# FORMWORK_FORCE_ASYNC tests
# ---------------------------------------------------------------------------


class TestForceAsync:
    @override_settings(FORMWORK_FORCE_ASYNC=True)
    def test_is_valid_raises(self):
        form = SyncCleanForm(data={"name": "alice", "email": "a@b.com"})
        with pytest.raises(RuntimeError, match="ais_valid"):
            form.is_valid()

    @override_settings(FORMWORK_FORCE_ASYNC=True)
    def test_full_clean_raises(self):
        form = SyncCleanForm(data={"name": "alice", "email": "a@b.com"})
        with pytest.raises(RuntimeError, match="afull_clean"):
            form.full_clean()

    @override_settings(FORMWORK_FORCE_ASYNC=True)
    def test_errors_property_raises(self):
        """errors triggers full_clean(), which should raise."""
        form = SyncCleanForm(data={"name": "alice", "email": "a@b.com"})
        with pytest.raises(RuntimeError, match="afull_clean"):
            _ = form.errors

    @override_settings(FORMWORK_FORCE_ASYNC=True)
    def test_an_unbound_form_renders(self):
        assert 'name="email"' in str(SyncCleanForm())

    @override_settings(FORMWORK_FORCE_ASYNC=True)
    def test_save_raises(self):
        form = BasicModelForm(data={"name": "alice", "email": "a@b.com", "message": "hi"})
        with pytest.raises(RuntimeError, match="asave"):
            form.save()

    @pytest.mark.asyncio
    @override_settings(FORMWORK_FORCE_ASYNC=True)
    async def test_async_methods_still_work(self):
        form = SyncCleanForm(data={"name": "alice", "email": "a@b.com"})
        assert await form.ais_valid() is True

    @override_settings(FORMWORK_FORCE_ASYNC=False)
    def test_disabled_allows_sync(self):
        form = SyncCleanForm(data={"name": "alice", "email": "a@b.com"})
        assert form.is_valid() is True

    def test_default_allows_sync(self):
        """Without the setting, sync methods work normally."""
        form = SyncCleanForm(data={"name": "alice", "email": "a@b.com"})
        assert form.is_valid() is True


@pytest.mark.parametrize("method", ["clean_name", "clean", "validate_unique", "validate_constraints"])
def test_sync_validation_names_the_async_check_it_cannot_run(method):
    async def check(self):
        raise AssertionError

    form_class = type("CheckedForm", (BasicModelForm,), {method: check})
    form = form_class({"name": "alice", "email": "a@b.com", "message": "hi"})

    with pytest.raises(RuntimeError, match=rf"CheckedForm\.{method}\(\) is async\. Use ais_valid\(\)"):
        form.is_valid()
    assert 'name="email"' in str(form_class())


@pytest.mark.asyncio
@pytest.mark.parametrize("validate_dirty_only", [False, True])
async def test_ais_valid_leaves_out_a_display_field_and_never_reads_its_value(validate_dirty_only):
    reads = []
    form_class = type(
        "NoteForm",
        (FormworkForm,),
        {"text": forms.CharField(), "author": DisplayField(initial=lambda: reads.append(1) or "Ada")},
    )
    form = form_class(data={"text": "Hi", "author": "Bob"}, validate_dirty_only=validate_dirty_only)

    assert await form.ais_valid()
    assert form.cleaned_data == {"text": "Hi"}
    assert reads == []
