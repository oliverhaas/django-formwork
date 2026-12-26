"""Tests for ``validate_dirty_only`` on FormworkForm and FormworkModelForm.

When the flag is on, fields whose value did not change (per
``BoundField.has_changed()`` or, for model fields, ``get_dirty_fields()``)
skip every validator that could fail on legacy data: field validators,
``clean_<name>``, model.clean_fields, validate_unique, validate_constraints.
"""

from __future__ import annotations

import pytest
from admin_app.models import Category, Item
from django import forms
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.db import models
from e2e.models import BasicFormData, DirtyTrackedData, DirtyUniquePair, Region

from django_formwork.forms import FormworkForm, FormworkModelForm
from django_formwork.widgets import SelectMultiple

pytestmark = pytest.mark.django_db


def _reject_legacy(value: str) -> None:
    if value == "LEGACY_BAD":
        raise ValidationError("Legacy bad value not allowed.")


# ---------------------------------------------------------------------------
# Form-only (no model)
# ---------------------------------------------------------------------------


class FormOnlyForm(FormworkForm):
    """Plain form with a validator that fails on a legacy-bad initial value."""

    name = forms.CharField(validators=[_reject_legacy])
    note = forms.CharField(required=False)


class FormOnlyMetaOn(FormworkForm):
    name = forms.CharField(validators=[_reject_legacy])
    note = forms.CharField(required=False)

    class Meta:
        validate_dirty_only = True


class TestFormOnly:
    def test_default_validates_unchanged_legacy_value(self):
        form = FormOnlyForm(
            data={"name": "LEGACY_BAD", "note": "new"},
            initial={"name": "LEGACY_BAD", "note": ""},
        )
        assert form.is_valid() is False
        assert "name" in form.errors

    def test_kwarg_skips_unchanged_legacy_value(self):
        form = FormOnlyForm(
            data={"name": "LEGACY_BAD", "note": "new"},
            initial={"name": "LEGACY_BAD", "note": ""},
            validate_dirty_only=True,
        )
        assert form.is_valid() is True
        assert form.cleaned_data["name"] == "LEGACY_BAD"
        assert form.cleaned_data["note"] == "new"

    def test_meta_default_skips_unchanged_legacy_value(self):
        form = FormOnlyMetaOn(
            data={"name": "LEGACY_BAD", "note": "new"},
            initial={"name": "LEGACY_BAD", "note": ""},
        )
        assert form.is_valid() is True

    def test_kwarg_overrides_meta(self):
        form = FormOnlyMetaOn(
            data={"name": "LEGACY_BAD", "note": "new"},
            initial={"name": "LEGACY_BAD", "note": ""},
            validate_dirty_only=False,
        )
        assert form.is_valid() is False
        assert "name" in form.errors

    def test_changed_field_still_validated(self):
        form = FormOnlyForm(
            data={"name": "LEGACY_BAD", "note": "new"},
            initial={"name": "ok", "note": ""},
            validate_dirty_only=True,
        )
        assert form.is_valid() is False
        assert "name" in form.errors

    def test_clean_method_skipped_for_unchanged(self):
        calls: list[str] = []

        class _Form(FormworkForm):
            name = forms.CharField()
            note = forms.CharField(required=False)

            def clean_name(self):
                calls.append("clean_name")
                return self.cleaned_data["name"].upper()

        form = _Form(
            data={"name": "alice", "note": "new"},
            initial={"name": "alice", "note": ""},
            validate_dirty_only=True,
        )
        assert form.is_valid() is True
        # clean_name() never ran, so the value carries through as-is.
        assert calls == []
        assert form.cleaned_data["name"] == "alice"

    def test_clean_method_runs_for_changed(self):
        class _Form(FormworkForm):
            name = forms.CharField()

            def clean_name(self):
                return self.cleaned_data["name"].upper()

        form = _Form(
            data={"name": "alice"},
            initial={"name": "bob"},
            validate_dirty_only=True,
        )
        assert form.is_valid() is True
        assert form.cleaned_data["name"] == "ALICE"


# ---------------------------------------------------------------------------
# ModelForm
# ---------------------------------------------------------------------------


class DirtyTrackedForm(FormworkModelForm):
    class Meta:
        model = DirtyTrackedData
        fields = ["name", "email", "note"]


