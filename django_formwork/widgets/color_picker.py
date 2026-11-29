"""ColorPicker widget."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from django import forms
from django.utils.translation import gettext_lazy as _

from ._base import _ModuleScript, _StubMixin

if TYPE_CHECKING:
    from collections.abc import Iterable

    from django.utils.functional import Promise

_HEX = re.compile(r"#?([\da-f]{3,4}|[\da-f]{6}|[\da-f]{8})", re.IGNORECASE)

DEFAULT_SWATCHES = (
    ("#ef4444", _("Red")),
    ("#f97316", _("Orange")),
    ("#f59e0b", _("Amber")),
    ("#22c55e", _("Green")),
    ("#14b8a6", _("Teal")),
    ("#0ea5e9", _("Sky blue")),
    ("#3b82f6", _("Blue")),
    ("#8b5cf6", _("Violet")),
    ("#ec4899", _("Pink")),
    ("#6b7280", _("Gray")),
)

# One text per digit, so that the widest of them is as wide as any color.
_SIZING_DIGITS = "0abcdef"


def normalize_color(value: object, *, alpha: bool = False) -> str | None:
    """``value`` as lowercase ``#rrggbb``, or ``#rrggbbaa`` with ``alpha`` for a color that is not opaque.

    Takes three, four, six or eight hex digits, with or without ``#``; four and eight only with
    ``alpha``. None for anything else.
    """
    match = _HEX.fullmatch(value.strip()) if isinstance(value, str) else None
    if match is None:
        return None
    digits = match[1].lower()
    if len(digits) <= 4:  # noqa: PLR2004 (the short forms #rgb and #rgba)
        digits = "".join(digit * 2 for digit in digits)
    if len(digits) == 8:  # noqa: PLR2004 (#rrggbbaa)
        if not alpha:
            return None
        if digits.endswith("ff"):
            digits = digits[:6]
    return f"#{digits}"


class ColorPicker(_StubMixin, forms.TextInput):
    """A color as hex text, typed or picked from swatches, an area of saturation and brightness, and a hue bar.

    ``alpha`` adds an opacity bar, and a color that is not opaque posts as ``#rrggbbaa``. ``swatches`` lists
    the colors the panel offers first, as hex strings or ``(hex, label)`` pairs; an empty list leaves them out.
    """

    template_name = "formwork/widgets/color_picker.html"
    stub_template_name = "formwork/widgets/color_picker_stub.html"
    input_type = "text"

    class Media:
        js = (_ModuleScript("formwork/widgets/color_picker.js"),)

    def __init__(
        self,
        attrs: dict[str, Any] | None = None,
        *,
        alpha: bool = False,
        swatches: Iterable[str | tuple[str, str | Promise]] | None = None,
    ) -> None:
        self.alpha = alpha
        self.swatches = []
        for swatch in DEFAULT_SWATCHES if swatches is None else swatches:
            value, label = (swatch, swatch) if isinstance(swatch, str) else swatch
            color = normalize_color(value, alpha=alpha)
            if color is None:
                msg = f"Swatch {value!r} is not a hex color."
                raise ValueError(msg)
            self.swatches.append({"value": color, "label": label})
        super().__init__(attrs)

    def get_context(self, name: str, value: object, attrs: dict[str, Any] | None) -> dict[str, Any]:
        context = self.get_stub_context(name, value, attrs)
        widget = context["widget"]
        widget["swatches"] = self.swatches
        # Built here, not in the template: Jinja's gettext would fill the placeholders.
        widget["area_text"] = _("Saturation %(saturation)s, brightness %(brightness)s")
        return context

    def get_stub_context(self, name: str, value: object, attrs: dict[str, Any] | None) -> dict[str, Any]:
        context = super().get_context(name, value, attrs)
        widget = context["widget"]
        widget["alpha"] = self.alpha
        widget["color"] = normalize_color(widget["value"], alpha=self.alpha) or ""
        # The template places the class itself, after its own.
        widget["extra_class"] = widget["attrs"].pop("class", "")
        length = 8 if self.alpha else 6
        widget["sizing_texts"] = [f"#{digit * length}" for digit in _SIZING_DIGITS]
        if placeholder := widget["attrs"].get("placeholder"):
            widget["sizing_texts"].append(str(placeholder))
        return context

    def format_value(self, value: Any) -> str | None:  # noqa: ANN401 (widget data)
        return normalize_color(value, alpha=self.alpha) or super().format_value(value)

    def value_from_datadict(self, data: Any, files: Any, name: str) -> Any:  # noqa: ANN401 (widget data)
        # Text that names no color goes to the field as typed, which reports it.
        value = super().value_from_datadict(data, files, name)
        return normalize_color(value, alpha=self.alpha) or value
