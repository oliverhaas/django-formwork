"""Browser tests for the rows of ``formset.as_rows``, with full widgets or with stubs."""

import datetime as dt
import re
from urllib.parse import quote

import pytest
from admin_app.models import Category, Item, Tag
from django import forms
from django.http import QueryDict
from django.utils.datastructures import MultiValueDict
from django.utils.html import format_html
from django.views import View
from e2e.models import AutoSaveFormData, DirtyTrackedData, Region
from playwright.sync_api import expect

from django_formwork import (
    DateRange,
    DateRangeField,
    DisplayField,
    FormworkCellMixin,
    FormworkModelForm,
    FormworkRowSaveMixin,
    formwork_modelformset_factory,
)
from django_formwork.forms import UNCHANGED_INPUT_NAME
from django_formwork.widgets import (
    CheckboxSelectMultiple,
    ChoiceLabel,
    ClearableFileInput,
    ComboBox,
    ComboBoxMultiple,
    DatePicker,
    FileDropzoneInput,
    ImageDropzoneInput,
    Select,
    SelectMultiple,
)

pytestmark = pytest.mark.django_db(transaction=True)

_NAMES = [ChoiceLabel("Lamp", icon="\U0001f4a1"), "Kettle", "Toaster"]


class RowForm(FormworkModelForm):
    period = DateRangeField(required=False)

    class Meta:
        model = Item
        fields = ["name", "category", "tags", "released", "notes"]
        widgets = {
            "name": ComboBox(suggestions=_NAMES),
            "category": Select(),
            "tags": SelectMultiple(),
            "released": DatePicker(),
            "notes": ComboBoxMultiple(suggestions=_NAMES),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        released = self.instance.released
        self.initial["period"] = DateRange(released, released and released + dt.timedelta(days=6))


RowFormSet = formwork_modelformset_factory(Item, form=RowForm, extra=0)


class RowCell(FormworkCellMixin):
    formset_class = RowFormSet
    queryset = Item.objects.all()


def rows():
    return RowFormSet(queryset=Item.objects.order_by("pk").prefetch_related("tags"))


@pytest.fixture
def items():
    kitchen = Category.objects.create(name="Kitchen", slug="kitchen")
    Category.objects.create(name="Garden", slug="garden")
    tags = [Tag.objects.create(name=name) for name in ("eco", "new", "sale", "used")]
    for name, count, released, notes in [
        ("Kettle", 0, None, ""),
        ("Lamp", 2, dt.date(2026, 3, 4), "Lamp, Kettle"),
        ("Toaster", 4, None, "Toaster"),
    ]:
        Item.objects.create(name=name, category=kitchen, released=released, notes=notes).tags.set(tags[:count])


def test_the_stubs_of_a_table_look_like_its_full_widgets_before_and_after_they_load(rows_page, items):
    rows_page.open(rows)
    full = rows_page.screenshot()
    rows_page.open(rows, RowCell)
    stubs = rows_page.page.locator("[data-formwork-stub]")
    expect(stubs).to_have_count(18)
    with_stubs = rows_page.screenshot()
    for count in range(stubs.count(), 0, -1):
        stubs.first.hover()
        expect(stubs).to_have_count(count - 1)
    rows_page.page.locator(".overflow-x-auto").evaluate("table => table.scrollTo(0, 0)")
    loaded = rows_page.screenshot()

    rows_page.assert_same_screens(full, with_stubs, "full", "stubs")
    rows_page.assert_same_screens(full, loaded, "full", "loaded")
    assert rows_page.errors == []


def test_a_select_multiple_stub_opens_as_the_full_select_on_the_first_press(rows_page, items):
    rows_page.open(rows, RowCell)
    lamp = rows_page.page.locator("tbody", has=rows_page.page.locator("[name$=-name][value=Lamp]"))
    tags = lamp.locator("details:has([name$=-tags])")

    tags.locator("summary").click()
    tags.get_by_role("option", name="used").click()

    expect(tags).to_have_attribute("x-data", "formworkSelectMultiple")
    expect(tags.locator("input[type=checkbox][name$=-tags]:checked")).to_have_count(3)
    assert rows_page.errors == []


def test_dates_typed_into_both_parts_of_a_range_stub_carry_over_to_the_full_picker(rows_page, items):
    rows_page.open(rows, RowCell)
    held = []
    rows_page.page.route("**/rows/cell/**", lambda route: held.append(route))  # noqa: PLW0108 (Playwright reads the handler's signature, which a builtin lacks)
    kettle = rows_page.page.locator("tbody", has=rows_page.page.locator("[name$=-name][value=Kettle]"))

    kettle.get_by_label("Start date").press_sequentially("2026-02-03")
    kettle.get_by_label("End date").press_sequentially("2026-02-09")
    held[0].fallback()
    expect(kettle.locator("[x-data=formworkDateRangePicker]")).to_be_attached()
    kettle.get_by_label("End date").blur()

    expect(kettle.locator("[name$=-period_0]")).to_have_value("2026-02-03")
    expect(kettle.locator("[name$=-period_1]")).to_have_value("2026-02-09")
    assert rows_page.errors == []


def test_a_press_on_the_icon_of_a_range_stub_opens_the_calendar_of_the_full_picker(rows_page, items):
    rows_page.open(rows, RowCell)
    kettle = rows_page.page.locator("tbody", has=rows_page.page.locator("[name$=-name][value=Kettle]"))

    kettle.locator(".icon-calendar-range").click()

    expect(kettle.get_by_role("dialog", name="Calendar")).to_be_visible()
    assert rows_page.errors == []


def test_a_press_on_the_icon_of_a_combo_box_stub_opens_the_suggestions_of_the_full_combo_box(rows_page, items):
    rows_page.open(rows, RowCell)
    lamp = rows_page.page.locator("tbody", has=rows_page.page.locator("[name$=-name][value=Lamp]"))
    name = lamp.locator(".formwork-combobox:has([name$=-name])")

    name.locator(".combobox-display").click()

    expect(name).to_have_attribute("x-data", "formworkComboBox")
    expect(name.locator("[name$=-name]")).to_be_focused()
    expect(name.get_by_role("listbox")).to_be_visible()


def _row(rows_page, name):
    return rows_page.page.locator("tbody", has=rows_page.page.locator(f"[name$=-name][value={name}]"))


def test_an_open_list_keeps_its_width_when_its_search_hides_the_widest_option(rows_page, items):
    Category.objects.bulk_create(Category(name=f"Shelf {n}", slug=f"shelf-{n}") for n in range(10))
    Category.objects.create(name="Zoology, botany and the other natural sciences of the coast", slug="long")
    rows_page.open(rows)
    category = _row(rows_page, "Kettle").locator("details:has([name$=-category])")
    category.locator("summary").click()
    panel = category.locator("[x-ref=panel]")
    widest = panel.get_by_role("option", name="Zoology", exact=False)
    expect(widest).to_be_visible()
    width = panel.evaluate("el => el.getBoundingClientRect().width")

    panel.get_by_role("searchbox").fill("Garden")

    expect(widest).to_be_hidden()
    assert panel.evaluate("el => el.getBoundingClientRect().width") == width
    assert rows_page.errors == []


_ROW_LAYOUT = """row => {
  const { top, height } = row.getBoundingClientRect();
  const boxes = row.querySelectorAll(".combobox-input, summary, .date-picker-label, .date-range-field, .formwork-chips");
  return { height, tops: [...boxes].map(box => box.getBoundingClientRect().top - top) };
}"""


def test_the_boxes_of_a_row_line_up_also_while_a_combo_box_multiple_grows_over_the_rows_below(rows_page, items):
    rows_page.open(rows)
    row = _row(rows_page, "Lamp")
    before = row.evaluate(_ROW_LAYOUT)
    box = row.locator(".formwork-chips")
    height = box.evaluate("box => box.getBoundingClientRect().height")

    row.locator("[name$=-notes]").locator("..").get_by_role("combobox").press_sequentially("Toaster, Spoon, Fork,")

    expect(box.locator("[data-chip]")).to_have_count(5)
    assert box.evaluate("box => box.getBoundingClientRect().height") > height
    assert len(before["tops"]) == 6
    assert set(before["tops"]) == {before["tops"][0]}
    assert row.evaluate(_ROW_LAYOUT) == before
    assert rows_page.errors == []


def test_text_typed_into_a_date_keeps_the_width_of_its_column(rows_page, items):
    rows_page.open(rows)
    headers = rows_page.page.locator("thead th")
    widths = headers.evaluate_all("cells => cells.map(cell => cell.getBoundingClientRect().width)")

    _row(rows_page, "Kettle").locator("[name$=-released]").fill("2026-03-04, and a note far longer than any date")

    assert headers.evaluate_all("cells => cells.map(cell => cell.getBoundingClientRect().width)") == widths
    assert rows_page.errors == []


def test_a_select_of_a_full_row_lists_the_options_of_its_column_and_marks_its_own(rows_page, items):
    rows_page.open(rows)
    category = _row(rows_page, "Lamp").locator("details:has([name$=-category])")

    category.locator("summary").click()
    expect(category.get_by_role("option", name="Kitchen")).to_have_attribute("aria-selected", "true")
    category.get_by_role("option", name="Garden").click()
    category.locator("summary").click()

    expect(category.get_by_role("option", name="Garden")).to_have_attribute("aria-selected", "true")
    expect(category.get_by_role("option", name="Kitchen")).to_have_attribute("aria-selected", "false")
    expect(category.locator("input[type=hidden][name$=-category]")).to_have_value(
        str(Category.objects.get(slug="garden").pk)
    )
    assert rows_page.errors == []


def test_a_select_multiple_of_a_full_row_posts_the_tags_picked_from_the_options_of_its_column(rows_page, items):
    rows_page.open(rows)
    tags = _row(rows_page, "Lamp").locator("details:has([name$=-tags])")

    tags.locator("summary").click()
    expect(tags.locator("input[type=checkbox]:checked")).to_have_count(2)
    tags.get_by_role("option", name="used").click()
    posted = rows_page.page.evaluate(
        """() => [...document.querySelectorAll("input[name]")]
          .filter((input) => !input.disabled && !(input.type === "checkbox" && !input.checked))
          .map((input) => [input.name, input.value])"""
    )
    data = MultiValueDict()
    for name, value in posted:
        data.appendlist(name, value)
    formset = RowFormSet(data, queryset=Item.objects.order_by("pk"))
    assert formset.is_valid(), formset.errors
    formset.save()

    tagged = {item.name: sorted(tag.name for tag in item.tags.all()) for item in Item.objects.all()}
    assert tagged == {"Kettle": [], "Lamp": ["eco", "new", "used"], "Toaster": ["eco", "new", "sale", "used"]}
    assert rows_page.errors == []


def _posted(rows_page):
    """What the table's form posts, as a browser builds it."""
    data = MultiValueDict()
    for name, value in rows_page.page.evaluate(
        """() => [...new FormData(document.querySelector("form"))].map(([name, value]) => [name, String(value)])"""
    ):
        data.appendlist(name, value)
    return data


def test_each_row_posts_its_own_picks_from_the_options_that_the_rows_share(rows_page, items):
    class SizesForm(FormworkModelForm):
        data = forms.MultipleChoiceField(choices=[("s", "Small"), ("m", "Medium")], widget=SelectMultiple())

        class Meta:
            model = Item
            fields = ["data"]

    formset_class = formwork_modelformset_factory(Item, form=SizesForm, extra=0)
    queryset = Item.objects.exclude(name="Toaster").order_by("pk")
    queryset.update(data=[])
    rows_page.open(lambda: formset_class(queryset=queryset), form=True)
    cells = rows_page.page.locator("td[data-field=data]")
    for cell, size in zip(cells.all(), ["Small", "Medium"], strict=True):
        cell.locator("summary").click()
        cell.get_by_role("option", name=size).click()
        cell.locator("summary").click()

    saved = formset_class(_posted(rows_page), queryset=queryset)
    assert saved.is_valid(), saved.errors
    saved.save()
    assert list(queryset.values_list("data", flat=True)) == [["s"], ["m"]]
    assert rows_page.errors == []


class NativeTagsForm(FormworkModelForm):
    class Meta:
        model = Item
        fields = ["name", "tags"]
        widgets = {"tags": forms.SelectMultiple()}


def test_a_table_posts_an_option_added_to_a_native_multiple_select(rows_page, items):
    formset_class = formwork_modelformset_factory(Item, form=NativeTagsForm, extra=0)
    lamps = Item.objects.filter(name="Lamp")
    rows_page.open(lambda: formset_class(queryset=lamps), form=True)

    rows_page.page.get_by_role("option", name="sale").click(modifiers=["ControlOrMeta"])

    saved = formset_class(_posted(rows_page), queryset=lamps)
    assert saved.is_valid(), saved.errors
    saved.save()
    assert set(lamps.get().tags.values_list("name", flat=True)) == {"eco", "new", "sale"}
    assert rows_page.errors == []


def test_a_table_posts_the_cleared_choices_of_a_widget_that_loads_on_use(rows_page, items):
    rows_page.open(rows, RowCell, form=True)
    dirty = rows_page.page.locator(".formwork-dirty")
    tags = _row(rows_page, "Toaster").locator("details:has([name$=-tags])")
    tags.hover()
    expect(tags).to_have_attribute("x-data", "formworkSelectMultiple")
    expect(dirty).to_have_count(0)
    assert "form-2-id" not in _posted(rows_page)

    tags.locator("summary").click()
    for name in ("eco", "new", "sale", "used"):
        tags.get_by_role("option", name=name).click()
    expect(dirty).to_have_count(1)

    saved = RowFormSet(_posted(rows_page), queryset=Item.objects.order_by("pk"))
    assert saved.is_valid(), saved.errors
    saved.save()
    assert list(Item.objects.get(name="Toaster").tags.all()) == []
    assert rows_page.errors == []


class PlacedForm(FormworkModelForm):
    class Meta:
        model = Item
        fields = ["name", "quantity"]
        widgets = {"quantity": forms.HiddenInput()}


def test_a_table_posts_a_hidden_value_that_a_script_changed(rows_page, items):
    formset_class = formwork_modelformset_factory(Item, form=PlacedForm, extra=0)
    queryset = Item.objects.order_by("pk")
    rows_page.open(lambda: formset_class(queryset=queryset), form=True)

    rows_page.page.locator("[name=form-1-quantity]").evaluate("(el) => { el.value = 7; }")

    saved = formset_class(_posted(rows_page), queryset=queryset)
    assert saved.is_valid(), saved.errors
    assert [item.name for item in saved.save()] == ["Lamp"]
    assert list(queryset.values_list("name", "quantity")) == [("Kettle", 0), ("Lamp", 7), ("Toaster", 0)]
    assert rows_page.errors == []


def test_a_table_posts_only_its_changed_rows_and_cells_and_keeps_what_changed_since_the_page_loaded(rows_page, items):
    rows_page.open(rows, form=True)
    category = _row(rows_page, "Lamp").locator("details:has([name$=-category])")
    category.locator("summary").click()
    category.get_by_role("option", name="Garden").click()
    Item.objects.filter(name="Lamp").update(released=dt.date(2026, 5, 6))
    Item.objects.filter(name="Toaster").update(name="Toaster XL")

    data = _posted(rows_page)

    assert [name for name in data if name.endswith("-id")] == ["form-1-id"]
    (unchanged,) = data.getlist(f"form-1-{UNCHANGED_INPUT_NAME}")
    assert "released" in unchanged.split()
    formset = RowFormSet(data, queryset=Item.objects.order_by("pk"))
    assert formset.is_valid(), formset.errors
    formset.save()
    saved = {item.name: (item.category.slug, item.released) for item in Item.objects.select_related("category")}
    assert saved == {
        "Kettle": ("kitchen", None),
        "Lamp": ("garden", dt.date(2026, 5, 6)),
        "Toaster XL": ("kitchen", None),
    }
    assert rows_page.errors == []


class OpenRowForm(RowForm):
    category = forms.ModelChoiceField(Category.objects.exclude(slug="garden"), widget=Select())


OpenRowFormSet = formwork_modelformset_factory(Item, form=OpenRowForm, extra=0)


class OpenRowCell(FormworkCellMixin):
    formset_class = OpenRowFormSet
    queryset = Item.objects.all()


@pytest.mark.parametrize("cell_view", [None, OpenRowCell])
def test_a_stored_choice_that_the_form_no_longer_offers_shows_its_error_until_the_user_picks_another(
    rows_page, items, cell_view
):
    Item.objects.filter(name="Lamp").update(category=Category.objects.get(slug="garden"))
    page = rows_page.page
    rows_page.open(lambda: OpenRowFormSet(queryset=Item.objects.order_by("pk")), cell_view, form=True)
    notes = _row(rows_page, "Lamp").locator("td[data-field=notes] input[type=text]")
    notes.focus()
    expect(_row(rows_page, "Lamp").locator("td[data-field=notes] [data-formwork-stub]")).to_have_count(0)
    notes.press_sequentially("Brass")
    notes.press("Enter")
    data = _posted(rows_page)
    error = (
        "The stored value “Garden” is no longer valid. "
        "Select a valid choice. That choice is not one of the available choices."
    )
    for _save in range(2):
        failed = OpenRowFormSet(data, queryset=Item.objects.order_by("pk"))
        assert failed.errors == [{}, {"category": [error]}, {}]
        rows_page.open(lambda: failed, cell_view, form=True)  # noqa: B023 (called before the next turn)
        assert _posted(rows_page) == data

    cell = _row(rows_page, "Lamp").locator("td[data-field=category]")
    toggle = cell.locator("summary")
    expect(toggle).to_have_text("Garden", use_inner_text=True)
    chips = _row(rows_page, "Lamp").locator("td[data-field=notes] .formwork-chips")
    border = "el => getComputedStyle(el).borderTopColor"
    assert toggle.evaluate(border) != chips.evaluate(border)
    cell.hover()
    expect(page.get_by_role("tooltip")).to_contain_text("The stored value “Garden” is no longer valid.")
    toggle.click()
    cell.get_by_role("option", name="Kitchen").click()
    fixed = OpenRowFormSet(_posted(rows_page), queryset=Item.objects.order_by("pk"))

    assert fixed.is_valid(), fixed.errors
    fixed.save()
    lamp = Item.objects.get(name="Lamp")
    assert (lamp.category.slug, lamp.notes) == ("kitchen", "Lamp, Kettle, Brass")
    assert rows_page.errors == []


@pytest.mark.parametrize("widget", [forms.SelectMultiple, CheckboxSelectMultiple, SelectMultiple])
def test_a_multiple_choice_keeps_the_stored_values_that_the_user_leaves_in_it_and_drops_the_others(
    rows_page, items, widget
):
    class OpenTagsForm(FormworkModelForm):
        tags = forms.ModelMultipleChoiceField(Tag.objects.exclude(name__in=["new", "sale"]), widget=widget())

        class Meta:
            model = Item
            fields = ["tags", "quantity"]

    # Without a column of buttons, the first cell also holds the key of the row, which is no option of its list.
    toaster = Item.objects.get(name="Toaster")
    Item.objects.exclude(pk=toaster.pk).delete()
    toaster.delete()
    toaster.pk = Tag.objects.get(name="new").pk
    toaster.save(force_insert=True)
    toaster.tags.set(Tag.objects.all())
    formset_class = formwork_modelformset_factory(Item, form=OpenTagsForm, extra=0)
    formset_class.can_add = False
    saved = Item.objects.filter(pk=toaster.pk)
    rows_page.open(lambda: formset_class(queryset=saved), form=True)
    page = rows_page.page
    page.locator("[name$=-quantity]").fill("7")
    tags = page.locator("td[data-field=tags]")

    def save_with_error():
        data = _posted(rows_page)
        failed = formset_class(data, queryset=saved)
        assert list(failed.errors[0]) == ["tags"]
        rows_page.open(lambda: failed, form=True)
        assert _posted(rows_page) == data

    def drop(name):
        if widget is forms.SelectMultiple:
            tags.locator("option", has_text=name).evaluate(
                "o => { o.selected = false; o.closest('select').dispatchEvent(new Event('change', {bubbles: true})) }"
            )
        elif widget is CheckboxSelectMultiple:
            tags.locator("label", has_text=name).locator("input").uncheck()
        else:
            tags.locator("summary").click()
            tags.get_by_role("option", name=name).click()

    save_with_error()
    drop("new")
    save_with_error()
    drop("sale")
    fixed = formset_class(_posted(rows_page), queryset=saved)

    assert fixed.is_valid(), fixed.errors
    fixed.save()
    toaster.refresh_from_db()
    assert (toaster.quantity, [tag.name for tag in toaster.tags.order_by("name")]) == (7, ["eco", "used"])
    assert rows_page.errors == []


@pytest.mark.parametrize("widget", [forms.SelectMultiple, SelectMultiple])
def test_a_table_posts_two_choices_that_replace_one_whose_value_joins_theirs(rows_page, items, widget):
    class SizesForm(FormworkModelForm):
        data = forms.MultipleChoiceField(choices=[("s", "Small"), ("m", "Medium"), ("s,m", "Set")], widget=widget())

        class Meta:
            model = Item
            fields = ["data"]

    Item.objects.exclude(name="Kettle").delete()
    Item.objects.update(data=["s,m"])
    formset_class = formwork_modelformset_factory(Item, form=SizesForm, extra=0)
    rows_page.open(lambda: formset_class(queryset=Item.objects.all()), form=True)
    cell = rows_page.page.locator("td[data-field=data]")
    if widget is forms.SelectMultiple:
        cell.locator("select").select_option(["s", "m"])
    else:
        cell.locator("summary").click()
        for name in ("Set", "Small", "Medium"):
            cell.get_by_role("option", name=name).click()

    saved = formset_class(_posted(rows_page), queryset=Item.objects.all())
    assert saved.is_valid(), saved.errors
    saved.save()
    assert sorted(Item.objects.get().data) == ["m", "s"]
    assert rows_page.errors == []


@pytest.mark.parametrize("widget", [forms.Select, forms.RadioSelect])
def test_a_stored_choice_that_the_user_cleared_stays_cleared_when_another_cell_fails(rows_page, widget):
    class OpenRegionForm(FormworkModelForm):
        region = forms.ModelChoiceField(
            Region.objects.exclude(name="North"), required=False, blank=True, widget=widget()
        )

        class Meta:
            model = DirtyTrackedData
            fields = ["name", "email", "region"]

    formset_class = formwork_modelformset_factory(DirtyTrackedData, form=OpenRegionForm, extra=0)
    north = Region.objects.create(name="North")
    stored = DirtyTrackedData.objects.create(name="Ada", email="ada@example.com", region=north)
    page = rows_page.page
    rows_page.open(lambda: formset_class(queryset=DirtyTrackedData.objects.all()), form=True)
    page.locator("[name$=-name]").fill("Bob")
    data = _posted(rows_page)

    for error in ("region", "email"):
        failed = formset_class(data, queryset=DirtyTrackedData.objects.all())
        assert list(failed.errors[0]) == [error]
        rows_page.open(lambda: failed, form=True)  # noqa: B023 (called before the next turn)
        if error == "region":
            region = page.locator("td[data-field=region]")
            if widget is forms.Select:
                region.locator("select").select_option("")
            else:
                region.locator("input[value='']").check()
            page.locator("[name$=-email]").fill("bob")
            data = _posted(rows_page)
    page.locator("[name$=-email]").fill("bob@example.com")
    fixed = formset_class(_posted(rows_page), queryset=DirtyTrackedData.objects.all())

    assert fixed.is_valid(), fixed.errors
    fixed.save()
    stored.refresh_from_db()
    assert (stored.name, stored.email, stored.region) == ("Bob", "bob@example.com", None)
    assert rows_page.errors == []


DeletableRowFormSet = formwork_modelformset_factory(Item, form=RowForm, extra=0, can_delete=True)


def deletable_rows():
    return DeletableRowFormSet(queryset=Item.objects.order_by("pk").prefetch_related("tags"))


def test_a_table_posts_a_row_marked_for_deletion(rows_page, items):
    rows_page.open(deletable_rows, form=True)
    _row(rows_page, "Kettle").get_by_title("Delete").click()

    formset = DeletableRowFormSet(_posted(rows_page), queryset=Item.objects.order_by("pk"))

    assert formset.is_valid(), formset.errors
    formset.save()
    assert list(Item.objects.order_by("pk").values_list("name", flat=True)) == ["Lamp", "Toaster"]


OrderedRowFormSet = formwork_modelformset_factory(Item, form=RowForm, extra=0, can_order=True)


def ordered_rows():
    return OrderedRowFormSet(queryset=Item.objects.order_by("pk").prefetch_related("tags"))


def test_an_ordered_table_posts_every_row(rows_page, items):
    rows_page.open(ordered_rows, form=True)

    formset = OrderedRowFormSet(_posted(rows_page), queryset=Item.objects.order_by("pk"))

    assert formset.is_valid(), formset.errors
    assert [form.instance.name for form in formset.ordered_forms] == ["Kettle", "Lamp", "Toaster"]


class BlurbForm(FormworkModelForm):
    blurb = DisplayField(max_lines=2, source=lambda item: " ".join([item.name] * (120 if item.name == "Lamp" else 1)))

    class Meta:
        model = Item
        fields = ["name"]


def blurbs():
    return formwork_modelformset_factory(Item, form=BlurbForm, extra=0)(queryset=Item.objects.order_by("pk"))


def test_a_value_cut_to_a_few_lines_opens_whole_on_more_and_a_short_one_offers_no_toggle(rows_page, items):
    rows_page.open(blurbs)
    lamp = _row(rows_page, "Lamp").locator(".formwork-clamp")
    toggle = lamp.locator("summary")
    cut = lamp.locator(".formwork-clamp-body").bounding_box()["height"]

    expect(_row(rows_page, "Kettle").locator(".formwork-clamp summary")).to_be_hidden()
    expect(toggle).to_be_visible()
    toggle.click()

    expect(lamp.locator("details")).to_have_attribute("open", "")
    assert lamp.locator(".formwork-clamp-body").bounding_box()["height"] > 2 * cut
    assert rows_page.errors == []


def test_a_line_separates_the_rows_of_a_table(rows_page, items):
    rows_page.open(blurbs)

    lines = rows_page.page.locator("tbody > tr:first-child > td:first-child").evaluate_all(
        "cells => cells.map(cell => getComputedStyle(cell).borderTopWidth)"
    )

    assert lines == ["0px", "1px", "1px"]


class DetailedBlurbs(formwork_modelformset_factory(Item, form=BlurbForm, extra=0)):
    def row_details(self, form):
        if form.instance.name == "Toaster":
            return None
        return format_html("<p>{}</p>", " ".join([f"{form.instance.name} notes"] * 80))


def test_a_click_on_a_row_opens_its_details_under_it_and_a_click_on_its_own_controls_does_not(rows_page, items):
    rows_page.open(lambda: DetailedBlurbs(queryset=Item.objects.order_by("pk")))
    kettle, lamp = _row(rows_page, "Kettle"), _row(rows_page, "Lamp")
    details = kettle.locator("tr[data-row-details]")
    headers = rows_page.page.locator("thead th")
    widths = headers.evaluate_all("cells => cells.map(cell => cell.getBoundingClientRect().width)")

    kettle.locator("input[name$=-name]").click()
    expect(details).to_be_hidden()
    kettle.locator("td[data-field=blurb]").click()
    expect(details).to_be_visible()
    expect(details).to_contain_text("Kettle notes")
    assert headers.evaluate_all("cells => cells.map(cell => cell.getBoundingClientRect().width)") == widths

    lamp.locator(".formwork-clamp summary").click()
    expect(lamp.locator(".formwork-clamp details")).to_have_attribute("open", "")
    expect(lamp.locator("tr[data-row-details]")).to_be_hidden()
    kettle.locator("summary[aria-controls]").click()
    expect(details).to_be_hidden()
    expect(_row(rows_page, "Toaster").locator("[data-row-toggle]")).to_have_count(0)
    assert rows_page.errors == []


class NameForm(FormworkModelForm):
    class Meta:
        model = Item
        fields = ["name", "slug"]


class NameSave(FormworkRowSaveMixin, View):
    form_class = NameForm
    queryset = Item.objects.all()


def names():
    return formwork_modelformset_factory(Item, form=NameForm, extra=0)(queryset=Item.objects.order_by("pk"))


def _change(page, selector, value):
    """Commit ``value`` to the field and wait until htmx has made a save of the change."""
    requests = page.evaluate("document._formworkRequests")
    field = page.locator(selector)
    field.fill(value)
    field.blur()
    page.wait_for_function(f"document._formworkRequests > {requests}")


@pytest.mark.parametrize("last", ["Kettle two", "Kettle"])
def test_changes_made_while_a_row_saves_are_saved_after_it_in_order(rows_page, items, last):
    rows_page.open(names, save_view=NameSave)
    rows_page.hold_saves()
    page = rows_page.page

    _change(page, "#id_form-0-name", "Kettle one")
    _change(page, "#id_form-0-slug", "steel")
    _change(page, "#id_form-0-name", last)
    with page.expect_response(lambda response: QueryDict(response.request.post_data).get("form-0-name") == last):
        rows_page.release_saves()

    expect(page.locator("#id_form-0-name")).to_have_attribute("value", last)
    kettle = Item.objects.order_by("pk").first()
    assert (kettle.name, kettle.slug) == (last, "steel")
    assert rows_page.errors == []


class NotesForm(FormworkModelForm):
    class Meta:
        model = Item
        fields = ["name", "notes"]
        widgets = {"notes": ComboBoxMultiple(suggestions=["platform-1", "platform-2"])}


def test_removing_a_new_row_renumbers_the_fields_below_it_and_keeps_their_text(rows_page):
    formset_class = formwork_modelformset_factory(Item, form=NotesForm, extra=0)
    data = {"platform-TOTAL_FORMS": "3", "platform-INITIAL_FORMS": "0"}
    for index in range(3):
        data |= {f"platform-{index}-name": f"platform-{index}", f"platform-{index}-notes": f"platform-{index}, Brass"}
    rows_page.open(lambda: formset_class(data, prefix="platform", queryset=Item.objects.none()), form=True)
    page = rows_page.page

    page.get_by_role("button", name="Remove", exact=True).nth(1).click()

    posted = _posted(rows_page).dict()
    assert posted["platform-TOTAL_FORMS"] == "2"
    assert {name: value for name, value in posted.items() if name.endswith(("-name", "-notes"))} == {
        "platform-0-name": "platform-0",
        "platform-0-notes": "platform-0, Brass",
        "platform-1-name": "platform-2",
        "platform-1-notes": "platform-2, Brass",
    }
    expect(page.locator("#id_platform-1-name")).to_have_value("platform-2")
    expect(page.locator("#id_platform-2-name")).to_have_count(0)
    assert rows_page.errors == []


@pytest.mark.parametrize(("max_num", "offers"), [(0, 0), (1, 1)])
def test_a_table_offers_add_another_up_to_max_num(rows_page, max_num, offers):
    formset_class = formwork_modelformset_factory(Item, form=NotesForm, extra=0, max_num=max_num)
    rows_page.open(lambda: formset_class(queryset=Item.objects.none()))
    add = rows_page.page.get_by_role("button", name="Add another")

    expect(add).to_have_count(offers)
    if offers:
        add.click()
        expect(add).to_have_count(0)
        expect(rows_page.page.locator("#id_form-0-name")).to_be_visible()
    assert rows_page.errors == []


class AttachmentForm(FormworkModelForm):
    class Meta:
        model = AutoSaveFormData
        fields = ["name", "attachment"]


class AttachmentSave(FormworkRowSaveMixin, View):
    form_class = AttachmentForm
    queryset = AutoSaveFormData.objects.all()


def test_a_row_that_saves_by_itself_saves_a_picked_file(rows_page, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    stored = AutoSaveFormData.objects.create(name="Lamp")
    formset_class = formwork_modelformset_factory(AutoSaveFormData, form=AttachmentForm, extra=0)
    rows_page.open(lambda: formset_class(queryset=AutoSaveFormData.objects.all()), save_view=AttachmentSave)
    page = rows_page.page

    with page.expect_response("**/rows/save/"):
        page.locator("#id_form-0-attachment").set_input_files(
            {"name": "manual.txt", "mimeType": "text/plain", "buffer": b"Plug it in."}
        )

    stored.refresh_from_db()
    assert stored.attachment.read() == b"Plug it in."
    assert rows_page.errors == []


@pytest.mark.parametrize(
    "widget", [ClearableFileInput, FileDropzoneInput, ImageDropzoneInput, forms.ClearableFileInput]
)
def test_a_picked_file_is_stored_once_when_the_row_saves_again(rows_page, settings, tmp_path, widget):
    settings.MEDIA_ROOT = tmp_path
    AutoSaveFormData.objects.create(name="Lamp")
    form_class = forms.modelform_factory(
        AutoSaveFormData, form=AttachmentForm, widgets={"attachment": widget(attrs={"accept": ".txt"})}
    )
    formset_class = formwork_modelformset_factory(AutoSaveFormData, form=form_class, extra=0)
    save_view = type("Save", (AttachmentSave,), {"form_class": form_class})
    rows_page.open(lambda: formset_class(queryset=AutoSaveFormData.objects.all()), save_view=save_view)
    page = rows_page.page

    page.locator("#id_form-0-attachment").set_input_files(
        {"name": "manual.txt", "mimeType": "text/plain", "buffer": b"Plug it in."}
    )
    expect(page.locator("[data-stored], td > a")).to_have_count(1)
    with page.expect_response("**/rows/save/"):
        _change(page, "#id_form-0-name", "Floor lamp")

    assert AutoSaveFormData.objects.get().name == "Floor lamp"
    assert [path.name for path in tmp_path.rglob("*") if path.is_file()] == ["manual.txt"]
    assert rows_page.errors == []


def test_a_picked_file_does_not_reach_the_record_that_takes_the_row(rows_page, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    lamp, kettle = (AutoSaveFormData.objects.create(name=name) for name in ("Lamp", "Kettle"))
    picker_form = forms.modelform_factory(
        AutoSaveFormData, form=AttachmentForm, widgets={"attachment": ClearableFileInput}
    )
    formset_class = formwork_modelformset_factory(AutoSaveFormData, form=picker_form, extra=0)

    class AnswerWithKettle(AttachmentSave):
        form_class = picker_form

        def render_row(self, request, form):
            return super().render_row(request, picker_form(instance=kettle, prefix=form.prefix))

    rows_page.open(
        lambda: formset_class(queryset=AutoSaveFormData.objects.filter(pk=lamp.pk)), save_view=AnswerWithKettle
    )
    page = rows_page.page
    attachment = page.locator("#id_form-0-attachment")
    # The pick alone saves nothing yet.
    attachment.evaluate("input => input.addEventListener('change', (event) => event.stopPropagation())")
    attachment.set_input_files({"name": "manual.txt", "mimeType": "text/plain", "buffer": b"Plug it in."})

    page.evaluate("htmx.trigger('#formwork-row-form-0', 'change')")

    expect(page.locator("#id_form-0-name")).to_have_value("Kettle")
    assert attachment.evaluate("input => input.files.length") == 0
    expect(page.get_by_text("No file chosen")).to_be_visible()


def test_a_row_added_while_the_table_saves_stays_below_the_rows_of_the_answer(rows_page, items):
    formset_class = formwork_modelformset_factory(Item, form=NameForm, extra=0)
    rows_page.open(lambda: formset_class(queryset=Item.objects.order_by("pk")), form=True)
    page = rows_page.page
    held = []
    page.route("**/rows/?save", lambda route: held.append(route))  # noqa: PLW0108 (Playwright reads the handler's signature, which a builtin lacks)
    page.locator("form").evaluate(
        "form => { for (const [name, value] of Object.entries({'hx-post': '/rows/?save', 'hx-target': 'this',"
        " 'hx-swap': 'outerMorph', 'hx-select': 'form'})) form.setAttribute(name, value); htmx.process(form); }"
    )
    add = page.get_by_role("button", name="Add another")
    add.click()
    page.locator("#id_form-3-name").fill("Mixer")
    page.evaluate("document.querySelector('form').requestSubmit()")
    page.wait_for_function("document._formworkRequests > 0")
    add.click()
    expect(page.locator("#id_form-4-name")).to_be_focused()
    page.keyboard.type("Blen")
    # The answer has one row more than the page had, as the save adds a blank or a computed one.
    Item.objects.bulk_create([Item(name=name, category=Category.objects.first()) for name in ("Mixer", "Whisk")])

    held[0].fallback()
    expect(page.locator("#id_form-4-name")).to_have_value("Whisk")
    expect(page.locator("#id_form-5-name")).to_have_value("Blen")
    page.keyboard.type("der")

    names = page.locator("input[name$=-name]")
    assert names.evaluate_all("inputs => inputs.map((input) => [input.name, input.value])") == [
        ["form-0-name", "Kettle"],
        ["form-1-name", "Lamp"],
        ["form-2-name", "Toaster"],
        ["form-3-name", "Mixer"],
        ["form-4-name", "Whisk"],
        ["form-5-name", "Blender"],
    ]
    expect(page.locator("#formwork-row-form-5")).to_have_count(1)
    expect(page.locator("[name=form-TOTAL_FORMS]")).to_have_value("6")
    add.click()
    expect(page.locator("#id_form-6-name")).to_be_focused()
    assert rows_page.errors == []


def test_a_row_added_while_the_table_saves_takes_no_index_of_a_row_that_the_answer_leaves_out(rows_page, items):
    formset_class = formwork_modelformset_factory(Item, form=NameForm, extra=0)
    left_out = []

    def formset():
        table = formset_class(queryset=Item.objects.order_by("pk"))
        for index in left_out:
            del table.forms[index]
        return table

    rows_page.open(formset, form=True)
    page = rows_page.page
    held = []
    page.route("**/rows/?save", lambda route: held.append(route))  # noqa: PLW0108 (Playwright reads the handler's signature, which a builtin lacks)
    page.locator("form").evaluate(
        "form => { for (const [name, value] of Object.entries({'hx-post': '/rows/?save', 'hx-target': 'this',"
        " 'hx-swap': 'outerMorph', 'hx-select': 'form'})) form.setAttribute(name, value); htmx.process(form); }"
    )
    page.evaluate("document.querySelector('form').requestSubmit()")
    page.wait_for_function("document._formworkRequests > 0")
    page.get_by_role("button", name="Add another").click()
    page.locator("#id_form-3-name").fill("Blender")
    left_out.append(1)

    held[0].fallback()

    expect(page.locator("#formwork-row-form-1")).to_have_count(0)
    names = page.locator("input[name$=-name]")
    assert names.evaluate_all("inputs => inputs.map((input) => [input.name, input.value])") == [
        ["form-0-name", "Kettle"],
        ["form-2-name", "Toaster"],
        ["form-3-name", "Blender"],
    ]
    expect(page.locator("[name=form-TOTAL_FORMS]")).to_have_value("4")
    assert rows_page.errors == []


@pytest.mark.parametrize("widget", [ClearableFileInput, forms.ClearableFileInput])
def test_a_save_that_waits_does_not_store_a_picked_file_again(rows_page, settings, tmp_path, widget):
    settings.MEDIA_ROOT = tmp_path
    AutoSaveFormData.objects.create(name="Lamp")
    form_class = forms.modelform_factory(AutoSaveFormData, form=AttachmentForm, widgets={"attachment": widget})
    formset_class = formwork_modelformset_factory(AutoSaveFormData, form=form_class, extra=0)
    save_view = type("Save", (AttachmentSave,), {"form_class": form_class})
    rows_page.open(lambda: formset_class(queryset=AutoSaveFormData.objects.all()), save_view=save_view)
    rows_page.hold_saves()
    page = rows_page.page
    page.locator("#id_form-0-attachment").set_input_files(
        {"name": "manual.txt", "mimeType": "text/plain", "buffer": b"Plug it in."}
    )
    page.wait_for_function("document._formworkRequests > 0")
    _change(page, "#id_form-0-name", "Floor lamp")

    with page.expect_response(lambda response: b"Floor lamp" in (response.request.post_data_buffer or b"")):
        rows_page.release_saves()

    assert AutoSaveFormData.objects.get().name == "Floor lamp"
    assert [path.name for path in tmp_path.rglob("*") if path.is_file()] == ["manual.txt"]
    assert rows_page.errors == []


def test_a_row_with_a_table_in_its_details_posts_its_own_changes(rows_page, items):
    inner_class = formwork_modelformset_factory(Item, form=NameForm, extra=0)

    class NestedNames(formwork_modelformset_factory(Item, form=NameForm, extra=0)):
        def row_details(self, form):
            return inner_class(queryset=Item.objects.filter(name="Toaster"), prefix="inner").as_rows()

    kettle = Item.objects.filter(name="Kettle")
    rows_page.open(lambda: NestedNames(queryset=kettle), form=True)
    page = rows_page.page
    page.locator("#id_form-0-name").fill("Teapot")
    page.locator("summary[aria-controls]").click()
    page.locator("#id_inner-0-slug").fill("bread")

    posted = _posted(rows_page)

    assert (posted.get("form-0-name"), posted.get("form-0-slug")) == ("Teapot", None)
    assert (posted.get("inner-0-name"), posted.get("inner-0-slug")) == (None, "bread")
    assert posted[f"form-0-{UNCHANGED_INPUT_NAME}"] == "slug"


class BlankChoiceForm(FormworkModelForm):
    sizes = forms.MultipleChoiceField(choices=[("", "None"), ("s", "Small")], widget=forms.SelectMultiple())

    class Meta:
        model = Item
        fields = ["name"]


def test_a_blank_option_of_a_multiple_select_counts_as_a_change(rows_page, items):
    formset_class = formwork_modelformset_factory(Item, form=BlankChoiceForm, extra=0)
    rows_page.open(lambda: formset_class(queryset=Item.objects.filter(name="Lamp")), form=True)

    rows_page.page.locator("#id_form-0-sizes").select_option("")

    expect(rows_page.page.locator(".formwork-dirty")).to_have_count(1)
    assert _posted(rows_page).getlist("form-0-sizes") == [""]


_LOGIN = re.compile(r"/elements/\?next=%2Frows%2F$")


def _end_session(rows_page, path):
    """Redirect ``path`` to a login page, as ``login_required`` does."""
    login = f"/elements/?next={quote(path)}"
    rows_page.page.route(f"**{path}*", lambda route: route.fulfill(status=302, headers={"location": login}))


def test_a_row_save_after_the_session_ended_goes_to_the_login_page_and_from_there_back_to_the_table(rows_page, items):
    rows_page.open(names, save_view=NameSave)
    _end_session(rows_page, "/rows/save/")

    _change(rows_page.page, "#id_form-0-name", "Kettle one")

    rows_page.page.wait_for_url(_LOGIN)


def test_a_page_with_only_the_formsets_media_goes_to_the_login_page_too(rows_page, items):
    media = 'import "./formwork-core.js"; import "./tables.js";'
    rows_page.page.route(
        re.compile(r"/formwork\.js"), lambda route: route.fulfill(content_type="text/javascript", body=media)
    )
    rows_page.open(names, save_view=NameSave)
    _end_session(rows_page, "/rows/save/")

    _change(rows_page.page, "#id_form-0-name", "Kettle one")

    rows_page.page.wait_for_url(_LOGIN)


def test_a_stub_goes_to_the_login_page_after_the_session_ended_only_when_it_is_pressed(rows_page, items):
    rows_page.open(rows, RowCell)
    _end_session(rows_page, "/rows/cell/")
    page = rows_page.page
    stub = page.locator("[data-formwork-stub]:has(summary)").first

    with page.expect_response(re.compile("/elements/")):
        stub.hover()
    expect(page.locator("[data-formwork-stub]")).to_have_count(18)
    stub.locator("summary").click()

    page.wait_for_url(_LOGIN)
