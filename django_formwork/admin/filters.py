"""The changelist's filter bar: a django-filter ``FilterSet`` built from ``list_filter``.

The filters read and write the query parameters of Django's list filters, such as
``status__exact`` and ``published__gte``, so a link filters the same rows in both admins."""

from __future__ import annotations

import copy
from calendar import monthrange
from datetime import date, datetime, time, timedelta
from functools import partial
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, ClassVar, NamedTuple, cast
from urllib.parse import parse_qs, parse_qsl

import django_filters
from django import forms
from django.conf import settings
from django.contrib.admin.filters import (
    AllValuesFieldListFilter,
    BooleanFieldListFilter,
    ChoicesFieldListFilter,
    DateFieldListFilter,
    EmptyFieldListFilter,
    FieldListFilter,
    RelatedFieldListFilter,
    RelatedOnlyFieldListFilter,
    SimpleListFilter,
)
from django.contrib.admin.options import IncorrectLookupParameters
from django.contrib.admin.utils import (
    build_q_object_from_lookup_parameters,
    get_fields_from_path,
    lookup_spawns_duplicates,
    prepare_lookup_value,
    reverse_field_path,
)
from django.contrib.admin.views.main import ChangeList as DjangoChangeList
from django.core.exceptions import ImproperlyConfigured, SuspiciousOperation
from django.db import models
from django.db.models.constants import LOOKUP_SEP
from django.db.models.fields.related import RelatedField
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from django.utils.html import format_html
from django.utils.http import urlencode
from django.utils.text import capfirst
from django.utils.translation import gettext_lazy as _
from django_filters.widgets import RangeWidget, SuffixedMultiWidget

from django_formwork.admin.cells import badge_color
from django_formwork.admin.widgets import RELATION_SEARCH_KEY, date_input_format, relation_widget
from django_formwork.forms import FormworkForm
from django_formwork.widgets import ChoiceLabel, DateRangePicker, SearchInput, Select

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from django.db.models import QuerySet
    from django.http import HttpRequest, QueryDict
    from django.utils.safestring import SafeString

    from django_formwork.widgets.select import BadgeColor

__all__ = ["NULL_VALUE", "SEARCH_VAR", "AdminFilterSet", "ObjectFilter", "build_filterset", "list_filter_path"]

SEARCH_VAR = "q"

# The option that picks rows without a value; the URL carries Django's "__isnull=True" instead. No stored text is this.
NULL_VALUE = "__null__"


def filter_lookups(queryset: QuerySet[Any], params: dict[str, list[str]]) -> QuerySet[Any]:
    """The rows that match the query's lookups, as Django's changelist applies them.

    A lookup that names no field or takes no such value raises ``IncorrectLookupParameters``."""
    lookups: dict[str, Iterable[object]] = {key: prepare_lookup_value(key, values) for key, values in params.items()}
    try:
        return queryset.filter(build_q_object_from_lookup_parameters(lookups))
    except SuspiciousOperation, ImproperlyConfigured:
        raise
    except Exception as error:
        # Django's changelist validates the lookups the same way: any other error means a bad URL.
        raise IncorrectLookupParameters(error) from error


def _floating(label: object, *, allow_clear: bool = True) -> dict[str, Any]:
    return {"attrs": {"placeholder": capfirst(str(label))}, "allow_clear": allow_clear, "floating": True}


def _truthy(value: str) -> bool:
    """An ``__isnull`` value as Django's ``prepare_lookup_value`` reads it."""
    return value.lower() not in {"", "false", "0"}


class _FloatingDateRangePicker(DateRangePicker):
    """The range picker with the filter's name on its border, and the presets of Django's date filter.

    The inputs post the first and the last day as ``__gte`` and ``__lte``, and a choice as ``__isnull``."""

    def __init__(self, label: object, choices: list[tuple[str, Any]]) -> None:
        super().__init__(format=date_input_format()[1], presets=True, choices=choices)
        self.widgets_names = ["__gte", "__lte", "__isnull"][: len(self.widgets)]
        self.label = capfirst(str(label))

    def render(self, name: str, value: Any, attrs: dict[str, Any] | None = None, renderer: Any = None) -> SafeString:
        attrs = dict(attrs or {})
        label_id = f"{attrs['id']}_floating_label" if attrs.get("id") else ""
        if label_id:
            attrs["aria-labelledby"] = label_id
        return format_html(
            '<div class="floating-label formwork-floating-select date-range-filter"><span{}>{}</span>{}</div>',
            format_html(' id="{}"', label_id) if label_id else "",
            self.label,
            super().render(name, value, attrs, renderer),
        )


# The min and max inputs sit bare inside the .input wrapper, which draws the field.
_RANGE_INPUT = "min-w-0 px-0 shadow-none"


