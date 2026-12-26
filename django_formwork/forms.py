"""Convenience form base classes with DaisyUI integration.

:class:`FormworkForm` and :class:`FormworkModelForm` use
:class:`~django_formwork.renderers.FormworkRenderer` so that both
``{{ form }}`` and ``{{ field.as_field_group }}`` produce DaisyUI-styled
markup.  The templates carry the DaisyUI classes and ``formwork.css`` the
rest; :class:`~django_formwork.boundfield.FormworkBoundField` adds the ARIA
attributes at render time.

Using ``FORM_RENDERER = "django_formwork.FormworkRenderer"`` in settings
is preferred over these base classes (it applies to *all* forms), but
these are useful when you want formwork styling on specific forms only.

Both classes register the server search of each field whose widget takes a
``search_queryset`` when the class is created, so a single
``include("django_formwork.urls")`` serves every search.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Mapping
from contextlib import contextmanager, nullcontext, suppress
from functools import cached_property
from itertools import chain
from typing import TYPE_CHECKING, Any, Self, TypeVar

from asgiref.sync import sync_to_async
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured, ObjectDoesNotExist, ValidationError
from django.core.files import File
from django.db.models import F, JSONField, Model, QuerySet
from django.db.models import fields as model_fields
from django.forms import FileField, Form, ModelForm, MultiValueField
from django.forms.forms import DeclarativeFieldsMetaclass
from django.forms.formsets import DELETION_FIELD_NAME
from django.forms.models import (
    BaseModelForm,
    InlineForeignKeyField,
    ModelChoiceField,
    ModelChoiceIteratorValue,
    ModelFormMetaclass,
    construct_instance,
)
from django.utils.formats import localize
from django.utils.html import format_html
from django.utils.safestring import mark_safe
from django.utils.text import Truncator
from django.utils.translation import gettext as _

from django_formwork.async_forms import AsyncFormMixin, AsyncModelFormMixin, run_method
from django_formwork.boundfield import FormworkBoundField
from django_formwork.fields import DisplayField
from django_formwork.renderers import FormworkRenderer, formwork_renderer
from django_formwork.search import register_form_searches

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Generator

    from django.forms import BoundField, Widget
    from django.utils.safestring import SafeString

__all__ = [
    "FormworkForm",
    "FormworkFormMetaclass",
    "FormworkModelForm",
    "FormworkModelFormMetaclass",
]

_M = TypeVar("_M", bound=Model)

#: The values of ``error_display`` and ``help_display``.
_DISPLAY_CHOICES = ("auto", "inline", "tooltip")

#: The values of ``unchanged_cells`` and ``FORMWORK_UNCHANGED_CELLS``.
_UNCHANGED_CELLS_CHOICES = ("validate", "trust")

#: Hidden input carrying the form prefix so the save endpoint can rebind the
#: same field namespace the row was rendered with.
PREFIX_INPUT_NAME = "_formwork_prefix"

#: Hidden input of a saved table row. formwork-core.js leaves out each cell that did not change and names its field
#: here. The server cleans the stored value of such a field.
UNCHANGED_INPUT_NAME = "_formwork_unchanged"

#: How much of a stored value its error message quotes.
_QUOTE_LENGTH = 50


def unchanged_cells_setting() -> str:
    """``FORMWORK_UNCHANGED_CELLS``, for each form whose ``Meta`` does not set ``unchanged_cells``."""
    value = getattr(settings, "FORMWORK_UNCHANGED_CELLS", "validate")
    if value not in _UNCHANGED_CELLS_CHOICES:
        msg = f"FORMWORK_UNCHANGED_CELLS must be one of {_UNCHANGED_CELLS_CHOICES}, got {value!r}"
        raise ImproperlyConfigured(msg)
    return value


def _holds_password(widget: Widget) -> bool:
    """Whether ``widget`` is a password input or wraps one."""
    parts = [getattr(widget, "widget", None), *getattr(widget, "widgets", ())]
    return getattr(widget, "input_type", None) == "password" or any(_holds_password(part) for part in parts if part)


def read_unchanged_cells(form: Any) -> None:  # noqa: ANN401
    """Let ``form`` read the marker of its unchanged cells: a formwork table rendered its row."""
    form._formwork_in_table = True  # noqa: SLF001
    # A form whose __init__() reads changed_data has these without the marker.
    for name in ("changed_data", "_unchanged_fields"):
        form.__dict__.pop(name, None)


def _constraint_fields(model: Any, constraint: Any) -> set[str]:  # noqa: ANN401
    """The names of the model fields that ``constraint`` reads."""
    expressions = [
        # An ExclusionConstraint pairs each expression with its operator.
        expression[0] if isinstance(expression, list | tuple) else expression
        for expression in getattr(constraint, "expressions", ())
    ]
    expressions += [*getattr(constraint, "fields", ()), getattr(constraint, "condition", None)]
    names: set[str] = set()
    while expressions:
        expression = expressions.pop()
        for name, *_lookups in model._get_expr_references(F(expression) if isinstance(expression, str) else expression):  # noqa: SLF001
            field = model._meta.pk if name == "pk" else model._meta.get_field(name)  # noqa: SLF001
            if field.name not in names:
                names.add(field.name)
                expressions += [field.expression] if field.generated else []
    return names


def _check_meta(cls: type) -> None:
    """Fail at import on a ``Meta`` option that would otherwise fail per request or not at all."""
    meta = getattr(cls, "Meta", None)
    for option, choices in (
        ("error_display", _DISPLAY_CHOICES),
        ("help_display", _DISPLAY_CHOICES),
        ("unchanged_cells", _UNCHANGED_CELLS_CHOICES),
    ):
        value = getattr(meta, option, choices[0])
        if value not in choices:
            msg = f"{cls.__name__}.Meta.{option} must be one of {choices}, got {value!r}"
            raise ImproperlyConfigured(msg)
    # Only where Meta sets it: a factory-built subclass can narrow the fields an inherited list names.
    mandatory = vars(meta).get("mandatory", ()) if meta is not None else ()
    if isinstance(mandatory, str):
        msg = f"{cls.__name__}.Meta.mandatory must be a list of field names, not the string {mandatory!r}."
        raise ImproperlyConfigured(msg)
    if unknown := sorted(set(mandatory) - set(getattr(cls, "base_fields", {}))):
        msg = (
            f"{cls.__name__}.Meta.mandatory names {unknown}, which the form does not declare. "
            f"Add a field built in __init__ to self.mandatory there."
        )
        raise ImproperlyConfigured(msg)
    model = getattr(getattr(cls, "_meta", None), "model", None)
    if getattr(meta, "validate_dirty_only", False) and model is not None and not hasattr(model, "get_dirty_fields"):
        msg = (
            f"{cls.__name__} has validate_dirty_only=True but {model.__name__} does not provide "
            f"get_dirty_fields(). Inherit from django_formwork.FormworkModel (or mix in "
            f"filthyfields.DirtyFieldsMixin) on the model."
        )
        raise ImproperlyConfigured(msg)


class FormworkFormMetaclass(DeclarativeFieldsMetaclass):
    """Checks the ``Meta`` options and registers each field's server search at class creation."""

    def __new__(mcs, name: str, bases: tuple[type, ...], attrs: dict[str, Any], **kwargs: Any) -> type:
        cls = super().__new__(mcs, name, bases, attrs, **kwargs)
        _check_meta(cls)
        register_form_searches(cls)
        return cls


