from __future__ import annotations

import pytest
from django import forms
from django.http import QueryDict

from django_formwork.forms import FormworkForm
from django_formwork.widgets import InputMask

from .conftest import render_form, render_widget, submit


class InputMaskForm(FormworkForm):
    """Form fixture for InputMask integration tests."""

    phone = forms.CharField(widget=InputMask(mask="(###) ###-####"), required=True)


# ─── Level 1: Widget object (pure Python) ────────────────────────────────


@pytest.mark.unit
def test_input_mask_instantiation():
    """InputMask stores the mask parameter."""
    widget = InputMask(mask="(###) ###-####")
    assert widget.mask == "(###) ###-####"


@pytest.mark.unit
def test_input_mask_get_context_has_mask():
    """get_context() exposes the mask value on the widget context."""
    widget = InputMask(mask="(###) ###-####")
    ctx = widget.get_context("phone", None, {"id": "id_phone"})
    assert ctx["widget"]["mask"] == "(###) ###-####"


@pytest.mark.unit
def test_input_mask_auto_placeholder():
    """Placeholder is auto-generated from the mask: # -> \u00b7, A -> \u00b7, * -> \u00b7."""
    widget = InputMask(mask="(###) ###-####")
    ctx = widget.get_context("phone", None, {"id": "id_phone"})
    assert ctx["widget"]["attrs"]["placeholder"] == "(\u00b7\u00b7\u00b7) \u00b7\u00b7\u00b7-\u00b7\u00b7\u00b7\u00b7"


@pytest.mark.unit
def test_input_mask_custom_placeholder():
    """An explicit placeholder in attrs overrides the auto-generated one."""
    widget = InputMask(attrs={"placeholder": "Enter phone"}, mask="(###) ###-####")
    ctx = widget.get_context("phone", None, {"id": "id_phone"})
    assert ctx["widget"]["attrs"]["placeholder"] == "Enter phone"


@pytest.mark.unit
def test_input_mask_value_from_datadict():
    """value_from_datadict behaves like standard TextInput."""
    widget = InputMask(mask="(###) ###-####")
    data = QueryDict("phone=1234567890")
    result = widget.value_from_datadict(data, {}, "phone")
    assert result == "1234567890"


# ─── Level 2: Widget rendering (HTML output) ─────────────────────────────


@pytest.mark.unit
def test_input_mask_renders_wrapper():
    """InputMask renders a div wrapper with hidden + display inputs."""
    soup = render_widget(InputMask(mask="(###) ###-####"), attrs={"id": "id_phone"})
    wrapper = soup.find("div", class_="input-mask")
    assert wrapper is not None
    hidden = wrapper.find("input", attrs={"type": "hidden"})
    assert hidden is not None
    display = wrapper.find("input", class_="input-mask-display")
    assert display is not None


@pytest.mark.unit
def test_input_mask_renders_placeholder():
    """Auto-generated placeholder appears on the display input element."""
    soup = render_widget(InputMask(mask="(###) ###-####"), attrs={"id": "id_phone"})
    display = soup.find("input", class_="input-mask-display")
    assert display is not None
    assert display.get("placeholder") == "(\u00b7\u00b7\u00b7) \u00b7\u00b7\u00b7-\u00b7\u00b7\u00b7\u00b7"


@pytest.mark.unit
def test_input_mask_alpine_x_data():
    """The wrapper div binds to the formworkInputMask Alpine.data component."""
    soup = render_widget(InputMask(mask="(###) ###-####"), attrs={"id": "id_phone"})
    wrapper = soup.find("div", attrs={"x-data": "formworkInputMask"})
    assert wrapper is not None
    assert wrapper["data-mask"] == "(###) ###-####"


# ─── Level 3: Form integration ───────────────────────────────────────────


@pytest.mark.integration
def test_input_mask_renders_via_form(renderer):
    """Field renders an input named after the form field."""
    form = InputMaskForm()
    soup = render_form(form, renderer=renderer)
    inp = soup.find("input", attrs={"name": "phone"})
    assert inp is not None


@pytest.mark.integration
def test_input_mask_form_wraps_in_fieldset(renderer):
    """Field template wraps InputMask in a fieldset with a stable id."""
    form = InputMaskForm()
    soup = render_form(form, renderer=renderer)
    fieldset = soup.find("fieldset", id="id_phone_field")
    assert fieldset is not None


@pytest.mark.integration
def test_input_mask_error_state(renderer):
    """Bound form with errors adds aria-invalid='true' to the display input."""
    form = InputMaskForm(data={})
    form.is_valid()
    soup = render_form(form, renderer=renderer)
    # The hidden input has name="phone"; the display input has aria-invalid.
    display = soup.find("input", class_="input-mask-display")
    assert display is not None
    assert display.get("aria-invalid") == "true"


