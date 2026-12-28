"""E2e tests for the behaviour Select and SelectMultiple share: placement, paging, read-only state."""

import re

import pytest
from django import forms
from django.contrib.auth.decorators import login_required
from e2e.models import SearchOption
from playwright.sync_api import expect

from django_formwork.forms import FormworkForm
from django_formwork.search import SEARCH_PAGE_SIZE
from django_formwork.widgets import ComboBox, Select, SelectMultiple

CITY_COUNT = 24
VIEWPORT = {"width": 1280, "height": 520}


def _open(page, trigger_id):
    page.locator(f"summary#{trigger_id}").click()
    panel = page.locator(f"#{trigger_id}_wrapper [x-ref=panel]")
    expect(panel).to_be_visible()
    return panel


def _row_values(panel):
    return panel.locator("li[role=option] > [data-value]").evaluate_all("els => els.map(el => el.dataset.value)")


def test_select_opens_downward_when_the_list_fits_below(dropdowns_page):
    """More room above than below does not flip a list that fits below."""
    dropdowns_page.set_viewport_size(VIEWPORT)
    dropdowns_page.evaluate("""() => {
        document.body.style.paddingBlock = '100vh';
        const trigger = document.querySelector('summary#id_brand');
        window.scrollBy(0, trigger.getBoundingClientRect().top - window.innerHeight * 0.55);
    }""")
    trigger = dropdowns_page.locator("summary#id_brand").bounding_box()
    panel = _open(dropdowns_page, "id_brand").bounding_box()
    assert trigger is not None
    assert panel is not None
    above = trigger["y"]
    below = VIEWPORT["height"] - trigger["y"] - trigger["height"]
    assert above > below
    assert panel["y"] > trigger["y"] + trigger["height"]
    assert panel["y"] + panel["height"] <= VIEWPORT["height"]


def test_short_select_menu_does_not_scroll(dropdowns_page):
    """The height cap covers the border box, so three rows fit without a scrollbar."""
    panel = _open(dropdowns_page, "id_brand")
    assert panel.evaluate("el => el.scrollHeight <= el.clientHeight")


@pytest.mark.parametrize("name", ["city", "cities"])
def test_a_press_beside_the_search_keeps_the_list_open_and_the_search_focused(dropdowns_page, name):
    """In a focusable ancestor, a press that takes no focus, like one on the scrollbar, moves no focus."""
    dropdowns_page.evaluate("document.body.tabIndex = -1")
    panel = _open(dropdowns_page, f"id_{name}")
    search = panel.get_by_role("searchbox")
    search.focus()
    box = panel.bounding_box()
    assert box is not None
    dropdowns_page.mouse.click(box["x"] + 2, box["y"] + 2)
    expect(panel).to_be_visible()
    expect(search).to_be_focused()


@pytest.mark.parametrize("name", ["city", "cities"])
def test_load_more_appends_the_next_page_without_repeating_the_selection(dropdowns_page, name):
    """The selection past the first page is listed once: the next page excludes it."""
    panel = _open(dropdowns_page, f"id_{name}")
    rows = panel.locator("li[role=option]")
    expect(rows).to_have_count(SEARCH_PAGE_SIZE + 1)
    panel.get_by_role("button", name="Load more").click()
    expect(rows).to_have_count(CITY_COUNT)
    expect(panel).to_be_visible()
    expect(panel.get_by_role("button", name="Load more")).to_have_count(0)
    values = _row_values(panel)
    assert len(set(values)) == len(values)


def test_attribute_search_swaps_in_rows_beyond_the_seeded_page(dropdowns_page):
    """The server search reaches rows the first page left out."""
    panel = _open(dropdowns_page, "id_city")
    rows = panel.locator("button[data-value]")
    expect(rows.filter(has_text="Singapore")).to_have_count(0)
    panel.locator("input[type=search]").fill("Singapore")
    expect(rows).to_have_count(1)
    expect(rows.filter(has_text="Singapore")).to_have_count(1)


def _shades(request):
    return SearchOption.objects.filter(kind="shade").order_by("code")


