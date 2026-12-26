"""Tests for the Formwork formset family.

The headline feature is batched uniqueness: a stock ``BaseModelFormSet`` runs
one ``.exists()`` query per unique check *per form* (N forms x M checks = N*M
round trips), because each child ``ModelForm._post_clean`` calls
``instance.validate_unique()``.  ``FormworkBaseModelFormSet`` collapses that into
one query per distinct unique check, regardless of form count, while producing
*byte-for-byte the same* validation result as stock Django.

The parity tests pin that promise: for the same model, DB state and POST data, a
Formwork formset and a stock ``modelformset_factory`` formset must report the
same per-form errors and the same non-form errors.  The query-count tests pin
the efficiency win.
"""

from __future__ import annotations

from typing import Any

import pytest
from admin_app.models import Category, Item
from django import forms
from django.db import DatabaseError, connection, models
from django.db.models import QuerySet
from django.db.models.functions import Upper
from django.forms import BaseModelFormSet, inlineformset_factory, modelformset_factory
from django.test.utils import CaptureQueriesContext
from e2e.models import (
    CheckThenUnique,
    City,
    ConditionalUnique,
    ConstraintPair,
    CustomMessageUnique,
    DatedCode,
    DatedRegionEntry,
    Membership,
    MultiCheck,
    Region,
    UniqueAndCheckPair,
    UniqueCode,
    UniquePair,
)

from django_formwork.forms import UNCHANGED_INPUT_NAME, FormworkModelForm
from django_formwork.formsets import (
    FormworkBaseModelFormSet,
    formwork_inlineformset_factory,
    formwork_modelformset_factory,
)

pytestmark = pytest.mark.django_db


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _management(prefix: str, total: int, initial: int) -> dict[str, str]:
    return {
        f"{prefix}-TOTAL_FORMS": str(total),
        f"{prefix}-INITIAL_FORMS": str(initial),
        f"{prefix}-MIN_NUM_FORMS": "0",
        f"{prefix}-MAX_NUM_FORMS": "1000",
    }


def _data(rows: list[dict[str, str]], *, prefix: str = "form", initial: int = 0) -> dict[str, str]:
    """Build a bound-formset payload from a list of per-form field dicts."""
    payload = _management(prefix, total=len(rows), initial=initial)
    for i, row in enumerate(rows):
        for key, value in row.items():
            payload[f"{prefix}-{i}-{key}"] = value
    return payload


def _errors_repr(formset: Any) -> tuple[list[dict[str, list[str]]], list[str]]:
    """Normalize a formset's errors to plain strings for parity comparison."""
    per_form = [
        {field: [str(m) for m in errs] for field, errs in form_errors.items()} for form_errors in formset.errors
    ]
    return per_form, [str(m) for m in formset.non_form_errors()]


def _assert_parity(model: type, fields: list[str], data: dict[str, str], **factory_kw: Any) -> None:
    """A Formwork formset must report exactly what stock Django reports."""
    stock_cls = modelformset_factory(model, fields=fields, extra=0, **factory_kw)
    our_cls = formwork_modelformset_factory(model, fields=fields, extra=0, **factory_kw)

    stock = stock_cls(data, queryset=model.objects.all())
    ours = our_cls(data, queryset=model.objects.all())

    assert stock.is_valid() == ours.is_valid()
    assert _errors_repr(stock) == _errors_repr(ours)


# ---------------------------------------------------------------------------
# Parity: single unique=True field
# ---------------------------------------------------------------------------


class TestSingleUniqueParity:
    def test_add_without_collision_is_valid(self):
        _assert_parity(
            UniqueCode,
            ["code", "label"],
            _data([{"code": "AAA", "label": "a"}, {"code": "BBB", "label": "b"}]),
        )

    def test_add_collides_with_existing_row(self):
        UniqueCode.objects.create(code="TAKEN", label="seed")
        _assert_parity(
            UniqueCode,
            ["code", "label"],
            _data([{"code": "TAKEN", "label": "x"}, {"code": "FREE", "label": "y"}]),
        )

    def test_collision_error_lands_on_the_unique_field(self):
        UniqueCode.objects.create(code="TAKEN", label="seed")
        our_cls = formwork_modelformset_factory(UniqueCode, fields=["code", "label"], extra=0)
        formset = our_cls(
            _data([{"code": "TAKEN", "label": "x"}]),
            queryset=UniqueCode.objects.all(),
        )
        assert formset.is_valid() is False
        # Single-field uniqueness errors attach to the field, not NON_FIELD_ERRORS.
        assert "code" in formset.forms[0].errors


# ---------------------------------------------------------------------------
# Parity: classic unique_together
# ---------------------------------------------------------------------------