class _FloatingRangeWidget(RangeWidget):
    """django-filter's min and max inputs drawn as one field, with the filter's name on its border.

    The inputs post ``__gte`` and ``__lte``, the lookups of Django's query string."""

    suffixes = ("_gte", "_lte")

    def __init__(self, label: object) -> None:
        super().__init__()
        self.label = capfirst(str(label))
        self.widgets = [
            forms.NumberInput(attrs={"step": "any", "placeholder": _("Min"), "class": _RANGE_INPUT}),
            forms.NumberInput(attrs={"step": "any", "placeholder": _("Max"), "class": _RANGE_INPUT}),
        ]

    def render(self, name: str, value: Any, attrs: dict[str, Any] | None = None, renderer: Any = None) -> SafeString:
        attrs = dict(attrs or {})
        label_id = f"{attrs['id']}_floating_label" if attrs.get("id") else ""
        subwidgets = self.get_context(name, value, attrs)["widget"]["subwidgets"]
        bounds = [_("%(name)s, minimum") % {"name": self.label}, _("%(name)s, maximum") % {"name": self.label}]
        start, end = (
            widget.render(sub["name"], sub["value"], {**sub["attrs"], "aria-label": bound}, renderer)
            for widget, sub, bound in zip(self.widgets, subwidgets, bounds, strict=True)
        )
        return format_html(
            '<div class="floating-label formwork-floating-select"><span{}>{}</span>'
            '<div class="input w-full" role="group"{}>{}'
            '<span class="shrink-0 opacity-50" aria-hidden="true">&#8211;</span>{}</div></div>',
            format_html(' id="{}"', label_id) if label_id else "",
            self.label,
            format_html(' aria-labelledby="{}"', label_id) if label_id else "",
            start,
            end,
        )


def _count() -> models.Count:
    # Distinct, so a row that a join repeats counts once.
    return models.Count("pk", distinct=True)


def _value_key(value: Any) -> str:
    return NULL_VALUE if value is None else str(value)


class _FieldFilterMixin:
    """Picks the control from the model field it filters, after the label is known."""

    model: type[models.Model]
    field_name: str
    label: Any
    extra: dict[str, Any]
    parent: AdminFilterSet
    null_param: str | None
    spawns_duplicates: bool

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        if isinstance(self, django_filters.ChoiceFilter):
            self.null_value = self.extra["null_value"] = NULL_VALUE

    @property
    def model_field(self) -> Any:
        return get_fields_from_path(self.model, self.field_name)[-1]

    def field_defaults(self, model_field: Any) -> dict[str, Any]:
        return {}

    @property
    def field(self) -> forms.Field:
        if not hasattr(self, "_field"):
            model_field = self.model_field
            if self.label is None:
                # A reverse relation has no verbose_name; Django's filter names its model.
                self.label = getattr(model_field, "verbose_name", None) or model_field.related_model._meta.verbose_name
            self.extra = self.field_defaults(model_field) | self.extra
            field = super().field  # type: ignore[misc]  # ty: ignore[missing-attribute]
            # The control floats the filter's name, so the field draws no label row.
            field.label = ""
            return field
        return super().field  # type: ignore[misc]  # ty: ignore[missing-attribute]


class BooleanFilter(_FieldFilterMixin, django_filters.ChoiceFilter):
    """Yes, No and, for a nullable field, Unknown, with the titles ``BooleanFieldListFilter`` shows."""

    # The values Django's BooleanField reads, to the two the options post.
    _VALUES: ClassVar[dict[str, str]] = {"1": "1", "t": "1", "True": "1", "0": "0", "f": "0", "False": "0"}

    def field_defaults(self, model_field: Any) -> dict[str, Any]:
        titles = dict(model_field.flatchoices)
        choices = [("1", titles.get(True, _("Yes"))), ("0", titles.get(False, _("No")))]
        if model_field.null:
            choices.append((NULL_VALUE, titles.get(None, _("Unknown"))))
        return {
            "choices": choices,
            "empty_label": _("All"),
            "widget": Select(show_search=False, **_floating(self.label)),
        }

    def read_params(self, name: str, data: QueryDict, form_data: QueryDict) -> None:
        form_data.setlist(name, [self._VALUES.get(value, value) for value in form_data.getlist(name)])

    def facet_counts(self, qs: QuerySet[Any]) -> dict[str, int]:
        rows = qs.order_by().values_list(self.field_name).annotate(count=_count())
        return {_value_key(value if value is None else int(value)): count for value, count in rows}


class ChoiceFilter(_FieldFilterMixin, django_filters.ChoiceFilter):
    """The field's choices as the badges the list shows; a choice for None, as Django's filter does, comes last."""

    def field_defaults(self, model_field: Any) -> dict[str, Any]:
        values = [value for value, _title in model_field.flatchoices]
        colors = self.parent.model_admin.list_badges.get(self.field_name)
        choices: list[tuple[Any, Any]] = [
            (value, ChoiceLabel(str(title), color=cast("BadgeColor", badge_color(value, values, colors))))
            for value, title in model_field.flatchoices
            if value is not None
        ]
        none_title = dict(model_field.flatchoices).get(None)
        if none_title and self.null_param:
            choices.append((NULL_VALUE, none_title))
        return {"choices": choices, "empty_label": _("All"), "widget": Select(badges=True, **_floating(self.label))}

    def facet_counts(self, qs: QuerySet[Any]) -> dict[str, int]:
        rows = qs.order_by().values_list(self.field_name).annotate(count=_count())
        return {_value_key(value): count for value, count in rows}


