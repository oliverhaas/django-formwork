"""Cross-cutting field states (disabled, readonly, color input) that apply to all widget types."""

from __future__ import annotations

import datetime as dt

import pytest
from admin_app.models import Category, Item
from django import forms

from django_formwork.fields import DateRange, DateRangeField
from django_formwork.forms import FormworkForm, FormworkModelForm
from django_formwork.formsets import formwork_modelformset_factory
from django_formwork.widgets import DateRangePicker, DateTimePicker, InputMask, Range, TimePicker

from .conftest import render_form, render_widget, submit


class DisabledFieldForm(FormworkForm):
    """Form fixture with a disabled text input."""

    name = forms.CharField(
        widget=forms.TextInput(attrs={"disabled": True}),
        required=False,
        initial="Cannot edit this",
    )


class ReadonlyFieldForm(FormworkForm):
    """Form fixture with a readonly text input."""

    name = forms.CharField(
        widget=forms.TextInput(attrs={"readonly": True}),
        required=False,
        initial="Read-only value",
    )


class ColorInputForm(FormworkForm):
    """Form fixture with a color input."""

    color = forms.CharField(
        widget=forms.TextInput(attrs={"type": "color"}),
        required=False,
    )


# ─── Level 1: Widget rendering (disabled / readonly) ────────────────────


@pytest.mark.unit
def test_disabled_field_renders_disabled_attr():
    """TextInput with disabled=True renders a disabled input."""
    widget = forms.TextInput(attrs={"disabled": True})
    soup = render_widget(widget, name="field", value="test")
    inp = soup.find("input")
    assert inp.has_attr("disabled")


@pytest.mark.unit
def test_disabled_field_renders_value():
    """Disabled input still renders its value."""
    widget = forms.TextInput(attrs={"disabled": True})
    soup = render_widget(widget, name="field", value="Cannot edit this")
    inp = soup.find("input")
    assert inp["value"] == "Cannot edit this"


@pytest.mark.unit
def test_readonly_field_renders_readonly_attr():
    """TextInput with readonly=True renders a readonly input."""
    widget = forms.TextInput(attrs={"readonly": True})
    soup = render_widget(widget, name="field", value="test")
    inp = soup.find("input")
    assert inp.has_attr("readonly")


@pytest.mark.unit
def test_readonly_field_renders_value():
    """Readonly input renders its value."""
    widget = forms.TextInput(attrs={"readonly": True})
    soup = render_widget(widget, name="field", value="Read-only value")
    inp = soup.find("input")
    assert inp["value"] == "Read-only value"


@pytest.mark.unit
def test_color_input_renders_type():
    """TextInput with type='color' renders an input[type=color]."""
    widget = forms.TextInput(attrs={"type": "color"})
    soup = render_widget(widget, name="color")
    inp = soup.find("input")
    assert inp["type"] == "color"


# ─── Level 2: Form integration ─────────────────────────────────────────


@pytest.mark.integration
def test_disabled_field_renders_via_form(renderer):
    """Disabled form field renders its input with the disabled attribute."""
    form = DisabledFieldForm()
    soup = render_form(form, renderer=renderer)
    inp = soup.find("input", attrs={"name": "name"})
    assert inp is not None
    assert inp.has_attr("disabled")


@pytest.mark.integration
def test_disabled_field_wraps_in_fieldset(renderer):
    """Disabled field is wrapped in a fieldset with id."""
    form = DisabledFieldForm()
    soup = render_form(form, renderer=renderer)
    fieldset = soup.find("fieldset", id="id_name_field")
    assert fieldset is not None


@pytest.mark.integration
def test_readonly_field_renders_via_form(renderer):
    """Readonly form field renders its input with the readonly attribute."""
    form = ReadonlyFieldForm()
    soup = render_form(form, renderer=renderer)
    inp = soup.find("input", attrs={"name": "name"})
    assert inp is not None
    assert inp.has_attr("readonly")


@pytest.mark.integration
def test_color_input_renders_via_form(renderer):
    """Color field renders as an input with type='color'."""
    form = ColorInputForm()
    soup = render_form(form, renderer=renderer)
    inp = soup.find("input", attrs={"name": "color"})
    assert inp is not None
    assert inp["type"] == "color"


@pytest.mark.integration
def test_color_input_wraps_in_fieldset(renderer):
    """Color input is wrapped in a fieldset with id."""
    form = ColorInputForm()
    soup = render_form(form, renderer=renderer)
    fieldset = soup.find("fieldset", id="id_color_field")
    assert fieldset is not None


# ─── Level 3: E2e interaction ───────────────────────────────────────────


@pytest.mark.e2e
def test_disabled_field_renders_on_page(builtin_page):
    """Disabled input is present and disabled on the /builtin/ page."""
    from playwright.sync_api import expect

    inp = builtin_page.locator('input[name="disabled_text"]')
    expect(inp).to_have_count(1)
    expect(inp).to_be_disabled()


@pytest.mark.e2e
def test_disabled_field_has_initial_value(builtin_page):
    """Disabled input shows its initial value."""
    from playwright.sync_api import expect

    inp = builtin_page.locator('input[name="disabled_text"]')
    expect(inp).to_have_value("Cannot edit this")


@pytest.mark.e2e
def test_disabled_field_wrapped_in_fieldset(builtin_page):
    """Disabled field is wrapped in a fieldset."""
    from playwright.sync_api import expect

    fieldset = builtin_page.locator("#id_disabled_text_field")
    expect(fieldset).to_be_visible()