class TestUniqueTogetherParity:
    def test_add_without_collision_is_valid(self):
        _assert_parity(
            UniquePair,
            ["left", "right"],
            _data([{"left": "a", "right": "1"}, {"left": "a", "right": "2"}]),
        )

    def test_add_collides_with_existing_row(self):
        UniquePair.objects.create(left="a", right="1")
        _assert_parity(
            UniquePair,
            ["left", "right"],
            _data([{"left": "a", "right": "1"}, {"left": "b", "right": "1"}]),
        )

    def test_in_post_duplicate_is_deduped(self):
        # Two submitted rows collide with each other (not the DB). This is the
        # in-memory cross-form dedup that stock BaseModelFormSet already does;
        # the Formwork formset must preserve it.
        _assert_parity(
            UniquePair,
            ["left", "right"],
            _data([{"left": "a", "right": "1"}, {"left": "a", "right": "1"}]),
        )


# ---------------------------------------------------------------------------
# Parity: editing existing rows excludes self
# ---------------------------------------------------------------------------


class TestEditParity:
    def test_edit_label_only_does_not_self_collide(self):
        row = UniqueCode.objects.create(code="AAA", label="old")
        _assert_parity(
            UniqueCode,
            ["code", "label"],
            _data([{"id": str(row.pk), "code": "AAA", "label": "new"}], initial=1),
        )

    def test_edit_into_another_rows_code_collides(self):
        row = UniqueCode.objects.create(code="AAA", label="a")
        UniqueCode.objects.create(code="BBB", label="b")
        _assert_parity(
            UniqueCode,
            ["code", "label"],
            _data([{"id": str(row.pk), "code": "BBB", "label": "a"}], initial=1),
        )


# ---------------------------------------------------------------------------
# Parity: Meta UniqueConstraint stays on Django's per-form path
# ---------------------------------------------------------------------------


class TestMetaConstraintParity:
    """Meta ``UniqueConstraint`` is validated by ``validate_constraints``, which
    the Formwork formset leaves untouched (per-form). Parity must still hold."""

    def test_add_without_collision_is_valid(self):
        _assert_parity(
            ConstraintPair,
            ["left", "right"],
            _data([{"left": "a", "right": "1"}, {"left": "a", "right": "2"}]),
        )

    def test_add_collides_with_existing_row(self):
        ConstraintPair.objects.create(left="a", right="1")
        _assert_parity(
            ConstraintPair,
            ["left", "right"],
            _data([{"left": "a", "right": "1"}, {"left": "c", "right": "9"}]),
        )


# ---------------------------------------------------------------------------
# Parity: unique_for_date (batched date checks)
# ---------------------------------------------------------------------------


class TestUniqueForDateParity:
    def test_same_slug_different_date_is_valid(self):
        DatedCode.objects.create(slug="hello", published="2026-01-01")
        _assert_parity(
            DatedCode,
            ["slug", "published"],
            _data([{"slug": "hello", "published": "2026-02-02"}]),
        )

    def test_same_slug_same_date_collides(self):
        DatedCode.objects.create(slug="hello", published="2026-01-01")
        _assert_parity(
            DatedCode,
            ["slug", "published"],
            _data([{"slug": "hello", "published": "2026-01-01"}, {"slug": "other", "published": "2026-01-01"}]),
        )


@pytest.mark.parametrize(("published", "collides"), [("2026-01-01", True), ("2026-02-02", False)])
def test_foreign_key_unique_for_date_matches_stock(published, collides):
    region = Region.objects.create(name="North")
    DatedRegionEntry.objects.create(region=region, published="2026-01-01")
    data = _data([{"region": str(region.pk), "published": published}])

    _assert_parity(DatedRegionEntry, ["region", "published"], data)
    our_cls = formwork_modelformset_factory(DatedRegionEntry, fields=["region", "published"], extra=0)
    assert our_cls(data, queryset=DatedRegionEntry.objects.all()).is_valid() is not collides


# ---------------------------------------------------------------------------
# Parity: a row marked for deletion is excluded from uniqueness
# ---------------------------------------------------------------------------


class TestDeletionParity:
    def test_deleted_row_collision_is_ignored(self):
        UniqueCode.objects.create(code="TAKEN", label="seed")
        stock_cls = modelformset_factory(UniqueCode, fields=["code", "label"], extra=0, can_delete=True)
        our_cls = formwork_modelformset_factory(UniqueCode, fields=["code", "label"], extra=0, can_delete=True)
        # One submitted row collides with the DB but is flagged for deletion;
        # neither formset should surface a uniqueness error for it.
        payload = _data([{"code": "TAKEN", "label": "x", "DELETE": "on"}, {"code": "FREE", "label": "y"}])

        stock = stock_cls(payload, queryset=UniqueCode.objects.all())
        ours = our_cls(payload, queryset=UniqueCode.objects.all())
        assert stock.is_valid() == ours.is_valid()
        assert _errors_repr(stock) == _errors_repr(ours)