class AllValuesFilter(_FieldFilterMixin, django_filters.ChoiceFilter):
    """The field's distinct values, as ``AllValuesFieldListFilter`` lists them."""

    def field_defaults(self, model_field: Any) -> dict[str, Any]:
        model_admin = self.parent.model_admin
        parent_model, _reverse_path = reverse_field_path(self.model, self.field_name)
        if parent_model == self.model:
            queryset = model_admin.get_queryset(self.parent.request)
        else:
            queryset = parent_model._default_manager.all()
        empty_strings = self._empty_strings(model_field)
        values = queryset.order_by(model_field.name).values_list(model_field.name, flat=True).distinct()
        choices: list[tuple[str, Any]] = []
        has_empty = False
        for value in values:
            if value is None or (empty_strings and value == ""):
                has_empty = True
            else:
                text = str(value)
                choices.append((text, text))
        if has_empty:
            choices.append((NULL_VALUE, model_admin.get_empty_value_display()))
        return {
            "choices": choices,
            "empty_label": _("All"),
            "widget": Select(**_floating(self.label)),
        }

    def filter(self, qs: QuerySet[Any], value: str) -> QuerySet[Any]:
        if value != self.null_value:
            return super().filter(qs, value)
        return qs.filter(self._empty())

    def facet_counts(self, qs: QuerySet[Any]) -> dict[str, int]:
        empty_strings = self._empty_strings(self.model_field)
        rows = qs.order_by().values_list(self.field_name).annotate(count=_count())
        counts: dict[str, int] = {}
        for value, count in rows:
            key = NULL_VALUE if value is None or (empty_strings and value == "") else str(value)
            counts[key] = counts.get(key, 0) + count
        return counts

    def _empty_strings(self, model_field: Any) -> bool:
        return bool(getattr(model_field, "empty_strings_allowed", False) and not model_field.is_relation)

    def _empty(self) -> models.Q:
        empty = models.Q(**{f"{self.field_name}__isnull": True})
        if self._empty_strings(self.model_field):
            empty |= models.Q(**{self.field_name: ""})
        return empty


class RelatedFilter(_FieldFilterMixin, django_filters.ModelChoiceFilter):
    """One related row, paged from the server when the related admin can search."""

    related_only = False

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        # Before django-filter sets its "---------".
        kwargs.setdefault("empty_label", _("All"))
        super().__init__(*args, **kwargs)

    def field_defaults(self, model_field: Any) -> dict[str, Any]:
        related = model_field.related_model
        model_admin = self.parent.model_admin
        request = self.parent.request
        if self.related_only:
            # Only rows the list points at, as RelatedOnlyFieldListFilter offers.
            used = model_admin.get_queryset(request).values(f"{self.field_name}{LOOKUP_SEP}pk")
            queryset = related._default_manager.filter(pk__in=used)
        elif isinstance(model_field, RelatedField):
            queryset = related._default_manager.complex_filter(model_field.get_limit_choices_to())
        else:
            queryset = related._default_manager.all()
        related_admin = model_admin.admin_site.get_model_admin_or_none(related)
        if related_admin is not None:
            # The rows the server's pages search, in the related admin's order, as Django's filter lists them.
            queryset = related_admin.choice_queryset(queryset)
            if ordering := related_admin.get_ordering(request):
                queryset = queryset.order_by(*ordering)
        direct = LOOKUP_SEP not in self.field_name and isinstance(model_field, RelatedField)
        searchable = direct and not self.related_only and model_admin.admin_site.is_searchable(related, request)
        # One row, as Django's related filter picks, a many-to-many relation included.
        widget = relation_widget(
            model_field,
            model_admin.admin_site,
            searchable=searchable,
            multiple=False,
            **_floating(self.label),
        )
        defaults: dict[str, Any] = {"queryset": queryset, "widget": widget}
        target = model_field.target_field.name
        if target != related._meta.pk.name:
            defaults["to_field_name"] = target
        if self.null_param:
            defaults["null_label"] = model_admin.get_empty_value_display()
        return defaults

    def facet_counts(self, qs: QuerySet[Any]) -> dict[str, int]:
        target = self.model_field.target_field.name
        rows = qs.order_by().values_list(f"{self.field_name}{LOOKUP_SEP}{target}").annotate(count=_count())
        return {_value_key(value): count for value, count in rows}


class ObjectFilter(django_filters.ModelChoiceFilter):
    """One row of ``model`` for a lookup that no relation follows, such as the object of the history list.

    The filter's ``method`` turns the row into the lookup. A registered model's rows page from the server and
    search as Django's autocomplete does: through the admin's ``get_queryset()`` and ``get_search_results()``.
    """

    def __init__(self, model: type[models.Model], *args: Any, **kwargs: Any) -> None:
        kwargs.setdefault("empty_label", _("All"))
        self.related_model = model
        super().__init__(*args, **kwargs)

    @property
    def field(self) -> forms.Field:
        if not hasattr(self, "_field"):
            request = self.parent.request
            site = self.parent.model_admin.admin_site
            related_admin = site.get_model_admin_or_none(self.related_model)
            if related_admin is None or not related_admin.has_view_permission(request):
                self.extra.setdefault("queryset", self.related_model._default_manager.all())
                self.extra.setdefault("widget", Select(**_floating(self.label)))
                field = super().field
            else:
                # The first page and the server's pages list the same rows in the same order.
                queryset = related_admin.choice_queryset(related_admin.get_queryset(request))
                if not queryset.ordered:
                    ordering = related_admin.get_ordering(request) or queryset.model._meta.ordering or ("-pk",)
                    queryset = queryset.order_by(*ordering)
                params = {"site": site.name, "model": self.related_model._meta.label_lower, "field": ""}
                # Without search_fields the server pages the rows but cannot search them.
                show_search = None if related_admin.get_search_fields(request) else False
                widget = Select(
                    search_key=RELATION_SEARCH_KEY,
                    search_params=params,
                    show_search=show_search,
                    **_floating(self.label),
                )
                self.extra.setdefault("queryset", queryset)
                self.extra.setdefault("widget", widget)
                field = super().field
                field.label_from_instance = related_admin.choice_label
            field.label = ""
            return field
        return super().field