@pytest.mark.e2e
def test_readonly_field_renders_on_page(builtin_page):
    """Readonly input is present with readonly attribute on the /builtin/ page."""
    inp = builtin_page.locator('input[name="readonly_text"]')
    assert inp.count() == 1
    assert inp.get_attribute("readonly") is not None


@pytest.mark.e2e
def test_readonly_field_has_initial_value(builtin_page):
    """Readonly input shows its initial value."""
    from playwright.sync_api import expect

    inp = builtin_page.locator('input[name="readonly_text"]')
    expect(inp).to_have_value("Read-only value")


@pytest.mark.e2e
def test_readonly_field_morph_preserves_value(builtin_page):
    """Readonly field value survives an htmx form morph."""
    from playwright.sync_api import expect

    inp = builtin_page.locator('input[name="readonly_text"]')
    submit(builtin_page)
    expect(inp).to_have_value("Read-only value")


@pytest.mark.e2e
def test_color_input_renders_on_page(builtin_page):
    """Color input is visible on the /builtin/ page."""
    from playwright.sync_api import expect

    inp = builtin_page.locator('input[name="color"]')
    expect(inp).to_be_visible()
    assert inp.get_attribute("type") == "color"


@pytest.mark.e2e
def test_color_input_morph_preserves_value(builtin_page):
    """Color input value survives an htmx form morph."""
    from playwright.sync_api import expect

    builtin_page.evaluate("""
        const inp = document.querySelector('input[name="color"]');
        const setter = Object.getOwnPropertyDescriptor(
            window.HTMLInputElement.prototype, 'value'
        ).set;
        setter.call(inp, '#ff5500');
        inp.dispatchEvent(new Event('input', {bubbles: true}));
    """)
    submit(builtin_page)
    expect(builtin_page.locator('input[name="color"]')).to_have_value("#ff5500")


# ─── Level 4: Screenshot (visual regression) ────────────────────────────


@pytest.mark.screenshot
def test_disabled_field_screenshot(builtin_page, assert_screenshot):
    """Visual snapshot: disabled text input."""
    wrapper = builtin_page.locator("#id_disabled_text_field")
    assert_screenshot(wrapper, "disabled-field.png")


@pytest.mark.screenshot
def test_readonly_field_screenshot(builtin_page, assert_screenshot):
    """Visual snapshot: readonly text input."""
    wrapper = builtin_page.locator("#id_readonly_text_field")
    assert_screenshot(wrapper, "readonly-field.png")


# ─── Widgets whose text does not spell their value ──────────────────────


class LossyRowForm(FormworkModelForm):
    phone = forms.CharField(widget=InputMask(mask="(###) ###-####"), initial="+49 30 1234567")
    level = forms.IntegerField(widget=Range(attrs={"min": 0, "max": 100}), required=False)
    starts = forms.DateTimeField(widget=DateTimePicker(format="d.m.Y"), initial="2026-11-28T14:30")
    opens = forms.TimeField(widget=TimePicker(format="H:i"), initial=dt.time(14, 30, 45))
    period = DateRangeField(
        widget=DateRangePicker(format="d.m.y"),
        initial=DateRange(dt.date(1961, 6, 1), dt.date(1961, 7, 1)),
    )

    class Meta:
        model = Item
        fields = ["name"]


def _lossy_rows():
    formset = formwork_modelformset_factory(Item, form=LossyRowForm, extra=0)
    return formset(queryset=Item.objects.order_by("pk"))


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    ("field", "keys", "posted"),
    [
        ("phone", ["Control+a", "Backspace", *"5551234567"], {"phone": "(555) 123-4567"}),
        ("level", ["ArrowRight"], {"level": "51"}),
        ("starts", ["Control+a", *"01.12.2026"], {"starts": "2026-12-01T14:30"}),
        ("opens", ["Control+a", *"15:00"], {"opens": "15:00"}),
        ("period", ["Control+a", *"01.06.26"], {"period_0": "2026-06-01", "period_1": "1961-07-01"}),
    ],
)
def test_only_a_changed_widget_counts_as_changed_in_a_row(rows_page, settings, field, keys, posted):
    """Focus alone changes nothing, and a change to one cell leaves the values of the others."""
    from playwright.sync_api import expect

    settings.TIME_ZONE = "UTC"
    category = Category.objects.create(name="Kitchen", slug="kitchen")
    Item.objects.create(name="Kettle", category=category)
    rows_page.open(_lossy_rows, form=True)
    page = rows_page.page
    names = ["phone", "level", "starts", "opens", "period"]
    changed = page.locator(".formwork-dirty")

    def row_data():
        return page.evaluate(
            """(names) => Object.fromEntries([...new FormData(document.querySelector("form[data-formwork-dirty]"))]
                .map(([name, value]) => [name.replace("form-0-", ""), value])
                .filter(([name]) => names.some((field) => name.startsWith(field))))""",
            names,
        )

    for name in names:
        page.locator(f"#id_form-0-{name}").focus()
    page.locator("#id_form-0-name").focus()
    expect(changed).to_have_count(0)
    assert row_data() == {}

    page.locator(f"#id_form-0-{field}").focus()
    for key in keys:
        page.keyboard.press(key)
    page.locator("#id_form-0-name").focus()
    expect(changed).to_have_count(1)
    stored = {"phone": "+49 30 1234567", "level": "", "starts": "2026-11-28T14:30", "opens": "14:30:45"}
    assert row_data() == stored | {"period_0": "1961-06-01", "period_1": "1961-07-01"} | posted
