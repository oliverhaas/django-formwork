"""Radio and checkbox choices drawn as cards."""

from __future__ import annotations

from typing import Any

from django import forms
from django.forms.widgets import ChoiceWidget

from ._base import _FormworkTemplatesMixin
from .select import label_extras


class _CardChoiceMixin(_FormworkTemplatesMixin, ChoiceWidget):
    """Shared rendering for the card choice widgets."""

    def get_context(self, name: str, value: object, attrs: dict[str, Any] | None) -> dict[str, Any]:
        context = super().get_context(name, value, attrs)
        # The template cannot read the hyphenated key; the error border needs it.
        context["widget"]["aria_invalid"] = context["widget"]["attrs"].get("aria-invalid")
        for _group, options, _index in context["widget"]["optgroups"]:
            for option in options:
                option.update(label_extras(option["label"]))
                color = "checkbox-primary" if option["type"] == "checkbox" else "radio-primary"
                option["attrs"]["class"] = " ".join(
                    filter(None, (color, "mt-0.5 shrink-0", option["attrs"].get("class"))),
                )
        return context


class CardRadioSelect(_CardChoiceMixin, forms.RadioSelect):
    """Radio choices drawn as selectable cards, as many side by side as the container fits."""

    template_name = "formwork/widgets/card_choice.html"


class CardCheckboxSelectMultiple(_CardChoiceMixin, forms.CheckboxSelectMultiple):
    """Checkbox choices drawn as selectable cards, as many side by side as the container fits."""

    template_name = "formwork/widgets/card_choice.html"