class EmptyFilter(_FieldFilterMixin, django_filters.ChoiceFilter):
    """Whether the field is empty, as ``EmptyFieldListFilter`` asks."""

    def field_defaults(self, model_field: Any) -> dict[str, Any]:
        return {
            "choices": [("1", _("Empty")), ("0", _("Not empty"))],
            "empty_label": _("All"),
            "widget": Select(show_search=False, **_floating(self.label)),
        }

    def _empty(self) -> models.Q:
        model_field = self.model_field
        empty = models.Q(**{f"{self.field_name}__isnull": True})
        if getattr(model_field, "empty_strings_allowed", False) and not model_field.is_relation:
            empty |= models.Q(**{self.field_name: ""})
        return empty

    def filter(self, qs: QuerySet[Any], value: str) -> QuerySet[Any]:
        if value not in {"1", "0"}:
            return qs
        empty = self._empty()
        return qs.filter(empty) if value == "1" else qs.exclude(empty)

    def facet_counts(self, qs: QuerySet[Any]) -> dict[str, int]:
        empty = self._empty()
        counts = qs.aggregate(
            empty=models.Count("pk", filter=empty, distinct=True),
            filled=models.Count("pk", filter=~empty, distinct=True),
        )
        return {"1": counts["empty"], "0": counts["filled"]}


def _moment(value: str) -> datetime | None:
    """A date or a moment in the query as local time, None for text that is neither."""
    try:
        moment = parse_datetime(value.strip())
        return timezone.localtime(moment) if moment is not None and timezone.is_aware(moment) else moment
    except ValueError, OverflowError:
        return None


def _hierarchy(data: QueryDict, name: str) -> tuple[date, date] | None:
    """The first and last day of ``date_hierarchy``'s ``__year``, ``__month`` and ``__day``."""
    year = data.get(f"{name}__year")
    if year is None:
        return None
    month, day = data.get(f"{name}__month"), data.get(f"{name}__day")
    try:
        start = date(int(year), int(month or 1), int(day or 1))
    except ValueError, OverflowError:
        return None
    if day:
        return start, start
    if month:
        return start, start.replace(day=monthrange(start.year, start.month)[1])
    return start, start.replace(month=12, day=31)


class _DateFilterValue(NamedTuple):
    start: date | None
    end: date | None
    isnull: bool | None


class _DateFilterField(forms.MultiValueField):
    """The first and the last day of a date filter, and its ``__isnull`` choice."""

    def __init__(self, **kwargs: Any) -> None:
        fields = (
            forms.DateField(required=False),
            forms.DateField(required=False),
            forms.NullBooleanField(required=False),
        )
        super().__init__(fields, require_all_fields=False, **kwargs)

    def compress(self, data_list: list[Any]) -> _DateFilterValue | None:
        if not any(value is not None for value in data_list):
            return None
        return _DateFilterValue(*data_list)