# ---------------------------------------------------------------------------
# Parity: the batched pass does not depend on formset.clean() running
# ---------------------------------------------------------------------------


def test_clean_override_without_super_still_reports_db_collision():
    UniqueCode.objects.create(code="TAKEN", label="seed")

    class NoSuperStock(BaseModelFormSet):
        def clean(self):
            pass

    class NoSuperOurs(FormworkBaseModelFormSet):
        def clean(self):
            pass

    payload = _data([{"code": "TAKEN", "label": "x"}])
    stock_cls = modelformset_factory(UniqueCode, fields=["code", "label"], extra=0, formset=NoSuperStock)
    our_cls = formwork_modelformset_factory(UniqueCode, fields=["code", "label"], extra=0, formset=NoSuperOurs)
    stock = stock_cls(payload, queryset=UniqueCode.objects.all())
    ours = our_cls(payload, queryset=UniqueCode.objects.all())

    assert ours.is_valid() is False
    assert _errors_repr(stock) == _errors_repr(ours)


def test_formset_form_validated_on_its_own_reports_db_collision():
    UniqueCode.objects.create(code="TAKEN", label="seed")
    our_cls = formwork_modelformset_factory(UniqueCode, fields=["code", "label"], extra=0)
    formset = our_cls(_data([{"code": "TAKEN", "label": "x"}]), queryset=UniqueCode.objects.all())

    assert formset.forms[0].is_valid() is False
    assert "code" in formset.forms[0].errors
    assert formset.is_valid() is False
    assert len(formset.errors[0]["code"]) == 1


def test_force_async_still_lets_a_formset_validate_and_save(settings):
    settings.FORMWORK_FORCE_ASYNC = True
    our_cls = formwork_modelformset_factory(UniqueCode, fields=["code", "label"], extra=0)
    formset = our_cls(_data([{"code": "NEW", "label": "x"}]), queryset=UniqueCode.objects.none())

    assert formset.is_valid() is True
    formset.save()
    assert UniqueCode.objects.filter(code="NEW").exists()


# ---------------------------------------------------------------------------
# Efficiency: query count
# ---------------------------------------------------------------------------


class TestInlineParity:
    """``FormworkBaseInlineFormSet`` must match stock ``inlineformset_factory``.

    The child is unique per ``(region, slug)``.  The foreign key is set on each
    child instance before validation, so ``region_id`` is part of the batched
    lookup just as it is part of stock's per-form ``.exists()`` filter.
    """

    def _assert_parity(self, parent: Region, rows: list[dict[str, str]], *, initial: int = 0) -> None:
        stock_cls = inlineformset_factory(Region, Membership, fields=["slug"], extra=0)
        our_cls = formwork_inlineformset_factory(Region, Membership, fields=["slug"], extra=0)
        prefix = our_cls.get_default_prefix()
        data = _data(rows, prefix=prefix, initial=initial)

        stock = stock_cls(data, instance=parent)
        ours = our_cls(data, instance=parent)

        assert stock.is_valid() == ours.is_valid()
        assert _errors_repr(stock) == _errors_repr(ours)

    def test_add_without_collision_is_valid(self):
        region = Region.objects.create(name="North")
        self._assert_parity(region, [{"slug": "a"}, {"slug": "b"}])

    def test_add_collides_with_existing_child(self):
        region = Region.objects.create(name="North")
        Membership.objects.create(region=region, slug="a")
        self._assert_parity(region, [{"slug": "a"}, {"slug": "c"}])

    def test_same_slug_under_a_different_parent_is_valid(self):
        north = Region.objects.create(name="North")
        south = Region.objects.create(name="South")
        Membership.objects.create(region=south, slug="a")
        # "a" is taken under South, but this formset is bound to North.
        self._assert_parity(north, [{"slug": "a"}])

    def test_in_post_duplicate_is_deduped(self):
        region = Region.objects.create(name="North")
        self._assert_parity(region, [{"slug": "a"}, {"slug": "a"}])


class TestInlineQueryCount:
    def _formset(self, region: Region, rows: list[dict[str, str]]):
        cls = formwork_inlineformset_factory(Region, Membership, fields=["slug"], extra=0)
        return cls(_data(rows, prefix=cls.get_default_prefix()), instance=region)

    def test_uniqueness_queries_are_constant_in_form_count(self):
        region = Region.objects.create(name="North")
        small = [{"slug": f"s{i}"} for i in range(3)]
        big = [{"slug": f"s{i}"} for i in range(12)]

        with CaptureQueriesContext(connection) as q_small:
            assert self._formset(region, small).is_valid()
        with CaptureQueriesContext(connection) as q_big:
            assert self._formset(region, big).is_valid()

        assert len(q_small.captured_queries) == len(q_big.captured_queries)


