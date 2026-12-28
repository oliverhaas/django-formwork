"""``ModelAdmin`` and the inlines, with Django's option and hook names.

The views render Jinja templates under ``formwork_admin/`` and formwork forms.
"""

from __future__ import annotations

import copy
import io
import json
from contextlib import suppress
from functools import cached_property, lru_cache, partial, update_wrapper
from secrets import token_urlsafe
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, ClassVar, cast
from urllib.parse import quote_plus, urlencode

from django import forms
from django.apps import apps
from django.contrib import messages
from django.contrib.admin import options as django_options
from django.contrib.admin.exceptions import DisallowedModelAdminToField
from django.contrib.admin.options import Action, ActionLocation, IncorrectLookupParameters, ShowFacets
from django.contrib.admin.utils import (
    NestedObjects,
    display_for_value,
    flatten_fieldsets,
    model_format_dict,
    model_ngettext,
    quote,
    unquote,
)
from django.core.exceptions import BadRequest, FieldDoesNotExist, FieldError, PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError, models, router, transaction
from django.db.models import FETCH_PEERS, ManyToOneRel
from django.db.models.constants import LOOKUP_SEP
from django.db.models.deletion import Collector
from django.forms.formsets import DELETION_FIELD_NAME, INITIAL_FORM_COUNT, all_valid
from django.forms.models import BaseModelFormSet, modelform_defines_fields
from django.forms.utils import ErrorDict
from django.http import (
    Http404,
    HttpResponse,
    HttpResponseBadRequest,
    HttpResponseBase,
    HttpResponseRedirect,
    QueryDict,
)
from django.template.loader import render_to_string
from django.urls import NoReverseMatch, path, reverse
from django.utils.html import escape, format_html, format_html_join
from django.utils.inspect import get_func_args
from django.utils.safestring import mark_safe
from django.utils.text import capfirst, get_text_list
from django.utils.translation import gettext as _
from django.utils.translation import ngettext

from django_formwork.admin import exports, formats, history, imports
from django_formwork.admin.cells import badge_color, is_password_hash, list_cell
from django_formwork.admin.changelist import ERROR_FLAG, PRESERVED_FILTERS_VAR, ChangeList, row_number
from django_formwork.admin.filters import build_filterset, list_filter_path
from django_formwork.admin.helpers import (
    FIRST_OBJECTS,
    AdminForm,
    DeletedObject,
    InlineAdminFormSet,
    InlinePager,
    display_field,
    field_name,
    list_display_field,
    readonly_contents,
    show_display_fields,
)
from django_formwork.admin.info import describe_fields, describe_search, describe_table
from django_formwork.admin.jinja import AdminTemplateResponse
from django_formwork.admin.paginator import EstimatedCountPaginator
from django_formwork.admin.widgets import (
    FORMFIELD_FOR_DBFIELD_DEFAULTS,
    IS_POPUP_VAR,
    RADIO_ROW_CLASS,
    TO_FIELD_VAR,
    NullBooleanSelect,
    RelatedChoiceField,
    RelatedMultipleChoiceField,
    RelatedWidgetWrapper,
    relation_widget,
    use_formwork_widgets,
)
from django_formwork.fields import DisplayField
from django_formwork.forms import FormworkModelForm
from django_formwork.formsets import (
    FormworkBaseInlineFormSet,
    FormworkBaseModelFormSet,
    fits_column,
    formwork_inlineformset_factory,
    formwork_modelformset_factory,
)
from django_formwork.widgets import ChoiceLabel, Select
from django_formwork.widgets._stub import formset_row, loaded_widget, stub_formset
from django_formwork.widgets.select import cache_cells, column_options, share_choices

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence

    from django.contrib.admin.options import _FieldsetSpec
    from django.db.models.fetch_modes import FetchMode
    from django.db.models.fields.related import RelatedField
    from django.http import HttpRequest
    from django.urls import URLPattern
    from django.utils.safestring import SafeString
    from django_stubs_ext import StrPromise

    from django_formwork.admin.filters import AdminFilterSet
    from django_formwork.admin.history_admin import HistoryAdmin
    from django_formwork.admin.models import ImportRun
    from django_formwork.widgets.select import BadgeColor

__all__ = [
    "ACTION_CHECKBOX_NAME",
    "HORIZONTAL",
    "VERTICAL",
    "Action",
    "ActionLocation",
    "BaseModelAdmin",
    "InlineModelAdmin",
    "ModelAdmin",
    "StackedInline",
    "TabularInline",
]

ACTION_CHECKBOX_NAME = "_selected_action"
HORIZONTAL, VERTICAL = 1, 2
#: The places on the changelist that a ``list_<name>`` method fills.
SLOTS = ("top", "bottom")
EMPTY_VALUE_STRING = django_options.EMPTY_VALUE_STRING


def get_content_type_for_model(obj: Any) -> Any:
    from django.contrib.contenttypes.models import ContentType

    return ContentType.objects.get_for_model(obj, for_concrete_model=False)


class _NestedObjects(NestedObjects):
    """Django's ``NestedObjects``, loading the object a row belongs to for all rows at the first read.

    Django joins it into each row, and a protected row never reads it. The fields a row's name
    reads load the same way, where Django loads each row whole.
    """

    def related_objects(self, related_model: Any, related_fields: Any, objs: Any) -> models.QuerySet[Any]:
        return Collector.related_objects(self, related_model, related_fields, objs).fetch_mode(FETCH_PEERS)


class BaseModelAdmin(metaclass=forms.MediaDefiningClass):
    """What a model admin and an inline share: the form, its fields and the ``Media`` of the class."""

    autocomplete_fields: Sequence[str] = ()
    raw_id_fields: Sequence[str] = ()
    fields: Sequence[Any] | None = None
    exclude: Sequence[str] | None = None
    fieldsets: Sequence[tuple[str | StrPromise | None, dict[str, Any]]] | None = None
    form: type[forms.ModelForm[Any]] = FormworkModelForm
    filter_vertical: Sequence[str] = ()
    filter_horizontal: Sequence[str] = ()
    radio_fields: ClassVar[dict[str, int]] = {}
    prepopulated_fields: ClassVar[dict[str, Sequence[str]]] = {}
    formfield_overrides: Mapping[type[models.Field[Any, Any]], Mapping[str, Any]] = {}
    readonly_fields: Sequence[Any] = ()
    ordering: Sequence[Any] | None = None
    sortable_by: Sequence[str] | None = None
    view_on_site: bool | Callable[[models.Model], str] = True
    show_full_result_count = True
    # Whether the relations of editable rows load their choices once for all rows. None shares them
    # unless a row can get choices of its own, which system check formwork_admin.E504 reports.
    share_choices: bool | None = None
    #: The fetch mode of the rows of ``get_queryset()``, as Django's ``QuerySet.fetch_mode()``. The default
    #: loads a relation or a deferred field for all rows of a read at once. None keeps the manager's.
    fetch_mode: FetchMode | None = FETCH_PEERS

    model: type[models.Model]
    admin_site: Any

    @property
    def media(self) -> forms.Media:
        """The files of a ``Media`` class on the admin. Unlike Django's, it holds no jQuery."""
        return forms.Media()

    def __init__(self) -> None:
        overrides = copy.deepcopy(FORMFIELD_FOR_DBFIELD_DEFAULTS)
        for field_class, kwargs in self.formfield_overrides.items():
            overrides.setdefault(field_class, {}).update(kwargs)
        self.formfield_overrides = overrides

    # Form fields

    def formfield_for_dbfield(
        self, db_field: models.Field[Any, Any], request: HttpRequest, **kwargs: Any
    ) -> forms.Field | None:
        """The form field for one model field, on a formwork widget."""
        if db_field.choices:
            return self.formfield_for_choice_field(db_field, request, **kwargs)
        if isinstance(db_field, models.ForeignKey | models.ManyToManyField):
            if db_field.__class__ in self.formfield_overrides:
                kwargs = {**self.formfield_overrides[db_field.__class__], **kwargs}
            if isinstance(db_field, models.ForeignKey):
                formfield = self.formfield_for_foreignkey(db_field, request, **kwargs)
            else:
                formfield = self.formfield_for_manytomany(db_field, request, **kwargs)
            return self._wrap_related(formfield, db_field, request)
        if isinstance(db_field, models.BooleanField) and db_field.null and "widget" not in kwargs:
            kwargs["widget"] = NullBooleanSelect
            return db_field.formfield(**kwargs)
        for klass in db_field.__class__.mro():
            if klass in self.formfield_overrides:
                kwargs = {
                    **copy.deepcopy(self.formfield_overrides[cast("type[models.Field[Any, Any]]", klass)]),
                    **kwargs,
                }
                return db_field.formfield(**kwargs)
        return db_field.formfield(**kwargs)

    def _wrap_related(
        self,
        formfield: forms.Field | None,
        db_field: models.ForeignKey[Any, Any] | models.ManyToManyField[Any, Any],
        request: HttpRequest,
    ) -> forms.Field | None:
        if formfield is None or formfield.widget.is_hidden:
            return formfield
        related_admin = self.admin_site.get_model_admin_or_none(db_field.remote_field.model)
        if related_admin is None:
            return formfield
        formfield.widget = RelatedWidgetWrapper(
            formfield.widget,
            db_field.remote_field,
            self.admin_site,
            can_add_related=related_admin.has_add_permission(request),
            can_change_related=related_admin.has_change_permission(request),
            can_view_related=related_admin.has_view_permission(request),
            can_lookup_related=db_field.name in self.raw_id_fields
            and related_admin.has_view_or_change_permission(request),
        )
        return formfield

    def to_field_allowed(self, request: HttpRequest, to_field: str) -> bool:
        """Whether a page may name this model's rows by ``to_field``: the primary key, or a field a relation targets."""
        try:
            field = self.opts.get_field(to_field)
        except FieldDoesNotExist:
            return False
        if getattr(field, "primary_key", False):
            return True
        if any(m2m.m2m_target_field_name() == to_field for m2m in self.opts.many_to_many):
            return True
        registered = set(self.admin_site._registry)
        for model_admin in self.admin_site._registry.values():
            registered.update(inline.model for inline in model_admin.inlines)
        for related in self.opts.get_fields(include_hidden=True):
            if not (related.auto_created and not related.concrete):
                continue
            remote_field = related.field.remote_field
            if (
                any(issubclass(model, related.related_model) for model in registered)
                and hasattr(remote_field, "get_related_field")
                and remote_field.get_related_field() == field
            ):
                return True
        return False

    def formfield_for_choice_field(
        self, db_field: models.Field[Any, Any], request: HttpRequest, **kwargs: Any
    ) -> forms.Field | None:
        if db_field.name in self.radio_fields:
            kwargs.setdefault("widget", self._radio_select(db_field))
            if "choices" not in kwargs:
                kwargs["choices"] = db_field.get_choices(include_blank=db_field.blank, blank_choice=[("", _("None"))])
        if "widget" not in kwargs and "choices" not in kwargs:
            # The select shows each value as the badge the list shows it as.
            kwargs["choices"] = self._badge_choices(db_field, initial="initial" in kwargs)
            kwargs["widget"] = Select(allow_clear=db_field.blank, badges=True)
        kwargs.setdefault("widget", Select(allow_clear=db_field.blank))
        return db_field.formfield(**kwargs)

    def _badge_colors(self, name: str) -> dict[str, str] | None:
        """The ``list_badges`` colors of a choice field. An inline has no list, so it takes its model's admin's."""
        owner = self if hasattr(self, "list_badges") else self.admin_site.get_model_admin_or_none(self.model)
        return getattr(owner, "list_badges", {}).get(name)

    def _badge_choices(self, db_field: models.Field[Any, Any], *, initial: bool) -> list[tuple[Any, Any]]:
        colors = self._badge_colors(db_field.name)
        values = [value for value, _label in db_field.flatchoices]

        def labelled(choices: Iterable[tuple[Any, Any]]) -> list[tuple[Any, Any]]:
            rows: list[tuple[Any, Any]] = []
            for value, label in choices:
                if isinstance(label, list | tuple):
                    rows.append((value, labelled(label)))
                elif value is None or value == "":
                    rows.append((value, label))
                else:
                    color = cast("BadgeColor", badge_color(value, values, colors))
                    rows.append((value, ChoiceLabel(str(label), color=color)))
            return rows

        # As Field.formfield() decides it: a required field with a default has no empty choice.
        include_blank = db_field.blank or not (db_field.has_default() or initial)
        return labelled(db_field.get_choices(include_blank=include_blank))

    def _radio_select(self, db_field: models.Field[Any, Any]) -> forms.RadioSelect:
        # The choice group stacks its options; HORIZONTAL lays them out in a row.
        horizontal = self.radio_fields[db_field.name] == HORIZONTAL
        return forms.RadioSelect(attrs={"class": RADIO_ROW_CLASS} if horizontal else None)

    def get_field_queryset(
        self, db: str | None, db_field: RelatedField[Any, Any], request: HttpRequest
    ) -> models.QuerySet[Any] | None:
        """The related admin's ordering, applied to the rows a relation offers."""
        related_admin = self.admin_site.get_model_admin_or_none(db_field.remote_field.model)
        if related_admin is None:
            return None
        ordering = related_admin.get_ordering(request)
        if not ordering:
            return None
        return db_field.remote_field.model._default_manager.using(db).order_by(*ordering)

    def _relation_searchable(
        self, db_field: RelatedField[Any, Any], request: HttpRequest, kwargs: dict[str, Any]
    ) -> bool:
        """Whether a relation pages its rows from the server.

        ``autocomplete_fields`` and ``raw_id_fields`` ask for it by name, as in Django, and the checks hold the
        target to it. The search lists the related admin's rows, so a queryset of the caller's own renders inline.
        """
        if db_field.name in {*self.get_autocomplete_fields(request), *self.raw_id_fields}:
            return True
        return "queryset" not in kwargs and self.admin_site.is_searchable(db_field.remote_field.model, request)

    def formfield_for_foreignkey(
        self, db_field: models.ForeignKey[Any, Any], request: HttpRequest, **kwargs: Any
    ) -> forms.Field | None:
        db = kwargs.get("using")
        if "widget" not in kwargs:
            if db_field.name in self.radio_fields:
                kwargs["widget"] = self._radio_select(db_field)
                kwargs["empty_label"] = _("None") if db_field.blank else None
            else:
                kwargs["widget"] = relation_widget(
                    db_field,
                    self.admin_site,
                    searchable=self._relation_searchable(db_field, request, kwargs),
                    allow_clear=db_field.blank,
                )
        if "queryset" not in kwargs:
            queryset = self.get_field_queryset(db, db_field, request)
            if queryset is not None:
                kwargs["queryset"] = queryset
        self._related_choices(db_field, RelatedChoiceField, kwargs)
        return db_field.formfield(**kwargs)

    def _related_choices(self, db_field: RelatedField[Any, Any], form_class: type[forms.Field], kwargs: Any) -> None:
        """Label the options of a relation as the related model's admin does."""
        related = db_field.remote_field.model
        related_admin = self.admin_site.get_model_admin_or_none(related)
        if related_admin is None or "form_class" in kwargs:
            return
        kwargs["form_class"] = form_class
        kwargs["choice_label"] = related_admin.choice_label
        queryset = kwargs.get("queryset")
        if queryset is None:
            queryset = related._default_manager.using(kwargs.get("using"))
        kwargs["queryset"] = related_admin.choice_queryset(queryset)

    def formfield_for_manytomany(
        self, db_field: models.ManyToManyField[Any, Any], request: HttpRequest, **kwargs: Any
    ) -> forms.Field | None:
        # A through model with fields of its own is edited as an inline.
        if not cast("type[models.Model]", db_field.remote_field.through)._meta.auto_created:
            return None
        db = kwargs.get("using")
        if "widget" not in kwargs:
            kwargs["widget"] = relation_widget(
                db_field, self.admin_site, searchable=self._relation_searchable(db_field, request, kwargs)
            )
        if "queryset" not in kwargs:
            queryset = self.get_field_queryset(db, db_field, request)
            if queryset is not None:
                kwargs["queryset"] = queryset
        self._related_choices(db_field, RelatedMultipleChoiceField, kwargs)
        return db_field.formfield(**kwargs)

    # Option getters

    def get_autocomplete_fields(self, request: HttpRequest) -> Sequence[str]:
        return self.autocomplete_fields

    def get_view_on_site_url(self, obj: models.Model | None = None) -> str | None:
        if obj is None or not self.view_on_site:
            return None
        if callable(self.view_on_site):
            return self.view_on_site(obj)
        if hasattr(obj, "get_absolute_url"):
            return reverse(
                f"{self.admin_site.name}:view_on_site",
                kwargs={"content_type_id": get_content_type_for_model(obj).pk, "object_id": obj.pk},
            )
        return None

    def get_empty_value_display(self) -> str:
        return str(getattr(self, "empty_value_display", None) or self.admin_site.empty_value_display)

    def get_exclude(self, request: HttpRequest, obj: models.Model | None = None) -> Sequence[str] | None:
        return self.exclude

    def get_fields(self, request: HttpRequest, obj: models.Model | None = None) -> Sequence[Any]:
        if self.fields:
            return self.fields
        form = self._get_form_for_get_fields(request, obj)
        readonly = self.get_readonly_fields(request, obj)
        # The form holds each read-only entry as a DisplayField; the entry itself keeps its place at the end.
        names = {field_name(name) for name in readonly}
        return [*(name for name in form.base_fields if name not in names), *readonly]

    def get_fieldsets(
        self, request: HttpRequest, obj: models.Model | None = None
    ) -> Sequence[tuple[str | StrPromise | None, dict[str, Any]]]:
        if self.fieldsets:
            return self.fieldsets
        return [(None, {"fields": self.get_fields(request, obj)})]

    def get_inlines(self, request: HttpRequest, obj: models.Model | None) -> Sequence[type[InlineModelAdmin]]:
        return getattr(self, "inlines", ())

    def get_ordering(self, request: HttpRequest) -> Sequence[Any]:
        return self.ordering or ()

    def get_readonly_fields(self, request: HttpRequest, obj: models.Model | None = None) -> Sequence[Any]:
        return self.readonly_fields

    def get_prepopulated_fields(
        self, request: HttpRequest, obj: models.Model | None = None
    ) -> dict[str, Sequence[str]]:
        return self.prepopulated_fields

    def get_queryset(self, request: HttpRequest) -> models.QuerySet[Any]:
        queryset = self._fetch(self.model._default_manager.get_queryset())
        ordering = self.get_ordering(request)
        if ordering:
            queryset = queryset.order_by(*ordering)
        return queryset

    def _fetch(self, queryset: models.QuerySet[Any]) -> models.QuerySet[Any]:
        return queryset if self.fetch_mode is None else queryset.fetch_mode(self.fetch_mode)

    def get_sortable_by(self, request: HttpRequest) -> Sequence[Any]:
        return self.sortable_by if self.sortable_by is not None else self.get_list_display(request)  # type: ignore[attr-defined]  # ty: ignore[missing-attribute]

    # Permissions

    @property
    def opts(self) -> Any:
        return self.model._meta

    def _has_perm(self, request: HttpRequest, action: str, obj: models.Model | None = None) -> bool:
        return self.admin_site.has_model_permission(request, self.model, action, obj)

    def has_add_permission(self, request: HttpRequest) -> bool:
        return self._has_perm(request, "add")

    def has_change_permission(self, request: HttpRequest, obj: models.Model | None = None) -> bool:
        return self._has_perm(request, "change", obj)

    def has_delete_permission(self, request: HttpRequest, obj: models.Model | None = None) -> bool:
        return self._has_perm(request, "delete", obj)

    def has_view_permission(self, request: HttpRequest, obj: models.Model | None = None) -> bool:
        # As in Django, the change permission of the model is enough, also for an object that has_change_permission()
        # locks: its page opens read-only.
        return self._has_perm(request, "view", obj) or self._has_perm(request, "change", obj)

    def has_view_or_change_permission(self, request: HttpRequest, obj: models.Model | None = None) -> bool:
        return self.has_view_permission(request, obj) or self.has_change_permission(request, obj)

    def has_module_permission(self, request: HttpRequest) -> bool:
        # A site's has_model_permission() can grant a model without a permission in its app.
        return request.user.has_module_perms(self.opts.app_label) or any(  # ty: ignore[missing-union-attribute]
            self._has_perm(request, action) for action in ("view", "change", "add", "delete")
        )

    def _get_form_for_get_fields(self, request: HttpRequest, obj: models.Model | None) -> Any:
        return self.get_form(request, obj, fields=None)  # type: ignore[attr-defined]  # ty: ignore[missing-attribute]

    def _display_fields(
        self, names: Sequence[Any], fields: Sequence[Any] | None, *, saved_only: bool = False
    ) -> dict[str, forms.Field]:
        """A DisplayField for each read-only entry the form shows, unless the form declares one by that name."""
        declared = getattr(self.form, "declared_fields", {})
        return {
            field_name(name): display_field(name, self, self.model, saved_only=saved_only)
            for name in names
            if (fields is None or name in fields) and not isinstance(declared.get(field_name(name)), DisplayField)
        }