@pytest.mark.integration
def test_input_mask_form_prefix(renderer):
    """Form prefix propagates to the hidden input name and the display input id."""
    form = InputMaskForm(prefix="contact")
    soup = render_form(form, renderer=renderer)
    hidden = soup.find("input", attrs={"name": "contact-phone"})
    assert hidden is not None
    assert not hidden.has_attr("id")
    display = soup.find("input", class_="input-mask-display")
    assert display["id"] == "id_contact-phone"


@pytest.mark.integration
def test_input_mask_label_targets_display_input(renderer):
    """The field label's for attribute points at the visible display input."""
    form = InputMaskForm()
    soup = render_form(form, renderer=renderer)
    label = soup.find("label", class_="fieldset-legend")
    display = soup.find("input", class_="input-mask-display")
    assert label["for"] == display["id"]


@pytest.mark.unit
def test_input_mask_keeps_the_caller_class_on_its_visible_box():
    """The caller's class reaches the box the user types in, next to the component class."""
    soup = render_widget(InputMask(attrs={"class": "input-sm w-40"}, mask="###"), name="zip")
    box = soup.select_one(".input-mask-display")
    assert box["class"] == ["input-mask-display", "formwork-input", "input-sm", "w-40"]


# ─── Level 5: E2e basic interaction ──────────────────────────────────────


@pytest.mark.e2e
def test_input_mask_formats_typed_input(new_widgets_page):
    """Smoke: typing digits into the masked phone input applies the pattern."""
    from playwright.sync_api import expect

    display = new_widgets_page.locator("#id_phone_masked_mask input.input-mask-display")
    display.click()
    new_widgets_page.keyboard.type("5551234567")
    expect(display).to_have_value("(555) 123-4567")
    hidden = new_widgets_page.locator("input[name='phone_masked']")
    expect(hidden).to_have_value("(555) 123-4567")


@pytest.mark.e2e
def test_input_mask_initial_value_keeps_literal_digits(new_widgets_page):
    """A mask's own literal digits are not read back as typed digits."""
    from playwright.sync_api import expect

    display = new_widgets_page.locator("#id_phone_intl")
    expect(display).to_have_value("+1 (555) 123-4567")
    expect(new_widgets_page.locator("input[name='phone_intl']")).to_have_value("+1 (555) 123-4567")


@pytest.mark.e2e
def test_input_mask_backspace_steps_over_literals(new_widgets_page):
    """Backspace after a literal removes the digit before it."""
    from playwright.sync_api import expect

    display = new_widgets_page.locator("#id_phone_masked")
    display.click()
    new_widgets_page.keyboard.type("5551")
    expect(display).to_have_value("(555) 1\u00b7\u00b7-\u00b7\u00b7\u00b7\u00b7")
    new_widgets_page.keyboard.press("Backspace")
    new_widgets_page.keyboard.press("Backspace")
    expect(display).to_have_value("(55\u00b7) \u00b7\u00b7\u00b7-\u00b7\u00b7\u00b7\u00b7")
    expect(new_widgets_page.locator("input[name='phone_masked']")).to_have_value("(55")


@pytest.mark.e2e
def test_input_mask_typing_into_the_middle_shifts_the_rest(new_widgets_page):
    """A digit typed between two others lands there, not at the end."""
    from playwright.sync_api import expect

    display = new_widgets_page.locator("#id_phone_masked")
    display.click()
    new_widgets_page.keyboard.type("5512")
    display.evaluate("el => el.setSelectionRange(3, 3)")
    new_widgets_page.keyboard.type("9")
    expect(new_widgets_page.locator("input[name='phone_masked']")).to_have_value("(559) 12")


class StoredForm(FormworkForm):
    """Values written before the field had its mask."""

    title = forms.CharField(required=False)
    phone = forms.CharField(widget=InputMask(mask="(###) ###-####"), initial="+49 30 1234567 ext 5")
    bare = forms.CharField(widget=InputMask(mask="(###) ###-####"), initial="5551234567")
    zip = forms.CharField(widget=InputMask(mask="#####"), initial="12345-6789")


def _posted(page, name):
    return page.locator(f"input[type=hidden][name={name}]")


@pytest.mark.e2e
def test_input_mask_keeps_a_stored_value_that_does_not_fit(morph_page):
    from playwright.sync_api import expect

    morph_page.open(StoredForm)
    page = morph_page.page
    for name, shown in (("phone", StoredForm.base_fields["phone"].initial), ("bare", "(555) 123-4567")):
        expect(page.locator(f"#id_{name}")).to_have_value(shown)
        expect(_posted(page, name)).to_have_value(StoredForm.base_fields[name].initial)
    text_color = "el => getComputedStyle(el).color"
    title_color = page.locator("#id_title").evaluate(text_color)
    assert page.locator("#id_phone").evaluate(text_color) == title_color
    assert page.locator("#id_bare").evaluate(text_color) != title_color

    morph_page.morph()
    expect(page.locator("#id_phone")).to_have_value("+49 30 1234567 ext 5")
    expect(_posted(page, "phone")).to_have_value("+49 30 1234567 ext 5")
    expect(_posted(page, "bare")).to_have_value("5551234567")

    page.locator("#id_phone").fill("")
    morph_page.morph({"phone": "n/a"})
    page.locator("#id_title").focus()
    morph_page.morph({"phone": "n/a"})
    expect(page.locator("#id_phone")).to_have_value("n/a")
    expect(_posted(page, "phone")).to_have_value("n/a")