class DateRangeFilter(_FieldFilterMixin, django_filters.DateFromToRangeFilter):
    """A range of days, read from and written as the ``__gte`` and ``__lt`` bounds of Django's date filter.

    It also reads an inclusive ``__lte`` and the ``__year``, ``__month`` and ``__day`` of ``date_hierarchy``.
    A nullable field adds Django's "No date" and "Has date" as ``__isnull``.
    """

    field_class = _DateFilterField
    # The lookups of the query with a time of day.
    timed: Sequence[tuple[str, str]] = ()

    def field_defaults(self, model_field: Any) -> dict[str, Any]:
        choices = [("True", _("No date")), ("False", _("Has date"))] if self.null_param else []
        return {"widget": _FloatingDateRangePicker(self.label, choices)}

    def bound(self, day: date) -> date | datetime:
        """The value Django's filter compares with: the day, or its local midnight on a date and time field."""
        if not isinstance(self.model_field, models.DateTimeField):
            return day
        midnight = datetime.combine(day, time.min)
        return timezone.make_aware(midnight) if settings.USE_TZ else midnight

    def claimed_params(self, name: str, data: QueryDict) -> set[str]:
        keys = {f"{name}__{lookup}" for lookup in ("gte", "lt", "lte")}
        if f"{name}__year" in data:
            keys |= {f"{name}__{part}" for part in ("year", "month", "day")}
        if self.null_param:
            keys.add(self.null_param)
        return keys & set(data)

    def read_params(self, name: str, data: QueryDict, form_data: QueryDict) -> None:
        bounds = [
            (lookup, value, _moment(value))
            for lookup in ("gte", "lt", "lte")
            for value in data.getlist(f"{name}__{lookup}")
            if value
        ]
        hierarchy = _hierarchy(data, name) if f"{name}__year" in data else (None, None)
        if hierarchy is None or any(moment is None for _lookup, _value, moment in bounds):
            # No day: the form rejects the value, so the filter shows that it is invalid.
            form_data.setlist(f"{name}__gte", ["invalid"])
            return
        # The form has days. A moment within a day goes in as its day, and narrows the rows and the links by itself.
        days: dict[str, list[date]] = {"gte": [], "lte": []}
        timed: list[tuple[str, str, date]] = []
        for lookup, value, moment in cast("list[tuple[str, str, datetime]]", bounds):
            day, side = moment.date(), "gte" if lookup == "gte" else "lte"
            if lookup == "lt" and moment.time() == time.min and day > date.min:
                day -= timedelta(days=1)
            elif parse_date(value) is None and (lookup == "lte" or moment.time() != time.min):
                timed.append((lookup, value, day))
            days[side].append(day)
        for side, limit in zip(days, hierarchy, strict=True):
            if limit is not None:
                days[side].append(limit)
        # Every bound applies, as Django's lookups do.
        start, end = max(days["gte"], default=None), min(days["lte"], default=None)
        form_data.setlist(f"{name}__gte", [start.isoformat()] if start else [])
        form_data.setlist(f"{name}__lte", [end.isoformat()] if end else [])
        if isinstance(self.model_field, models.DateTimeField):
            self.timed = [(lookup, value) for lookup, value, day in timed if day == (start if lookup == "gte" else end)]
        if self.null_param and (isnull := data.get(self.null_param)) is not None:
            form_data[self.null_param] = str(_truthy(isnull))

    def bounds(self, start: date | None, end: date | None) -> list[tuple[str, object]]:
        """The lookups that keep the days from ``start`` to ``end``, or the moments the query has in their place."""
        bounds: list[tuple[str, object]] = [*self.timed]
        timed = {lookup for lookup, _value in self.timed}
        if start is not None and "gte" not in timed:
            bounds.append(("gte", self.bound(start)))
        if end is not None and not timed & {"lt", "lte"}:
            # The last day of the calendar has no day after it.
            last = end == date.max
            bounds.append(("lte", self.bound(end)) if last else ("lt", self.bound(end + timedelta(days=1))))
        return bounds

    def written_params(self, name: str, form_data: QueryDict) -> list[tuple[str, str]]:
        start, end = (parse_date(form_data.get(f"{name}__{lookup}") or "") for lookup in ("gte", "lte"))
        pairs = [(f"{name}__{lookup}", str(value)) for lookup, value in self.bounds(start, end)]
        if self.null_param and (isnull := form_data.get(self.null_param)):
            pairs.append((self.null_param, isnull))
        return pairs

    def filter(self, qs: QuerySet[Any], value: _DateFilterValue | None) -> QuerySet[Any]:
        if not value:
            return qs
        lookups = self.bounds(value.start, value.end)
        if value.isnull is not None:
            lookups.append(("isnull", value.isnull))
        return qs.filter(*(models.Q((f"{self.field_name}__{lookup}", bound)) for lookup, bound in lookups))


class _ListFilter(django_filters.ChoiceFilter):
    """A list filter class of the project, which gives the options and the rows itself."""

    parent: AdminFilterSet
    label: Any
    instance: Any
    # The option that filters the rows without a parameter.
    default: str | None = None

    @property
    def field(self) -> forms.Field:
        field = super().field
        field.label = ""
        return field

    def filter(self, qs: QuerySet[Any], value: str) -> QuerySet[Any]:
        # Django calls queryset() whether or not the filter has a value, so a filter can apply a default.
        # The check is for None: the truth of a queryset loads all of its rows.
        filtered = self.instance.queryset(self.parent.request, qs)
        return qs if filtered is None else filtered


class SimpleFilter(_ListFilter):
    """A Django ``SimpleListFilter``: its ``lookups()`` are the options, its ``queryset()`` filters."""

    def __init__(self, list_filter: type[SimpleListFilter], **kwargs: Any) -> None:
        self.list_filter = list_filter
        super().__init__(field_name=list_filter.parameter_name, label=list_filter.title, **kwargs)

    def bind(self, name: str, data: QueryDict) -> None:
        request, model_admin = self.parent.request, self.parent.model_admin
        # The form posts a blank value where Django's links leave the parameter out.
        params = {name: data.getlist(name)} if data.get(name) else {}
        self.instance = self.list_filter(request, params, model_admin.model, model_admin)
        titles: dict[Any, Any] = dict(self.instance.lookup_choices)
        choices = [(str(value), title) for value, title in titles.items() if value is not None]
        # An option for None is the list without the parameter.
        empty_label = titles.get(None, _("All"))
        self.default = self._default()
        self.extra.update(
            choices=choices,
            # Without the parameter the default filters the rows, so there is no option for all of them.
            empty_label=empty_label if self.default is None else None,
            widget=Select(**_floating(str(self.label), allow_clear=self.default is None)),
        )

    def _default(self) -> str | None:
        """What an overridden ``value()`` falls back to without the parameter, None when no option has that value."""
        used, self.instance.used_parameters = self.instance.used_parameters, {}
        value = self.instance.value()
        self.instance.used_parameters = used
        offered = {str(choice) for choice, _title in self.instance.lookup_choices if choice is not None}
        return str(value) if str(value) in offered else None

    def read_params(self, name: str, data: QueryDict, form_data: QueryDict) -> None:
        if not data.get(name) and self.default is not None:
            form_data[name] = self.default

    def written_params(self, name: str, form_data: QueryDict) -> list[tuple[str, str]]:
        return [(name, value) for value in form_data.getlist(name) if value not in {"", self.default}]

    def facet_counts(self, qs: QuerySet[Any]) -> dict[str, int]:
        # Django's own count of each lookup: rows of qs that queryset() keeps with that value set.
        expressions = self.instance.get_facet_counts("pk", qs)
        counts = qs.aggregate(**expressions) if expressions else {}
        return {
            str(value): counts[f"{index}__c"]
            for index, (value, _title) in enumerate(self.instance.lookup_choices)
            if f"{index}__c" in counts
        }


