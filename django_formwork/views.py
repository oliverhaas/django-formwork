"""Server-side views for formwork widgets and tables.

:class:`FormworkSearchView` serves every registered field search.
:class:`FormworkValidateView` is the base class for textarea validation endpoints.
:class:`FormworkRowSaveMixin` and :class:`FormworkCellMixin` serve the rows of ``formset.as_rows()``.
"""

from __future__ import annotations

from functools import partial
from html import escape as html_escape
from typing import TYPE_CHECKING, Any, ClassVar, final

from django.apps import apps
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.db.models import Q
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseBase
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.csrf import csrf_exempt

from django_formwork.forms import PREFIX_INPUT_NAME, read_unchanged_cells
from django_formwork.renderers import FormworkRenderer
from django_formwork.search import SEARCH_PAGE_SIZE, declared_params, get_field, in_total_order, matching, ranked_search
from django_formwork.widgets import ComboBox, Select, SelectMultiple
from django_formwork.widgets._stub import formset_row, loaded_widget
from django_formwork.widgets.select import SearchableSelectMixin, label_extras, with_peers

if TYPE_CHECKING:
    from collections.abc import Callable

    from django import forms
    from django.db.models import QuerySet

__all__ = [
    "FormworkCellMixin",
    "FormworkRowSaveMixin",
    "FormworkSearchView",
    "FormworkValidateView",
]

_DB_INT_MAX = 2**63 - 1