class _ShadeForm(FormworkForm):
    """Lists the shades last first, while the search pages them first to last."""

    shades = forms.ModelMultipleChoiceField(
        queryset=SearchOption.objects.filter(kind="shade").order_by("-code"),
        to_field_name="code",
        initial=[f"s{number}" for number in range(130, 190)],
        widget=SelectMultiple(search_fields=["name"], search_queryset=_shades, search_decorator=None),
    )


class _PrivateShadeForm(FormworkForm):
    shade = forms.ModelChoiceField(
        SearchOption.objects.all(),
        widget=Select(search_fields=["name"], search_queryset=_shades, search_decorator=login_required),
    )


def test_a_search_after_the_session_ended_goes_to_the_login_page_and_from_there_back_to_the_form(morph_page, settings):
    settings.LOGIN_URL = "/elements/"
    codes = [f"s{number}" for number in range(SEARCH_PAGE_SIZE + 1)]
    SearchOption.objects.bulk_create(SearchOption(kind="shade", code=code, name=code) for code in codes)
    morph_page.open(_PrivateShadeForm)

    morph_page.page.locator("summary#id_shade").click()
    morph_page.page.keyboard.type("s7")

    morph_page.page.wait_for_url(re.compile(r"/elements/\?next=%2Fmorph%2F$"))


def test_load_more_skips_the_pages_whose_rows_the_list_holds(morph_page):
    """50 of the selected rows show from the start, and each "Load more" adds rows until the list is whole."""
    codes = [f"s{number}" for number in range(100, 100 + 5 * SEARCH_PAGE_SIZE)]
    SearchOption.objects.bulk_create(SearchOption(kind="shade", code=code, name=code) for code in codes)
    morph_page.open(_ShadeForm)
    panel = _open(morph_page.page, "id_shades")
    rows = panel.locator("li[role=option]")
    expect(rows).to_have_count(SEARCH_PAGE_SIZE + 50)
    more = panel.get_by_role("button", name="Load more")
    more.click()
    expect(rows).to_have_count(SEARCH_PAGE_SIZE + 60)
    more.click()
    expect(rows).to_have_count(len(codes))
    expect(more).to_have_count(0)
    assert sorted(_row_values(panel)) == codes
    expect(panel.locator("input:checked")).to_have_count(60)


@pytest.mark.parametrize("name", ["city", "cities"])
def test_enter_right_after_typing_picks_from_the_answer_to_the_typed_text(dropdowns_page, name):
    panel = _open(dropdowns_page, f"id_{name}")
    expect(panel.locator("li[role=option]")).not_to_have_count(0)
    panel.locator("input[type=search]").press_sequentially("Singapore")
    dropdowns_page.keyboard.press("Enter")
    expect(dropdowns_page.locator(f"summary#id_{name} [x-formwork-html], summary#id_{name} [x-text]")).to_contain_text(
        ["Singapore"] if name == "cities" else ["", "Singapore"]
    )


def test_enter_waits_for_no_answer_once_the_text_changes_again(dropdowns_page):
    panel = _open(dropdowns_page, "id_city")
    rows = panel.locator("li[role=option]")
    expect(rows).not_to_have_count(0)
    search = panel.locator("input[type=search]")
    search.press_sequentially("Singapor")
    search.press("Enter")
    search.press_sequentially("e")
    expect(rows).to_have_count(1)
    expect(panel).to_be_visible()


def test_a_select_lists_every_option_again_after_a_searched_pick(dropdowns_page):
    panel = _open(dropdowns_page, "id_city")
    rows = panel.locator("li[role=option]")
    panel.locator("input[type=search]").fill("Singapore")
    expect(rows).to_have_count(1)
    rows.locator("button").click()
    expect(panel).to_be_hidden()
    dropdowns_page.locator("summary#id_city").click()
    expect(panel.locator("input[type=search]")).to_have_value("")
    expect(rows.nth(SEARCH_PAGE_SIZE - 1)).to_be_visible()


@pytest.mark.parametrize("name", ["city", "cities"])
@pytest.mark.parametrize("init", [{"isComposing": True}, {"keyCode": 229}])
def test_enter_that_ends_a_composition_picks_nothing(dropdowns_page, name, init):
    """An input method confirms its candidate with Enter; in Safari only key code 229 tells."""
    panel = _open(dropdowns_page, f"id_{name}")
    expect(panel.locator("li[role=option]")).not_to_have_count(0)
    handled = panel.locator("input[type=search]").evaluate(
        """(el, init) => !el.dispatchEvent(
            new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true, ...init }))""",
        init,
    )
    assert not handled
    expect(panel).to_be_visible()