class TestQueryCount:
    def _our_formset(self, rows: list[dict[str, str]]):
        cls = formwork_modelformset_factory(UniqueCode, fields=["code", "label"], extra=0)
        return cls(_data(rows), queryset=UniqueCode.objects.none())

    def _stock_formset(self, rows: list[dict[str, str]]):
        cls = modelformset_factory(UniqueCode, fields=["code", "label"], extra=0)
        return cls(_data(rows), queryset=UniqueCode.objects.none())

    def test_uniqueness_queries_are_constant_in_form_count(self):
        small = [{"code": f"C{i}", "label": ""} for i in range(3)]
        big = [{"code": f"C{i}", "label": ""} for i in range(12)]

        with CaptureQueriesContext(connection) as q_small:
            assert self._our_formset(small).is_valid()
        with CaptureQueriesContext(connection) as q_big:
            assert self._our_formset(big).is_valid()

        # Batched: the query count does not grow with the number of forms.
        assert len(q_small.captured_queries) == len(q_big.captured_queries)

    def test_uses_fewer_queries_than_stock(self):
        rows = [{"code": f"C{i}", "label": ""} for i in range(12)]

        with CaptureQueriesContext(connection) as q_ours:
            assert self._our_formset(rows).is_valid()
        with CaptureQueriesContext(connection) as q_stock:
            assert self._stock_formset(rows).is_valid()

        assert len(q_ours.captured_queries) < len(q_stock.captured_queries)


# ---------------------------------------------------------------------------
# Parity: batchable Meta UniqueConstraint alongside a CheckConstraint
# ---------------------------------------------------------------------------


class TestUniqueAndCheckParity:
    """A field-based ``UniqueConstraint`` is batched; the ``CheckConstraint``
    next to it stays on Django's per-form path. Both must match stock."""

    def test_add_without_collision_is_valid(self):
        _assert_parity(
            UniqueAndCheckPair,
            ["left", "right"],
            _data([{"left": "a", "right": "1"}, {"left": "a", "right": "2"}]),
        )

    def test_unique_collision_matches_stock(self):
        UniqueAndCheckPair.objects.create(left="a", right="1")
        _assert_parity(
            UniqueAndCheckPair,
            ["left", "right"],
            _data([{"left": "a", "right": "1"}, {"left": "b", "right": "2"}]),
        )

    def test_check_violation_matches_stock(self):
        # left="BAD" trips the CheckConstraint, which is never batched.
        _assert_parity(
            UniqueAndCheckPair,
            ["left", "right"],
            _data([{"left": "BAD", "right": "1"}, {"left": "ok", "right": "2"}]),
        )

    def test_unique_and_check_violations_together_match_stock(self):
        UniqueAndCheckPair.objects.create(left="a", right="1")
        _assert_parity(
            UniqueAndCheckPair,
            ["left", "right"],
            _data([{"left": "a", "right": "1"}, {"left": "BAD", "right": "9"}]),
        )


class TestMultiCheckParity:
    """Two ``CheckConstraint`` s evaluated in one batched round trip must
    surface byte-for-byte what stock per-form validation does: each message,
    each code, ``__all__`` placement, and ``Meta`` declaration order."""

    def test_no_violation_is_valid(self):
        _assert_parity(
            MultiCheck,
            ["left", "right"],
            _data([{"left": "ok", "right": "ok"}, {"left": "fine", "right": "fine"}]),
        )

    def test_first_check_violation_matches_stock(self):
        _assert_parity(
            MultiCheck,
            ["left", "right"],
            _data([{"left": "BAD", "right": "ok"}, {"left": "ok", "right": "ok"}]),
        )

    def test_second_check_custom_message_matches_stock(self):
        _assert_parity(
            MultiCheck,
            ["left", "right"],
            _data([{"left": "ok", "right": "BAD"}]),
        )

    def test_both_checks_violation_order_matches_stock(self):
        # One row trips both checks; the two messages must land in __all__ in
        # Meta declaration order (left check, then right check).
        _assert_parity(
            MultiCheck,
            ["left", "right"],
            _data([{"left": "BAD", "right": "BAD"}]),
        )

    def test_mixed_rows_match_stock(self):
        _assert_parity(
            MultiCheck,
            ["left", "right"],
            _data(
                [
                    {"left": "BAD", "right": "ok"},
                    {"left": "ok", "right": "ok"},
                    {"left": "ok", "right": "BAD"},
                    {"left": "BAD", "right": "BAD"},
                ],
            ),
        )