@pytest.mark.e2e
def test_input_mask_masks_a_stored_value_once_it_fits(morph_page):
    from playwright.sync_api import expect

    morph_page.open(StoredForm)
    page = morph_page.page
    page.locator("#id_zip").focus()
    page.keyboard.press("End")
    page.keyboard.press("Backspace")
    expect(_posted(page, "zip")).to_have_value("12345-678")
    for _ in range(4):
        page.keyboard.press("Backspace")
    expect(page.locator("#id_zip")).to_have_value("12345")
    page.keyboard.type("6")
    page.keyboard.press("Backspace")
    expect(page.locator("#id_zip")).to_have_value("1234\u00b7")
    expect(_posted(page, "zip")).to_have_value("1234")


@pytest.mark.e2e
def test_input_mask_shows_stored_markup_as_text(morph_page):
    from playwright.sync_api import expect

    class Form(FormworkForm):
        code = forms.CharField(widget=InputMask(mask="*" * 40), initial="<img src=x onerror=boom()>")

    morph_page.open(Form)
    expect(morph_page.page.locator("#id_code_mask .input-mask-overlay")).to_contain_text("<img src=x onerror=boom()>")
    morph_page.morph()
    expect(morph_page.page.locator("#id_code_mask img")).to_have_count(0)


@pytest.mark.e2e
@pytest.mark.parametrize("text", ["+1 (555) 123-4567", "+1 555 123 4567", "5551234567"])
def test_input_mask_paste_skips_the_literals_of_the_mask(new_widgets_page, text):
    from playwright.sync_api import expect

    display = new_widgets_page.locator("#id_phone_intl")
    display.focus()
    new_widgets_page.keyboard.press("Control+a")
    new_widgets_page.keyboard.press("Backspace")
    display.evaluate(
        """(el, text) => {
            const dataTransfer = new DataTransfer();
            dataTransfer.setData("text/plain", text);
            el.dispatchEvent(new InputEvent("beforeinput", { inputType: "insertFromPaste", dataTransfer, cancelable: true }));
        }""",
        text,
    )
    expect(_posted(new_widgets_page, "phone_intl")).to_have_value("+1 (555) 123-4567")


@pytest.mark.e2e
def test_input_mask_reads_a_composition_once(new_widgets_page):
    from playwright.sync_api import expect

    new_widgets_page.locator("#id_phone_masked").click()
    cdp = new_widgets_page.context.new_cdp_session(new_widgets_page)
    for text in ("5", "55", "555"):
        cdp.send("Input.imeSetComposition", {"text": text, "selectionStart": len(text), "selectionEnd": len(text)})
    expect(_posted(new_widgets_page, "phone_masked")).to_have_value("(555")
    cdp.send("Input.insertText", {"text": "555"})
    new_widgets_page.keyboard.type("1")
    expect(_posted(new_widgets_page, "phone_masked")).to_have_value("(555) 1")
    expect(new_widgets_page.locator("#id_phone_masked")).to_have_value("(555) 1\u00b7\u00b7-\u00b7\u00b7\u00b7\u00b7")


# ─── Level 6: E2e error flow ─────────────────────────────────────────────
#
# Needs a page with a required InputMask; both masked fields on /new-widgets/
# are optional.


# ─── Level 7: E2e morph resilience ───────────────────────────────────────


@pytest.mark.e2e
def test_input_mask_morph_keeps_display(new_widgets_page):
    """The masked text stays visible after the form re-renders."""
    from playwright.sync_api import expect

    display = new_widgets_page.locator("#id_phone_masked")
    display.click()
    new_widgets_page.keyboard.type("5551234567")
    submit(new_widgets_page)
    expect(display).to_have_value("(555) 123-4567")
    expect(new_widgets_page.locator("#id_phone_masked_mask .input-mask-overlay")).to_have_text("(555) 123-4567")


@pytest.mark.e2e
def test_input_mask_server_reset_clears_display(new_widgets_page):
    """A server-side reset (Delete) empties the masked display too."""
    from playwright.sync_api import expect

    display = new_widgets_page.locator("#id_phone_masked")
    display.click()
    new_widgets_page.keyboard.type("5551234567")
    submit(new_widgets_page)
    new_widgets_page.get_by_role("button", name="Delete").click()
    expect(new_widgets_page.locator("input[name='phone_masked']")).to_have_value("")
    expect(display).to_have_value("(\u00b7\u00b7\u00b7) \u00b7\u00b7\u00b7-\u00b7\u00b7\u00b7\u00b7")


# ─── Level 8: Screenshot (visual regression) ─────────────────────────────
#
# No InputMask screenshot baselines yet.