class OwnFieldFilter(_ListFilter):
    """A ``FieldListFilter`` class that is not one of Django's: its ``choices()`` are the options.

    An option posts the query string of its link, and the URL keeps the parameters in it, as in Django."""

    params: tuple[str, ...]

    def __init__(self, list_filter: type[FieldListFilter], path: str, **kwargs: Any) -> None:
        self.list_filter = list_filter
        self.path = path
        super().__init__(field_name=path, **kwargs)

    def create(self, request: HttpRequest, params: dict[str, list[str]], model_admin: Any) -> FieldListFilter:
        model_field: Any = get_fields_from_path(model_admin.model, self.path)[-1]
        return self.list_filter(model_field, request, params, model_admin.model, model_admin, self.path)

    def bind(self, name: str, data: QueryDict) -> None:
        request, model_admin = self.parent.request, self.parent.model_admin
        picked = data.get(name)
        given = parse_qs(picked, keep_blank_values=True) if picked else dict(data.lists())
        # The filter takes its parameters out of the dictionary.
        self.instance = self.create(request, {**given}, model_admin)
        own = {key: given[key] for key in self.instance.expected_parameters() if key and key in given}
        if own:
            self.params = tuple(own)
        links: Any = SimpleNamespace(add_facets=False, filter_params=own)
        links.get_query_string = partial(DjangoChangeList.get_query_string, links)
        titles: dict[str, Any] = {}
        selected = ""
        for choice in self.instance.choices(links):
            query = choice["query_string"].removeprefix("?")
            titles[query] = choice["display"]
            if choice["selected"]:
                selected = query or selected
        empty_label = titles.pop("", None)
        if own:
            # A value that no option has goes in as it is, so the form rejects it and the filter shows that.
            self.parent.data[name] = selected or urlencode(own, doseq=True)
        elif selected:
            self.default = self.parent.data[name] = selected
        self.label = self.instance.title
        self.extra.update(
            choices=list(titles.items()),
            empty_label=empty_label if self.default is None else None,
            widget=Select(**_floating(self.label, allow_clear=empty_label is not None and self.default is None)),
        )

    def written_params(self, name: str, form_data: QueryDict) -> list[tuple[str, str]]:
        value = form_data.get(name) or ""
        return [] if value == self.default else parse_qsl(value, keep_blank_values=True)