class TestConstraintOrderParity:
    """``Meta.constraints`` declaration order must survive batching.

    A check batched in one pass and a unique batched in another must still
    interleave their ``__all__`` messages in the order stock Django emits them.
    """

    def test_check_before_unique_order_matches_stock(self):
        # note=BAD trips the check (declared first); (a, 1) trips the unique
        # (declared second). Stock lists check then unique in __all__.
        CheckThenUnique.objects.create(left="a", right="1", note="ok")
        _assert_parity(
            CheckThenUnique,
            ["left", "right", "note"],
            _data([{"left": "a", "right": "1", "note": "BAD"}]),
        )


# ---------------------------------------------------------------------------
# Parity: non-batchable UniqueConstraints stay on Django's per-form path
# ---------------------------------------------------------------------------


class TestConditionalUniqueParity:
    """A conditional (partial) ``UniqueConstraint`` is not batchable."""

    def test_two_active_rows_collide_like_stock(self):
        ConditionalUnique.objects.create(slug="x", active=True)
        _assert_parity(
            ConditionalUnique,
            ["slug", "active"],
            _data([{"slug": "x", "active": "on"}]),
        )

    def test_inactive_row_does_not_collide_like_stock(self):
        ConditionalUnique.objects.create(slug="x", active=True)
        # The condition is active=True, so an inactive duplicate is allowed.
        _assert_parity(
            ConditionalUnique,
            ["slug", "active"],
            _data([{"slug": "x"}]),  # active unchecked -> False
        )


class TestCustomMessageUniqueParity:
    """A custom ``violation_error_message`` means Django uses
    ``get_violation_error_message`` (not ``unique_error_message``), so the
    constraint is not batchable and the custom text must survive."""

    def test_custom_message_is_preserved_like_stock(self):
        CustomMessageUnique.objects.create(code="taken")
        _assert_parity(
            CustomMessageUnique,
            ["code"],
            _data([{"code": "taken"}]),
        )


# ---------------------------------------------------------------------------
# Efficiency: Meta UniqueConstraint is batched too
# ---------------------------------------------------------------------------


class LenientForm(forms.ModelForm):
    def validate_unique(self):
        pass


class LenientFormworkForm(FormworkModelForm):
    def validate_unique(self):
        pass


class NamedCheck(models.CheckConstraint):
    def validate(self, model, instance, exclude=None, using="default"):
        if instance.note == "BAD":
            raise forms.ValidationError(f"{instance.left} is bad.")


class NamedUnique(models.UniqueConstraint):
    def validate(self, model, instance, exclude=None, using="default"):
        raise forms.ValidationError(f"{instance.left} is taken.")


class TestOwnChecksParity:
    """The checks that a project writes itself run as Django runs them."""

    ROWS = _data([{"left": "a", "right": "b", "note": "BAD"}, {"left": "c", "right": "d", "note": ""}])
    FIELDS = ("left", "right", "note")

    def test_overridden_checks_of_the_model(self, monkeypatch):
        def validate_unique(self, exclude=None):
            raise forms.ValidationError({"right": f"{self.left} is taken."})

        def validate_constraints(self, exclude=None):
            raise forms.ValidationError(f"{self.left} is not allowed.")

        monkeypatch.setattr(CheckThenUnique, "validate_unique", validate_unique)
        monkeypatch.setattr(CheckThenUnique, "validate_constraints", validate_constraints)

        _assert_parity(CheckThenUnique, self.FIELDS, self.ROWS)

    def test_overridden_check_of_the_form(self):
        UniqueCode.objects.create(code="TAKEN")
        data = _data([{"code": "TAKEN"}, {"code": "FREE"}])

        for form, factory in [
            (LenientForm, modelformset_factory),
            (LenientFormworkForm, formwork_modelformset_factory),
        ]:
            assert factory(UniqueCode, form=form, fields=["code"], extra=0)(data).is_valid()

    @pytest.mark.parametrize(
        "constraint",
        [
            NamedCheck(condition=~models.Q(note="BAD"), name="named_check"),
            NamedUnique(fields=["left", "right"], name="named_unique"),
            models.CheckConstraint(condition=models.Q(note__in=[]), name="no_note"),
            models.CheckConstraint(condition=~models.Q(note__in=[]), name="any_note"),
        ],
        ids=lambda constraint: constraint.name,
    )
    def test_constraint(self, monkeypatch, constraint):
        monkeypatch.setattr(CheckThenUnique._meta, "constraints", [constraint])

        _assert_parity(CheckThenUnique, self.FIELDS, self.ROWS)

    @pytest.mark.parametrize("kind", ["unique", "constraint"])
    def test_unique_json(self, monkeypatch, kind):
        """``1`` and ``true`` are two JSON values that Python counts as equal."""
        Item.objects.create(name="Lamp", category=Category.objects.create(name="Kitchen"), data={"on": 1})
        if kind == "constraint":
            constraint = models.UniqueConstraint(fields=["data"], name="unique_data")
            monkeypatch.setattr(Item._meta, "constraints", [constraint])
        else:
            monkeypatch.setattr(Item._meta.get_field("data"), "_unique", True)
        rows = [{"name": "Kettle", "data": data} for data in ('{"on": 1}', '{"on": true}', '{"on": 2}', "")]

        _assert_parity(Item, ["name", "data"], _data(rows))