class _DisplayFieldsLast:
    """Adds the admin's DisplayFields after the ``__init__()`` of the project's form.

    That code looks up fields by name and expects inputs: Django's forms have no field for a read-only value.
    """

    _admin_display_fields: frozenset[str] = frozenset()

    if TYPE_CHECKING:
        base_fields: dict[str, forms.Field]
        fields: dict[str, forms.Field]

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        # BaseForm copies self.base_fields into self.fields.
        self.base_fields = {
            name: field for name, field in type(self).base_fields.items() if name not in self._admin_display_fields
        }
        super().__init__(*args, **kwargs)
        del self.base_fields
        fields = {}
        for name, field in self.base_fields.items():
            if name in self._admin_display_fields:
                fields[name] = copy.deepcopy(field)
            elif name in self.fields:
                fields[name] = self.fields[name]
        self.fields = {**fields, **self.fields}


def _with_display_fields(
    form_class: type[forms.ModelForm[Any]],
    display_fields: Mapping[str, forms.Field],
    attrs: dict[str, None] | None = None,
) -> type[forms.ModelForm[Any]]:
    """A subclass of ``form_class`` with the DisplayFields of the admin's read-only values."""
    namespace = {**(attrs or {}), **display_fields, "_admin_display_fields": frozenset(display_fields)}
    return type(form_class.__name__, (_DisplayFieldsLast, form_class), namespace)