class FormworkModelFormMetaclass(ModelFormMetaclass):
    """Checks the ``Meta`` options and registers each field's server search at class creation."""

    def __new__(mcs, name: str, bases: tuple[type, ...], attrs: dict[str, Any], **kwargs: Any) -> type:
        cls = super().__new__(mcs, name, bases, attrs, **kwargs)
        _check_meta(cls)
        register_form_searches(cls)
        return cls


class _DisplayFormMixin:
    """Form-level choice of where field errors and help texts render: ``auto``, ``inline`` or ``tooltip``.

    ``error_display="auto"`` resolves per field in ``formwork/forms/field.html``: inline when the field shows its
    help text under it, a tooltip when it does not. ``help_display="auto"`` resolves per layout: a tooltip on the
    label in ``as_compact()``, under the field in the others.
    """

    def __init__(
        self, *args: Any, error_display: str | None = None, help_display: str | None = None, **kwargs: Any
    ) -> None:
        meta = getattr(type(self), "Meta", None)
        if error_display is None:
            error_display = getattr(meta, "error_display", "auto")
        if help_display is None:
            help_display = getattr(meta, "help_display", "auto")
        for option, value in (("error_display", error_display), ("help_display", help_display)):
            if value not in _DISPLAY_CHOICES:
                msg = f"{option} must be one of {_DISPLAY_CHOICES}, got {value!r}"
                raise ImproperlyConfigured(msg)
        self.error_display: str = error_display
        self.help_display: str = help_display
        super().__init__(*args, **kwargs)


