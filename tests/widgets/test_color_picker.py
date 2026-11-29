from __future__ import annotations

import re

import pytest
from bs4 import BeautifulSoup
from django import forms

from django_formwork import ColorField
from django_formwork.forms import FormworkForm
from django_formwork.widgets import ColorPicker

from .conftest import render_widget, submit


class PaintForm(FormworkForm):
    """A ColorField next to a field that can fail on its own."""

    color = ColorField()
    note = forms.CharField()


@pytest.mark.unit
@pytest.mark.parametrize(
    ("alpha", "value", "cleaned"),
    [
        (False, "#3B82F6", "#3b82f6"),
        (False, "3b82f6", "#3b82f6"),
        (False, "#abc", "#aabbcc"),
        (False, "", ""),
        (True, "#3b82f680", "#3b82f680"),
        (True, "#3b82f6ff", "#3b82f6"),
        (True, "#abcd", "#aabbccdd"),
    ],
)
def test_color_field_cleans_a_hex_color_to_lowercase(alpha, value, cleaned):
    assert ColorField(alpha=alpha, required=False).clean(value) == cleaned


@pytest.mark.unit
@pytest.mark.parametrize("value", ["blue", "#12345", "#3b82f680"])
def test_color_field_rejects_text_that_names_no_opaque_color(value):
    """Without ``alpha``, eight digits are no color either."""
    with pytest.raises(forms.ValidationError, match="hex code"):
        ColorField().clean(value)


@pytest.mark.unit
def test_color_field_reads_a_stored_color_in_capitals_as_unchanged():
    assert not ColorField().has_changed("#3B82F6", "#3b82f6")


@pytest.mark.unit
@pytest.mark.parametrize(("field", "bars"), [(ColorField(), ["Hue"]), (ColorField(alpha=True), ["Hue", "Opacity"])])
def test_color_picker_adds_the_opacity_bar_for_a_field_with_alpha(field, bars):
    soup = render_widget(field.widget)
    assert [bar["aria-label"] for bar in soup.select("input[type=range]")] == bars


@pytest.mark.unit
def test_color_picker_offers_its_own_swatches_with_their_labels():
    soup = render_widget(ColorPicker(swatches=["#000", ("#FFFFFF", "Paper")]))
    swatches = [(swatch["data-value"], swatch["aria-label"]) for swatch in soup.select("button[data-value]")]
    assert swatches == [("#000000", "#000"), ("#ffffff", "Paper")]


@pytest.mark.unit
@pytest.mark.parametrize("swatch", ["blue", ("#00000080", "Shadow")])
def test_color_picker_rejects_a_swatch_that_names_no_color(swatch):
    with pytest.raises(ValueError, match="Swatch"):
        ColorPicker(swatches=[swatch])


@pytest.mark.integration
@pytest.mark.parametrize(("data", "text"), [("ABC", "#aabbcc"), ("nope", "nope")])
def test_color_picker_shows_a_submitted_value_after_an_error(data, text):
    """A form with errors shows a posted color as the field cleans it, and text that names none as typed."""
    form = PaintForm(data={"color": data, "note": ""})
    assert not form.is_valid()
    assert BeautifulSoup(str(form["color"]), "html.parser").select_one("input[name=color]")["value"] == text


@pytest.mark.e2e
def test_color_picker_picks_a_swatch(new_widgets_page):
    """A swatch sets the input and shows as pressed, and the server shows the color back."""
    from playwright.sync_api import expect

    page = new_widgets_page
    inp = page.locator("#id_color")
    panel = page.locator("#id_color_palette")
    page.locator("#id_color_colorpicker .date-picker-toggle").click()
    panel.get_by_role("button", name="Teal").click()
    expect(inp).to_have_value("#14b8a6")
    expect(panel.get_by_role("button", name="Teal")).to_have_attribute("aria-pressed", "true")
    submit(page)
    expect(inp).to_have_attribute("value", "#14b8a6")
    expect(page.locator("#id_color_colorpicker .date-picker-label rect")).to_have_attribute("fill", "#14b8a6")