class TestMetaConstraintEfficiency:
    def _our(self, model, fields, rows):
        cls = formwork_modelformset_factory(model, fields=fields, extra=0)
        return cls(_data(rows), queryset=model.objects.none())

    def _stock(self, model, fields, rows):
        cls = modelformset_factory(model, fields=fields, extra=0)
        return cls(_data(rows), queryset=model.objects.none())

    def test_constraint_pair_queries_are_constant_in_form_count(self):
        small = [{"left": f"L{i}", "right": f"R{i}"} for i in range(3)]
        big = [{"left": f"L{i}", "right": f"R{i}"} for i in range(12)]

        with CaptureQueriesContext(connection) as q_small:
            assert self._our(ConstraintPair, ["left", "right"], small).is_valid()
        with CaptureQueriesContext(connection) as q_big:
            assert self._our(ConstraintPair, ["left", "right"], big).is_valid()

        assert len(q_small.captured_queries) == len(q_big.captured_queries)

    def test_constraint_pair_uses_fewer_queries_than_stock(self):
        rows = [{"left": f"L{i}", "right": f"R{i}"} for i in range(12)]

        with CaptureQueriesContext(connection) as q_ours:
            assert self._our(ConstraintPair, ["left", "right"], rows).is_valid()
        with CaptureQueriesContext(connection) as q_stock:
            assert self._stock(ConstraintPair, ["left", "right"], rows).is_valid()

        assert len(q_ours.captured_queries) < len(q_stock.captured_queries)

    def test_unique_part_is_batched_even_next_to_a_check(self):
        # Both the unique part and the check are batched, so we beat stock's
        # several-queries-per-form by a wide margin.
        rows = [{"left": f"L{i}", "right": f"R{i}"} for i in range(12)]

        with CaptureQueriesContext(connection) as q_ours:
            assert self._our(UniqueAndCheckPair, ["left", "right"], rows).is_valid()
        with CaptureQueriesContext(connection) as q_stock:
            assert self._stock(UniqueAndCheckPair, ["left", "right"], rows).is_valid()

        assert len(q_ours.captured_queries) < len(q_stock.captured_queries)


# ---------------------------------------------------------------------------
# Efficiency: CheckConstraints are batched into one round trip
# ---------------------------------------------------------------------------


class TestCheckBatchingEfficiency:
    def _our(self, model, fields, rows):
        cls = formwork_modelformset_factory(model, fields=fields, extra=0)
        return cls(_data(rows), queryset=model.objects.none())

    def _stock(self, model, fields, rows):
        cls = modelformset_factory(model, fields=fields, extra=0)
        return cls(_data(rows), queryset=model.objects.none())

    def test_multi_check_queries_are_constant_in_form_count(self):
        small = [{"left": f"L{i}", "right": f"R{i}"} for i in range(3)]
        big = [{"left": f"L{i}", "right": f"R{i}"} for i in range(12)]

        with CaptureQueriesContext(connection) as q_small:
            assert self._our(MultiCheck, ["left", "right"], small).is_valid()
        with CaptureQueriesContext(connection) as q_big:
            assert self._our(MultiCheck, ["left", "right"], big).is_valid()

        assert len(q_small.captured_queries) == len(q_big.captured_queries)

    def test_multi_check_uses_fewer_queries_than_stock(self):
        rows = [{"left": f"L{i}", "right": f"R{i}"} for i in range(12)]

        with CaptureQueriesContext(connection) as q_ours:
            assert self._our(MultiCheck, ["left", "right"], rows).is_valid()
        with CaptureQueriesContext(connection) as q_stock:
            assert self._stock(MultiCheck, ["left", "right"], rows).is_valid()

        assert len(q_ours.captured_queries) < len(q_stock.captured_queries)

    def test_unique_and_check_queries_are_constant_in_form_count(self):
        small = [{"left": f"L{i}", "right": f"R{i}"} for i in range(3)]
        big = [{"left": f"L{i}", "right": f"R{i}"} for i in range(12)]

        with CaptureQueriesContext(connection) as q_small:
            assert self._our(UniqueAndCheckPair, ["left", "right"], small).is_valid()
        with CaptureQueriesContext(connection) as q_big:
            assert self._our(UniqueAndCheckPair, ["left", "right"], big).is_valid()

        assert len(q_small.captured_queries) == len(q_big.captured_queries)


# ---------------------------------------------------------------------------
# Non-batchable: GeneratedField and custom-collation unique constraints
# ---------------------------------------------------------------------------