class ModelAdmin(BaseModelAdmin):
    """The admin pages of one model: list, add, change, delete and history."""

    #: The Lucide icon next to the model in the navigation; unset, the site picks a shape.
    icon: str | None = None
    list_display: Sequence[Any] = ("__str__",)
    list_display_links: Sequence[Any] | None = ()
    list_filter: Sequence[Any] = ()
    list_per_page = 100
    #: The page sizes the list offers next to its pages, with ``list_per_page`` among them; empty hides the menu.
    list_per_page_options: Sequence[int] = (25, 50, 100, 250)
    list_max_show_all = 200
    list_editable: Sequence[str] = ()
    #: Render the selects, combo boxes and date pickers of editable cells as stubs that load the full widget on
    #: first use.
    list_editable_stubs = True
    #: Load only these columns on the changelist (opt-in: a ``__str__`` that reads a deferred field queries per row).
    list_only_fields: Sequence[str] | None = None
    #: Skip loading these columns on the changelist.
    list_defer_fields: Sequence[str] | None = None
    #: Badge colours per choice value, by column: ``{"status": {"done": "success"}}``.
    list_badges: ClassVar[dict[str, dict[str, str]]] = {}
    search_fields: Sequence[str] = ()
    search_help_text: str | None = None
    #: What a row shows under its name as an option of a relation: ``list_display`` entries.
    choice_description: Sequence[Any] = ()
    date_hierarchy: str | None = None
    save_as = False
    save_as_continue = True
    save_on_top = False
    paginator = EstimatedCountPaginator
    preserve_filters = True
    show_facets = ShowFacets.ALLOW
    inlines: Sequence[type[InlineModelAdmin]] = ()
    delete_confirmation_max_display: int | None = 100
    #: How many entries the history panel loads at a time.
    history_per_page = 20
    #: The admin of the model's history list (``HistoryAdmin`` or a subclass); None turns the list off.
    history_admin: type[HistoryAdmin] | None

    # Custom templates (a name or a list of names, looked up in the admin's Jinja engine).
    add_form_template: str | Sequence[str] | None = None
    change_form_template: str | Sequence[str] | None = None
    change_list_template: str | Sequence[str] | None = None
    delete_confirmation_template: str | Sequence[str] | None = None
    delete_selected_confirmation_template: str | Sequence[str] | None = None
    #: The page of an action with ``confirm`` or ``form``.
    action_confirmation_template: str | Sequence[str] | None = None
    import_template: str | Sequence[str] | None = None
    popup_response_template: str | Sequence[str] | None = None

    #: The export's columns: field names, admin methods, callables or ``__`` lookups; unset, every field.
    export_fields: Sequence[Any] | None = None
    #: The file types the Export menu offers, by name in ``formats.FORMATS``; empty hides the menu.
    export_formats: Sequence[str] = ("csv", "xlsx", "json")
    #: Above this many rows an export runs as a background task; None keeps every export in the request.
    export_background_threshold: int | None = 5000

    #: The file types the Import page reads, by name in ``formats.FORMATS``; empty hides the Import button.
    import_formats: Sequence[str] = ()
    #: The fields an import sets; unset, the add form's fields without the read-only ones.
    import_fields: Sequence[str] | None = None
    #: The fields that find the record a row updates; unset, the primary key.
    import_id_fields: Sequence[str] | None = None

    #: A method ``(request, queryset)`` whose HTML the list shows above its search: charts, counts, notes.
    #: ``queryset`` holds the rows the filters and the search leave, unsorted. ``@slot`` makes it load lazily.
    list_top: Callable[..., str] | None = None
    #: The same for the end of the page, under the list.
    list_bottom: Callable[..., str] | None = None
    #: A method ``(request, obj)`` whose HTML the change page shows above its fields. ``@slot`` works here too.
    change_top: Callable[..., str] | None = None
    #: The same for the end of the change page, under the save bar.
    change_bottom: Callable[..., str] | None = None
    #: A method ``(request, obj)`` whose HTML opens under the object's row of the list, on a click on the row.
    #: A row whose method returns nothing has no details. ``@slot`` makes it load as the row opens.
    row_details: Callable[..., str] | None = None

    actions: Sequence[Any] | None = ()
    actions_on_top = True
    actions_on_bottom = False
    actions_selection_counter = True

    def __init__(self, model: type[models.Model], admin_site: Any) -> None:
        self.model = model
        self.admin_site = admin_site
        super().__init__()

    def __str__(self) -> str:
        return f"{self.opts.app_label}.{self.__class__.__name__}"

    def __repr__(self) -> str:
        return f"<{self.__class__.__qualname__}: model={self.model.__qualname__} site={self.admin_site!r}>"

    # URLs

    def get_urls(self) -> list[URLPattern]:
        def wrap(view: Callable[..., HttpResponseBase]) -> Callable[..., HttpResponseBase]:
            def wrapper(*args: Any, **kwargs: Any) -> HttpResponseBase:
                return self.admin_site.admin_view(view)(*args, **kwargs)

            wrapper.model_admin = self  # type: ignore[attr-defined]  # ty: ignore[missing-attribute]
            return update_wrapper(wrapper, view)

        info = self.opts.app_label, self.opts.model_name
        return [
            path("", wrap(self.changelist_view), name="{}_{}_changelist".format(*info)),
            path("add/", wrap(self.add_view), name="{}_{}_add".format(*info)),
            path("export/", wrap(self.export_view), name="{}_{}_export".format(*info)),
            path("import/", wrap(self.import_view), name="{}_{}_import".format(*info)),
            path("info/", wrap(self.info_view), name="{}_{}_info".format(*info)),
            path("slots/<str:slot>/", wrap(self.slot_view), name="{}_{}_slot".format(*info)),
            path("cells/<str:field>/", wrap(self.cell_view), name="{}_{}_cell".format(*info)),
            path("history/", wrap(self.history_list_view), name="{}_{}_history_list".format(*info)),
            path("history/export/", wrap(self.history_export_view), name="{}_{}_history_export".format(*info)),
            path("<path:object_id>/history/", wrap(self.history_view), name="{}_{}_history".format(*info)),
            path("<path:object_id>/delete/", wrap(self.delete_view), name="{}_{}_delete".format(*info)),
            path("<path:object_id>/change/", wrap(self.change_view), name="{}_{}_change".format(*info)),
            path(
                "<path:object_id>/slots/<str:slot>/",
                wrap(self.change_slot_view),
                name="{}_{}_change_slot".format(*info),
            ),
            path(
                "<path:object_id>/cells/<str:field>/",
                wrap(self.change_cell_view),
                name="{}_{}_change_cell".format(*info),
            ),
            path("<path:object_id>/details/", wrap(self.row_details_view), name="{}_{}_row_details".format(*info)),
            path("<path:object_id>/", wrap(self.redirect_to_change), name="{}_{}_redirect".format(*info)),
        ]

    @property
    def urls(self) -> list[URLPattern]:
        return self.get_urls()

    def url_name(self, view: str) -> str:
        return f"{self.admin_site.name}:{self.opts.app_label}_{self.opts.model_name}_{view}"

    def _cell_url(self, field: str) -> str:
        return reverse(self.url_name("cell"), args=(field,), current_app=self.admin_site.name)

    def _change_cell_url(self, obj: models.Model, field: str) -> str:
        return reverse(self.url_name("change_cell"), args=(quote(obj.pk), field), current_app=self.admin_site.name)

    def redirect_to_change(self, request: HttpRequest, object_id: str) -> HttpResponse:
        return HttpResponseRedirect(reverse(self.url_name("change"), args=(object_id,)))

    def get_model_perms(self, request: HttpRequest) -> dict[str, bool]:
        return {
            "add": self.has_add_permission(request),
            "change": self.has_change_permission(request),
            "delete": self.has_delete_permission(request),
            "view": self.has_view_permission(request),
        }

    # Forms

    def get_form(
        self, request: HttpRequest, obj: models.Model | None = None, change: bool = False, **kwargs: Any
    ) -> type[forms.ModelForm[Any]]:
        fields = (
            kwargs.pop("fields")
            if "fields" in kwargs
            else flatten_fieldsets(cast("_FieldsetSpec", self.get_fieldsets(request, obj)))
        )
        excluded = self.get_exclude(request, obj)
        exclude: list[Any] = [] if excluded is None else list(excluded)
        readonly_fields = self.get_readonly_fields(request, obj)
        exclude.extend(readonly_fields)
        declared = getattr(self.form, "declared_fields", {})
        shown = list(readonly_fields)
        if change and hasattr(request, "user") and not self.has_change_permission(request, obj):
            exclude.extend(fields or ())
            shown.extend(name for name in fields or () if name not in readonly_fields and name not in declared)
        if excluded is None and hasattr(self.form, "_meta") and self.form._meta.exclude:
            exclude.extend(self.form._meta.exclude)
        # A declared field of a read-only name goes, as in Django.
        removed = {
            name: None for name in readonly_fields if name in declared and not isinstance(declared[name], DisplayField)
        }
        form = _with_display_fields(self.form, self._display_fields(shown, fields), removed)
        defaults: dict[str, Any] = {
            "form": form,
            "fields": fields,
            "exclude": exclude or None,
            "formfield_callback": partial(self.formfield_for_dbfield, request=request),
            **kwargs,
        }
        if defaults["fields"] is None and not modelform_defines_fields(defaults["form"]):
            defaults["fields"] = forms.ALL_FIELDS
        try:
            form_class = forms.modelform_factory(self.model, **defaults)
        except FieldError as error:
            msg = f"{error}. Check fields/fieldsets/exclude attributes of class {self.__class__.__name__}."
            raise FieldError(msg) from error
        use_formwork_widgets(form_class, self.admin_site)
        return form_class

    def get_changelist(self, request: HttpRequest, **kwargs: Any) -> type[ChangeList]:
        return ChangeList

    def get_changelist_instance(self, request: HttpRequest) -> ChangeList:
        return self.get_changelist(request)(request, self)

    def get_object(self, request: HttpRequest, object_id: str, from_field: str | None = None) -> models.Model | None:
        queryset = self.get_queryset(request)
        model = queryset.model
        field = model._meta.pk if from_field is None else model._meta.get_field(from_field)
        try:
            value = field.to_python(object_id)
            return queryset.get(**{field.name: value})
        except model.DoesNotExist, ValidationError, ValueError:
            return None

    def _changelist_formfield(
        self, db_field: models.Field[Any, Any], request: HttpRequest, **kwargs: Any
    ) -> forms.Field | None:
        formfield = self.formfield_for_dbfield(db_field, request, **kwargs)
        # A table cell has no room for the add and change buttons.
        if formfield is not None and isinstance(formfield.widget, RelatedWidgetWrapper):
            formfield.widget = formfield.widget.widget
        return formfield

    def get_changelist_form(self, request: HttpRequest, **kwargs: Any) -> type[forms.ModelForm[Any]]:
        """The form of an editable row. As in Django, it is not ``self.form``, which can count on fields a row lacks."""
        defaults: dict[str, Any] = {
            "form": FormworkModelForm,
            "formfield_callback": partial(self._changelist_formfield, request=request),
            **kwargs,
        }
        if defaults.get("fields") is None and not modelform_defines_fields(defaults.get("form")):  # type: ignore[arg-type]  # ty: ignore[invalid-argument-type]
            defaults["fields"] = forms.ALL_FIELDS
        form_class = forms.modelform_factory(self.model, **defaults)
        use_formwork_widgets(form_class, self.admin_site)
        return form_class

    def get_changelist_formset(self, request: HttpRequest, **kwargs: Any) -> type[FormworkBaseModelFormSet]:
        """The rows of the list: a field per ``list_editable`` entry, a ``DisplayField`` per other column."""
        defaults: dict[str, Any] = {
            "extra": 0,
            "fields": self.list_editable,
            "formfield_callback": partial(self._changelist_formfield, request=request),
            **kwargs,
        }
        formset = formwork_modelformset_factory(self.model, form=self.get_changelist_form(request), **defaults)
        editable = set(defaults["fields"])
        columns = {field_name(entry): entry for entry in self.get_list_display(request)}
        shown = {
            name: list_display_field(entry, self, self.model) for name, entry in columns.items() if name not in editable
        }
        formset.form = _with_display_fields(formset.form, shown)
        _lay_out(formset.form, list(columns))
        # A new row has no values for the columns to show.
        formset.can_add = False
        return formset

    def get_formsets_with_inlines(self, request: HttpRequest, obj: models.Model | None = None) -> Any:
        for inline in self.get_inline_instances(request, obj):
            yield inline.get_formset(request, obj), inline

    def get_inline_instances(self, request: HttpRequest, obj: models.Model | None = None) -> list[InlineModelAdmin]:
        instances = []
        for inline_class in self.get_inlines(request, obj):
            inline = inline_class(self.model, self.admin_site)
            if request:
                if not (
                    inline.has_view_or_change_permission(request, obj)
                    or inline.has_add_permission(request, obj)
                    or inline.has_delete_permission(request, obj)
                ):
                    continue
                if not inline.has_add_permission(request, obj):
                    inline.max_num = 0
            instances.append(inline)
        return instances

    def get_paginator(
        self,
        request: HttpRequest,
        queryset: models.QuerySet[Any],
        per_page: int,
        orphans: int = 0,
        allow_empty_first_page: bool = True,
    ) -> Any:
        return self.paginator(queryset, per_page, orphans, allow_empty_first_page)

    # Changelist options

    def get_list_display(self, request: HttpRequest) -> Sequence[Any]:
        return self.list_display

    def get_list_display_links(self, request: HttpRequest, list_display: Sequence[Any]) -> Sequence[Any] | None:
        if self.list_display_links or self.list_display_links is None or not list_display:
            return self.list_display_links
        return list(list_display)[:1]

    def get_list_filter(self, request: HttpRequest) -> Sequence[Any]:
        return self.list_filter

    def get_search_fields(self, request: HttpRequest) -> Sequence[str]:
        return self.search_fields

    def choice_label(self, obj: models.Model) -> str | ChoiceLabel:
        """A row as an option of a relation to this model, in a select of any admin.

        The values of ``choice_description`` follow the row's name on a second line, as the
        list shows them. Override it for an option with an icon or a label of its own.
        """
        cells = [list_cell(name, obj, self) for name in self.choice_description]
        texts = [cell["text"] for cell in cells if cell["kind"] not in {"empty", "boolean", "json"}]
        if not texts:
            return str(obj)
        return ChoiceLabel(str(obj), description=format_html_join(" · ", "{}", ((text,) for text in texts)))

    def choice_queryset(self, queryset: models.QuerySet[Any]) -> models.QuerySet[Any]:
        """The rows of a relation to this model, in this admin's ``fetch_mode``."""
        return self._fetch(queryset)

    def get_search_results(
        self, request: HttpRequest, queryset: models.QuerySet[Any], search_term: str
    ) -> tuple[models.QuerySet[Any], bool]:
        """Django's search: every word matches some field, ``^``, ``=`` and ``@`` prefixes included."""
        return django_options.ModelAdmin.get_search_results(self, request, queryset, search_term)  # type: ignore[arg-type]  # ty: ignore[invalid-argument-type]

    @cached_property
    def _build_filterset(self) -> Callable[[tuple[Any, ...], tuple[str, ...]], type[AdminFilterSet] | None]:
        # get_list_filter() can build its filters per request, so the cache has a bound.
        return lru_cache(maxsize=16)(partial(build_filterset, self))

    def _reads_password_hash(self, lookup: str) -> bool:
        """Whether a lookup is on a user's password hash, which it could read out one character at a time."""
        opts = self.opts
        for name in lookup.split(LOOKUP_SEP):
            try:
                field = opts.pk if name == "pk" else opts.get_field(name)
            except FieldDoesNotExist:
                return False
            if is_password_hash(field):
                return True
            if not field.is_relation or field.related_model is None:
                return False
            opts = field.related_model._meta
        return False

    def lookup_allowed(self, lookup: str, value: str, request: HttpRequest) -> bool:
        """Django's check of a lookup in the changelist URL; a ``Filter`` in ``list_filter`` allows its field path."""
        if self._reads_password_hash(lookup):
            return False
        admin = SimpleNamespace(
            model=self.model,
            date_hierarchy=self.date_hierarchy,
            get_list_filter=lambda request: [list_filter_path(item) for item in self.get_list_filter(request)],
        )
        return django_options.BaseModelAdmin.lookup_allowed(admin, lookup, value, request)  # type: ignore[arg-type]  # ty: ignore[invalid-argument-type]

    def get_filterset_class(self, request: HttpRequest) -> type[AdminFilterSet] | None:
        """The filter bar's ``FilterSet``, kept for the latest ``list_filter`` and ``search_fields``."""
        list_filter = list(self.get_list_filter(request))
        paths = {item[0] if isinstance(item, tuple | list) else list_filter_path(item) for item in list_filter}
        if self.date_hierarchy and self.date_hierarchy not in paths:
            list_filter.append(self.date_hierarchy)
        search_fields = tuple(self.get_search_fields(request))
        return self._build_filterset(
            tuple(tuple(item) if isinstance(item, list) else item for item in list_filter), search_fields
        )

    def prepare_rows(self, request: HttpRequest, rows: list[Any]) -> None:
        """Load what the columns read for a page of the list or a chunk of an export, in a few queries."""

    def get_changelist_queryset(self, request: HttpRequest, queryset: models.QuerySet[Any]) -> models.QuerySet[Any]:
        """The changelist's rows narrowed to ``list_only_fields`` or without ``list_defer_fields``."""
        if self.list_only_fields:
            return queryset.only(*self.list_only_fields)
        if self.list_defer_fields:
            return queryset.defer(*self.list_defer_fields)
        return queryset

    # Exports

    def has_export_permission(self, request: HttpRequest) -> bool:
        """Whoever sees the list can export it."""
        return self.has_view_or_change_permission(request)

    def get_export_fields(self, request: HttpRequest) -> Sequence[Any]:
        """``export_fields``, or every field and many-to-many field of the model without a user's password hash."""
        if self.export_fields is not None:
            return self.export_fields
        fields = (*self.opts.concrete_fields, *self.opts.many_to_many)
        return [field.name for field in fields if not is_password_hash(field)]

    def get_export_columns(self, request: HttpRequest) -> list[exports.Column]:
        return exports.get_columns(self, request)

    def get_export_formats(self, request: HttpRequest) -> list[formats.FileFormat]:
        """The formats of ``export_formats`` that can run here; Excel needs openpyxl."""
        named = (formats.FORMATS.get(name) for name in self.export_formats)
        return [format_ for format_ in named if format_ is not None and format_.is_available()]

    def export_name(self) -> str:
        """The start of an export's file name, before its date."""
        return str(self.opts.verbose_name_plural)

    def get_export_queryset(self, request: HttpRequest) -> models.QuerySet[Any]:
        """The changelist's rows for ``request.GET``, with every column loaded."""
        return self.get_changelist_instance(request).queryset.defer(None)

    def export_view(self, request: HttpRequest) -> HttpResponse:
        """Export the list as the changelist filters it: in the response, or as a task above the threshold."""
        if request.method != "POST":
            return HttpResponseRedirect(self.changelist_url(request))
        if not self.has_export_permission(request):
            raise PermissionDenied
        offered = {format_.name: format_ for format_ in self.get_export_formats(request)}
        export_format = offered.get(request.POST.get("format", ""))
        if export_format is None:
            return HttpResponseBadRequest(_("Pick one of the export formats."))
        query = request.POST.get("query", "")
        list_request = copy.copy(request)
        list_request.method = "GET"
        list_request.GET = QueryDict(query)
        try:
            queryset = self.get_export_queryset(list_request)
        except IncorrectLookupParameters:
            return HttpResponseBadRequest(_("The list's filters name a field the list does not have."))
        threshold = self.export_background_threshold
        if threshold is not None and (count := queryset.count()) > threshold:
            self.start_export(request, export_format, query, count)
            changelist_url = self.changelist_url(request)
            return HttpResponseRedirect(f"{changelist_url}?{query}" if query else changelist_url)
        columns = self.get_export_columns(list_request)
        buffer = io.BytesIO()
        try:
            export_format.write(
                columns, exports.export_rows(columns, queryset, partial(self.prepare_rows, list_request)), buffer
            )
        except formats.FileError as error:
            return HttpResponseBadRequest(str(error), content_type="text/plain")
        response = HttpResponse(buffer.getvalue(), content_type=export_format.content_type)
        filename = exports.export_filename(self.export_name(), export_format)
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        return response

    def start_export(self, request: HttpRequest, export_format: formats.FileFormat, query: str, count: int) -> None:
        """Queue an export job once the request's transaction commits, and say where the file turns up."""
        from django.contrib.contenttypes.models import ContentType

        from django_formwork.admin.models import ExportJob

        exports.fail_overdue_jobs()
        ExportJob.delete_expired()
        job = ExportJob.objects.create(
            user_id=cast("int | str", request.user.pk),
            site_name=self.admin_site.name,
            content_type=ContentType.objects.get_for_model(self.model, for_concrete_model=False),
            query=query,
            format=export_format.name,
        )
        transaction.on_commit(partial(self.admin_site.enqueue_export, job), using=router.db_for_write(ExportJob))
        job.refresh_from_db()
        exports_url = reverse(f"{self.admin_site.name}:exports", current_app=self.admin_site.name)
        name = model_ngettext(self.opts, count)
        if job.status == ExportJob.Status.DONE:
            download_url = reverse(f"{self.admin_site.name}:export_download", args=[job.pk])
            msg = format_html(
                _('Exported {count} {name}. <a href="{url}">Download the file</a>.'),
                count=count,
                name=name,
                url=download_url,
            )
            self.message_user(request, msg, messages.SUCCESS)
        elif job.status == ExportJob.Status.FAILED:
            msg = format_html(
                _('The export of {count} {name} failed. <a href="{url}">See Exports</a>.'),
                count=count,
                name=name,
                url=exports_url,
            )
            self.message_user(request, msg, messages.ERROR)
        else:
            msg = format_html(
                _('Exporting {count} {name} in the background. The file turns up under <a href="{url}">Exports</a>.'),
                count=count,
                name=name,
                url=exports_url,
            )
            self.message_user(request, msg, messages.INFO)

    # Imports

    def has_import_permission(self, request: HttpRequest) -> bool:
        """Whoever can add or change records can import; each row is checked again."""
        return self.has_add_permission(request) or self.has_change_permission(request)

    def get_import_formats(self, request: HttpRequest) -> list[formats.FileFormat]:
        """The formats of ``import_formats`` that can run here; Excel needs openpyxl."""
        named = (formats.FORMATS.get(name) for name in self.import_formats)
        return [format_ for format_ in named if format_ is not None and format_.is_available()]

    def get_import_fields(self, request: HttpRequest) -> Sequence[str]:
        """``import_fields``, or the add form's fields without the read-only ones and the files."""
        if self.import_fields is not None:
            return self.import_fields
        readonly = set(self.get_readonly_fields(request))
        names = flatten_fieldsets(cast("_FieldsetSpec", self.get_fieldsets(request)))
        return [name for name in names if name not in readonly and not self._is_file_field(name)]

    def _is_file_field(self, name: str) -> bool:
        try:
            return isinstance(self.opts.get_field(name), models.FileField)
        except FieldDoesNotExist:
            return False

    def get_import_id_fields(self, request: HttpRequest) -> Sequence[str]:
        """``import_id_fields``, or the primary key."""
        return self.import_id_fields if self.import_id_fields is not None else [self.opts.pk.name]

    def get_import_form(self, request: HttpRequest) -> type[forms.ModelForm[Any]]:
        """The form each row of an import runs through: the add form with ``get_import_fields()``."""
        return self.get_form(request, None, fields=list(self.get_import_fields(request)))

    def import_view(self, request: HttpRequest) -> HttpResponse:
        """Check a file's rows with the admin's form; a second post of the same file saves them."""
        if not self.has_import_permission(request):
            raise PermissionDenied
        import_formats = self.get_import_formats(request)
        if not import_formats:
            raise Http404
        posted = request.method == "POST"
        if posted and "_import" in request.POST and (run := imports.find_run(self, request)) is not None:
            return self._already_imported(request, run)
        form = imports.ImportFileForm(
            request.POST if posted else None, request.FILES if posted else None, formats=import_formats
        )
        result = None
        stale = False
        if posted and form.is_valid():
            content = form.cleaned_data["file"].read()
            try:
                table = cast("formats.FileFormat", form.file_format).read(io.BytesIO(content))
                result = imports.check_import(self, request, table, content)
            except formats.FileError as error:
                form.add_error("file", str(error))
            else:
                if "_import" in request.POST:
                    stale = request.POST.get("digest") != result.digest
                    if not stale and result.can_import:
                        return self.response_import(request, form, result)
        return self._import_page(request, form, result, stale=stale)

    def _import_page(
        self, request: HttpRequest, form: forms.Form, result: imports.ImportResult | None, *, stale: bool = False
    ) -> HttpResponse:
        context = self.page_context(
            request,
            title=_("Import %(name)s") % {"name": self.opts.verbose_name_plural},
            subtitle=None,
            form=form,
            result=result,
            preview=imports.preview_rows(self, result) if result is not None else [],
            preview_limit=imports.PREVIEW_LIMIT,
            guide=imports.column_guide(self, request),
            stale=stale,
            # The import keeps this token, so that a second post of the same preview saves nothing.
            token=token_urlsafe(),
            earlier_run=imports.earlier_run(self, result) if result is not None and not stale else None,
            media=self.media + form.media,
        )
        return self.render(request, self._templates(self.import_template, "import.html"), context)

    def response_import(self, request: HttpRequest, form: forms.Form, result: imports.ImportResult) -> HttpResponse:
        """Save the checked rows and return to the list, or show why nothing was saved."""
        try:
            added, changed = imports.import_once(self, request, result)
        except imports.AlreadyImportedError as error:
            return self._already_imported(request, error.run)
        except IntegrityError as error:
            form.add_error(None, _("Saving failed, nothing was imported: %(error)s") % {"error": error})
            return self._import_page(request, form, None)
        count = added + changed
        msg = ngettext(
            "Imported %(count)s %(name)s: %(added)s added, %(changed)s changed.",
            "Imported %(count)s %(name)s: %(added)s added, %(changed)s changed.",
            count,
        ) % {"count": count, "name": model_ngettext(self.opts, count), "added": added, "changed": changed}
        self.message_user(request, msg, messages.SUCCESS)
        return HttpResponseRedirect(self.changelist_url(request))

    def _already_imported(self, request: HttpRequest, run: ImportRun) -> HttpResponse:
        """Answer a second post of an import, such as a double click or a retry after a timeout."""
        msg = _("This import has already run: %(added)s added, %(changed)s changed. It did not run again.") % {
            "added": run.added,
            "changed": run.changed,
        }
        self.message_user(request, msg, messages.INFO)
        return HttpResponseRedirect(self.changelist_url(request))

    # The info dialog

    def info_view(self, request: HttpRequest) -> HttpResponse:
        """The changelist's info dialog: what the search looks in, the fields and, for a superuser, the table."""
        if not self.has_view_or_change_permission(request):
            raise PermissionDenied
        paginator = self.get_paginator(request, self.get_queryset(request).order_by("pk"), 1)
        context = {
            "opts": self.opts,
            "model_admin": self,
            "search_fields": describe_search(self.model, self.get_search_fields(request)),
            "search_help_text": self.search_help_text,
            "fields": describe_fields(self.opts),
            "ordering": [str(item) for item in self.get_ordering(request) or self.opts.ordering or ("-pk",)],
            "row_count": paginator.count,
            "row_count_is_estimate": getattr(paginator, "is_estimate", False),
            "table": describe_table(self.model) if getattr(request.user, "is_superuser", False) else None,
            "model_path": f"{self.model.__module__}.{self.model.__qualname__}",
            "admin_path": f"{type(self).__module__}.{type(self).__qualname__}",
        }
        return self.render(request, self._templates(None, "change_list_info.html"), context)

    # Slots

    def _slot_method(self, slot: str, page: str = "list") -> Callable[..., str] | None:
        return getattr(self, f"{page}_{slot}", None) if slot in SLOTS else None

    def _slots(
        self, request: HttpRequest, page: str, subject: Any, url: Callable[[str], str], closed: Sequence[str] = ()
    ) -> dict[str, dict[str, Any]]:
        """A page's filled slots by name: the HTML, or for a lazy slot its skeleton and its URL.

        A slot in ``closed`` does not run. It loads from its URL, as a lazy slot does, when the user shows it.
        """
        slots = {}
        for slot in SLOTS:
            method = self._slot_method(slot, page)
            if method is None:
                continue
            if slot in closed or getattr(method, "slot_lazy", False):
                slots[slot] = {
                    "skeleton": self.slot_skeleton(request, method),
                    "url": url(slot),
                    "closed": slot in closed,
                }
            elif html := method(request, subject):
                slots[slot] = {"html": mark_safe(html)}  # noqa: S308
        return slots

    def slot_skeleton(self, request: HttpRequest, method: Callable[..., str]) -> str | None:
        """The HTML of the skeleton that ``@slot`` gives ``method``, else ``None``."""
        skeleton = getattr(method, "slot_skeleton", None)
        if skeleton is None:
            return None
        return mark_safe(render_to_string(skeleton, {"model_admin": self, "opts": self.opts}, request))  # noqa: S308

    def get_slots(self, request: HttpRequest, cl: ChangeList) -> dict[str, dict[str, Any]]:
        """The list's filled slots by name. A slot that returns nothing has no entry."""
        if cl.is_popup:
            return {}

        def url(slot: str) -> str:
            url = reverse(self.url_name("slot"), args=(slot,), current_app=self.admin_site.name)
            return f"{url}?{cl.slot_query}" if cl.slot_query else url

        closed = ("top",) if request.session.get(self._list_top_closed_key()) else ()
        return self._slots(request, "list", cl.queryset.order_by(), url, closed)

    def _list_top_closed_key(self) -> str:
        return f"formwork_admin:closed:{self.opts.label_lower}:list_top"

    def get_change_slots(self, request: HttpRequest, obj: models.Model) -> dict[str, dict[str, Any]]:
        """The change page's filled slots by name. A slot that returns nothing has no entry."""

        def url(slot: str) -> str:
            return reverse(self.url_name("change_slot"), args=(quote(obj.pk), slot), current_app=self.admin_site.name)

        return self._slots(request, "change", obj, url)

    def slot_view(self, request: HttpRequest, slot: str) -> HttpResponse:
        """The HTML of a lazy slot, for the rows that the list's filters in ``request.GET`` leave.

        A POST hides the top slot of this list, or shows it again, for the rest of the user's session.
        """
        if not self.has_view_or_change_permission(request):
            raise PermissionDenied
        method = self._slot_method(slot)
        if method is None:
            raise Http404
        if request.method == "POST":
            if slot != "top":
                raise Http404
            if request.POST.get("closed"):
                request.session[self._list_top_closed_key()] = True
            else:
                request.session.pop(self._list_top_closed_key(), None)
            return HttpResponse(status=204)
        try:
            queryset = self.get_changelist_instance(request).queryset.order_by()
        except IncorrectLookupParameters:
            return HttpResponseBadRequest(_("The list's filters name a field the list does not have."))
        return HttpResponse(method(request, queryset))

    def change_slot_view(self, request: HttpRequest, object_id: str, slot: str) -> HttpResponse:
        """The HTML of a lazy slot of an object's change page."""
        if not self.has_view_or_change_permission(request):
            raise PermissionDenied
        method = self._slot_method(slot, "change")
        obj = self.get_object(request, unquote(object_id))
        if method is None or obj is None:
            raise Http404
        if not self.has_view_or_change_permission(request, obj):
            raise PermissionDenied
        return HttpResponse(method(request, obj))

    def row_details_view(self, request: HttpRequest, object_id: str) -> HttpResponse:
        """The HTML of a lazy ``row_details``, for the object's row of the list."""
        if not self.has_view_or_change_permission(request):
            raise PermissionDenied
        obj = self.get_object(request, unquote(object_id))
        if self.row_details is None or obj is None:
            raise Http404
        if not self.has_view_or_change_permission(request, obj):
            raise PermissionDenied
        return HttpResponse(self.row_details(request, obj))

    def cell_view(self, request: HttpRequest, field: str) -> HttpResponse:
        """The full widget of an editable cell, for the stub that the list rendered in its place.

        The query names the row's ``pk`` and form ``prefix``, and holds the stub's inputs under their names.
        """
        if not self.has_change_permission(request):
            raise PermissionDenied
        if field not in self.list_editable:
            raise Http404
        try:
            pk = self.opts.pk.to_python(request.GET.get("pk"))
        except ValidationError as error:
            raise Http404 from error
        # Built by the list's formset, so that a hook of the formset gives the row its choices.
        form = formset_row(
            self.get_changelist_formset(request),
            request.GET.get("prefix", ""),
            field,
            request.GET,
            queryset=self.get_queryset(request).filter(pk=pk),
        )
        if form is None:
            raise Http404
        if not self.has_change_permission(request, form.instance):
            raise PermissionDenied
        return HttpResponse(loaded_widget(form[field]))

    def change_cell_view(self, request: HttpRequest, object_id: str, field: str) -> HttpResponse:
        """The full widget of a cell of a tabular inline, for the stub that the change form rendered in its place.

        The query names the row's ``pk`` and form ``prefix``, and holds the stub's inputs under their names.
        """
        obj = self.get_object(request, unquote(object_id))
        if obj is None:
            raise Http404
        if not self.has_change_permission(request, obj):
            raise PermissionDenied
        row_prefix = request.GET.get("prefix", "")
        formset_prefix = row_prefix.rpartition("-")[0]
        found = next((item for item in self._inline_formsets(request, obj) if item[2] == formset_prefix), None)
        if found is None:
            raise Http404
        FormSet, inline, prefix = found  # noqa: N806
        if not inline.has_change_permission(request, obj):
            raise PermissionDenied
        try:
            pk = inline.opts.pk.to_python(request.GET.get("pk"))
        except ValidationError as error:
            raise Http404 from error
        kwargs = self.get_formset_kwargs(request, obj, inline, prefix)
        # Built by the inline's formset, which keeps the rows of this object only.
        form = formset_row(
            FormSet,
            row_prefix,
            field,
            request.GET,
            **{**kwargs, "queryset": kwargs["queryset"].filter(pk=pk)},
        )
        if form is None or field not in form.fields or form.fields[field].disabled:
            raise Http404
        return HttpResponse(loaded_widget(form[field]))

    # Actions

    def _get_base_actions(self, action_location: ActionLocation = ActionLocation.CHANGE_LIST) -> list[Action]:
        own = [action for action in (self.get_action(item, action_location) for item in self.actions or ()) if action]
        names = {action.name for action in own}
        # The site's actions come first, unless the admin has its own under that name.
        actions = [
            self._action(func, name)
            for name, func in self.admin_site.actions
            if name not in names and action_location in getattr(func, "locations", [ActionLocation.CHANGE_LIST])
        ]
        return actions + own

    @staticmethod
    def _action(func: Callable[..., Any], name: str) -> Action:
        description = getattr(func, "short_description", None) or capfirst(name.replace("_", " "))
        return Action(
            func=func,
            name=name,
            description=description,
            plural_description=getattr(func, "plural_description", description),
            locations=getattr(func, "locations", [ActionLocation.CHANGE_LIST]),
        )

    def _filter_actions_by_permissions(self, request: HttpRequest, actions: list[Action]) -> list[Action]:
        """Keep the actions the user may run: no ``allowed_permissions``, or any one of them."""
        allowed = []
        for action in actions:
            permissions = getattr(action.func, "allowed_permissions", None)
            if permissions is None or any(
                getattr(self, f"has_{permission}_permission")(request) for permission in permissions
            ):
                allowed.append(action)
        return allowed

    def get_actions(
        self, request: HttpRequest, action_location: ActionLocation = ActionLocation.CHANGE_LIST
    ) -> dict[str, Action]:
        if self.actions is None or IS_POPUP_VAR in request.GET:
            return {}
        actions = self._filter_actions_by_permissions(request, self._get_base_actions(action_location))
        return {action.name: action for action in actions}

    def _actions_at(self, request: HttpRequest, action_location: ActionLocation) -> dict[str, Action]:
        """``get_actions()`` for one location, also from an override written before Django 6.1.

        Such an override gives the list's actions and none for the change form, as in Django.
        """
        if "action_location" in get_func_args(self.get_actions):
            actions = self.get_actions(request, action_location=action_location)
        elif action_location == ActionLocation.CHANGE_LIST:
            actions = self.get_actions(request)
        else:
            return {}
        # An override can still build Django 6.0's (func, name, description) tuples.
        return {
            name: action
            if isinstance(action, Action)
            else Action(action[0], action[1], action[2], action[2], [ActionLocation.CHANGE_LIST])
            for name, action in actions.items()
        }

    def get_action(
        self, action: str | Callable[..., Any], action_location: ActionLocation = ActionLocation.CHANGE_LIST
    ) -> Action | None:
        if callable(action):
            func, name = action, action.__name__  # ty: ignore[missing-attribute]
        elif hasattr(self.__class__, action):
            # A method comes off the class, so it gets the admin as its first argument like a function.
            func, name = getattr(self.__class__, action), action
        else:
            try:
                func, name = self.admin_site.get_action(action), action
            except KeyError:
                return None
        if action_location not in getattr(func, "locations", [ActionLocation.CHANGE_LIST]):
            return None
        return self._action(func, name)

    def get_action_choices(
        self, request: HttpRequest, action_location: ActionLocation = ActionLocation.CHANGE_LIST
    ) -> list[dict[str, Any]]:
        """The actions as the page draws them: name, label, icon, help text, and whether it destroys or
        shows as a button.

        The list labels an action with its plural description, the change form with its description.
        """
        names = model_format_dict(self.opts)
        choices = []
        for action in self._actions_at(request, action_location).values():
            if action_location == ActionLocation.CHANGE_LIST:
                label = action.plural_description
            else:
                label = action.description
            choices.append(
                {
                    "name": action.name,
                    "label": str(label) % names,
                    "icon": getattr(action.func, "icon", ""),
                    "danger": getattr(action.func, "danger", False),
                    "help_text": str(getattr(action.func, "help_text", "")) % names,
                    "button": getattr(action.func, "button", False),
                }
            )
        return choices

    def response_action(
        self,
        request: HttpRequest,
        queryset: models.QuerySet[Any],
        action_location: ActionLocation = ActionLocation.CHANGE_LIST,
    ) -> HttpResponse | None:
        """Run the posted action over the selected rows, or over every filtered row with ``select_across``.

        The change form posts ``CHANGE_FORM-action`` and runs it over its own row only.
        """
        in_list = action_location == ActionLocation.CHANGE_LIST
        name = request.POST.get("action" if in_list else f"{action_location.value}-action", "")
        actions = self._actions_at(request, action_location)
        if name not in actions:
            self.message_user(request, _("No action selected."), messages.WARNING)
            return None
        selected = request.POST.getlist(ACTION_CHECKBOX_NAME)
        select_across = in_list and request.POST.get("select_across") == "1"
        if not selected and not select_across:
            msg = _("Items must be selected in order to perform actions on them. No items have been changed.")
            self.message_user(request, msg, messages.WARNING)
            return None
        if not select_across:
            queryset = queryset.filter(pk__in=selected)
        func: Callable[..., Any] = actions[name].func
        form_class = getattr(func, "form", None)
        if form_class is not None or getattr(func, "confirm", False):
            posted = request.POST.get("post") == "yes"
            form = form_class(request.POST if posted else None, prefix="action") if form_class else None
            if not posted or (form is not None and not form.is_valid()):
                return self.render_action_page(request, queryset, actions[name], action_location, form)
            if form is not None:
                response = func(self, request, queryset, form=form)
            else:
                response = func(self, request, queryset)
        else:
            response = func(self, request, queryset)
        if hasattr(response, "status_code"):
            return response
        return HttpResponseRedirect(request.get_full_path())

    def render_action_page(
        self,
        request: HttpRequest,
        queryset: models.QuerySet[Any],
        action: Action,
        action_location: ActionLocation,
        form: forms.Form | None,
    ) -> HttpResponse:
        """The page an action with ``confirm`` or ``form`` shows before it runs.

        A ``confirm`` question can use the model's names, ``%(count)s`` and ``%(name)s``, the name that
        agrees with the count.
        """
        in_list = action_location == ActionLocation.CHANGE_LIST
        select_across = in_list and request.POST.get("select_across") == "1"
        func = action.func
        count = queryset.count()
        names = {**model_format_dict(self.opts), "count": count, "name": model_ngettext(self.opts, count)}
        label = capfirst(str(action.plural_description if in_list else action.description) % names)
        confirm = getattr(func, "confirm", False)
        shown = list(queryset[:FIRST_OBJECTS])
        context = self.page_context(
            request,
            title=label,
            subtitle=None,
            action={
                "name": action.name,
                "label": label,
                "icon": getattr(func, "icon", ""),
                "danger": getattr(func, "danger", False),
                "help_text": str(getattr(func, "help_text", "")) % names,
                "question": "" if isinstance(confirm, bool) else str(confirm) % names,
            },
            action_field="action" if in_list else f"{action_location.value}-action",
            action_checkbox_name=ACTION_CHECKBOX_NAME,
            selected=request.POST.getlist(ACTION_CHECKBOX_NAME),
            select_across=select_across,
            count=count,
            objects_name=names["name"],
            objects=[(o, reverse(self.url_name("change"), args=(quote(o.pk),))) for o in shown],
            more=max(count - len(shown), 0),
            object=None if in_list else (shown[0] if shown else None),
            back_url=request.get_full_path(),
            form=form,
            media=self.media + (form.media if form is not None else forms.Media()),
        )
        return self.render(
            request, self._templates(self.action_confirmation_template, "action_confirmation.html"), context
        )

    # Saving

    def save_form(self, request: HttpRequest, form: forms.ModelForm[Any], change: bool) -> models.Model:
        return form.save(commit=False)

    def save_model(self, request: HttpRequest, obj: models.Model, form: forms.ModelForm[Any], change: bool) -> None:
        obj.save()

    def delete_model(self, request: HttpRequest, obj: models.Model) -> None:
        obj.delete()

    def delete_queryset(self, request: HttpRequest, queryset: models.QuerySet[Any]) -> None:
        queryset.delete()

    def save_formset(self, request: HttpRequest, form: forms.ModelForm[Any], formset: Any, change: bool) -> None:
        formset.save()

    def save_related(self, request: HttpRequest, form: forms.ModelForm[Any], formsets: list[Any], change: bool) -> None:
        form.save_m2m()
        for formset in formsets:
            self.save_formset(request, form, formset, change=change)

    def get_changeform_initial_data(self, request: HttpRequest) -> dict[str, Any]:
        initial: dict[str, Any] = dict(request.GET.items())
        for key, value in initial.items():
            try:
                field = self.opts.get_field(key)
            except FieldDoesNotExist:
                continue
            if isinstance(field, models.ManyToManyField):
                initial[key] = value.split(",")
        return initial

    def construct_change_message(
        self, request: HttpRequest, form: forms.ModelForm[Any], formsets: list[Any], add: bool = False
    ) -> list[dict[str, Any]]:
        """Django's change message, with the values before and after each changed field."""
        return history.change_message(form, formsets, add)

    def get_deleted_objects(
        self, objs: Any, request: HttpRequest
    ) -> tuple[list[Any], dict[str, int], set[str], list[Any]]:
        """Django's ``get_deleted_objects``, but a row of a ``ManyToManyField`` names the two objects it links.

        Django shows such a row as "Item_tags object (1)".
        """
        try:
            first = objs[0]
        except IndexError:
            return [], {}, set(), []
        collector = _NestedObjects(using=router.db_for_write(first._meta.model), origin=objs)
        collector.collect(objs)
        # The stubs key model_objs by name; Django keys it by model.
        model_objs = cast("dict[type[models.Model], set[models.Model]]", collector.model_objs)
        # The collector reads the rows with FETCH_PEERS, so the first line of a link row loads both ends of all.
        links = {
            model: [field.name for field in model._meta.fields if field.is_relation]
            for model in model_objs
            if model._meta.auto_created
        }
        perms_needed: set[str] = set()

        def change_link(obj: models.Model) -> SafeString:
            opts = obj._meta
            try:
                change_url = reverse(
                    f"{self.admin_site.name}:{opts.app_label}_{opts.model_name}_change", args=(quote(obj.pk),)
                )
            except NoReverseMatch:
                return escape(obj)
            return format_html('<a href="{}">{}</a>', change_url, display_for_value(str(obj), EMPTY_VALUE_STRING))

        def format_callback(obj: models.Model) -> DeletedObject:
            if type(obj) in links:
                return DeletedObject(
                    obj, lambda: escape(" \u2192 ".join(str(getattr(obj, end)) for end in links[type(obj)]))
                )
            if not self.admin_site.is_registered(type(obj)):
                return DeletedObject(obj, lambda: escape(obj))
            if not self.admin_site.get_model_admin(type(obj)).has_delete_permission(request, obj):
                perms_needed.add(str(obj._meta.verbose_name))
            return DeletedObject(obj, lambda: change_link(obj))

        to_delete = collector.nested(format_callback)
        protected = [format_callback(obj) for obj in collector.protected]
        model_count = {str(model._meta.verbose_name_plural): len(found) for model, found in model_objs.items()}
        return to_delete, model_count, perms_needed, protected

    # History

    def log_addition(self, request: HttpRequest, obj: models.Model, message: Any) -> None:
        self.admin_site.history.log(request, [obj], history.ADD, message)

    def log_change(self, request: HttpRequest, obj: models.Model, message: Any) -> None:
        self.admin_site.history.log(request, [obj], history.CHANGE, message)

    def log_deletions(self, request: HttpRequest, queryset: Any) -> None:
        self.admin_site.history.log(request, queryset, history.DELETE)

    def message_user(
        self,
        request: HttpRequest,
        message: str,
        level: int | str = messages.INFO,
        extra_tags: str = "",
        fail_silently: bool = False,
    ) -> None:
        if not isinstance(level, int):
            try:
                level = cast("int", getattr(messages.constants, level.upper()))
            except AttributeError:
                levels = messages.constants.DEFAULT_TAGS.values()
                msg = f"Bad message level string: `{level}`. Possible values are: {', '.join(f'`{item}`' for item in levels)}"
                raise ValueError(msg) from None
        messages.add_message(request, level, message, extra_tags=extra_tags, fail_silently=fail_silently)

    # Responses

    def get_preserved_filters(self, request: HttpRequest) -> str:
        """The changelist state to return to, as ``_changelist_filters=...``."""
        match = request.resolver_match
        if not self.preserve_filters or match is None:
            return ""
        if match.url_name == f"{self.opts.app_label}_{self.opts.model_name}_changelist":
            preserved = self.get_changelist_instance(request).encoded_params
        else:
            preserved = request.GET.get(PRESERVED_FILTERS_VAR, "")
        return f"{PRESERVED_FILTERS_VAR}={quote_plus(preserved)}" if preserved else ""

    def get_icon(self) -> str:
        """The model's icon: ``icon``, or a placeholder shape that the site picks."""
        return self.icon or self.admin_site.placeholder_icon(self.model)

    def changelist_url(self, request: HttpRequest) -> str:
        """The changelist with the filters this page carried."""
        url = reverse(self.url_name("changelist"))
        preserved = request.GET.get(PRESERVED_FILTERS_VAR, "")
        if self.preserve_filters and preserved:
            return f"{url}?{preserved}"
        return url

    def with_preserved_filters(self, request: HttpRequest, url: str) -> str:
        preserved = self.get_preserved_filters(request)
        if not preserved:
            return url
        return f"{url}{'&' if '?' in url else '?'}{preserved}"

    def _object_link(self, obj: models.Model) -> str:
        url = reverse(self.url_name("change"), args=(quote(obj.pk),))
        return format_html('<a href="{}">{}</a>', url, obj)

    def response_popup(self, request: HttpRequest, data: dict[str, str]) -> HttpResponse:
        """The page that hands a dialog's saved or deleted row back to the form that opened it."""
        opts = self.opts
        templates = self.popup_response_template or [
            f"formwork_admin/{opts.app_label}/{opts.model_name}/popup_response.html",
            f"formwork_admin/{opts.app_label}/popup_response.html",
            "formwork_admin/popup_response.html",
        ]
        return self.render(request, templates, {"popup_response_data": json.dumps(data)})

    def response_add(
        self, request: HttpRequest, obj: models.Model, post_url_continue: str | None = None
    ) -> HttpResponse:
        if IS_POPUP_VAR in request.POST:
            to_field = request.POST.get(TO_FIELD_VAR)
            value = obj.serializable_value(str(to_field) if to_field else obj._meta.pk.attname)
            return self.response_popup(request, {"value": str(value), "obj": str(obj)})
        msg_dict = {"name": self.opts.verbose_name, "obj": self._object_link(obj)}
        if "_continue" in request.POST or (
            "_saveasnew" in request.POST and self.save_as_continue and self.has_change_permission(request, obj)
        ):
            msg = _("The {name} “{obj}” was added successfully.")
            if self.has_change_permission(request, obj):
                msg += " " + _("You may edit it again below.")
            self.message_user(request, format_html(msg, **msg_dict), messages.SUCCESS)
            url = post_url_continue or reverse(self.url_name("change"), args=(quote(obj.pk),))
            return HttpResponseRedirect(self.with_preserved_filters(request, url))
        if "_addanother" in request.POST:
            msg = format_html(
                _("The {name} “{obj}” was added successfully. You may add another {name} below."), **msg_dict
            )
            self.message_user(request, msg, messages.SUCCESS)
            return HttpResponseRedirect(self.with_preserved_filters(request, request.path))
        msg = format_html(_("The {name} “{obj}” was added successfully."), **msg_dict)
        self.message_user(request, msg, messages.SUCCESS)
        return self.response_post_save_add(request, obj)

    def response_change(self, request: HttpRequest, obj: models.Model) -> HttpResponse:
        if IS_POPUP_VAR in request.POST:
            to_field = request.POST.get(TO_FIELD_VAR)
            match = request.resolver_match
            new_value = obj.serializable_value(str(to_field) if to_field else obj._meta.pk.attname)
            data = {
                "action": "change",
                "value": str(unquote(match.kwargs["object_id"]) if match else new_value),
                "obj": str(obj),
                "new_value": str(new_value),
            }
            return self.response_popup(request, data)
        msg_dict = {"name": self.opts.verbose_name, "obj": self._object_link(obj)}
        if "_continue" in request.POST:
            msg = format_html(
                _("The {name} “{obj}” was changed successfully. You may edit it again below."), **msg_dict
            )
            self.message_user(request, msg, messages.SUCCESS)
            # The form comes back at the pages of the inlines it showed.
            pages = urlencode([(key, value) for key, value in request.GET.items() if key.endswith("-page")])
            url = f"{request.path}?{pages}" if pages else request.path
            return HttpResponseRedirect(self.with_preserved_filters(request, url))
        if "_saveasnew" in request.POST:
            msg = format_html(_("The {name} “{obj}” was added successfully. You may edit it again below."), **msg_dict)
            self.message_user(request, msg, messages.SUCCESS)
            url = reverse(self.url_name("change"), args=(quote(obj.pk),))
            return HttpResponseRedirect(self.with_preserved_filters(request, url))
        if "_addanother" in request.POST:
            msg = format_html(
                _("The {name} “{obj}” was changed successfully. You may add another {name} below."), **msg_dict
            )
            self.message_user(request, msg, messages.SUCCESS)
            return HttpResponseRedirect(self.with_preserved_filters(request, reverse(self.url_name("add"))))
        msg = format_html(_("The {name} “{obj}” was changed successfully."), **msg_dict)
        self.message_user(request, msg, messages.SUCCESS)
        return self.response_post_save_change(request, obj)

    def _response_post_save(self, request: HttpRequest, obj: models.Model) -> HttpResponse:
        if self.has_view_or_change_permission(request):
            return HttpResponseRedirect(self.changelist_url(request))
        return HttpResponseRedirect(reverse(f"{self.admin_site.name}:index"))

    def response_post_save_add(self, request: HttpRequest, obj: models.Model) -> HttpResponse:
        return self._response_post_save(request, obj)

    def response_post_save_change(self, request: HttpRequest, obj: models.Model) -> HttpResponse:
        return self._response_post_save(request, obj)

    def response_delete(self, request: HttpRequest, obj_display: str, obj_id: Any) -> HttpResponse:
        if IS_POPUP_VAR in request.POST:
            return self.response_popup(request, {"action": "delete", "value": str(obj_id)})
        msg = _("The %(name)s “%(obj)s” was deleted successfully.") % {
            "name": self.opts.verbose_name,
            "obj": obj_display,
        }
        self.message_user(request, msg, messages.SUCCESS)
        if self.has_change_permission(request, None) or self.has_view_permission(request, None):
            return HttpResponseRedirect(self.changelist_url(request))
        return HttpResponseRedirect(reverse(f"{self.admin_site.name}:index"))

    def _get_obj_does_not_exist_redirect(self, request: HttpRequest, object_id: str) -> HttpResponse:
        msg = _("%(name)s with ID “%(key)s” doesn’t exist. Perhaps it was deleted?") % {
            "name": capfirst(self.opts.verbose_name),
            "key": unquote(object_id),
        }
        self.message_user(request, msg, messages.WARNING)
        return HttpResponseRedirect(reverse(f"{self.admin_site.name}:index"))

    # Templates

    def _templates(self, custom: str | Sequence[str] | None, name: str) -> Any:
        if custom:
            return custom
        app_label, model_name = self.opts.app_label, self.opts.model_name
        return [
            f"formwork_admin/{app_label}/{model_name}/{name}",
            f"formwork_admin/{app_label}/{name}",
            f"formwork_admin/{name}",
        ]

    def render(self, request: HttpRequest, templates: Any, context: dict[str, Any]) -> HttpResponse:
        request.current_app = self.admin_site.name
        return AdminTemplateResponse(request, templates, context)

    def page_context(self, request: HttpRequest, **context: Any) -> dict[str, Any]:
        """The site's context, this model's metadata and ``context``."""
        return {
            **self.admin_site.each_context(request),
            "opts": self.opts,
            "model_admin": self,
            "app_label": self.opts.app_label,
            "changelist_url": self.changelist_url(request),
            "has_view_permission": self.has_view_permission(request),
            "has_add_permission": self.has_add_permission(request),
            "has_change_permission": self.has_change_permission(request),
            "has_delete_permission": self.has_delete_permission(request),
            "preserved_filters": self.get_preserved_filters(request),
            **context,
        }

    # Views

    def changelist_view(self, request: HttpRequest, extra_context: dict[str, Any] | None = None) -> HttpResponse:
        if not self.has_view_or_change_permission(request):
            raise PermissionDenied
        try:
            cl = self.get_changelist_instance(request)
            cl.queryset  # noqa: B018
        except IncorrectLookupParameters:
            # A lookup that names no field: Django's changelist starts over without the query.
            if ERROR_FLAG in request.GET:
                raise
            msg = _("The address had a filter this list cannot apply. The list shows all rows instead.")
            self.message_user(request, msg, messages.WARNING)
            return HttpResponseRedirect(f"{request.path}?{ERROR_FLAG}=1")
        actions = self.get_action_choices(request)

        if request.method == "POST" and "action" in request.POST and "_save" not in request.POST:
            if not actions:
                raise PermissionDenied
            response = self.response_action(request, queryset=cl.queryset)
            return response or HttpResponseRedirect(request.get_full_path())

        formset = None
        saving = request.method == "POST" and "_save" in request.POST
        if cl.list_editable and self.has_change_permission(request):
            FormSet = self.get_changelist_formset(request)  # noqa: N806
            if saving:
                # The post holds the changed rows alone, and the save reads no other row.
                edited = {*self._get_edited_object_pks(request, FormSet.get_default_prefix())}
                formset = FormSet(request.POST, request.FILES, queryset=cl.root_queryset.filter(pk__in=edited))
                if any(form.has_changed() for form in formset.extra_forms):
                    msg = "list_editable does not allow adding."
                    raise BadRequest(msg)
                locked, gone = self._drop_unsavable_rows(request, formset)
                self._message_unsaved(request, len(locked), len(gone))
                if formset.is_valid():
                    saved: dict[Any, int] = {}
                    with transaction.atomic(using=router.db_for_write(self.model)):
                        for form in formset.forms:
                            if form.has_changed():
                                obj = self.save_form(request, form, change=True)
                                self.save_model(request, obj, form, change=True)
                                self.save_related(request, form, formsets=[], change=True)
                                self.log_change(request, obj, self.construct_change_message(request, form, []))
                                saved[obj.pk] = row_number(form)
                    if saved:
                        name = model_ngettext(self.opts, len(saved))
                        msg = ngettext(
                            "%(count)s %(name)s was changed successfully.",
                            "%(count)s %(name)s were changed successfully.",
                            len(saved),
                        )
                        self.message_user(request, msg % {"count": len(saved), "name": name}, messages.SUCCESS)
                    if request.headers.get("HX-Request") == "true":
                        return self._saved_rows(request, cl, FormSet, saved, locked, gone, actions)
                    return HttpResponseRedirect(request.get_full_path())
                # A failed save shows the page with its errors. The rows the post leaves out keep their places,
                # so the formset reads them in the page's order.
                rows = cl.root_queryset.filter(pk__in=edited | {obj.pk for obj in cl.result_list})
                formset = FormSet(request.POST, request.FILES, queryset=rows.order_by(*cl.ordering))
            else:
                formset = FormSet(queryset=cast("models.QuerySet[Any]", cl.page.object_list))
            self._drop_unsavable_rows(request, formset)
            if saving:
                cl.keep_rows([form.instance.pk for form in formset.forms])
            share_choices(formset, share=self.share_choices)
            if self.list_editable_stubs:
                stub_formset(formset, self._cell_url, share=self.share_choices)
            cl.formset = formset
        elif cl.list_editable and saving:
            # The user lost the permission while the list was open. The page now shows every row as text.
            prefix = self.get_changelist_formset(request).get_default_prefix()
            self._message_unsaved(request, len({*self._get_edited_object_pks(request, prefix)}), 0)

        context = self.page_context(
            request,
            cl=cl,
            title=cl.title,
            subtitle=None,
            actions=actions,
            action_checkbox_name=ACTION_CHECKBOX_NAME,
            actions_selection_counter=self.actions_selection_counter,
            formset=formset,
            media=self.media
            + (formset.media if formset is not None else forms.Media())
            + (cl.filter_form.media if cl.filter_form is not None else forms.Media()),
            is_popup=cl.is_popup,
            to_field=cl.to_field,
            slots=self.get_slots(request, cl),
            # The dialog picks a row; exports and imports stay on the full page.
            export_formats=(
                self.get_export_formats(request) if self.has_export_permission(request) and not cl.is_popup else []
            ),
            export_url=reverse(self.url_name("export"), current_app=self.admin_site.name),
            import_url=(
                reverse(self.url_name("import"), current_app=self.admin_site.name)
                if self.has_import_permission(request) and self.get_import_formats(request) and not cl.is_popup
                else ""
            ),
            history_url=self._history_list_url(request) if not cl.is_popup else "",
            **(extra_context or {}),
        )
        response = self.render(request, self._templates(self.change_list_template, "change_list.html"), context)
        if (
            request.method == "GET"
            and request.headers.get("HX-Request")
            and cl.encode(request.GET) != cl.encoded_params
        ):
            # The address bar shows the filters as Django's links write them, as a reload reads them.
            response["HX-Push-Url"] = f"{request.path}?{cl.encoded_params}" if cl.encoded_params else request.path
        return response

    def _saved_rows(
        self,
        request: HttpRequest,
        cl: ChangeList,
        FormSet: type[BaseModelFormSet[Any, Any]],  # noqa: N803
        saved: dict[Any, int],
        locked: dict[Any, int],
        gone: dict[str, int],
        actions: list[dict[str, Any]],
    ) -> HttpResponse:
        """The answer to a list save through htmx: the saved rows, each morphing into its row of the page.

        The page's other rows stay as they are, and a saved row keeps its place until the page loads again.
        An edit that was not saved must not stay on the page as if it were: a locked row comes back with its
        stored values, and a row that is no longer in the list goes.
        The page posts its layout, the columns that wrap and the details column, which the rows keep."""
        numbers = saved | locked
        queryset = self.get_changelist_queryset(request, cl.root_queryset.filter(pk__in=numbers)).order_by("pk")
        objs = cl.prepare(list(queryset))
        formset = FormSet(queryset=queryset)
        for form in formset.forms:
            form.prefix = formset.add_prefix(numbers[form.instance.pk])
        self._drop_unsavable_rows(request, formset)
        share_choices(formset, share=self.share_choices)
        if self.list_editable_stubs:
            stub_formset(formset, self._cell_url, share=self.share_choices)
        # The page holds the option lists of the columns, which the rows copy.
        column_options(formset)
        cache_cells(formset)
        cl.formset = formset
        cl.wrapping = set(request.POST.getlist("_wrap"))
        cl.expandable = "_expandable" in request.POST
        details = cl.details_of(objs) if cl.expandable else [None] * len(objs)
        editable = {form.instance.pk: form for form in formset.forms}
        rows = [
            cl.row(numbers[obj.pk], obj, editable.get(obj.pk), html) for obj, html in zip(objs, details, strict=True)
        ]
        context = {
            "cl": cl,
            "rows": rows,
            "gone": gone,
            "select": ACTION_CHECKBOX_NAME if actions else "",
            "messages": messages.get_messages(request),
        }
        response = self.render(request, self._templates(None, "change_list_saved.html"), context)
        response["HX-Reswap"] = "none"
        response["HX-Trigger"] = "formwork-admin:saved"
        return response

    def _drop_unsavable_rows(
        self, request: HttpRequest, formset: BaseModelFormSet[Any, Any]
    ) -> tuple[dict[Any, int], dict[str, int]]:
        """Take the forms of the rows the user may not save out of ``formset``, before it validates.

        Validation writes the posted values to the object, and the permission is about the stored one. A row
        without a form shows its values as text. Returns the numbers of the rows that posted an edit, by
        primary key: those the user may not change, then those that are not in the list."""
        locked: dict[Any, int] = {}
        gone: dict[str, int] = {}
        kept = []
        for form in formset.forms:
            obj = form.instance
            if obj._state.adding:
                # The posted row is not in the queryset. A page posts the rows with an edit alone.
                key = form.data.get(form.add_prefix(self.opts.pk.name))
                if key is not None:
                    gone[key] = row_number(form)
            elif self.has_change_permission(request, obj):
                kept.append(form)
            elif form.is_bound and form.has_changed():
                locked[obj.pk] = row_number(form)
        formset.forms = kept
        return locked, gone

    def _message_unsaved(self, request: HttpRequest, locked: int, gone: int) -> None:
        if locked:
            msg = ngettext(
                "%(count)s %(name)s was not saved: you may not change it.",
                "%(count)s %(name)s were not saved: you may not change them.",
                locked,
            )
            name = model_ngettext(self.opts, locked)
            self.message_user(request, msg % {"count": locked, "name": name}, messages.WARNING)
        if gone:
            msg = ngettext(
                "%(count)s %(name)s was not saved: it is no longer in this list.",
                "%(count)s %(name)s were not saved: they are no longer in this list.",
                gone,
            )
            name = model_ngettext(self.opts, gone)
            self.message_user(request, msg % {"count": gone, "name": name}, messages.WARNING)

    def _get_edited_object_pks(self, request: HttpRequest, prefix: str) -> list[Any]:
        pk = self.opts.pk
        start, end = f"{prefix}-", f"-{pk.name}"
        pks = []
        for key, value in request.POST.items():
            if key.startswith(start) and key.endswith(end) and key[len(start) : -len(end)].isdigit():
                # A value that is no primary key names no row.
                with suppress(ValidationError):
                    pks.append(pk.to_python(value))
        return [value for value in pks if fits_column(pk, value, self.model._default_manager.db)]

    def add_view(
        self, request: HttpRequest, form_url: str = "", extra_context: dict[str, Any] | None = None
    ) -> HttpResponse:
        return self.changeform_view(request, None, form_url, extra_context)

    def change_view(
        self, request: HttpRequest, object_id: str, form_url: str = "", extra_context: dict[str, Any] | None = None
    ) -> HttpResponse:
        return self.changeform_view(request, object_id, form_url, extra_context)

    def changeform_view(
        self,
        request: HttpRequest,
        object_id: str | None = None,
        form_url: str = "",
        extra_context: dict[str, Any] | None = None,
    ) -> HttpResponse:
        with transaction.atomic(using=router.db_for_write(self.model)):
            return self._changeform_view(request, object_id, form_url, extra_context)

    def _create_formsets(
        self, request: HttpRequest, obj: models.Model | None, change: bool
    ) -> tuple[list[Any], list[InlineModelAdmin]]:
        formsets: list[Any] = []
        inline_instances: list[InlineModelAdmin] = []
        for FormSet, inline, prefix in self._inline_formsets(request, obj if change else None):  # noqa: N806
            kwargs = self.get_formset_kwargs(request, obj, inline, prefix)
            formset = inline._paged_formset(request, FormSet, kwargs) if change else FormSet(**kwargs)
            share_choices(formset, share=inline.share_choices)
            can_change = inline.has_change_permission(request, obj if change else None)
            if change and obj is not None and can_change and inline.stubs and inline.layout == "tabular":
                stub_formset(formset, partial(self._change_cell_url, obj), share=inline.share_choices)
            # A view-only inline posts nothing for its rows, so they skip validation unless deleted.
            if not can_change:
                for index, form in enumerate(formset.initial_forms):
                    deleted = (
                        inline.has_delete_permission(request, obj)
                        and f"{formset.prefix}-{index}-DELETE" in request.POST
                    )
                    if not deleted:
                        form._errors = {}
                        form.cleaned_data = form.initial
            formsets.append(formset)
            inline_instances.append(inline)
        return formsets, inline_instances

    def _inline_formsets(
        self, request: HttpRequest, obj: models.Model | None
    ) -> Iterator[tuple[Any, InlineModelAdmin, str]]:
        """Each inline's formset class, the inline and the prefix of its formset on the change form."""
        prefixes: dict[str, int] = {}
        for FormSet, inline in self.get_formsets_with_inlines(request, obj):  # noqa: N806
            prefix = FormSet.get_default_prefix()
            prefixes[prefix] = prefixes.get(prefix, 0) + 1
            if prefixes[prefix] != 1 or not prefix:
                prefix = f"{prefix}-{prefixes[prefix]}"
            yield FormSet, inline, prefix

    def get_formset_kwargs(
        self, request: HttpRequest, obj: models.Model | None, inline: InlineModelAdmin, prefix: str
    ) -> dict[str, Any]:
        kwargs: dict[str, Any] = {"instance": obj, "prefix": prefix, "queryset": inline.get_queryset(request)}
        if request.method == "POST":
            kwargs.update(data=request.POST.copy(), files=request.FILES, save_as_new="_saveasnew" in request.POST)
        return kwargs

    def get_inline_formsets(
        self,
        request: HttpRequest,
        formsets: list[Any],
        inline_instances: list[InlineModelAdmin],
        obj: models.Model | None = None,
    ) -> list[InlineAdminFormSet]:
        can_edit_parent = self.has_change_permission(request, obj) if obj else self.has_add_permission(request)
        wrapped = []
        for inline, formset in zip(inline_instances, formsets, strict=True):
            if can_edit_parent:
                permissions = {
                    "has_add_permission": inline.has_add_permission(request, obj),
                    "has_change_permission": inline.has_change_permission(request, obj),
                    "has_delete_permission": inline.has_delete_permission(request, obj),
                }
            else:
                permissions = dict.fromkeys(
                    ("has_add_permission", "has_change_permission", "has_delete_permission"), False
                )
                formset.extra = formset.max_num = 0
                formset.can_add = formset.can_delete = False
            wrapped.append(
                InlineAdminFormSet(
                    inline,
                    formset,
                    list(inline.get_fieldsets(request, obj)),
                    list(inline.get_readonly_fields(request, obj)),
                    prepopulated_fields=inline.get_prepopulated_fields(request, obj),
                    has_view_permission=inline.has_view_permission(request, obj),
                    pager=getattr(formset, "inline_pager", None),
                    **permissions,
                ),
            )
        return wrapped

    def _popup_to_field(self, request: HttpRequest) -> str | None:
        # The field the page that opened this dialog names the row by.
        to_field = request.POST.get(TO_FIELD_VAR, request.GET.get(TO_FIELD_VAR))
        if to_field and not self.to_field_allowed(request, to_field):
            msg = f"The field {to_field} cannot be referenced."
            raise DisallowedModelAdminToField(msg)
        return to_field

    def _changeform_view(
        self, request: HttpRequest, object_id: str | None, form_url: str, extra_context: dict[str, Any] | None
    ) -> HttpResponse:
        to_field = self._popup_to_field(request)
        if request.method == "POST" and "_saveasnew" in request.POST:
            object_id = None
        add = object_id is None
        if add:
            if not self.has_add_permission(request):
                raise PermissionDenied
            obj = None
        else:
            obj = self.get_object(request, unquote(object_id), to_field)  # type: ignore[arg-type]
            if obj is None:
                if not self.has_view_or_change_permission(request):
                    raise PermissionDenied
                return self._get_obj_does_not_exist_redirect(request, object_id)  # type: ignore[arg-type]
            if not self.has_view_or_change_permission(request, obj):
                raise PermissionDenied

        actions = [] if add else self.get_action_choices(request, ActionLocation.CHANGE_FORM)
        fieldsets = self.get_fieldsets(request, obj)
        fields = flatten_fieldsets(cast("_FieldsetSpec", fieldsets))
        ModelForm = self.get_form(request, obj, change=not add, fields=fields)  # noqa: N806
        form_validated = False
        if request.method == "POST":
            # As in Django, an action runs before the change permission is checked, so a view-only
            # user can run one that allows it.
            if (
                actions
                and f"{ActionLocation.CHANGE_FORM.value}-action" in request.POST
                and not any(name in request.POST for name in ("_save", "_continue", "_addanother"))
            ):
                if request.POST.getlist(ACTION_CHECKBOX_NAME) != [str(cast("models.Model", obj).pk)]:
                    raise BadRequest
                response = self.response_action(
                    request, self.get_queryset(request), action_location=ActionLocation.CHANGE_FORM
                )
                return response or HttpResponseRedirect(request.get_full_path())
            if not add and not self.has_change_permission(request, obj):
                raise PermissionDenied
            form = ModelForm(request.POST, request.FILES, instance=obj)
            formsets, inline_instances = self._create_formsets(request, form.instance, change=not add)
            # A row added in a dialog re-renders the form as posted, so every relation lists it. Errors
            # show again only when the page showed them before.
            refresh = request.POST.get("_refresh")
            if refresh:
                if refresh != "errors":
                    # Empty error lists render the form as posted without validating it.
                    form._errors = ErrorDict(renderer=form.renderer)  # type: ignore[attr-defined]  # ty: ignore[missing-attribute]
                    for formset in formsets:
                        for inline_form in formset.forms:
                            inline_form._errors = ErrorDict(renderer=inline_form.renderer)
                        formset._errors = [inline_form._errors for inline_form in formset.forms]
                        formset._non_form_errors = formset.error_class(error_class="nonform", renderer=formset.renderer)
            else:
                form_validated = form.is_valid()
                new_object = self.save_form(request, form, change=not add) if form_validated else form.instance
                if all_valid(formsets) and form_validated:
                    self.save_model(request, new_object, form, not add)
                    self.save_related(request, form, formsets, not add)
                    change_message = self.construct_change_message(request, form, formsets, add)
                    self._remember_save_way(request, add)
                    if add:
                        self.log_addition(request, new_object, change_message)
                        return self.response_add(request, new_object)
                    self.log_change(request, new_object, change_message)
                    return self.response_change(request, new_object)
                form_validated = False
        elif add:
            form = ModelForm(initial=self.get_changeform_initial_data(request))
            formsets, inline_instances = self._create_formsets(request, form.instance, change=False)
        else:
            form = ModelForm(instance=obj)
            formsets, inline_instances = self._create_formsets(request, obj, change=True)

        can_change = add or self.has_change_permission(request, obj)
        readonly_fields = (
            self.get_readonly_fields(request, obj)
            if can_change
            else flatten_fieldsets(cast("_FieldsetSpec", fieldsets))
        )
        admin_form = AdminForm(
            form,
            list(fieldsets),
            self.get_prepopulated_fields(request, obj) if can_change else {},
            readonly_fields,
            model_admin=self,
        )
        inline_formsets = self.get_inline_formsets(request, formsets, inline_instances, obj)
        media = self.media + admin_form.media
        for inline_formset in inline_formsets:
            media += inline_formset.media

        if add:
            title = _("Add %s")
        elif self.has_change_permission(request, obj):
            title = _("Change %s")
        else:
            title = _("View %s")
        error_count = len(form.errors) + sum(inline.error_count() for inline in inline_formsets)
        context = self.page_context(
            request,
            title=title % self.opts.verbose_name,
            subtitle=str(obj) if obj else None,
            adminform=admin_form,
            object_id=object_id,
            original=obj,
            media=media,
            inline_admin_formsets=inline_formsets,
            actions=actions,
            action_checkbox_name=ACTION_CHECKBOX_NAME,
            error_count=error_count,
            errors=error_count,
            is_popup=IS_POPUP_VAR in request.POST or IS_POPUP_VAR in request.GET,
            to_field=to_field,
            is_popup_var=IS_POPUP_VAR,
            to_field_var=TO_FIELD_VAR,
            **(extra_context or {}),
        )
        if request.method == "POST" and not form_validated and "_saveasnew" in request.POST:
            context["show_save"] = False
            context["show_save_and_continue"] = False
            add = False
        return self.render_change_form(request, context, add=add, change=not add, obj=obj, form_url=form_url)

    def _save_way_key(self, add: bool) -> str:
        return f"formwork_admin:save:{self.opts.label_lower}:{'add' if add else 'change'}"

    def _remember_save_way(self, request: HttpRequest, add: bool) -> None:
        """Keep the button a form was saved with, so the next add or change form of the model offers it first.

        Save as new is never kept, and a dialog and the keyboard shortcut leave the choice as it was.
        """
        if "_shortcut" in request.POST or IS_POPUP_VAR in request.POST:
            return
        key = self._save_way_key(add)
        way = next((name for name in ("_continue", "_addanother") if name in request.POST), None)
        if way and request.session.get(key) != way:
            request.session[key] = way
        elif not way and "_save" in request.POST:
            request.session.pop(key, None)

    def render_change_form(
        self,
        request: HttpRequest,
        context: dict[str, Any],
        add: bool = False,
        change: bool = False,
        form_url: str = "",
        obj: models.Model | None = None,
    ) -> HttpResponse:
        can_add = self.has_add_permission(request)
        has_change = self.has_change_permission(request, obj)
        has_view = self.has_view_permission(request, obj)
        editable_inlines = any(
            inline.has_add_permission or inline.has_change_permission or inline.has_delete_permission
            for inline in context.get("inline_admin_formsets", ())
        )
        # The same buttons as Django's submit_row tag. A dialog saves and closes, so it shows Save only.
        is_popup = context.get("is_popup", False)
        can_save = (has_change and change) or (can_add and add) or editable_inlines
        show_save = context.get("show_save", True) and can_save
        show_history = bool(obj) and not is_popup and self.has_view_or_change_permission(request, obj)
        if show_history and obj is not None:
            context.update(self._history_context(request, obj, 0))
        ways = {
            "_save": show_save,
            "_continue": not is_popup and can_save and has_view and context.get("show_save_and_continue", True),
            "_addanother": can_add
            and not is_popup
            and (not self.save_as or add)
            and can_save
            and context.get("show_save_and_add_another", True),
            "_saveasnew": change and not is_popup and self.save_as and can_add,
        }
        shown = [name for name, show in ways.items() if show]
        remembered = request.session.get(self._save_way_key(add))
        context.update(
            {
                "add": add,
                "change": change,
                "has_add_permission": can_add,
                "has_change_permission": has_change,
                "has_view_permission": has_view,
                "has_delete_permission": self.has_delete_permission(request, obj),
                "has_editable_inline_admin_formsets": editable_inlines,
                "has_file_field": context["adminform"].form.is_multipart()
                or any(inline.formset.is_multipart() for inline in context.get("inline_admin_formsets", ())),
                "form_url": form_url,
                "content_type_id": get_content_type_for_model(self.model).pk
                if apps.is_installed("django.contrib.contenttypes")
                else None,
                "save_as": self.save_as,
                "save_on_top": self.save_on_top,
                "view_on_site_url": None if is_popup else self.get_view_on_site_url(obj),
                "show_history": show_history,
                "slots": self.get_change_slots(request, obj) if obj and change and not is_popup else {},
                "delete_url": self.with_preserved_filters(
                    request, reverse(self.url_name("delete"), args=(quote(obj.pk),))
                )
                if obj
                and change
                and not is_popup
                and context.get("show_delete", True)
                and self.has_delete_permission(request, obj)
                else "",
                "show_save": show_save,
                "show_save_and_continue": ways["_continue"],
                "show_save_and_add_another": ways["_addanother"],
                "show_save_as_new": ways["_saveasnew"],
                # The main save button: the one this form of the model was last saved with, or Save.
                "save_way": remembered if remembered in shown else next(iter(shown), None),
                "show_close": not show_save,
                "can_change": has_change or editable_inlines,
            }
        )
        templates = self._templates(
            self.add_form_template if add and self.add_form_template else self.change_form_template, "change_form.html"
        )
        return self.render(request, templates, context)

    def delete_view(
        self, request: HttpRequest, object_id: str, extra_context: dict[str, Any] | None = None
    ) -> HttpResponse:
        with transaction.atomic(using=router.db_for_write(self.model)):
            return self._delete_view(request, object_id, extra_context)

    def _delete_view(self, request: HttpRequest, object_id: str, extra_context: dict[str, Any] | None) -> HttpResponse:
        to_field = self._popup_to_field(request)
        obj = self.get_object(request, unquote(object_id), to_field)
        if not self.has_delete_permission(request, obj):
            raise PermissionDenied
        if obj is None:
            return self._get_obj_does_not_exist_redirect(request, object_id)
        deleted_objects, model_count, perms_needed, protected = self.get_deleted_objects([obj], request)
        if request.method == "POST" and not protected:
            if perms_needed:
                raise PermissionDenied
            obj_display = str(obj)
            obj_id = obj.serializable_value(to_field or self.opts.pk.attname)
            self.log_deletions(request, [obj])
            self.delete_model(request, obj)
            return self.response_delete(request, obj_display, obj_id)
        object_name = str(self.opts.verbose_name)
        title = _("Cannot delete %(name)s") % {"name": object_name} if perms_needed or protected else _("Delete")
        context = self.page_context(
            request,
            title=title,
            subtitle=None,
            object_name=object_name,
            object=obj,
            original=obj,
            deleted_objects=deleted_objects,
            delete_confirmation_max_display=self.delete_confirmation_max_display,
            model_count=list(dict(model_count).items()),
            perms_lacking=sorted(str(name) for name in perms_needed),
            protected=protected,
            change_url=self.with_preserved_filters(request, reverse(self.url_name("change"), args=(quote(obj.pk),))),
            media=self.media,
            is_popup=IS_POPUP_VAR in request.POST or IS_POPUP_VAR in request.GET,
            to_field=to_field,
            is_popup_var=IS_POPUP_VAR,
            to_field_var=TO_FIELD_VAR,
            **(extra_context or {}),
        )
        return self.render(
            request, self._templates(self.delete_confirmation_template, "delete_confirmation.html"), context
        )

    def _history_context(self, request: HttpRequest, obj: models.Model, start: int) -> dict[str, Any]:
        """One page of the object's history, and the URL of the next page while older entries exist."""
        entries = self.admin_site.history.entries(request, obj, start, start + self.history_per_page + 1)
        more = len(entries) > self.history_per_page
        entries = entries[: self.history_per_page]
        if any(entry.names_fields for entry in entries):
            allowed = history.visible_fields(request, self, obj)
            entries = [entry.limited_to(allowed) for entry in entries]
        url = reverse(self.url_name("history"), args=(quote(obj.pk),))
        return {
            "history_entries": entries,
            "history_next_url": f"{url}?start={start + self.history_per_page}" if more else "",
            "history_list_url": self._history_list_url(request, obj),
        }

    def get_history_admin(self) -> HistoryAdmin | None:
        """The admin of the model's history list; None when ``history_admin`` is None or the backend has no table."""
        from django_formwork.admin.history_admin import HistoryAdmin

        backend = self.admin_site.history
        admin_class = getattr(self, "history_admin", HistoryAdmin)
        cached = self.__dict__.get("_history_admin")
        if cached is None or cached[0] is not backend or cached[1] is not admin_class:
            source = backend.source(self.model) if admin_class is not None else None
            instance = admin_class(self, source) if admin_class is not None and source is not None else None
            cached = (backend, admin_class, instance)
            self.__dict__["_history_admin"] = cached
        return cached[2]

    def _history_list_url(self, request: HttpRequest, obj: models.Model | None = None) -> str:
        """The history list, of one object or of all; empty without a list or the permission to see it."""
        history_admin = self.get_history_admin()
        if history_admin is None or not history_admin.has_view_permission(request):
            return ""
        url = reverse(self.url_name("history_list"), current_app=self.admin_site.name)
        return url if obj is None else f"{url}?{urlencode({'object': obj.pk})}"

    def history_list_view(self, request: HttpRequest) -> HttpResponse:
        """Every change of the model's rows, newest first, as a list with filters."""
        history_admin = self.get_history_admin()
        if history_admin is None:
            raise Http404
        return history_admin.changelist_view(request)

    def history_export_view(self, request: HttpRequest) -> HttpResponse:
        history_admin = self.get_history_admin()
        if history_admin is None:
            raise Http404
        return history_admin.export_view(request)

    def history_view(
        self, request: HttpRequest, object_id: str, extra_context: dict[str, Any] | None = None
    ) -> HttpResponse:
        """The history of one object: the history list filtered to it.

        An htmx request for ``?start=`` answers with the panel's next entries only, which its
        "Show older" button swaps in.
        """
        obj = self.get_object(request, unquote(object_id))
        if obj is None:
            return self._get_obj_does_not_exist_redirect(request, object_id)
        if not self.has_view_or_change_permission(request, obj):
            raise PermissionDenied
        if request.headers.get("HX-Request") == "true" and "start" in request.GET:
            try:
                start = max(int(request.GET.get("start", 0)), 0)
            except ValueError:
                start = 0
            context = self.page_context(
                request, object=obj, original=obj, **self._history_context(request, obj, start), **(extra_context or {})
            )
            return self.render(request, "formwork_admin/history_entries.html", context)
        url = self._history_list_url(request, obj)
        if not url:
            raise Http404
        return HttpResponseRedirect(url)