@final
class FormworkSearchView(View):
    """Resolve a field by URL key and return its search's ``<li>`` option rows.

    Mounted by ``include("django_formwork.urls")``. Widgets configure their
    search with ``search_queryset``, ``search_fields`` and ``search_decorator``;
    the view is not meant to be subclassed.

    An anonymous request for an unknown key redirects to ``settings.LOGIN_URL``
    when ``django.contrib.auth`` is installed, so it cannot tell a missing key
    from one it may not reach.
    """

    field: forms.Field | None = None
    #: Maximum query length (characters). Longer queries are truncated.
    MAX_QUERY_LENGTH: ClassVar[int] = 200

    # The rows take the markup of the widget that asks, so one search serves every widget.
    option_templates: ClassVar[dict[str, str]] = {
        cls.search_variant: cls.option_list_template_name for cls in (Select, SelectMultiple, ComboBox)
    }

    def setup(self, request: HttpRequest, *args: Any, **kwargs: Any) -> None:
        super().setup(request, *args, **kwargs)
        self.field = get_field(kwargs.get("key", ""))

    def dispatch(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponseBase:
        if self.field is None:
            user = getattr(request, "user", None)
            if apps.is_installed("django.contrib.auth") and not (user and user.is_authenticated):
                # Deferred: the auth views need django.contrib.auth installed.
                from django.contrib.auth.views import redirect_to_login

                return redirect_to_login(request.get_full_path())
            raise Http404
        # The key is a routing detail; get() does not accept it.
        kwargs.pop("key", None)
        decorator = self.field.widget.search_decorator
        if decorator is not None:
            return decorator(super().dispatch)(request, *args, **kwargs)
        return super().dispatch(request, *args, **kwargs)

    def search(self, queryset: QuerySet[Any], *, widget: forms.Widget, query: str) -> QuerySet[Any]:
        """Narrow ``queryset`` to the rows matching ``query``, best match first when ``search_ranked``.

        Without ``search_fields`` the ``search_queryset`` reads ``q`` itself
        and returns its rows best-first.
        """
        search_fields = getattr(widget, "search_fields", ())
        if not query or not search_fields:
            return queryset
        if getattr(widget, "search_ranked", False):
            return ranked_search(queryset, search_fields, query)
        condition = Q()
        for field_name in search_fields:
            condition |= Q(**{f"{field_name}__icontains": query})
        return matching(queryset, condition, search_fields)

    def get(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:  # noqa: ARG002
        field = self.field
        if field is None:  # pragma: no cover (dispatch() already guards)
            raise Http404
        widget: Any = field.widget
        template = self.option_templates.get(request.GET.get("widget", ""))
        if template is None:
            raise Http404
        try:
            params = {name: kind(request.GET[name]) for name, kind in declared_params(widget.search_queryset).items()}
            offset = int(request.GET.get("offset", 0))
        except KeyError, ValueError:
            raise Http404 from None
        # Past a signed 64-bit integer the database raises instead of matching no rows.
        ints = [offset + SEARCH_PAGE_SIZE + 1, *(value for value in params.values() if isinstance(value, int))]
        if offset < 0 or any(abs(value) > _DB_INT_MAX for value in ints):
            raise Http404
        query = request.GET.get("q", "").strip()[: self.MAX_QUERY_LENGTH]
        to_field_name = getattr(field, "to_field_name", None) or "pk"
        queryset = widget.search_queryset(request, **params)
        meta = queryset.model._meta  # noqa: SLF001
        target = meta.pk if to_field_name == "pk" else meta.get_field(to_field_name)
        try:
            excluded = [target.get_prep_value(value) for value in request.GET.getlist("exclude")]
        except ValueError, ValidationError:
            raise Http404 from None
        # SQLite raises on these, while PostgreSQL compares them as numeric and excludes nothing.
        if any(isinstance(value, int) and abs(value) > _DB_INT_MAX for value in excluded):
            raise Http404
        queryset = queryset.exclude(**{f"{to_field_name}__in": excluded})
        queryset = with_peers(in_total_order(self.search(queryset, widget=widget, query=query)))
        # One row past the cap: cheaper than a COUNT and enough to say "there are more".
        rows = list(queryset[offset : offset + SEARCH_PAGE_SIZE + 1])
        truncated = len(rows) > SEARCH_PAGE_SIZE
        del rows[SEARCH_PAGE_SIZE:]
        # ModelChoiceField provides label_from_instance; a free-text ComboBox over a
        # CharField supplies its own (or falls back to str()).
        label_from_instance = (
            getattr(field, "label_from_instance", None) or getattr(widget, "label_from_instance", None) or str
        )
        # A search that several fields share labels a row by the params of the field that asks.
        search_label = getattr(widget, "search_label", None)
        if search_label is not None:
            label_from_instance = partial(search_label, **params)
        badges = getattr(widget, "badges", False)
        options = []
        for obj in rows:
            label = label_from_instance(obj)
            extras = label_extras(label, badges=badges)
            options.append({"value": str(getattr(obj, to_field_name)), "label": str(label), **extras})
        # Only an optional field clears, with the label of its blank choice.
        clear_label = None if field.required else getattr(field, "empty_label", None)
        if offset == 0 and clear_label is not None and request.GET.get("allow_clear") == "1":
            row = {"value": "", "label": str(clear_label)}
            options.insert(0, widget.clear_row(row, widget.attrs) if isinstance(widget, SearchableSelectMixin) else row)
        more = request.GET.copy()
        more["offset"] = str(offset + SEARCH_PAGE_SIZE)
        html = FormworkRenderer().render(
            template,
            {
                "options": options,
                # The first page that a widget loads on open sits above the widget's own hint.
                "truncated": truncated and "page_only" not in request.GET,
                "more_url": f"{request.path}?{more.urlencode()}",
            },
            request=request,
        )
        return HttpResponse(html)


# SECURITY: CSRF-exempt because this view performs read-only validation
# (no side effects, no data mutation).  The POST body contains only the
# textarea text and an errors_id for OOB swap targeting.
@method_decorator(csrf_exempt, name="dispatch")
class FormworkValidateView(View):
    """Base view for server-side textarea validation with highlighting.

    Subclass and implement :meth:`get_errors` to return validation errors.
    The view renders highlighted HTML (with ``<mark>`` tags around errors)
    that htmx swaps into the widget's highlight overlay, plus error messages
    via out-of-band swap.

    The view is CSRF-exempt because it performs read-only validation.

    Usage::

        class SpellCheckView(FormworkValidateView):
            def get_errors(self, text: str, **kwargs) -> list[dict]:
                errors = []
                for match in find_misspellings(text):
                    errors.append({
                        "message": f"Misspelled: {match.word}",
                        "start": match.start,
                        "end": match.end,
                    })
                return errors

        # urls.py
        urlpatterns = [
            path("validate/spell/", SpellCheckView.as_view(), name="spell-check"),
        ]

        # forms.py
        content = forms.CharField(
            widget=ValidatedTextarea(validate_url=reverse_lazy("spell-check")),
        )

    Error dict keys:

    - ``message`` (required): error description shown below the textarea
    - ``start`` (optional): start character index in the text
    - ``end`` (optional): end character index in the text

    When ``start`` and ``end`` are provided, the corresponding text span is
    wrapped in a ``<mark>`` tag in the highlight overlay.
    """

    #: Optional decorator (e.g. ``login_required``) applied to ``dispatch``,
    #: the same access-control hook the search side exposes via
    #: ``search_decorator``.  ``None`` means public.
    validate_decorator: Callable | None = None

    #: Maximum text length (characters). Longer texts are truncated before
    #: validation, mirroring ``FormworkSearchView.MAX_QUERY_LENGTH``.
    MAX_TEXT_LENGTH = 50_000

    def dispatch(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponseBase:
        # Class-level access: instance access would bind a plain function
        # (e.g. login_required) as a method and pass ``self`` into it.
        decorator = type(self).validate_decorator
        if decorator is not None:
            decorated = decorator(super().dispatch)
            return decorated(request, *args, **kwargs)
        return super().dispatch(request, *args, **kwargs)

    def get_errors(self, text: str, **kwargs: Any) -> list[dict[str, Any]]:  # noqa: ARG002
        """The errors in ``text``; ``kwargs`` holds the ``request``, ``self.kwargs`` the URL kwargs."""
        return []

    def post(self, request: HttpRequest, *_args: Any, **_kwargs: Any) -> HttpResponse:
        text = request.POST.get("text", "")[: self.MAX_TEXT_LENGTH]
        errors_id = request.POST.get("errors_id", "")

        errors = self.get_errors(text, request=request)
        highlighted = self._build_highlighted(text, errors)

        parts = [highlighted]
        if errors_id:
            parts.append(self._build_errors(errors, errors_id))

        return HttpResponse("\n".join(parts))

    @staticmethod
    def _build_highlighted(text: str, errors: list[dict[str, Any]]) -> str:
        """Build HTML with ``<mark>`` tags around error spans."""
        text_len = len(text)
        clamped = (
            (max(0, e["start"]), min(text_len, e["end"]))
            for e in errors
            if "start" in e and "end" in e and e["start"] < e["end"]
        )
        # Drop spans clamped to nothing (entirely outside the text) so no
        # empty <mark> is emitted.
        spans = sorted((s for s in clamped if s[0] < s[1]), key=lambda x: x[0])
        if not spans:
            return html_escape(text)

        # Merge overlapping spans.
        merged = [list(spans[0])]
        for start, end in spans[1:]:
            if start <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], end)
            else:
                merged.append([start, end])

        result: list[str] = []
        pos = 0
        for start, end in merged:
            if start > pos:
                result.append(html_escape(text[pos:start]))
            result.append(f"<mark>{html_escape(text[start:end])}</mark>")
            pos = end
        if pos < len(text):
            result.append(html_escape(text[pos:]))
        return "".join(result)

    @staticmethod
    def _build_errors(errors: list[dict[str, Any]], errors_id: str) -> str:
        """Build out-of-band swap HTML for error messages."""
        messages = [e["message"] for e in errors if "message" in e]
        escaped_id = html_escape(errors_id)
        if not messages:
            return f'<div id="{escaped_id}" hx-swap-oob="innerHTML"></div>'
        msg_html = "".join(f"<p>{html_escape(m)}</p>" for m in messages)
        return f'<div id="{escaped_id}" hx-swap-oob="innerHTML">{msg_html}</div>'


class _RowsViewMixin:
    """The rows a view can reach: ``queryset`` or ``get_queryset()``."""

    queryset: QuerySet[Any] | None = None

    def get_queryset(self, request: HttpRequest) -> QuerySet[Any]:  # noqa: ARG002
        """The rows this endpoint can change, e.g. ``Task.objects.filter(owner=request.user)``."""
        if self.queryset is None:
            msg = (
                f"{type(self).__name__} needs a queryset (or get_queryset()) of the rows a user can "
                "change, e.g. Task.objects.filter(owner=request.user), or Task.objects.all() for every row."
            )
            raise ImproperlyConfigured(msg)
        return self.queryset.all()


class FormworkRowSaveMixin(_RowsViewMixin):
    """View mixin: save one row's changes (keyed on the posted pk) and re-render it.

    ``queryset`` (or ``get_queryset()``) holds the rows a post can change; a pk
    outside it gets a 404.
    """

    form_class: type[Any]

    def get_save_url(self, request: HttpRequest) -> str:
        """URL the re-rendered row keeps posting to (the save endpoint itself)."""
        return request.path

    def get_prefix(self, request: HttpRequest) -> str | None:
        return request.POST.get(PREFIX_INPUT_NAME) or None

    def get_object(self, request: HttpRequest, prefix: str | None) -> Any:  # noqa: ANN401
        queryset = self.get_queryset(request)
        pk_name = queryset.model._meta.pk.name  # noqa: SLF001
        field = f"{prefix}-{pk_name}" if prefix else pk_name
        pk = request.POST.get(field)
        if pk is None:
            raise Http404("Row primary key missing from the request")
        try:
            return queryset.get(pk=pk)
        except queryset.model.DoesNotExist as exc:
            # Row deleted between render and autosave, or outside the queryset: a clean 404 beats a 500.
            raise Http404("Row no longer exists") from exc
        except (ValueError, ValidationError) as exc:
            # A malformed pk (wrong type for the key field) is a bad request,
            # not a server error; 404 it like a missing row.
            raise Http404("Row primary key is malformed") from exc

    def get_form_kwargs(self) -> dict[str, Any]:
        """Extra kwargs for the row form's constructor."""
        return {}

    def get_form(self, request: HttpRequest, instance: Any, prefix: str | None) -> Any:  # noqa: ANN401
        return self.form_class(request.POST, request.FILES, instance=instance, prefix=prefix, **self.get_form_kwargs())

    def render_row(self, request: HttpRequest, form: Any) -> str:  # noqa: ANN401
        """HTML for the re-rendered row. Override to render a hand-authored row partial."""
        return form.as_row(self.get_save_url(request))

    def post(self, request: HttpRequest, *_args: Any, **_kwargs: Any) -> HttpResponse:
        prefix = self.get_prefix(request)
        instance = self.get_object(request, prefix)
        form = self.get_form(request, instance, prefix)
        read_unchanged_cells(form)
        if form.is_valid():
            form.save()
            # The saved row starts over from what it saved, without the marks of changed fields.
            form = self.form_class(instance=instance, prefix=prefix, **self.get_form_kwargs())
        return HttpResponse(self.render_row(request, form))


class FormworkCellMixin(_RowsViewMixin):
    """View mixin: answer a stub of ``as_rows(cell_url=...)`` with its field's full widget.

    ``queryset`` (or ``get_queryset()``) holds the rows a user can change; a pk outside it gets a 404.
    """

    formset_class: type[Any]

    def get_formset_kwargs(self, request: HttpRequest) -> dict[str, Any]:  # noqa: ARG002
        """Extra kwargs for ``formset_class``, as the page passes them, such as ``form_kwargs``."""
        return {}

    def get(self, request: HttpRequest, *_args: Any, **_kwargs: Any) -> HttpResponse:
        queryset = self.get_queryset(request)
        try:
            pk = queryset.model._meta.pk.to_python(request.GET.get("pk"))  # noqa: SLF001
        except ValidationError as exc:
            raise Http404("Row primary key is malformed") from exc
        name = request.GET.get("field", "")
        # Built by the formset, so that a hook of the formset gives the row its choices.
        form = formset_row(
            self.formset_class,
            request.GET.get("prefix", ""),
            name,
            request.GET,
            **{**self.get_formset_kwargs(request), "queryset": queryset.filter(pk=pk)},
        )
        if form is None:
            raise Http404("Row no longer exists")
        if name not in form.fields or form.fields[name].disabled:
            raise Http404("No such field")
        return HttpResponse(loaded_widget(form[name]))
