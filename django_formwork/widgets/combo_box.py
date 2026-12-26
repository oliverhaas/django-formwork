"""Free-text combo boxes: a text input with a suggestion dropdown."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, Concatenate

from django import forms
from django.core.exceptions import ImproperlyConfigured
from django.utils.html import conditional_escape

from django_formwork.search import check_search_params, search_url

from ._base import _ModuleScript, _StubMixin
from .select import _UNSET_DECORATOR, label_extras

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Mapping, Sequence

    from django.db.models import Model, QuerySet
    from django.http import HttpRequest

    from .select import ChoiceLabel, _UnsetDecorator

    Suggestion = str | ChoiceLabel
    Suggestions = Sequence[Suggestion] | Sequence[tuple[str, Sequence[Suggestion]]]


class ComboBox(_StubMixin, forms.TextInput):
    """Text input with a suggestion dropdown; the submitted value is free text.

    ``suggestions`` are hints, flat or grouped as ``[(group, [...])]``.
    """

    template_name = "formwork/widgets/combo_box.html"
    #: The option rows alone, which a server search answers with.
    option_list_template_name = "formwork/widgets/partials/combo_box_options.html"
    stub_template_name = "formwork/widgets/combo_box_stub.html"
    search_variant = "combo_box"
    multiple = False

    class Media:
        js = (_ModuleScript("formwork/widgets/combo_box.js"),)

    def __init__(  # noqa: PLR0913
        self,
        attrs: dict[str, Any] | None = None,
        *,
        suggestions: Suggestions | None = None,
        show_spinner: bool = True,
        search_key: str | None = None,
        search_params: Mapping[str, int | str] | None = None,
        search_fields: Sequence[str] | None = None,
        search_queryset: Callable[Concatenate[HttpRequest, ...], QuerySet[Any]] | None = None,
        search_decorator: Callable[..., Any] | _UnsetDecorator | None = _UNSET_DECORATOR,
        search_ranked: bool = False,
        label_from_instance: Callable[[Model], object] | None = None,
    ) -> None:
        if search_key is not None and search_fields:
            msg = "Pass either search_key or search_fields, not both."
            raise ImproperlyConfigured(msg)
        super().__init__(attrs)
        self.suggestions = list(suggestions or [])
        if any(isinstance(entry, (tuple, list)) and isinstance(entry[1], str) for entry in self.suggestions):
            msg = "ComboBox suggestions are the text a pick fills in, not (value, label) pairs."
            raise ImproperlyConfigured(msg)
        self.show_spinner = show_spinner
        self.search_key = search_key
        self.search_params = dict(search_params or {})
        if search_key is not None:
            check_search_params(search_key, self.search_params)
        self.search_fields: tuple[str, ...] = tuple(search_fields) if search_fields else ()
        self.search_queryset = search_queryset
        self.search_decorator = search_decorator
        self.search_ranked = search_ranked
        self.label_from_instance = label_from_instance

    def _suggestions(self) -> Iterator[tuple[str, Suggestion]]:
        """Each suggestion with the name of its group, blank outside a group."""
        for entry in self.suggestions:
            group, items = (str(entry[0]), entry[1]) if isinstance(entry, (tuple, list)) else ("", [entry])
            for item in items:
                yield group, item

    def _input_context(self, name: str, value: object, attrs: dict[str, Any] | None) -> dict[str, Any]:
        context = super().get_context(name, value, attrs)
        widget = context["widget"]
        # The template merges `class` into its own class attribute.
        widget["input_attrs"] = {key: val for key, val in widget["attrs"].items() if key != "class"}
        widget["multiple"] = self.multiple
        return context

    def get_context(self, name: str, value: object, attrs: dict[str, Any] | None) -> dict[str, Any]:
        context = self._input_context(name, value, attrs)
        widget = context["widget"]
        # The suggestions as option rows; a pick fills the input with the label.
        widget["options"] = [
            {"value": str(item), "label": str(item), "group": group, **label_extras(item)}
            for group, item in self._suggestions()
        ]
        widget["show_spinner"] = self.show_spinner
        # A server search fills the list on first focus.
        widget["search_url"] = (
            search_url(self.search_key, self.search_params, widget=self.search_variant)
            if self.search_key is not None
            else None
        )
        widget["truncated"] = False
        widget["more_url"] = None
        # The closed input shows a picked suggestion's icon beside its text.
        icons = {option["label"]: str(option["icon"]) for option in widget["options"] if option["icon"]}
        widget["icons_json"] = json.dumps(icons)
        if self.multiple:
            widget["display_parts"] = self._display_parts(
                widget["value"] or "", [item for _group, item in self._suggestions()]
            )
        return context

    def get_stub_context(self, name: str, value: Any, attrs: dict[str, Any] | None) -> dict[str, Any]:  # noqa: ANN401
        context = self._input_context(name, value, attrs)
        widget = context["widget"]
        suggestions = [item for _group, item in self._suggestions()]
        # The full combo box sizes its input by the labels of its suggestions; a server search has none.
        widget["suggestion_labels"] = [] if self.search_key is not None else [str(item) for item in suggestions]
        widget["display_parts"] = self._display_parts(widget["value"] or "", suggestions)
        return context

    def _display_parts(self, value: str, suggestions: Sequence[Suggestion]) -> list[dict[str, Any]]:
        """The chips of a multiple box, or the icon and text that cover a single input's text while it has no focus."""
        icons = {str(item): conditional_escape(icon) for item in suggestions if (icon := getattr(item, "icon", ""))}
        if self.multiple:
            texts = [text.strip() for text in value.split(",") if text.strip()]
            return [{"text": text, "icon": icons.get(text, "")} for text in texts]
        text = value.strip()
        return [{"text": text, "icon": icons[text]}] if text in icons else []


class ComboBoxMultiple(ComboBox):
    """``ComboBox`` for several free-text values, shown as chips and posted comma-separated."""

    multiple = True