class DirtyTrackedFormOn(FormworkModelForm):
    class Meta:
        model = DirtyTrackedData
        fields = ["name", "email", "note"]
        validate_dirty_only = True


def _seed_legacy() -> DirtyTrackedData:
    """Insert a legacy-bad row, bypassing validation."""
    obj = DirtyTrackedData(name="LEGACY_BAD", email="a@b.com", note="")
    # save() bypasses full_clean(), so the bad value lands in the DB.
    obj.save()
    return obj


class TestModelFormUpdate:
    def test_default_validates_legacy_field_on_untouched_submission(self):
        obj = _seed_legacy()
        # Reload so dirty-tracking baseline is the DB row.
        obj = DirtyTrackedData.objects.get(pk=obj.pk)
        form = DirtyTrackedForm(
            data={"name": "LEGACY_BAD", "email": "a@b.com", "note": "changed"},
            instance=obj,
        )
        assert form.is_valid() is False
        assert "name" in form.errors

    def test_dirty_only_skips_legacy_field(self):
        obj = _seed_legacy()
        obj = DirtyTrackedData.objects.get(pk=obj.pk)
        form = DirtyTrackedFormOn(
            data={"name": "LEGACY_BAD", "email": "a@b.com", "note": "changed"},
            instance=obj,
        )
        assert form.is_valid() is True
        form.save()
        obj.refresh_from_db()
        assert obj.note == "changed"
        assert obj.name == "LEGACY_BAD"  # legacy stayed put

    def test_dirty_only_kwarg_overrides_meta(self):
        obj = _seed_legacy()
        obj = DirtyTrackedData.objects.get(pk=obj.pk)
        form = DirtyTrackedFormOn(
            data={"name": "LEGACY_BAD", "email": "a@b.com", "note": "changed"},
            instance=obj,
            validate_dirty_only=False,
        )
        assert form.is_valid() is False

    def test_changed_field_still_validated(self):
        obj = DirtyTrackedData(name="ok", email="a@b.com", note="")
        obj.save()
        obj = DirtyTrackedData.objects.get(pk=obj.pk)
        form = DirtyTrackedFormOn(
            data={"name": "LEGACY_BAD", "email": "a@b.com", "note": ""},
            instance=obj,
        )
        # name changed to LEGACY_BAD, so the validator must run and fail.
        assert form.is_valid() is False
        assert "name" in form.errors


class TestModelFormCreate:
    def test_dirty_only_does_not_skip_on_create(self):
        # _state.adding=True -> validate everything regardless of flag.
        form = DirtyTrackedFormOn(data={"name": "LEGACY_BAD", "email": "a@b.com", "note": ""})
        assert form.is_valid() is False
        assert "name" in form.errors

    def test_dirty_only_create_valid(self):
        form = DirtyTrackedFormOn(data={"name": "ok", "email": "a@b.com", "note": "hi"})
        assert form.is_valid() is True
        obj = form.save()
        assert obj.pk is not None


class TestImproperlyConfigured:
    def test_validate_dirty_only_requires_dirtyfieldsmixin(self):
        with pytest.raises(ImproperlyConfigured, match="get_dirty_fields"):

            class _BadForm(FormworkModelForm):
                class Meta:
                    model = BasicFormData  # plain models.Model, no get_dirty_fields()
                    fields = ["name", "email"]
                    validate_dirty_only = True


class TestCrossFieldRuleGuard:
    """``model.clean()`` runs unconditionally; the rule body uses
    ``self.fields_dirty(...)`` to decide whether to fire on legacy data."""

    def test_rule_fires_when_relevant_field_changes(self):
        obj = DirtyTrackedData(name="alice", email="a@b.com", note="")
        obj.save()
        obj = DirtyTrackedData.objects.get(pk=obj.pk)
        # Change name to equal email -> rule fires.
        form = DirtyTrackedFormOn(
            data={"name": "a@b.com", "email": "a@b.com", "note": ""},
            instance=obj,
        )
        assert form.is_valid() is False
        assert "name" in form.errors

    def test_rule_skipped_when_neither_field_changes(self):
        # Seed a row where name == email; rule would normally fire,
        # but with neither dirty the guarded body skips.
        obj = DirtyTrackedData(name="x@y.com", email="x@y.com", note="")
        obj.save()
        obj = DirtyTrackedData.objects.get(pk=obj.pk)
        form = DirtyTrackedFormOn(
            data={"name": "x@y.com", "email": "x@y.com", "note": "changed"},
            instance=obj,
        )
        assert form.is_valid() is True