class InlineModelAdmin(BaseModelAdmin):
    """Rows of a related model edited on the parent's change page."""

    model: type[models.Model]
    fk_name: str | None = None
    formset: type[BaseModelFormSet[Any, Any]] = FormworkBaseInlineFormSet
    extra = 3
    min_num: int | None = None
    max_num: int | None = None
    template: str | None = None
    verbose_name: str | StrPromise | None = None
    verbose_name_plural: str | StrPromise | None = None
    can_delete = True
    show_change_link = False
    classes: Sequence[str] | None = None
    #: ``"tabular"`` draws a table row per object, ``"stacked"`` a card per object.
    layout = "stacked"
    #: The saved rows a change form shows at a time, with links to the other pages; ``None`` shows all.
    #: A formset class with a ``clean()`` of its own reads all rows, so it has pages only where a project sets this.
    per_page: int | None = 5
    #: The saved rows of a tabular inline render their selects, combo boxes and date pickers as stubs.
    #: A stub loads the full widget on use. False renders the full widgets.
    stubs = True

    def __init__(self, parent_model: type[models.Model], admin_site: Any) -> None:
        self.admin_site = admin_site
        self.parent_model = parent_model
        self.has_registered_model = admin_site.is_registered(self.model)
        super().__init__()
        meta = self.model._meta
        if self.verbose_name_plural is None:
            self.verbose_name_plural = (
                meta.verbose_name_plural if self.verbose_name is None else f"{self.verbose_name}s"
            )
        if self.verbose_name is None:
            self.verbose_name = meta.verbose_name

    def get_extra(self, request: HttpRequest, obj: models.Model | None = None, **kwargs: Any) -> int:
        return self.extra

    def get_min_num(self, request: HttpRequest, obj: models.Model | None = None, **kwargs: Any) -> int | None:
        return self.min_num

    def get_max_num(self, request: HttpRequest, obj: models.Model | None = None, **kwargs: Any) -> int | None:
        return self.max_num

    def has_add_permission(self, request: HttpRequest, obj: models.Model | None = None) -> bool:
        if self.opts.auto_created:
            return self._has_any_perms_for_target_model(request, ["change"])
        return super().has_add_permission(request)

    def has_change_permission(self, request: HttpRequest, obj: models.Model | None = None) -> bool:
        if self.opts.auto_created:
            return self._has_any_perms_for_target_model(request, ["change"])
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request: HttpRequest, obj: models.Model | None = None) -> bool:
        if self.opts.auto_created:
            return self._has_any_perms_for_target_model(request, ["change"])
        return super().has_delete_permission(request, obj)

    def has_view_permission(self, request: HttpRequest, obj: models.Model | None = None) -> bool:
        if self.opts.auto_created:
            return self._has_any_perms_for_target_model(request, ["view", "change"])
        return super().has_view_permission(request, obj)

    def _has_any_perms_for_target_model(self, request: HttpRequest, perms: list[str]) -> bool:
        # An auto-created through model takes the permissions of the model on the far side.
        opts = self.opts
        for field in opts.fields:
            if field.remote_field and field.remote_field.model != self.parent_model:
                opts = field.remote_field.model._meta
                break
        return any(self.admin_site.has_model_permission(request, opts.model, perm) for perm in perms)

    def get_formset(
        self, request: HttpRequest, obj: models.Model | None = None, **kwargs: Any
    ) -> type[BaseModelFormSet[Any, Any]]:
        fields = (
            kwargs.pop("fields")
            if "fields" in kwargs
            else flatten_fieldsets(cast("_FieldsetSpec", self.get_fieldsets(request, obj)))
        )
        excluded = self.get_exclude(request, obj)
        exclude: list[Any] = [] if excluded is None else list(excluded)
        readonly_fields = self.get_readonly_fields(request, obj)
        exclude.extend(readonly_fields)
        if excluded is None and hasattr(self.form, "_meta") and self.form._meta.exclude:
            exclude.extend(self.form._meta.exclude)
        can_delete = self.can_delete and self.has_delete_permission(request, obj)
        display_fields = self._display_fields(readonly_fields, fields, saved_only=True)
        defaults: dict[str, Any] = {
            "form": _with_display_fields(self.form, display_fields),
            "formset": self.formset,
            "fk_name": self.fk_name,
            "fields": fields,
            "exclude": exclude or None,
            "formfield_callback": partial(self.formfield_for_dbfield, request=request),
            "extra": self.get_extra(request, obj, **kwargs),
            "min_num": self.get_min_num(request, obj, **kwargs),
            "max_num": self.get_max_num(request, obj, **kwargs),
            "can_delete": can_delete,
            **kwargs,
        }
        can_change = self.has_change_permission(request, obj) if request else True
        can_add = self.has_add_permission(request, obj) if request else True
        defaults["form"] = _delete_protected_form(
            defaults["form"], self, request, can_change=can_change, can_add=can_add
        )
        if defaults["fields"] is None and not modelform_defines_fields(defaults["form"]):
            defaults["fields"] = forms.ALL_FIELDS
        formset = self._formset_factory(defaults)
        formset.can_add = can_add  # type: ignore[attr-defined]  # ty: ignore[missing-attribute]
        if isinstance(fields, list | tuple):
            _lay_out(formset.form, [field_name(name) for name in fields])
        show_display_fields(formset.form, self)
        use_formwork_widgets(formset.form, self.admin_site)
        return formset

    def _formset_factory(self, defaults: dict[str, Any]) -> type[BaseModelFormSet[Any, Any]]:
        return formwork_inlineformset_factory(self.parent_model, self.model, **defaults)

    def _paged_formset(
        self, request: HttpRequest, formset_class: type[BaseModelFormSet[Any, Any]], kwargs: dict[str, Any]
    ) -> BaseModelFormSet[Any, Any]:
        """The formset of a change form, with one page of the saved rows when they fill more than one.

        A posted form binds the rows it posted, as a changelist binds the rows of its page.
        """
        owner = next((cls for cls in type(self).__mro__ if "per_page" in vars(cls)), InlineModelAdmin)
        is_default = "per_page" not in vars(self) and owner.__module__.startswith("django_formwork.")
        if not self.per_page or (is_default and formset_class.clean is not BaseModelFormSet.clean):
            return formset_class(**kwargs)
        prefix = kwargs["prefix"]
        unbound = {key: value for key, value in kwargs.items() if key not in {"data", "files"}}
        # The formset narrows the queryset to the parent's rows and orders it; the pages follow that.
        rows = formset_class(**unbound).get_queryset()
        paginator = Paginator(rows.values_list("pk", flat=True), self.per_page)
        if paginator.count <= self.per_page:
            return formset_class(**kwargs)
        param = f"{prefix}-page"
        page = paginator.get_page(request.GET.get(param))
        data = kwargs.get("data")
        pks = (
            list(page.object_list)
            if data is None
            else _bound_pks(self.model, prefix, data, formset_class.absolute_max, page.object_list)
        )
        formset = formset_class(**{**kwargs, "queryset": kwargs["queryset"].filter(pk__in=pks)})
        # The rows of the other pages count against the inline's limits; the blank rows follow the
        # last row, on the last page.
        others = paginator.count - len(pks)
        max_num = formset.max_num
        formset.max_num = max(max_num - others, 0)
        if page.has_next():
            formset.min_num = formset.extra = 0
        else:
            formset.min_num = max(formset.min_num - others, 0)
        formset.inline_pager = InlinePager(paginator, page, param, request, max_num)  # type: ignore[attr-defined]  # ty: ignore[missing-attribute]
        return formset

    def get_queryset(self, request: HttpRequest) -> models.QuerySet[Any]:
        queryset = super().get_queryset(request)
        if not self.has_view_or_change_permission(request):
            queryset = queryset.none()
        return queryset

    def _get_form_for_get_fields(self, request: HttpRequest, obj: models.Model | None = None) -> Any:
        return self.get_formset(request, obj, fields=None).form