@pytest.mark.parametrize(("name", "gutter"), [("brand", "auto"), ("city", "stable"), ("cities", "stable")])
def test_a_list_that_scrolls_reserves_its_scrollbar_gutter(dropdowns_page, name, gutter):
    """Rows and search keep their width whether the results scroll or not."""
    panel = _open(dropdowns_page, f"id_{name}")
    expect(panel).to_have_css("scrollbar-gutter", gutter)


@pytest.mark.parametrize("name", ["country_many", "city_grouped"])
def test_keyboard_scrolls_the_row_and_its_heading_clear_of_the_search(select_page, name):
    """Down from the last row wraps to the first, which shows below the sticky search with its group heading."""
    panel = _open(select_page, f"id_{name}")
    panel.evaluate("el => { el.style.maxHeight = '9rem'; }")
    search = panel.locator("input[type=search]")
    search.press("ArrowUp")
    search.press("ArrowDown")
    expect(panel.locator("li.highlighted")).to_have_count(1)
    covered = panel.evaluate("""el => {
        const searchBottom = el.querySelector('.sticky').getBoundingClientRect().bottom;
        const shown = [el.querySelector('li.highlighted'), el.querySelector('li[data-group]')].filter(Boolean);
        return shown.map(row => searchBottom - row.getBoundingClientRect().top);
    }""")
    assert max(covered) <= 0


def test_load_more_error_shows_the_alert(dropdowns_page):
    """A failed "Load more" swaps nothing and says so, like a failed search."""
    dropdowns_page.route("**offset=20**", lambda route: route.fulfill(status=500, body="boom"))
    panel = _open(dropdowns_page, "id_city")
    panel.get_by_role("button", name="Load more").click()
    expect(panel.get_by_role("alert")).to_be_visible()
    expect(panel.locator("ul[role=listbox]")).to_be_hidden()


def test_disabled_fieldset_makes_dropdowns_read_only(read_only_page):
    """A disabled fieldset reaches form controls, not the <summary> triggers: CSS and the open guard cover them."""
    for name in ("brand", "city", "cities"):
        expect(read_only_page.locator(f"summary#id_{name}")).to_have_css("pointer-events", "none")
    root = read_only_page.locator("#id_brand_wrapper")
    read_only_page.locator("summary#id_brand").focus()
    read_only_page.keyboard.press("Enter")
    read_only_page.evaluate("document.querySelector('#id_cities_wrapper').open = true")
    for wrapper in ("#id_brand_wrapper", "#id_cities_wrapper"):
        expect(read_only_page.locator(wrapper)).not_to_have_attribute("open", "")
        expect(read_only_page.locator(f"{wrapper} [x-ref=panel]")).to_be_hidden()
    assert root.evaluate("el => el.querySelector('input[type=hidden]').matches(':disabled')")


def _add_project_dropdown(page):
    """A project's own DaisyUI dropdown next to the formwork widgets."""
    page.evaluate("""() => {
        const host = document.createElement('div');
        host.innerHTML = `
            <details class="dropdown" id="project_menu" open>
                <summary>Menu</summary>
                <div class="dropdown-content"><input id="project_input"></div>
            </details>`;
        document.body.append(host);
    }""")


def test_project_dropdown_input_keeps_its_focus_ring(dropdowns_page):
    _add_project_dropdown(dropdowns_page)
    dropdowns_page.locator("#project_input").focus()
    outline = dropdowns_page.locator("#project_input").evaluate("el => getComputedStyle(el).outlineStyle")
    assert outline != "none"


def test_project_details_dropdown_gets_no_click_overlay(dropdowns_page):
    _add_project_dropdown(dropdowns_page)
    position = dropdowns_page.locator("#project_menu > summary").evaluate(
        "el => getComputedStyle(el, '::before').position",
    )
    assert position != "fixed"