# ---------------------------------------------------------------------------
# Fields the post leaves out
# ---------------------------------------------------------------------------


class FlagsForm(FormworkForm):
    tags = forms.MultipleChoiceField(
        choices=[("a", "A"), ("b", "B")],
        required=False,
        widget=SelectMultiple(),
    )
    agree = forms.BooleanField(required=False)

    class Meta:
        validate_dirty_only = True


class TestOmittedField:
    def test_omitted_required_field_counts_as_unchanged(self):
        form = FormOnlyForm(data={"note": "new"}, initial={"name": "alice", "note": ""}, validate_dirty_only=True)
        assert form.is_valid() is True
        assert form.cleaned_data == {"name": "alice", "note": "new"}

    def test_omitted_field_fails_without_dirty_only(self):
        form = FormOnlyForm(data={"note": "new"}, initial={"name": "alice", "note": ""})
        assert form.is_valid() is False
        assert "name" in form.errors

    def test_omitted_field_renders_its_initial_value(self):
        form = FormOnlyForm(data={"note": "new"}, initial={"name": "alice", "note": ""}, validate_dirty_only=True)
        assert form["name"].value() == "alice"
        assert form["note"].value() == "new"

    def test_omitted_field_renders_empty_without_dirty_only(self):
        form = FormOnlyForm(data={"note": "new"}, initial={"name": "alice", "note": ""})
        assert form["name"].value() is None

    def test_unchecked_checkbox_is_a_change(self):
        form = FlagsForm(data={}, initial={"agree": True})
        assert form.is_valid() is True
        assert form.cleaned_data["agree"] is False

    def test_select_multiple_without_its_marker_is_unchanged(self):
        form = FlagsForm(data={"agree": "on"}, initial={"tags": ["a"], "agree": True})
        assert form.is_valid() is True
        assert form.cleaned_data["tags"] == ["a"]

    def test_select_multiple_marker_alone_clears_the_selection(self):
        form = FlagsForm(data={"tags": "", "agree": "on"}, initial={"tags": ["a"], "agree": True})
        assert form.is_valid() is True
        assert form.cleaned_data["tags"] == []

    def test_model_form_keeps_omitted_fields(self):
        obj = DirtyTrackedData(name="alice", email="a@b.com", note="")
        obj.save()
        obj = DirtyTrackedData.objects.get(pk=obj.pk)
        form = DirtyTrackedFormOn(data={"note": "changed"}, instance=obj)
        assert form.is_valid() is True
        form.save()
        obj.refresh_from_db()
        assert (obj.name, obj.email, obj.note) == ("alice", "a@b.com", "changed")

    def test_model_form_without_dirty_only_rejects_omitted_fields(self):
        obj = DirtyTrackedData(name="alice", email="a@b.com", note="")
        obj.save()
        form = DirtyTrackedForm(data={"note": "changed"}, instance=obj)
        assert form.is_valid() is False
        assert set(form.errors) == {"name", "email"}

    def test_model_form_keeps_an_omitted_relation(self):
        obj = _seed_with_region()
        obj = DirtyTrackedData.objects.get(pk=obj.pk)
        region_id = obj.region_id
        form = DirtyTrackedFKForm(data={"note": "changed"}, instance=obj)
        assert form.is_valid() is True
        form.save()
        obj.refresh_from_db()
        assert obj.region_id == region_id
        assert obj.note == "changed"


@pytest.mark.asyncio(loop_scope="class")
class TestAsyncOmittedField:
    async def test_omitted_required_field_counts_as_unchanged(self):
        form = FormOnlyForm(data={"note": "new"}, initial={"name": "alice", "note": ""}, validate_dirty_only=True)
        assert await form.ais_valid() is True
        assert form.cleaned_data == {"name": "alice", "note": "new"}

    async def test_model_form_keeps_omitted_fields(self):
        from asgiref.sync import sync_to_async

        obj = await DirtyTrackedData.objects.acreate(name="alice", email="a@b.com", note="")
        obj = await DirtyTrackedData.objects.aget(pk=obj.pk)
        form = DirtyTrackedFormOn(data={"note": "changed"}, instance=obj)
        assert await form.ais_valid() is True
        await form.asave()
        await sync_to_async(obj.refresh_from_db)()
        assert (obj.name, obj.email, obj.note) == ("alice", "a@b.com", "changed")