class GeneratedItem(models.Model):
    """Unique constraint covering a GeneratedField; must not be batched."""

    base = models.CharField(max_length=50)
    upper = models.GeneratedField(
        expression=Upper("base"),
        output_field=models.CharField(max_length=50),
        db_persist=True,
    )

    class Meta:
        app_label = "e2e"
        constraints = [models.UniqueConstraint(fields=["upper"], name="uq_generated_item_upper")]

    def __str__(self):
        return self.base


class CollatedItem(models.Model):
    """Unique constraint over a custom-collation field; must not be batched."""

    code = models.CharField(max_length=50, db_collation="NOCASE")

    class Meta:
        app_label = "e2e"
        constraints = [models.UniqueConstraint(fields=["code"], name="uq_collated_item_code")]

    def __str__(self):
        return self.code


def test_plain_unique_constraint_is_batchable():
    """Control: a plain field-based UniqueConstraint stays on the batched path."""
    constraint = ConstraintPair._meta.constraints[0]
    assert FormworkBaseModelFormSet._is_batchable_unique(constraint, ConstraintPair) is True


def test_generated_field_unique_constraint_is_not_batchable():
    """Stock validate substitutes the DB expression, so batching must bail out."""
    constraint = GeneratedItem._meta.constraints[0]
    assert FormworkBaseModelFormSet._is_batchable_unique(constraint, GeneratedItem) is False


def test_custom_collation_unique_constraint_is_not_batchable():
    """Python equality cannot replay a case-insensitive column collation."""
    constraint = CollatedItem._meta.constraints[0]
    assert FormworkBaseModelFormSet._is_batchable_unique(constraint, CollatedItem) is False


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(connection.vendor != "sqlite", reason="NOCASE is a SQLite collation")
def test_collated_unique_collision_matches_stock():
    """A case-insensitive duplicate must raise exactly what stock raises."""
    with connection.schema_editor() as editor:
        editor.create_model(CollatedItem)
    try:
        CollatedItem.objects.create(code="taken")
        _assert_parity(CollatedItem, ["code"], _data([{"code": "TAKEN"}]))
    finally:
        with connection.schema_editor() as editor:
            editor.delete_model(CollatedItem)


# ---------------------------------------------------------------------------
# Fallback: a failing batched unique prefetch degrades to per-form checks
# ---------------------------------------------------------------------------


def _raise_database_error(*args, **kwargs):
    """Stand-in for a batched prefetch that exceeds backend limits."""
    raise DatabaseError("simulated oversized batched query")


def test_unique_prefetch_database_error_falls_back_to_stock_errors(monkeypatch):
    """Classic unique checks must survive a failing batched prefetch."""
    UniqueCode.objects.create(code="TAKEN", label="seed")
    data = _data([{"code": "TAKEN", "label": "x"}, {"code": "FREE", "label": "y"}])
    stock_cls = modelformset_factory(UniqueCode, fields=["code", "label"], extra=0)
    stock = stock_cls(data, queryset=UniqueCode.objects.all())
    assert stock.is_valid() is False

    monkeypatch.setattr(QuerySet, "values_list", _raise_database_error)
    our_cls = formwork_modelformset_factory(UniqueCode, fields=["code", "label"], extra=0)
    ours = our_cls(data, queryset=UniqueCode.objects.all())
    assert ours.is_valid() is False
    assert _errors_repr(ours) == _errors_repr(stock)


def test_meta_unique_prefetch_database_error_falls_back_to_constraint_validate(monkeypatch):
    """Meta UniqueConstraints must survive a failing batched prefetch."""
    ConstraintPair.objects.create(left="a", right="1")
    data = _data([{"left": "a", "right": "1"}, {"left": "b", "right": "2"}])
    stock_cls = modelformset_factory(ConstraintPair, fields=["left", "right"], extra=0)
    stock = stock_cls(data, queryset=ConstraintPair.objects.all())
    assert stock.is_valid() is False

    monkeypatch.setattr(QuerySet, "values_list", _raise_database_error)
    our_cls = formwork_modelformset_factory(ConstraintPair, fields=["left", "right"], extra=0)
    ours = our_cls(data, queryset=ConstraintPair.objects.all())
    assert ours.is_valid() is False
    assert _errors_repr(ours) == _errors_repr(stock)


# ---------------------------------------------------------------------------
# The rows that the forms post for a relation
# ---------------------------------------------------------------------------


class _NorthernCityForm(FormworkModelForm):
    region = forms.ModelChoiceField(queryset=Region.objects.filter(name__startswith="North"))

    class Meta:
        model = City
        fields = ["name", "region"]


class _AnyRegionCityForm(FormworkModelForm):
    region = forms.ModelChoiceField(queryset=Region.objects.all())

    class Meta:
        model = City
        fields = ["name", "region"]