class AdminFilterSet(django_filters.FilterSet):
    """The search box and the filters of one changelist, bound to its request.

    Each filter has ``params`` (the keys it reads), ``null_param`` (the ``__isnull`` behind its
    option for rows without a value) and ``spawns_duplicates`` (its lookup crosses a to-many join)."""

    may_have_duplicates = False
    base_filters: ClassVar[dict[str, django_filters.Filter]]
    request: HttpRequest

    def __init__(self, data: QueryDict, queryset: QuerySet[Any], *, request: HttpRequest, model_admin: Any) -> None:
        self.model_admin = model_admin
        self.query = data
        super().__init__(data, queryset, request=request)
        # The form reads its own inputs; Django's parameters turn into their values first.
        self.data = data.copy()
        for name, filter_ in self.filters.items():
            if isinstance(filter_, SimpleFilter | OwnFieldFilter):
                filter_.bind(name, data)
            null_param = filter_.null_param
            if null_param and not data.get(name) and _truthy(data.get(null_param, "")):
                self.data[name] = NULL_VALUE
            if reader := getattr(filter_, "read_params", None):
                reader(name, data, self.data)

    @classmethod
    def claimed_params(cls, request: HttpRequest, model_admin: Any) -> set[str]:
        """The keys of the query that a filter reads; Django's changelist applies the rest as lookups."""
        for name, filter_ in cls.base_filters.items():
            # Only an instance knows its parameters. They stay with the class, as a filter can load its options for it.
            if isinstance(filter_, OwnFieldFilter) and filter_.params == (name,):
                expected = filter_.create(request, {}, model_admin).expected_parameters()
                filter_.params = (name, *(param for param in expected if param))
        return {key for name in cls.base_filters for key in cls.claimed_by(name, request.GET)}

    @classmethod
    def claimed_by(cls, name: str, data: QueryDict) -> set[str]:
        """The keys of ``data`` that one filter reads.

        An ``__isnull`` counts only while true, the one value a filter's option writes."""
        filter_ = cls.base_filters[name]
        if claimed := getattr(filter_, "claimed_params", None):
            return claimed(name, data)
        keys = {key for key in filter_.params if key in data}  # ty: ignore[missing-attribute]
        null_param = filter_.null_param  # ty: ignore[missing-attribute]
        if null_param and _truthy(data.get(null_param, "")):
            keys.add(null_param)
        return keys

    def written_params(self) -> list[tuple[str, str]]:
        """The filters' values as Django's list filters write them; a value the form rejects stays as given."""
        form = self.form
        form.is_valid()
        pairs: list[tuple[str, str]] = []
        for name, filter_ in self.filters.items():
            if name == SEARCH_VAR:
                continue
            writer = getattr(filter_, "written_params", None)
            if writer is not None and name not in form.errors:
                pairs += writer(name, self.data)
                continue
            null_param = filter_.null_param
            for key in filter_.params:
                for value in self.data.getlist(key):
                    if value == NULL_VALUE and null_param:
                        pairs.append((null_param, "True"))
                    elif value != "":
                        pairs.append((key, value))
        return pairs

    def search(self, queryset: QuerySet[Any]) -> tuple[QuerySet[Any], bool]:
        """The rows that match the search box, and whether some can repeat, from ``get_search_results()``."""
        if SEARCH_VAR in self.form.errors:
            return queryset.none(), False
        term = self.form.cleaned_data.get(SEARCH_VAR, "")
        return self.model_admin.get_search_results(self.request, queryset, term)

    @property
    def form(self) -> forms.Form:
        if not hasattr(self, "_form"):
            form = super().form
            # A django-filter range the admin declares gets the same field as the date ranges.
            for field in form.fields.values():
                if type(field.widget) is RangeWidget:
                    field.widget = _FloatingRangeWidget(field.label)
                    field.label = ""
                elif field.widget.template_name == RangeWidget.template_name:
                    # Django's own template, as django-filter need not be in INSTALLED_APPS.
                    field.widget.template_name = forms.MultiWidget.template_name
            for name, filter_ in self.filters.items():
                values = {value for value in self.data.getlist(name) if value}
                if filter_.null_param and _truthy(self.data.get(filter_.null_param, "")):
                    values.add(NULL_VALUE)
                if isinstance(filter_, _FieldFilterMixin) and len(values) > 1:
                    # The control shows one value; the rows match them all, as in Django.
                    form.add_error(name, _("Select one value."))
        return self._form

    def filter_queryset(self, queryset: QuerySet[Any], *, exclude: str | None = None) -> QuerySet[Any]:
        """The rows the filters keep; ``exclude`` names one filter to skip."""
        errors = self.form.errors
        for name, filter_ in self.filters.items():
            if name in {SEARCH_VAR, exclude}:
                continue
            if name in errors:
                queryset = self.filter_rejected(queryset, name)
                continue
            value = self.form.cleaned_data.get(name)
            if filter_.spawns_duplicates and value not in (None, "", [], ()):
                self.may_have_duplicates = True
            queryset = filter_.filter(queryset, value)
        return queryset

    def filter_rejected(self, queryset: QuerySet[Any], name: str) -> QuerySet[Any]:
        """The rows for a value the form rejects, such as a deleted related row; it never widens the list.

        Django's admin shows the same ones: its lookup usually finds none."""
        filter_ = self.filters[name]
        self.may_have_duplicates |= filter_.spawns_duplicates
        if isinstance(filter_, _ListFilter):
            return filter_.filter(queryset, "")
        if not isinstance(filter_, _FieldFilterMixin):
            return queryset.none()
        claimed = self.claimed_by(name, self.query)
        return filter_lookups(queryset, {key: self.query.getlist(key) for key in claimed})

    def facet_counts(self, name: str) -> dict[str, int] | None:
        """Rows per option of one filter, with the search and the other filters applied, as Django's facets count.

        None for a filter without counts, such as a date range.
        """
        counter = getattr(self.filters[name], "facet_counts", None)
        if counter is None:
            return None
        duplicates, self.may_have_duplicates = self.may_have_duplicates, False
        queryset, search_duplicates = self.search(self.filter_queryset(self.queryset.all(), exclude=name))
        if self.may_have_duplicates or search_duplicates:
            queryset = self.queryset.filter(pk__in=queryset.values("pk"))
        self.may_have_duplicates = duplicates
        return counter(queryset)


def _bind(
    filter_: django_filters.Filter,
    params: tuple[str, ...],
    *,
    null_param: str | None = None,
    spawns: bool = False,
) -> django_filters.Filter:
    filter_.params = params  # ty: ignore[missing-attribute]
    filter_.null_param = null_param  # ty: ignore[missing-attribute]
    filter_.spawns_duplicates = spawns  # ty: ignore[missing-attribute]
    return filter_


# The filters whose options and rows the classes of this module give; another class decides on its own.
_DJANGO_FILTERS: tuple[type[FieldListFilter], ...] = (
    AllValuesFieldListFilter,
    BooleanFieldListFilter,
    ChoicesFieldListFilter,
    DateFieldListFilter,
    EmptyFieldListFilter,
    RelatedFieldListFilter,
    RelatedOnlyFieldListFilter,
)