class _MandatoryFormMixin:
    """Fields a later step such as publish needs, though a save takes them empty.

    ``Meta.mandatory`` seeds ``self.mandatory`` before ``Form.__init__``, so a
    subclass adds data-dependent names after its own ``super().__init__()``.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        meta = getattr(type(self), "Meta", None)
        self.mandatory: set[str] = set(getattr(meta, "mandatory", ()))
        super().__init__(*args, **kwargs)


class _DirtyOnlyFormMixin:
    """Skip field-level validation for fields the user didn't change.

    When ``validate_dirty_only`` is on (via ``Meta.validate_dirty_only = True``
    or the ``__init__`` kwarg), ``_clean_fields`` / ``_aclean_fields`` skip
    fields where ``BoundField._has_changed()`` returns False (the per-field
    machinery behind ``Form.changed_data``) and carry the bound field's
    ``initial`` value through to ``cleaned_data``.  ``clean_<name>`` methods
    are skipped for those fields too.  A field the post leaves out (the
    widget's ``value_omitted_from_data()``) counts as unchanged, so a form
    can post only the fields that differ from the render.

    One consequence to know about: for an unchanged field, ``cleaned_data``
    holds ``BoundField.initial`` rather than the field's cleaned Python value.
    For a relational field on a model form that difference shows: ``initial``
    is the raw pk (from ``model_to_dict``), whereas a normal clean would put
    the related instance there.  On an edit this does not affect saving: the
    model-form mixin excludes unchanged fields from ``construct_instance``
    (see ``_dirty_construct_exclude``), so the stored relation is left
    untouched.  Expect a pk in ``cleaned_data[<relation>]`` for a field the
    user left alone, not an instance.  A model form that creates an object
    ignores the flag: it has no stored values to keep.

    Without the flag, a saved table row still names its unchanged cells in
    ``UNCHANGED_INPUT_NAME``.  A model form cleans their stored values like
    Django cleans a disabled field (see ``_clean_field``).
    """

    if TYPE_CHECKING:
        _bound_items: Any
        cleaned_data: dict[str, Any]
        add_error: Any
        add_prefix: Any
        data: Any
        files: Any
        fields: Any
        is_bound: bool

    def __init__(self, *args: Any, validate_dirty_only: bool | None = None, **kwargs: Any) -> None:
        if validate_dirty_only is None:
            meta = getattr(type(self), "Meta", None)
            validate_dirty_only = bool(getattr(meta, "validate_dirty_only", False))
        self._validate_dirty_only: bool = validate_dirty_only
        super().__init__(*args, **kwargs)

    @property
    def _skips_unchanged(self) -> bool:
        """Whether ``validate_dirty_only`` applies to this form."""
        return self._validate_dirty_only

    def _stored_cells(self) -> frozenset[str]:
        """The fields a table row can name as unchanged and leave out. A plain form has no stored values to keep."""
        return frozenset()

    def _keepable_fields(self) -> frozenset[str]:
        """``_stored_cells()`` for the row of a formwork table. Any other form ignores the marker."""
        return self._stored_cells() if getattr(self, "_formwork_in_table", False) else frozenset()

    @cached_property
    def _unchanged_fields(self) -> frozenset[str]:
        """The fields the post names as unchanged. Read on first use, after a formset added its fields."""
        key = self.add_prefix(UNCHANGED_INPUT_NAME)
        if not self.is_bound or key not in self.data:
            return frozenset()
        getlist = getattr(self.data, "getlist", None)
        posted = getlist(key) if getlist is not None else self.data[key]
        names = {name for value in ([posted] if isinstance(posted, str) else posted) for name in value.split()}
        return self._keepable_fields() & names if names else frozenset()

    @cached_property
    def changed_data(self) -> list[str]:
        """Django's ``changed_data`` without the fields the post names as unchanged: their values are not in it."""
        unchanged = self._unchanged_fields
        return [name for name, bf in self._bound_items() if name not in unchanged and bf._has_changed()]  # noqa: SLF001

    def _unchanged(self, bf: BoundField) -> bool:
        """Whether ``validate_dirty_only`` skips the field."""
        if bf.name in self._unchanged_fields:
            return True
        omitted = bf.field.widget.value_omitted_from_data(self.data, self.files, bf.html_name)
        return omitted or not bf._has_changed()  # type: ignore[attr-defined]  # noqa: SLF001

    def _clean_field(self, bf: BoundField) -> Any:  # noqa: ANN401
        """The field's cleaned value, before ``clean_<name>()``."""
        field: Any = bf.field
        return field._clean_bound_field(bf)  # noqa: SLF001

    def _drop_display_fields(self) -> None:
        for name, field in self.fields.items():
            if isinstance(field, DisplayField):
                self.cleaned_data.pop(name, None)

    def _clean_fields(self) -> None:
        if not self._skips_unchanged and not self._unchanged_fields:
            super()._clean_fields()  # type: ignore[misc]
            self._drop_display_fields()
            return
        for name, bf in self._bound_items():
            field = bf.field
            if isinstance(field, DisplayField):
                continue
            if self._skips_unchanged and self._unchanged(bf):
                self.cleaned_data[name] = bf.initial
                continue
            try:
                self.cleaned_data[name] = self._clean_field(bf)
                method = getattr(self, f"clean_{name}", None)
                if method is not None:
                    self.cleaned_data[name] = method()
            except ValidationError as e:
                self.add_error(name, e)

    async def _aclean_fields(self) -> None:
        if not self._skips_unchanged and not self._unchanged_fields:
            await super()._aclean_fields()  # type: ignore[misc]
            self._drop_display_fields()
            return
        for name, bf in self._bound_items():
            field = bf.field
            if isinstance(field, DisplayField):
                continue
            if self._skips_unchanged and self._unchanged(bf):
                self.cleaned_data[name] = bf.initial
                continue
            try:
                # A field's clean() may hit the ORM (e.g. ModelChoiceField
                # resolving a FK), so run it off the event loop.
                self.cleaned_data[name] = await sync_to_async(self._clean_field)(bf)
                method = getattr(self, f"clean_{name}", None)
                if method is not None:
                    self.cleaned_data[name] = await run_method(method)
            except ValidationError as e:
                self.add_error(name, e)


class StoredRowMixin:
    """The stored values of a saved formset row that the post leaves alone."""

    #: Set by ``read_unchanged_cells()``. On any other form, a user could post the marker to keep a value that
    #: ``clean()`` resets.
    _formwork_in_table = False
    #: Set by a formwork formset: loads the related rows of a foreign key for all its forms.
    _load_related: Callable[..., None] | None = None

    if TYPE_CHECKING:
        instance: Any
        fields: Any
        is_bound: bool
        empty_permitted: bool
        has_changed: Callable[[], bool]
        _bound_items: Any
        _errors: Any
        _meta: Any

    def full_clean(self) -> None:
        super().full_clean()  # type: ignore[misc]
        if self._is_left_alone:
            # Django gives a form without a change no data. The property below reads the stored row instead.
            self.__dict__.pop("cleaned_data", None)

    @property
    def _is_left_alone(self) -> bool:
        """Whether this is a saved row whose post changes nothing: it is neither validated nor saved."""
        return (
            self._formwork_in_table
            and self.is_bound
            and self.empty_permitted
            and not self.instance._state.adding  # noqa: SLF001
            and not self.has_changed()
        )

    def _read_stored(self) -> dict[str, Any]:
        """The stored values of a row left alone, so that a formset's ``clean()`` can go over all rows.

        Built on first use, as it can load related rows. Any other form gets the attribute that Django sets.
        """
        if self._errors is None or not self._is_left_alone:
            msg = f"{type(self).__name__!r} object has no attribute 'cleaned_data'"
            raise AttributeError(msg)
        assigned = self._assigned_fields()
        stored: dict[str, Any] = {}
        for name, bf in self._bound_items():
            field = bf.field
            if isinstance(field, DisplayField):
                continue
            if isinstance(field, InlineForeignKeyField):
                stored[name] = field.parent_instance
            elif name in assigned:
                stored[name] = self._stored_value(bf)
            elif name == self.instance._meta.pk.name and isinstance(field, ModelChoiceField):  # noqa: SLF001
                stored[name] = self.instance
            else:
                stored[name] = bf.initial
                # A field of the form alone, such as Delete.
                with suppress(ValidationError):
                    stored[name] = field.to_python(bf.initial)
        return stored

    if not TYPE_CHECKING:  # Django's stubs declare a plain attribute.
        cleaned_data = cached_property(_read_stored)

    def _assigned_fields(self) -> set[str]:
        """The model fields that the form reads from its instance and writes to it."""
        opts = self.instance._meta  # noqa: SLF001
        assigned = {f.name for f in chain(opts.concrete_fields, opts.many_to_many) if f.editable and not f.primary_key}
        if self._meta.fields is not None:
            assigned.intersection_update(self._meta.fields)
        return assigned.difference(self._meta.exclude or ())

    def _stored_value(self, bf: BoundField) -> Any:  # noqa: ANN401
        """The stored value as ``cleaned_data`` holds it: the related rows for a relation, ``None`` for one gone."""
        f = self.instance._meta.get_field(bf.name)  # noqa: SLF001
        if f.many_to_many:
            return getattr(self.instance, f.name).all()
        if not f.is_relation:
            return bf.initial
        if self._load_related is not None and not f.is_cached(self.instance):
            self._load_related(f.name, changed=self.has_changed())
        try:
            return getattr(self.instance, f.name)
        except ObjectDoesNotExist:
            return None


class _DirtyOnlyModelFormMixin(StoredRowMixin, _DirtyOnlyFormMixin):
    """Extend dirty-only to ``_post_clean`` / ``_apost_clean``.

    Requires the bound instance to provide ``get_dirty_fields()`` when
    ``validate_dirty_only`` is on (via :class:`~django_formwork.FormworkModel`
    or any direct mix of ``filthyfields.DirtyFieldsMixin``).

    It also cleans the cells that a table row's post names as unchanged: their
    stored values pass the same rules as posted ones, and only a value that
    ``clean_<name>()`` or ``clean()`` changes is assigned to the instance.
    """

    if TYPE_CHECKING:
        errors: Any
        initial: Any
        instance: Any
        fields: Any
        _meta: Any
        _validate_unique: bool
        _validate_constraints: bool
        _uniqueness_deferred: bool
        _update_errors: Any
        validate_unique: Any
        validate_constraints: Any
        avalidate_unique: Any
        avalidate_constraints: Any
        __getitem__: Any

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        # The cleaned stored value of each named cell, as _comparable() returns it.
        self._stored_values: dict[str, Any] = {}
        self._stored_choice_cache: dict[str, dict[str, tuple[Any, Any]]] = {}
        super().__init__(*args, **kwargs)
        if self._validate_dirty_only and not hasattr(self.instance, "get_dirty_fields"):
            msg = (
                f"{type(self).__name__} has validate_dirty_only=True but "
                f"{type(self.instance).__name__} does not provide get_dirty_fields(). "
                f"Inherit from django_formwork.FormworkModel (or mix in "
                f"filthyfields.DirtyFieldsMixin) on the model."
            )
            raise ImproperlyConfigured(msg)

    @property
    def _skips_unchanged(self) -> bool:
        return self._validate_dirty_only and not self.instance._state.adding  # noqa: SLF001

    def _unchanged(self, bf: BoundField) -> bool:
        return super()._unchanged(bf) and not self._is_suggested(bf)

    def _is_suggested(self, bf: BoundField) -> bool:
        """Whether the post holds the form's own ``initial`` for a model field, which differs from the stored value."""
        if bf.name not in self._assigned_fields() or bf.name not in self.initial:
            return False
        if not bf.field.disabled and bf.field.widget.value_omitted_from_data(self.data, self.files, bf.html_name):
            return False
        # Not bf.initial, which drops the microseconds that the widget does not show.
        initial = self.initial[bf.name]
        if callable(initial):
            initial = bf.initial
        stored = self.instance._meta.get_field(bf.name).value_from_object(self.instance)  # noqa: SLF001
        initial = initial.pk if isinstance(initial, Model) else initial
        return bool(self._comparable(bf.name, initial) != self._comparable(bf.name, stored))

    def _undirty_fields(self) -> tuple[set[str], set[str]]:
        """With ``validate_dirty_only``, the fields whose stored value stays, and those of them that a check reads."""
        if not self._skips_unchanged:
            return set(), set()
        dirty = set(self.instance.get_dirty_fields(check_relationship=True))
        undirty = {f.name for f in self.instance._meta.fields if not f.primary_key} - dirty  # noqa: SLF001
        return undirty, undirty & self._check_members(dirty)

    def _get_validation_exclusions(self) -> set[str]:
        """Django's exclusions, and with ``validate_dirty_only`` every unchanged field.

        An unchanged field that shares a uniqueness check or a constraint with
        a dirty one is kept: Django drops such a check entirely when any member
        is excluded, and the save would then raise an IntegrityError.
        """
        exclude: set[str] = super()._get_validation_exclusions()  # type: ignore[misc]
        undirty, checked = self._undirty_fields()
        return exclude | (undirty - checked)

    def _stored_cells(self) -> frozenset[str]:
        """The model fields of a saved row, whose stored values the server knows.

        A field of the form alone has none, so it always posts its value.
        """
        if self.instance._state.adding:  # noqa: SLF001
            return frozenset()
        assigned = self._assigned_fields()
        return frozenset(
            name
            for name, field in self.fields.items()
            if name in assigned and not field.disabled and not field.widget.is_hidden
        )

    def _check_members(self, dirty: set[str]) -> set[str]:
        """The fields that a uniqueness check or a constraint reads together with a dirty field."""
        opts = self.instance._meta  # noqa: SLF001
        groups: list[set[str]] = [
            set(group)
            for model in (type(self.instance), *opts.all_parents)
            for group in model._meta.unique_together  # noqa: SLF001
        ]
        groups += [
            _constraint_fields(model, constraint)
            for model, constraints in self.instance.get_constraints()
            for constraint in constraints
        ]
        groups += [
            {f.name, paired}
            for f in opts.fields
            for paired in (f.unique_for_date, f.unique_for_month, f.unique_for_year)
            if paired
        ]
        return set().union(*(group for group in groups if group & dirty))

    def _dirty_construct_exclude(self) -> set[str]:
        """The unchanged fields of a stored instance, which ``construct_instance()`` leaves at their stored values.

        The FK descriptor rejects the raw pk that an unchanged relation holds.
        """
        exclude: set[str] = set(self._meta.exclude or ()) | self._unchanged_fields
        if self._skips_unchanged:
            exclude.update(name for name, bf in self._bound_items() if self._unchanged(bf))
        return exclude

    @property
    def _trusts_stored(self) -> bool:
        """Whether a stored value counts as valid even when the field's own checks reject it."""
        mode = getattr(getattr(type(self), "Meta", None), "unchanged_cells", None) or unchanged_cells_setting()
        return mode == "trust"

    def _clean_field(self, bf: BoundField) -> Any:  # noqa: ANN401
        """The cleaned value of the post, or of the stored value for a cell that the post names as unchanged."""
        if bf.name not in self._unchanged_fields:
            return super()._clean_field(bf)
        trusts = self._trusts_stored
        try:
            value = self._clean_stored(bf)
        except ValidationError as e:
            if not trusts:
                raise self._stored_error(bf, e.error_list) from None
            # Read before a rule changes the instance, for the option that shows the value.
            self._stored_choices(bf)
            value = self._stored_value(bf)
        self._stored_values[bf.name] = self._comparable(bf.name, value)
        if isinstance(value, Model | QuerySet | File):
            return value
        # A post gives a new object each time. A rule that changes this one in place must not change the instance's.
        try:
            return copy.deepcopy(value)
        except TypeError, copy.Error:  # Such as a memoryview, PostgreSQL's value of a BinaryField.
            return value

    @staticmethod
    def _clean_stored(bf: BoundField) -> Any:  # noqa: ANN401
        """Clean the stored value as Django does for a disabled field."""
        field: Any = bf.field
        if isinstance(field, FileField):
            # As a post without a new file. A disabled FileField would read the size of the stored file.
            return field.clean(None, bf.initial)
        # A disabled MultiValueField disables its subfields too, in its constructor.
        parts = [field, *field.fields] if isinstance(field, MultiValueField) else [field]
        disabled = [part.disabled for part in parts]
        for part in parts:
            part.disabled = True
        try:
            return field._clean_bound_field(bf)  # noqa: SLF001
        finally:
            for part, value in zip(parts, disabled, strict=True):
                part.disabled = value

    def _comparable(self, name: str, value: Any) -> Any:  # noqa: ANN401
        """``value`` in a form that ``==`` compares."""
        f = self.instance._meta.get_field(name)  # noqa: SLF001
        if f.many_to_many:
            return {getattr(item, "pk", item) for item in value or ()}
        if isinstance(f, JSONField):
            # As in the form field's has_changed(): 1 equals True in Python, but not in JSON.
            with suppress(TypeError, ValueError):
                return json.dumps(value, sort_keys=True, cls=f.encoder)
        return value

    def _kept_fields(self) -> set[str]:
        """The named cells whose values no rule changed: the instance keeps the stored ones."""
        return {
            name
            for name, stored in self._stored_values.items()
            if name not in self.cleaned_data or self._comparable(name, self.cleaned_data[name]) == stored
        }

    def _assign_stored(self, kept: set[str]) -> None:
        """Assign the values that ``clean_<name>()`` or ``clean()`` gave to cells the post names as unchanged."""
        for name in self._stored_values.keys() & self.cleaned_data.keys():
            f = self.instance._meta.get_field(name)  # noqa: SLF001
            value = self.cleaned_data[name]
            if f.many_to_many:
                continue  # _save_m2m() writes these.
            if name not in kept:
                f.save_form_data(self.instance, value)
            elif f.is_relation and isinstance(value, Model) and not f.is_cached(self.instance):
                # The model's clean() finds the related row without a query, as after a full post.
                f.set_cached_value(self.instance, value)

    @contextmanager
    def _naming_stored(self, names: set[str]) -> Generator[None]:
        """Let the model fields' own errors of the kept cells ``names`` name the stored value.

        Those of the model's ``clean()`` are the project's own words, so only ``clean_fields()`` is watched.
        """
        if not names:
            yield
            return
        instance = self.instance
        clean_fields, replaced = instance.clean_fields, "clean_fields" in vars(instance)

        def restore() -> None:
            if replaced:
                instance.clean_fields = clean_fields
            else:
                vars(instance).pop("clean_fields", None)

        def named(exclude: Collection[str] | None = None) -> None:
            # The model's clean() runs next. It can copy or pickle the instance, or call clean_fields() itself.
            restore()
            try:
                clean_fields(exclude=exclude)
            except ValidationError as e:
                errors = e.update_error_dict({})
                for name in names & errors.keys():
                    messages = self.fields[name].error_messages
                    own = errors.pop(name)
                    for error in own:
                        # As _update_errors() does: the form's text for a code replaces the model's.
                        error.message = messages.get(error.code, error.message)
                    self.add_error(name, self._stored_error(self[name], own))
                if errors:
                    raise ValidationError(errors) from None

        instance.clean_fields = named
        try:
            yield
        finally:
            restore()

    def _stored_error(self, bf: BoundField, errors: list[ValidationError]) -> ValidationError:
        """``errors`` of a cell the user did not touch: the first one says that it is the stored value, and which."""
        error, *others = errors
        if bf.initial in bf.field.empty_values:
            message, quote = _("The stored value is empty. %(error)s"), ""
        elif _holds_password(bf.field.widget):
            # Not the text of the rule either, which can hold the value.
            return ValidationError(_("The stored value is no longer valid."), code=error.code)
        elif quote := self._quote_stored(bf, error):
            message = _("The stored value “%(stored)s” is no longer valid. %(error)s")
        else:
            message = _("The stored value is no longer valid. %(error)s")
        params = dict(error.params) if isinstance(error.params, Mapping) else {}
        if quote and error.code == "invalid_choice" and "value" in params:
            # The user knows the label, not the key.
            error.params = {**params, "value": quote}
        params |= {"stored": quote, "error": error.messages[0]}
        return ValidationError([ValidationError(message, code=error.code, params=params), *others])

    def _stored_choices(self, bf: BoundField) -> dict[str, tuple[Any, Any]]:
        """The value and the label of each stored value, as a choice of the field, by the text that its option posts.

        Also of a related row that the field does not offer. The error on a stored value and the option that shows it
        take the label from here and nowhere else.
        """
        if bf.name not in self._stored_choice_cache:
            self._stored_choice_cache[bf.name] = {str(value): (value, label) for value, label in self._label_stored(bf)}
        return self._stored_choice_cache[bf.name]

    def _label_stored(self, bf: BoundField) -> Generator[tuple[Any, Any]]:
        field: Any = bf.field
        f = self.instance._meta.get_field(bf.name)  # noqa: SLF001
        value = field.prepare_value(bf.initial)
        if bf.initial in field.empty_values:
            yield "", model_fields.BLANK_CHOICE_LABEL
        elif f.is_relation:
            stored = self._stored_value(bf)
            rows = [(field.prepare_value(row), row) for row in stored] if f.many_to_many else [(value, stored)]
            for key, row in rows:
                if row is None:
                    yield key, str(key)
                    continue
                try:
                    label = field.label_from_instance(row)
                except AttributeError:
                    # A field without this method, or a label that reads an annotation of the field's queryset.
                    label = str(row)
                yield ModelChoiceIteratorValue(key, row) if isinstance(field, ModelChoiceField) else key, label
        elif isinstance(value, list | tuple | set):
            yield from ((item, item) for item in value)
        else:
            yield value, getattr(self.instance, f"get_{f.name}_display")() if f.choices else value

    def _quote_stored(self, bf: BoundField, error: ValidationError) -> str:
        """The stored value as the user knows it, shortened; ``""`` for a checkbox.

        Of several values only the one that ``error`` is about.
        """
        if isinstance(bf.initial, bool):
            return ""
        labels = {text: label for text, (_value, label) in self._stored_choices(bf).items()}
        failed = str(error.params.get("value")) if isinstance(error.params, Mapping) else ""
        text = ", ".join(str(localize(label)) for label in ([labels[failed]] if failed in labels else labels.values()))
        return Truncator(" ".join(text.split())).chars(_QUOTE_LENGTH)

    def _kept_many_to_many(self) -> set[str]:
        return self._kept_fields() & {f.name for f in self.instance._meta.many_to_many}  # noqa: SLF001

    @contextmanager
    def _without(self, names: set[str]) -> Generator[None]:
        """``cleaned_data`` without ``names``, which Django's ``_save_m2m()`` then does not write."""
        cleaned_data = self.cleaned_data
        self.cleaned_data = {name: value for name, value in cleaned_data.items() if name not in names}
        try:
            yield
        finally:
            self.cleaned_data = cleaned_data

    def _save_m2m(self) -> None:
        with self._without(self._kept_many_to_many()):
            super()._save_m2m()  # type: ignore[misc]

    def _clean_instance(self) -> None:
        """Fill the instance and run its ``full_clean()``, for both ``_post_clean()`` and ``_apost_clean()``.

        Reordered copy of Django's ``ModelForm._post_clean()``: ``construct_instance()`` runs BEFORE
        ``_get_validation_exclusions()`` so the latter can consult ``instance.get_dirty_fields()`` on the post-form
        state.
        """
        opts = self._meta
        kept = self._kept_fields()
        try:
            self.instance = construct_instance(self, self.instance, opts.fields, self._dirty_construct_exclude())  # type: ignore[arg-type]
            self._assign_stored(kept)
        except ValidationError as e:
            self._update_errors(e)

        # The fields' own checks skip every unchanged field, also one that a constraint reads.
        exclude = self._get_validation_exclusions() | self._undirty_fields()[0]
        for name, field in self.fields.items():
            if isinstance(field, InlineForeignKeyField):
                exclude.add(name)
        if kept and self._trusts_stored:
            exclude |= kept

        # A FormworkBaseModelFormSet looks up the foreign keys of all its forms at once.
        checks = getattr(self, "_foreign_key_checks", None)
        try:
            with checks.serving(self.instance) if checks else nullcontext(), self._naming_stored(kept - exclude):
                self.instance.full_clean(exclude=exclude, validate_unique=False, validate_constraints=False)
        except ValidationError as e:
            self._update_errors(e)

    def _defers_checks(self) -> bool:
        """Whether the formset runs the uniqueness and constraint checks of this form.

        A method that the form or the model overrides runs per form, as the formset stands in for Django's own only.
        """
        return getattr(self, "_defer_unique_to_formset", False) and all(
            getattr(getattr(owner, name), "__func__", None) is getattr(base, name)
            for owner, base in ((self, BaseModelForm), (self.instance, Model))
            for name in ("validate_unique", "validate_constraints")
        )

    def _post_clean(self) -> None:
        self._clean_instance()
        # A FormworkBaseModelFormSet runs every child's against-the-database
        # uniqueness and constraint checks once, in a batched pass on the formset
        # (see django_formwork.formsets). When so instructed, skip both here and
        # record that we deferred so the formset knows to cover this form.
        if self._defers_checks():
            self._uniqueness_deferred = True
        else:
            if self._validate_unique:
                self.validate_unique()
            if self._validate_constraints:
                self.validate_constraints()

    async def _apost_clean(self) -> None:
        await sync_to_async(self._clean_instance)()
        # See _post_clean(): the formset batches the uniqueness and constraint
        # checks; skip both here and record that we deferred when instructed.
        if self._defers_checks():
            self._uniqueness_deferred = True
        else:
            if self._validate_unique:
                await self.avalidate_unique()
            if self._validate_constraints:
                await self.avalidate_constraints()


if TYPE_CHECKING:
    from django.forms import ModelForm as _GenericModelForm
else:

    class _GenericModelForm:
        """``ModelForm[_M]`` for the type checker, plain ``ModelForm`` at runtime."""

        def __class_getitem__(cls, item: object) -> type[ModelForm]:
            return ModelForm


class CompactRenderMixin:
    """Add ``as_compact()`` to a form: a line per field, with the label beside the field."""

    template_name_compact = "formwork/forms/compact.html"

    if TYPE_CHECKING:
        renderer: Any
        render: Any

    def as_compact(self) -> SafeString:
        return self.render(self.template_name_compact, renderer=formwork_renderer(self.renderer))


class RowRenderMixin:
    """Add ``as_row()`` to a form: render it as one table ``<tbody>``."""

    template_name_row = "formwork/tables/row.html"

    if TYPE_CHECKING:
        prefix: str | None
        instance: Any
        fields: dict[str, Any]
        renderer: Any
        add_prefix: Any
        render: Any
        hidden_fields: Any
        non_field_errors: Any
        visible_fields: Any
        __getitem__: Any

    def as_row(self, save_url: str = "") -> SafeString:
        return self.render_row(self.get_row_context(save_url=save_url))

    def render_row(self, context: dict[str, Any]) -> SafeString:
        """The row template with ``context``, a dict from ``get_row_context()``."""
        return self.render(self.template_name_row, context, formwork_renderer(self.renderer))

    def get_row_context(  # noqa: PLR0913
        self,
        *,
        save_url: str = "",
        new: bool = False,
        can_delete: bool = False,
        link: str = "",
        actions: bool = False,
        details: str | None = None,
        expandable: bool = False,
    ) -> dict[str, Any]:
        """The row template's context: a cell per visible field, and what the last columns hold.

        ``new`` rows have Remove, saved ones with ``can_delete`` a Delete toggle, and ``link`` an Open link.
        ``details`` is HTML that opens under the row; ``expandable`` gives a row without any the toggle's column.
        """
        hidden = self.row_hidden_inputs if save_url else mark_safe("".join(str(bf) for bf in self.hidden_fields()))  # noqa: S308
        keepable: Collection[str] = ()
        if isinstance(self, _DirtyOnlyFormMixin) and not new:
            # A page that left out cells for a form that ignores the marker would blank them. The view behind
            # save_url reads it.
            keepable = self._stored_cells() if save_url else self._keepable_fields()
        if keepable:
            # formwork-core.js leaves out each of these cells that did not change and names it in the marker. The
            # wrapper keeps the row's own inputs apart from the widget of the cell they render in. The pk tells it
            # when a sort or a page puts another record into the row.
            marker = format_html(
                '<input type="hidden" name="{}" value="" data-formwork-unchanged="{}" data-formwork-pk="{}">',
                self.add_prefix(UNCHANGED_INPUT_NAME),
                " ".join(name for name in self.fields if name in keepable),
                self.instance.pk,
            )
            hidden = format_html("<div hidden>{}{}</div>", hidden, marker)
        deletion_field = None
        if can_delete and not new and DELETION_FIELD_NAME in self.fields:
            deletion_field = self[DELETION_FIELD_NAME]
        instance = getattr(self, "instance", None)
        return {
            "form": self,
            "row_id": self.row_id,
            # A new object can have its key already, such as a UUID.
            "record": "" if instance is None or instance._state.adding else instance.pk,  # noqa: SLF001
            "cells": [bound_field for bound_field in self.visible_fields() if bound_field.name != DELETION_FIELD_NAME],
            "hidden": hidden,
            "new": new,
            "deletion_field": deletion_field,
            "link": link,
            "save_url": save_url,
            "actions": actions,
            "details": details,
            "details_id": f"{self.row_id}-details",
            "expandable": expandable or details is not None,
        }

    @property
    def row_hidden_inputs(self) -> SafeString:
        """Prefix + hidden inputs for hand-authored autosave rows.

        Emits the pk explicitly, not via the formset's ``id`` field, so a row re-rendered from a
        standalone form (as the save view does) still round-trips its pk.
        """
        parts: list[str] = [
            format_html('<input type="hidden" name="{}" value="{}">', PREFIX_INPUT_NAME, self.prefix or ""),
        ]
        instance = getattr(self, "instance", None)
        pk_name = None
        if instance is not None:
            pk_name = instance._meta.pk.name  # noqa: SLF001
            pk = "" if instance.pk is None else instance.pk
            parts.append(format_html('<input type="hidden" name="{}" value="{}">', self.add_prefix(pk_name), pk))
        parts.extend(str(bf) for bf in self.hidden_fields() if bf.name != pk_name)
        return mark_safe("".join(parts))  # noqa: S308 (parts are escaped / widget-safe)

    @property
    def row_errors(self) -> list[str]:
        """The errors that no cell shows: those of the whole row and of its hidden fields."""
        errors = [*self.non_field_errors()]
        instance = getattr(self, "instance", None)
        for bf in self.hidden_fields():
            for error in bf.errors.as_data():
                if error.code == "invalid_choice" and instance is not None and bf.name == instance._meta.pk.name:  # noqa: SLF001
                    errors.append(_("This row is no longer in the list. Someone may have deleted it."))
                else:
                    # Django's own text, from its catalog.
                    message = _("(Hidden field %(name)s) %(error)s")
                    errors += [message % {"name": bf.name, "error": text} for text in error]
        return errors

    @property
    def row_id(self) -> str:
        return f"formwork-row-{self.prefix or 'form'}"


class FormworkForm(
    CompactRenderMixin,
    RowRenderMixin,
    _MandatoryFormMixin,
    _DisplayFormMixin,
    _DirtyOnlyFormMixin,
    AsyncFormMixin,
    Form,
    metaclass=FormworkFormMetaclass,
):
    """Form base class with DaisyUI styling and async support.

    Usage::

        class ContactForm(FormworkForm):
            name = forms.CharField()
            email = forms.EmailField()
            message = forms.CharField(widget=forms.Textarea)

    Async clean methods are supported::

        class ContactForm(FormworkForm):
            async def clean_email(self):
                if await is_email_blocked(self.cleaned_data["email"]):
                    raise ValidationError("Blocked")
                return self.cleaned_data["email"]

        # In async view:
        if await form.ais_valid():
            ...

    Pass ``validate_dirty_only=True`` (or set ``Meta.validate_dirty_only = True``)
    to skip field validators on fields the user did not change.

    ``Meta.error_display`` (or the ``error_display`` kwarg) picks where field
    errors render: ``"auto"`` (default) puts them inline when the field shows
    its help text under it and in a DaisyUI tooltip when it does not;
    ``"inline"`` and ``"tooltip"`` force one placement.

    ``Meta.help_display`` (or the ``help_display`` kwarg) picks where help
    texts render: ``"auto"`` (default) puts them in a tooltip on the label in
    ``as_compact()`` and under the field elsewhere; ``"inline"`` and
    ``"tooltip"`` force one placement.

    Required fields carry a red asterisk.  ``Meta.mandatory`` names fields
    that a save accepts empty but a later step needs: they get the asterisk
    too and announce ``aria-required``.
    """

    default_renderer = FormworkRenderer
    bound_field_class = FormworkBoundField


class FormworkModelForm(
    CompactRenderMixin,
    RowRenderMixin,
    _MandatoryFormMixin,
    _DisplayFormMixin,
    _DirtyOnlyModelFormMixin,
    AsyncModelFormMixin,
    _GenericModelForm[_M],
    metaclass=FormworkModelFormMetaclass,
):
    """ModelForm base class with DaisyUI styling and async support.

    Subscript it with the model for typed ``instance`` and ``save()``:
    ``class BookForm(FormworkModelForm[Book])``.

    With ``Meta.validate_dirty_only = True`` (or the matching ``__init__``
    kwarg), field validation, model field validation, unique checks and
    constraint checks are all skipped for fields the user did not change.
    A uniqueness check or a constraint that also reads a changed field runs.
    A form that creates an object validates every field.
    Requires the bound model to inherit :class:`~django_formwork.FormworkModel`.

    ``Meta.unchanged_cells`` is for the rows of a formset, whose post leaves
    out the cells the user did not change: ``"validate"`` rejects a stored
    value that no longer passes the field's own checks, ``"trust"`` keeps it.
    The default comes from the ``FORMWORK_UNCHANGED_CELLS`` setting.

    ``Meta.error_display``, ``Meta.help_display`` and ``Meta.mandatory`` work
    as on :class:`FormworkForm`.
    """

    default_renderer = FormworkRenderer
    bound_field_class = FormworkBoundField

    if TYPE_CHECKING:
        # The mixins above declare these as Any, which hides ModelForm[_M]'s types.
        instance: _M

        def save(self, commit: bool = True) -> _M: ...  # noqa: FBT001, FBT002

    def __class_getitem__(cls, item: object) -> type[Self]:
        return cls