def _cities(rows: list[str], *, stock: bool = False, **factory_kw: Any) -> Any:
    factory = modelformset_factory if stock else formwork_modelformset_factory
    cls = factory(City, fields=["name", "region"], extra=0, **factory_kw)
    return cls(
        _data([{"name": f"City {i}", "region": region} for i, region in enumerate(rows)]), queryset=City.objects.none()
    )


def test_relation_lookups_are_constant_in_form_count():
    north, south = Region.objects.create(name="North"), Region.objects.create(name="South")
    regions = [str(north.pk), str(south.pk)]

    with CaptureQueriesContext(connection) as q_small:
        assert not _cities([*regions[:1], "abc"]).is_valid()
    with CaptureQueriesContext(connection) as q_big:
        assert not _cities([*regions * 6, "abc"]).is_valid()

    assert len(q_small.captured_queries) == len(q_big.captured_queries)


@pytest.mark.parametrize(
    ("form", "model_limit"),
    [(None, None), (_NorthernCityForm, None), (_AnyRegionCityForm, {"name__startswith": "North"})],
    ids=["model-field", "limited-form-queryset", "limited-model-field"],
)
def test_relation_values_clean_as_in_stock(form, model_limit, monkeypatch):
    if model_limit:
        monkeypatch.setattr(City._meta.get_field("region").remote_field, "limit_choices_to", model_limit)
    north, south = Region.objects.create(name="North"), Region.objects.create(name="South")
    rows = [
        *[str(north.pk), str(south.pk), str(north.pk), "", "999", "abc", f" {north.pk}", f"0{south.pk}", "1\x00"],
        *["9" * 20, "-" + "9" * 20],
    ]
    factory_kw = {"form": form} if form else {}

    stock, ours = _cities(rows, stock=True, **factory_kw), _cities(rows, **factory_kw)

    assert stock.is_valid() == ours.is_valid()
    assert _errors_repr(stock) == _errors_repr(ours)
    assert [f.cleaned_data.get("region") for f in stock] == [f.cleaned_data.get("region") for f in ours]


class Place(models.Model):
    name = models.CharField(max_length=50)

    class Meta:
        app_label = "e2e"

    def __str__(self):
        return self.name


class Harbor(Place):
    class Meta:
        app_label = "e2e"

    def __str__(self):
        return f"Harbor {self.name}"


class Lighthouse(models.Model):
    place = models.OneToOneField(Place, models.CASCADE, primary_key=True)

    class Meta:
        app_label = "e2e"

    def __str__(self):
        return f"Lighthouse {self.place_id}"


class Boat(models.Model):
    name = models.CharField(max_length=50)
    harbor = models.ForeignKey(Harbor, models.CASCADE)
    lighthouse = models.ForeignKey(Lighthouse, models.CASCADE)

    class Meta:
        app_label = "e2e"

    def __str__(self):
        return self.name


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("left_out", [False, True])
def test_a_related_row_is_found_by_a_key_that_is_a_relation_itself(left_out):
    """The key of an inherited model is the link to its parent."""
    tables = [Place, Harbor, Lighthouse, Boat]
    with connection.schema_editor() as editor:
        for model in tables:
            editor.create_model(model)
    try:
        harbor = Harbor.objects.create(name="Kiel")
        lighthouse = Lighthouse.objects.create(place=Place.objects.create(name="Westerhever"))
        relations = {"harbor": str(harbor.pk), "lighthouse": str(lighthouse.pk)}
        cells = {UNCHANGED_INPUT_NAME: " ".join(relations)} if left_out else relations
        formset_class = formwork_modelformset_factory(Boat, fields=["name", *relations], extra=0)
        counts = []
        for _ in range(2):
            boat = Boat.objects.create(name="Ida", harbor=harbor, lighthouse=lighthouse)
            rows = [{"id": str(pk), "name": "Uwe", **cells} for pk in range(1, boat.pk + 1)]
            formset = formset_class(_data(rows, initial=len(rows)))
            with CaptureQueriesContext(connection) as captured:
                assert formset.is_valid(), formset.errors
            counts.append(len(captured))
            found = [(form.cleaned_data["harbor"], form.cleaned_data["lighthouse"]) for form in formset]
            assert found == [(harbor, lighthouse)] * len(rows)

        assert counts[0] == counts[1]
    finally:
        with connection.schema_editor() as editor:
            for model in reversed(tables):
                editor.delete_model(model)


def test_each_form_gets_its_own_instance_of_a_posted_row():
    north = Region.objects.create(name="North")

    formset = _cities([str(north.pk), str(north.pk)])

    assert formset.is_valid()
    assert formset.forms[0].cleaned_data["region"] is not formset.forms[1].cleaned_data["region"]