def _bound_pks(model: type[models.Model], prefix: str, data: Any, limit: int, shown: Iterable[Any]) -> list[Any]:
    """The saved rows of ``model`` that a posted formset binds: those it names, and one of ``shown`` for each left out.

    A value that is no key is skipped.
    """
    name = model._meta.pk.name
    field = model._meta.pk
    while isinstance(field.remote_field, ManyToOneRel):
        field = field.remote_field.get_related_field()
    try:
        initial = int(data.get(f"{prefix}-{INITIAL_FORM_COUNT}", 0))
    except ValueError:
        return []
    pks, left_out = [], 0
    for index in range(min(initial, limit)):
        try:
            pk = field.to_python(data[f"{prefix}-{index}-{name}"])
        except KeyError:
            left_out += 1
        except ValidationError:
            continue
        else:
            if fits_column(field, pk, model._default_manager.db):
                pks.append(pk)
    return pks + [pk for pk in shown if pk not in pks][:left_out]


def _lay_out(form_class: type[forms.ModelForm[Any]], names: Sequence[str]) -> None:
    """Keep the fields of ``form_class`` that ``names`` lay out, in that order, and its hidden fields.

    A table has a column for each field it shows, so a field that the layout leaves out goes."""
    fields = form_class.base_fields
    form_class.base_fields = {
        **{name: fields[name] for name in names if name in fields},
        **{name: field for name, field in fields.items() if field.widget.is_hidden and name not in names},
    }


