"""Read-only values: a display value as text, a disabled field in its grey box."""

import pytest
from django import forms
from playwright.sync_api import expect

from django_formwork import DisplayField
from django_formwork.forms import FormworkForm
from django_formwork.widgets import Select

TRANSPARENT = "rgba(0, 0, 0, 0)"
TEXT_LEFT = """(el) => {
    const range = document.createRange();
    range.selectNodeContents(el);
    return range.getBoundingClientRect().left;
}"""
INPUT_TEXT_LEFT = """(el) => {
    const style = getComputedStyle(el);
    return el.getBoundingClientRect().left + parseFloat(style.borderLeftWidth) + parseFloat(style.paddingLeft);
}"""


class AccountForm(FormworkForm):
    name = forms.CharField(initial="Granite Systems")
    legal = forms.CharField(label="Legal name", initial="Granite Systems GmbH", disabled=True)
    color = forms.ChoiceField(choices=[("r", "Red"), ("g", "Green")], initial="g", widget=Select, disabled=True)
    number = DisplayField(label="Customer number", initial="C-10482")


class CompactAccountForm(AccountForm):
    template_name = AccountForm.template_name_compact


def test_a_display_value_shows_as_text_under_its_label_and_a_disabled_field_keeps_its_box(morph_page):
    morph_page.open(AccountForm)
    value = morph_page.page.locator("#id_number")
    label = morph_page.page.locator("#id_number_label")

    expect(value).to_have_css("background-color", TRANSPARENT)
    assert value.locator("span").first.evaluate(TEXT_LEFT) == pytest.approx(label.evaluate(TEXT_LEFT), abs=0.5)
    expect(morph_page.page.locator("#id_legal")).not_to_have_css("background-color", TRANSPARENT)
    expect(morph_page.page.locator("summary#id_color")).not_to_have_css("background-color", TRANSPARENT)


def test_a_display_value_of_a_compact_form_lines_up_with_the_text_of_the_fields(morph_page):
    morph_page.open(CompactAccountForm)
    value = morph_page.page.locator("#id_number")
    morph_page.page.locator('.formwork-compact-row[data-field="number"]').hover()

    expect(value).to_have_css("background-color", TRANSPARENT)
    text_left = morph_page.page.locator("#id_name").evaluate(INPUT_TEXT_LEFT)
    assert value.locator("span").first.evaluate(TEXT_LEFT) == pytest.approx(text_left, abs=0.5)


@pytest.mark.parametrize("name, control", [("legal", "#id_legal"), ("color", "summary#id_color")])
def test_a_disabled_field_of_a_compact_form_shows_its_grey_box_under_the_pointer(morph_page, name, control):
    morph_page.open(CompactAccountForm)
    field = morph_page.page.locator(control)
    color = morph_page.page.locator("#id_name").evaluate("(el) => getComputedStyle(el).color")
    box = field.bounding_box()

    expect(field).to_have_css("background-color", TRANSPARENT)
    expect(field).to_have_css("color", color)

    morph_page.page.locator(f'.formwork-compact-row[data-field="{name}"]').hover()

    expect(field).not_to_have_css("background-color", TRANSPARENT)
    expect(field).not_to_have_css("color", color)
    assert field.bounding_box() == box