_LAZY_PARTS = """() => [...document.querySelectorAll('[data-formwork-lazy]')].map((root) => ({
    started: root._x_dataStack !== undefined,
    text: root.innerText,
    parts: [root, ...root.querySelectorAll('*')].filter((el) => el.getClientRects().length).map((el) => {
        const box = el.getBoundingClientRect();
        const style = getComputedStyle(el);
        const edges = [box.x, box.y, box.width, box.height].map((n) => Math.round(n * 2) / 2);
        return [el.tagName, ...edges, style.color, style.backgroundColor, style.borderColor].join(' ');
    }),
}))"""


@pytest.mark.usefixtures("live_server")
@pytest.mark.parametrize(
    "gallery", ["select_page", "select_multiple_page", "dropdowns_page", "new_widgets_page", "complex_page"]
)
def test_widgets_start_on_first_use_without_a_shift(request, gallery):
    """A dropdown or date picker starts on first use and looks the same before as after."""
    gallery_page = request.getfixturevalue(gallery)
    before = gallery_page.evaluate(_LAZY_PARTS)
    gallery_page.evaluate("""() => {
        for (const root of document.querySelectorAll('[data-formwork-lazy]')) {
            root.dispatchEvent(new Event('formwork:start'));
        }
        return new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
    }""")
    after = gallery_page.evaluate(_LAZY_PARTS)
    assert before
    assert not any(widget["started"] for widget in before)
    assert all(widget["started"] for widget in after)
    assert [{**widget, "started": True} for widget in before] == after


_FRUIT = [("a", "Apple"), ("b", "Banana"), ("bl", "Blueberry"), ("c", "Cherry"), ("p", "Peach")]


class _FruitForm(FormworkForm):
    one = forms.ChoiceField(choices=_FRUIT, widget=Select)
    many = forms.MultipleChoiceField(choices=_FRUIT, widget=SelectMultiple)


@pytest.mark.parametrize("name", ["one", "many"])
def test_letters_home_and_end_move_in_a_list_without_a_search(morph_page, name):
    morph_page.open(_FruitForm)
    keyboard = morph_page.page.keyboard
    trigger = morph_page.page.locator(f"summary#id_{name}")
    active = morph_page.page.locator(f"#id_{name}_wrapper li.highlighted")
    trigger.focus()
    keyboard.press("b")
    expect(active).to_have_text("Banana")
    keyboard.press("b")
    expect(active).to_have_text("Blueberry")
    keyboard.press("End")
    expect(active).to_have_text("Peach")
    keyboard.press("Home")
    expect(active).to_have_text("Apple")
    morph_page.page.wait_for_timeout(800)
    keyboard.type("bl")
    expect(active).to_have_text("Blueberry")
    keyboard.press("Enter")
    expect(trigger).to_contain_text("Blueberry")


class _MethodForm(FormworkForm):
    methods = forms.MultipleChoiceField(
        choices=[("toString", "To string"), ("valueOf", "Value of")], widget=SelectMultiple
    )


def test_an_option_named_like_an_object_method_starts_unselected(morph_page):
    morph_page.open(_MethodForm)
    panel = _open(morph_page.page, "id_methods")
    expect(panel.locator("input:checked")).to_have_count(0)
    panel.get_by_text("To string").click()
    expect(panel.locator("input:checked")).to_have_count(1)
    expect(morph_page.page.locator("summary#id_methods")).to_contain_text("To string")


_LONG = [("long", "A label that is a good deal longer than the screen of a phone is wide"), ("b", "Short")]


class _LongForm(FormworkForm):
    select = forms.ChoiceField(choices=_LONG, widget=Select)
    multiple = forms.MultipleChoiceField(choices=_LONG, widget=SelectMultiple)
    combo = forms.CharField(widget=ComboBox(suggestions=[label for _, label in _LONG]))
    floating = forms.ChoiceField(choices=_LONG, widget=Select(attrs={"placeholder": "Kind"}, floating=True))


def test_a_long_option_does_not_make_a_widget_wider_than_its_field(morph_page):
    morph_page.open(_LongForm)
    morph_page.page.set_viewport_size({"width": 320, "height": 700})
    morph_page.page.locator("form").evaluate("el => { el.style.width = '260px'; }")
    for name in ("select", "multiple", "combo", "floating"):
        widget = morph_page.page.locator(f"#id_{name}")
        too_wide = widget.evaluate(
            "el => el.getBoundingClientRect().right - el.closest('fieldset').getBoundingClientRect().right"
        )
        assert too_wide <= 0.5, name