def _field_filter(model: type[models.Model], path: str, own: type[FieldListFilter] | None) -> tuple[str, Any]:
    """The filter of a field path, under the parameter names of Django's filter of that kind."""
    model_field: Any = get_fields_from_path(model, path)[-1]
    # Without a class, the one that Django's admin or the project registers for the field.
    registered = cast("Any", FieldListFilter)._field_list_filters
    kind: type[FieldListFilter] = own or next(kind for test, kind in registered if test(model_field))
    spawns = lookup_spawns_duplicates(model._meta, path)
    if kind not in _DJANGO_FILTERS:
        name = f"_filter_{path}"
        return name, _bind(OwnFieldFilter(kind, path), (name,), spawns=spawns)
    isnull = f"{path}__isnull"
    if issubclass(kind, EmptyFieldListFilter):
        name = f"{path}__isempty"
        return name, _bind(EmptyFilter(field_name=path), (name,), spawns=spawns)
    if issubclass(kind, RelatedFieldListFilter):
        name = f"{path}__{model_field.target_field.name}__exact"
        filter_ = RelatedFilter(field_name=path)
        filter_.related_only = issubclass(kind, RelatedOnlyFieldListFilter)
        empty = model_field.null or model_field.many_to_many
        return name, _bind(filter_, (name,), null_param=isnull if empty else None, spawns=spawns)
    if issubclass(kind, BooleanFieldListFilter):
        name = f"{path}__exact"
        return name, _bind(BooleanFilter(field_name=path), (name,), null_param=isnull if model_field.null else None)
    if issubclass(kind, ChoicesFieldListFilter):
        name = f"{path}__exact"
        has_none = bool(dict(model_field.flatchoices).get(None))
        return name, _bind(ChoiceFilter(field_name=path), (name,), null_param=isnull if has_none else None)
    if issubclass(kind, DateFieldListFilter):
        lookups = ("gte", "lt", "lte", "year", "month", "day")
        params = tuple(f"{path}__{lookup}" for lookup in lookups)
        return path, _bind(DateRangeFilter(field_name=path), params, null_param=isnull if model_field.null else None)
    # AllValuesFieldListFilter: the field's value under its own name.
    if model_field.flatchoices:
        has_none = bool(dict(model_field.flatchoices).get(None))
        return path, _bind(
            ChoiceFilter(field_name=path),
            (path,),
            null_param=isnull if has_none else None,
            spawns=spawns,
        )
    empty = model_field.null or (getattr(model_field, "empty_strings_allowed", False) and not model_field.is_relation)
    return path, _bind(AllValuesFilter(field_name=path), (path,), null_param=isnull if empty else None, spawns=spawns)


def _declared(filter_: Any, model: type[models.Model]) -> tuple[str, Any]:
    """A django-filter ``Filter``, named by its lookup; its inputs carry the widget's suffixes."""
    path = filter_.field_name
    if not path:
        msg = f"list_filter: {type(filter_).__name__} needs a field_name."
        raise TypeError(msg)
    name = path if filter_.lookup_expr == "exact" else f"{path}{LOOKUP_SEP}{filter_.lookup_expr}"
    widget = filter_.extra.get("widget") or filter_.field_class.widget
    widget_class: Any = widget if isinstance(widget, type) else type(widget)
    if widget_class is RangeWidget:
        widget_class = _FloatingRangeWidget
    params: tuple[str, ...] = (name,)
    if issubclass(widget_class, SuffixedMultiWidget):
        params = tuple(f"{name}_{suffix}" if suffix else name for suffix in widget_class.suffixes)
    return name, _bind(filter_, params, spawns=lookup_spawns_duplicates(model._meta, path))


def _filter_for(item: Any, model_admin: Any) -> tuple[str, Any]:
    """The parameter name of a ``list_filter`` entry and its filter."""
    model = model_admin.model
    if isinstance(item, str):
        return _field_filter(model, item, None)
    if isinstance(item, django_filters.Filter):
        return _declared(copy.deepcopy(item), model)
    if isinstance(item, type) and issubclass(item, SimpleListFilter):
        name = cast("str", item.parameter_name)
        return name, _bind(SimpleFilter(item), (name,))
    if isinstance(item, tuple | list) and len(item) == 2:  # noqa: PLR2004
        path, kind = item
        if isinstance(kind, type) and issubclass(kind, django_filters.Filter):
            return _declared(kind(field_name=path), model)
        if isinstance(kind, type) and issubclass(kind, FieldListFilter):
            return _field_filter(model, path, kind)
    msg = f"{type(model_admin).__name__}.list_filter: {item!r} is not a field name, Filter or SimpleListFilter."
    raise TypeError(msg)


def list_filter_path(item: Any) -> Any:
    """What Django's ``lookup_allowed`` reads from a ``list_filter`` entry: a ``Filter`` gives its field path."""
    return item.field_name if isinstance(item, django_filters.Filter) else item


def build_filterset(model_admin: Any, list_filter: Any, search_fields: Any) -> type[AdminFilterSet] | None:
    """The filterset class of one admin; None for a list that neither searches nor filters."""
    declared: dict[str, Any] = {}
    if search_fields:
        search = django_filters.CharFilter(
            label=_("Search"),
            widget=SearchInput(attrs={"placeholder": _("Search"), "aria-label": _("Search")}),
        )
        declared[SEARCH_VAR] = _bind(search, ())
    for item in list_filter:
        name, filter_ = _filter_for(item, model_admin)
        declared[name] = filter_
    if not declared:
        return None
    meta = type("Meta", (), {"model": model_admin.model, "fields": [], "form": FormworkForm})
    attrs = {**declared, "Meta": meta, "__module__": type(model_admin).__module__}
    filterset = cast("type[AdminFilterSet]", type(f"{type(model_admin).__name__}FilterSet", (AdminFilterSet,), attrs))
    # django-filter sorts declared filters by creation; the bar keeps list_filter's order.
    filterset.base_filters = {name: filterset.base_filters[name] for name in declared}
    return filterset