# ---------------------------------------------------------------------------
# Async mirror
# ---------------------------------------------------------------------------


@pytest.mark.asyncio(loop_scope="class")
class TestAsyncFormOnly:
    async def test_dirty_only_skips_unchanged_in_ais_valid(self):
        form = FormOnlyForm(
            data={"name": "LEGACY_BAD", "note": "new"},
            initial={"name": "LEGACY_BAD", "note": ""},
            validate_dirty_only=True,
        )
        assert await form.ais_valid() is True
        assert form.cleaned_data["note"] == "new"

    async def test_dirty_only_off_validates_unchanged(self):
        form = FormOnlyForm(
            data={"name": "LEGACY_BAD", "note": "new"},
            initial={"name": "LEGACY_BAD", "note": ""},
        )
        assert await form.ais_valid() is False
        assert "name" in form.errors


@pytest.mark.asyncio(loop_scope="class")
class TestAsyncModelForm:
    async def test_dirty_only_skips_legacy_field(self):
        from asgiref.sync import sync_to_async

        obj = await sync_to_async(_seed_legacy)()
        obj = await DirtyTrackedData.objects.aget(pk=obj.pk)
        form = DirtyTrackedFormOn(
            data={"name": "LEGACY_BAD", "email": "a@b.com", "note": "changed"},
            instance=obj,
        )
        assert await form.ais_valid() is True
        await form.asave()
        await sync_to_async(obj.refresh_from_db)()
        assert obj.note == "changed"

    async def test_dirty_only_does_not_skip_on_create(self):
        form = DirtyTrackedFormOn(data={"name": "LEGACY_BAD", "email": "a@b.com", "note": ""})
        assert await form.ais_valid() is False
        assert "name" in form.errors


# ---------------------------------------------------------------------------
# Relational field (ForeignKey) on the dirty-only edit path
# ---------------------------------------------------------------------------


class DirtyTrackedFKForm(FormworkModelForm):
    class Meta:
        model = DirtyTrackedData
        fields = ["name", "email", "note", "region"]
        validate_dirty_only = True


def _seed_with_region() -> DirtyTrackedData:
    from e2e.models import Region

    region = Region.objects.create(name="North")
    obj = DirtyTrackedData(name="LEGACY_BAD", email="a@b.com", note="", region=region)
    obj.save()  # bypasses full_clean so the legacy name persists
    return obj


class TestDirtyOnlyForeignKey:
    def test_unchanged_fk_edit_succeeds(self):
        # Regression: an unchanged FK left its raw pk in cleaned_data and
        # construct_instance rejected the int. Editing only ``note`` must work
        # and leave the relation (and the legacy name) untouched.
        obj = _seed_with_region()
        obj = DirtyTrackedData.objects.get(pk=obj.pk)
        form = DirtyTrackedFKForm(
            data={"name": "LEGACY_BAD", "email": "a@b.com", "note": "changed", "region": str(obj.region_id)},
            instance=obj,
        )
        assert form.is_valid() is True
        form.save()
        obj.refresh_from_db()
        assert obj.note == "changed"
        assert obj.region_id is not None
        assert obj.name == "LEGACY_BAD"

    def test_unchanged_fk_on_create_saves_the_initial_relation(self):
        from e2e.models import Region

        region = Region.objects.create(name="North")
        form = DirtyTrackedFKForm(
            data={"name": "Alice", "email": "a@b.com", "note": "", "region": str(region.pk)},
            instance=DirtyTrackedData(region=region),
        )
        assert form.is_valid() is True
        assert form.save().region == region

    def test_changed_fk_still_validates_and_saves(self):
        from e2e.models import Region

        obj = _seed_with_region()
        obj = DirtyTrackedData.objects.get(pk=obj.pk)
        other = Region.objects.create(name="South")
        form = DirtyTrackedFKForm(
            data={"name": "LEGACY_BAD", "email": "a@b.com", "note": "", "region": str(other.pk)},
            instance=obj,
        )
        assert form.is_valid() is True
        form.save()
        obj.refresh_from_db()
        assert obj.region_id == other.pk