def _delete_protected_form(
    base: type[forms.ModelForm[Any]], inline: InlineModelAdmin, request: HttpRequest, *, can_change: bool, can_add: bool
) -> type[forms.ModelForm[Any]]:
    """The inline's form, refusing a deletion that would cascade into protected rows.

    A saved row that the user cannot change shows its values."""

    class DeleteProtectedModelForm(base):  # type: ignore[valid-type, misc]  # ty: ignore[unsupported-base]
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            if can_change or self.instance._state.adding:
                return
            pk_name = self._meta.model._meta.pk.name
            for name, form_field in list(self.fields.items()):
                if name == pk_name or form_field.widget.is_hidden or isinstance(form_field, DisplayField):
                    continue
                self.fields[name] = DisplayField(
                    label=form_field.label,
                    help_text=form_field.help_text,
                    source=partial(readonly_contents, name, model_admin=inline),
                )

        def hand_clean_DELETE(self) -> None:  # noqa: N802
            if not self.cleaned_data.get(DELETION_FIELD_NAME, False):
                return
            using = router.db_for_write(self._meta.model)
            collector = _NestedObjects(using=using)
            if self.instance._state.adding:
                return
            collector.collect([self.instance])
            if collector.protected:
                objs = [
                    _("%(class_name)s %(instance)s") % {"class_name": capfirst(p._meta.verbose_name), "instance": p}
                    for p in collector.protected
                ]
                params = {
                    "class_name": self._meta.model._meta.verbose_name,
                    "instance": self.instance,
                    "related_objects": get_text_list(objs, _("and")),
                }
                msg = _(
                    "Deleting %(class_name)s %(instance)s would require deleting the following protected related objects: %(related_objects)s"
                )
                raise ValidationError(msg, code="deleting_protected", params=params)

        def is_valid(self) -> bool:
            result = super().is_valid()
            self.hand_clean_DELETE()
            return result

        def has_changed(self) -> bool:
            # A form the user cannot change or add counts as unchanged, so it never saves.
            if not can_change and not self.instance._state.adding:
                return False
            if not can_add and self.instance._state.adding:
                return False
            return super().has_changed()

    DeleteProtectedModelForm.__name__ = base.__name__
    return DeleteProtectedModelForm


class StackedInline(InlineModelAdmin):
    layout = "stacked"


class TabularInline(InlineModelAdmin):
    layout = "tabular"
    per_page = 10