@pytest.mark.e2e
def test_color_picker_moves_between_the_swatches_by_keyboard(new_widgets_page):
    """Down goes from the input to the first swatch, Right to the next, and Enter picks it."""
    from playwright.sync_api import expect

    inp = new_widgets_page.locator("#id_color")
    inp.focus()
    inp.press("ArrowDown")
    panel = new_widgets_page.locator("#id_color_palette")
    expect(panel.get_by_role("button", name="Red")).to_be_focused()
    new_widgets_page.keyboard.press("ArrowRight")
    new_widgets_page.keyboard.press("Enter")
    expect(inp).to_have_value("#f97316")


@pytest.mark.e2e
@pytest.mark.parametrize(("typed", "text"), [("ABC", "#aabbcc"), ("#FF000080", "#FF000080")])
def test_color_picker_writes_a_typed_color_as_the_server_does(new_widgets_page, typed, text):
    """Typed text that names a color reads back in lowercase after the input loses focus; other text stays."""
    from playwright.sync_api import expect

    inp = new_widgets_page.locator("#id_color")
    inp.fill(typed)
    inp.press("Tab")
    expect(inp).to_have_value(text)


@pytest.mark.e2e
def test_color_picker_area_sets_saturation_and_brightness(new_widgets_page):
    """Arrow keys step through the area, and a drag past its corner stops at black."""
    from playwright.sync_api import expect

    page = new_widgets_page
    inp = page.locator("#id_color")
    inp.fill("#ff0000")
    area = page.locator("#id_color_palette").get_by_role("slider", name="Saturation and brightness")
    for _ in range(5):
        area.press("Shift+ArrowLeft")
    expect(inp).to_have_value("#ff8080")
    expect(area).to_have_attribute("aria-valuetext", "Saturation 50%, brightness 100%")
    box = area.bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    page.mouse.move(box["x"] - 40, box["y"] + box["height"] + 40, steps=4)
    page.mouse.up()
    expect(inp).to_have_value("#000000")


@pytest.mark.e2e
def test_color_picker_hue_bar_turns_the_color_and_marks_the_field_changed(new_widgets_page):
    """The bar posts nothing itself: the field counts as changed through the color it writes."""
    from playwright.sync_api import expect

    page = new_widgets_page
    page.evaluate("""() => {
        document.querySelector('form[hx-post]').setAttribute('data-formwork-dirty', '');
        document.dispatchEvent(new Event('htmx:after:swap'));
    }""")
    inp = page.locator("#id_tint")
    inp.click()
    page.locator("#id_tint_palette").get_by_role("slider", name="Hue").fill("0")
    expect(inp).to_have_value("#f63b3b80")
    expect(page.locator("#id_tint_field")).to_have_class(re.compile(r"\bformwork-dirty\b"))


@pytest.mark.e2e
@pytest.mark.parametrize(("percent", "posted"), [("25", "#3b82f640"), ("100", "#3b82f6")])
def test_color_picker_opacity_bar_posts_the_alpha_digits_of_a_color_not_opaque(new_widgets_page, percent, posted):
    from playwright.sync_api import expect

    page = new_widgets_page
    page.locator("#id_tint").click()
    page.locator("#id_tint_palette").get_by_role("slider", name="Opacity").fill(percent)
    expect(page.locator("#id_tint")).to_have_value(posted)


def _reload_with(page, script):
    page.add_init_script(script)
    page.reload()
    page.wait_for_function("window.Alpine !== undefined && window.htmx !== undefined")


@pytest.mark.e2e
def test_color_picker_eyedropper_picks_a_color_from_the_screen(new_widgets_page):
    from playwright.sync_api import expect

    page = new_widgets_page
    _reload_with(page, "window.EyeDropper = class { open() { return Promise.resolve({sRGBHex: '#123456'}); } };")
    page.locator("#id_tint").click()
    page.locator("#id_tint_palette").get_by_role("button", name="Pick a color from the screen").click()
    expect(page.locator("#id_tint")).to_have_value("#123456")


@pytest.mark.e2e
def test_color_picker_hides_the_eyedropper_where_the_browser_has_none(new_widgets_page):
    from playwright.sync_api import expect

    page = new_widgets_page
    _reload_with(page, "delete window.EyeDropper;")
    page.locator("#id_tint").click()
    panel = page.locator("#id_tint_palette")
    expect(panel.get_by_role("slider", name="Hue")).to_be_visible()
    expect(panel.get_by_role("button", name="Pick a color from the screen")).to_be_hidden()