@pytest.mark.asyncio(loop_scope="class")
class TestAsyncDirtyOnlyForeignKey:
    async def test_unchanged_fk_edit_succeeds(self):
        from asgiref.sync import sync_to_async

        obj = await sync_to_async(_seed_with_region)()
        obj = await DirtyTrackedData.objects.aget(pk=obj.pk)
        form = DirtyTrackedFKForm(
            data={"name": "LEGACY_BAD", "email": "a@b.com", "note": "changed", "region": str(obj.region_id)},
            instance=obj,
        )
        assert await form.ais_valid() is True
        await form.asave()
        await sync_to_async(obj.refresh_from_db)()
        assert obj.note == "changed"
        assert obj.region_id is not None

    async def test_unchanged_fk_on_create_saves_the_initial_relation(self):
        from e2e.models import Region

        region = await Region.objects.acreate(name="North")
        form = DirtyTrackedFKForm(
            data={"name": "Alice", "email": "a@b.com", "note": "", "region": str(region.pk)},
            instance=DirtyTrackedData(region=region),
        )
        assert await form.ais_valid() is True
        assert (await form.asave()).region_id == region.pk


# ---------------------------------------------------------------------------
# fields_dirty() and compound uniqueness checks
# ---------------------------------------------------------------------------


class DirtyPairForm(FormworkModelForm):
    class Meta:
        model = DirtyUniquePair
        fields = ["region", "slug"]
        validate_dirty_only = True


def _seed_pair(region, slug):
    obj = DirtyUniquePair(region=region, slug=slug)
    obj.save()
    return DirtyUniquePair.objects.get(pk=obj.pk)


def test_fields_dirty_detects_changed_foreign_key():
    """A changed FK is dirty under both its field name and its attname."""
    # Regression: fields_dirty() called get_dirty_fields() without
    # check_relationship=True, so FK changes were invisible.
    from e2e.models import Region

    obj = _seed_with_region()
    obj = DirtyTrackedData.objects.get(pk=obj.pk)
    other = Region.objects.create(name="South")
    obj.region = other
    assert obj.fields_dirty("region") is True
    assert obj.fields_dirty("region_id") is True
    assert obj.fields_dirty("name") is False


def test_changed_fk_compound_unique_collision_is_form_error():
    """Changing only the FK member of a (region, slug) unique pair errors on the form."""
    # Regression: the changed FK was never dirty, landed in the validation
    # exclusions, and the collision hit the DB as IntegrityError.
    from e2e.models import Region

    north = Region.objects.create(name="North")
    south = Region.objects.create(name="South")
    obj = _seed_pair(north, "alpha")
    _seed_pair(south, "alpha")
    form = DirtyPairForm(data={"region": str(south.pk), "slug": "alpha"}, instance=obj)
    assert form.is_valid() is False
    assert "__all__" in form.errors


def test_changed_slug_compound_unique_collision_is_form_error():
    """Changing only slug still runs the (region, slug) unique check."""
    # Regression: the unchanged member was excluded and Django dropped the
    # whole compound check, so the collision surfaced as IntegrityError.
    from e2e.models import Region

    north = Region.objects.create(name="North")
    obj = _seed_pair(north, "alpha")
    _seed_pair(north, "beta")
    form = DirtyPairForm(data={"region": str(north.pk), "slug": "beta"}, instance=obj)
    assert form.is_valid() is False
    assert "__all__" in form.errors


def test_changed_slug_without_collision_stays_valid():
    """A non-colliding single-member edit of a unique pair saves normally."""
    from e2e.models import Region

    north = Region.objects.create(name="North")
    obj = _seed_pair(north, "alpha")
    form = DirtyPairForm(data={"region": str(north.pk), "slug": "gamma"}, instance=obj)
    assert form.is_valid() is True
    form.save()
    obj.refresh_from_db()
    assert obj.slug == "gamma"


@pytest.mark.parametrize(
    "constraint",
    [
        models.CheckConstraint(condition=~models.Q(name=models.F("note")), name="other_note"),
        models.UniqueConstraint(fields=["note"], condition=models.Q(name="Ada"), name="unique_note_of_ada"),
        models.UniqueConstraint(models.functions.Lower("name"), "note", name="unique_name_and_note"),
    ],
    ids=lambda constraint: constraint.name,
)
def test_a_constraint_that_reads_a_changed_and_an_unchanged_field_runs(monkeypatch, constraint):
    monkeypatch.setattr(DirtyTrackedData._meta, "constraints", [constraint])
    DirtyTrackedData.objects.create(name="Ada", email="ada@example.com", note="Ada")
    # The email is no longer valid. No constraint reads it, so it does not block the change.
    pk = DirtyTrackedData.objects.create(name="Ada", email="LEGACY", note="Called").pk

    def is_valid(note):
        data = {"name": "Ada", "email": "LEGACY", "note": note}
        return DirtyTrackedFormOn(data, instance=DirtyTrackedData.objects.get(pk=pk)).is_valid()

    assert is_valid("Mailed")
    assert not is_valid("Ada")


class TrackedProxy(DirtyTrackedData):
    class Meta:
        app_label = "e2e"
        proxy = True


def test_the_unique_together_of_a_parent_model_runs_with_a_changed_field(monkeypatch):
    monkeypatch.setattr(DirtyTrackedData._meta, "unique_together", [("name", "note")])
    DirtyTrackedData.objects.create(name="Ada", email="ada@example.com", note="Called")
    pk = DirtyTrackedData.objects.create(name="Ada", email="ada@example.com").pk
    data = {"name": "Ada", "email": "ada@example.com", "note": "Called"}

    form = DirtyTrackedFormOn(data, instance=TrackedProxy.objects.get(pk=pk))

    assert not form.is_valid()


def test_an_unchanged_field_that_a_constraint_reads_keeps_its_stored_value():
    """The slug fails its own validator, and the unique check of the pair still reads it."""

    class SlugPairForm(DirtyPairForm):
        slug = forms.SlugField()

    region = Region.objects.create(name="North")
    pair = _seed_pair(region, "old slug")
    other = Region.objects.create(name="South")

    form = SlugPairForm({"region": other.pk, "slug": "old slug"}, instance=pair)

    assert form.is_valid(), form.errors
    _seed_pair(other, "old slug")
    assert not SlugPairForm({"region": other.pk, "slug": "old slug"}, instance=pair).is_valid()


def test_a_form_that_creates_an_object_validates_and_saves_every_field(monkeypatch):
    monkeypatch.setattr(Item, "get_dirty_fields", dict, raising=False)

    class NewItemForm(FormworkModelForm):
        reason = forms.CharField()

        class Meta:
            model = Item
            fields = ["name", "category", "tags", "notes", "is_featured"]
            validate_dirty_only = True

    kitchen = Category.objects.create(name="Kitchen")
    data = {"name": "Kettle", "category": kitchen.pk, "notes": "", "reason": "Restocked"}

    form = NewItemForm(data)
    assert form.is_valid(), form.errors
    item = form.save()

    assert (item.category, item.notes, item.is_featured, list(item.tags.all())) == (kitchen, "", False, [])
    assert NewItemForm(data | {"reason": ""}).errors == {"reason": ["This field is required."]}


def test_an_initial_value_that_differs_from_the_stored_one_saves_when_it_is_posted():
    north, south = (Region.objects.create(name=name) for name in ("North", "South"))
    row = DirtyTrackedData.objects.create(name="LEGACY_BAD", email="ada@example.com", note="Called", region=north)
    initial = {"note": "Mailed", "region": south}
    data = {"name": "LEGACY_BAD", "email": "ada@example.com", "note": "Mailed", "region": south.pk}

    form = DirtyTrackedFKForm(data, instance=DirtyTrackedData.objects.get(pk=row.pk), initial=initial)
    assert form.is_valid(), form.errors
    form.save()
    row.refresh_from_db()
    assert (row.note, row.region) == ("Mailed", south)

    form = DirtyTrackedFKForm({"note": "Mailed"}, instance=row, initial={"region": north})
    assert form.is_valid(), form.errors
    form.save()
    row.refresh_from_db()
    assert row.region == south
