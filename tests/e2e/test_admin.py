"""E2e tests for the admin's changelist filters, selection, columns and imports, and its inline rows."""

import io
import re
from functools import partial
from urllib.parse import parse_qs

import django_filters
import pytest
from admin_app.admin import ItemAdmin, LowStockFilter, PartInline, ReviewInline, TagAdmin
from admin_app.models import Category, Item, Part, Review, Tag
from django import forms
from django.contrib.admin import EmptyFieldListFilter, ShowFacets
from django.core.exceptions import PermissionDenied
from django.db.models import ForeignKey
from django.utils import timezone
from django.utils.html import format_html
from PIL import Image
from playwright.sync_api import expect

from django_formwork import FormworkModelForm
from django_formwork.admin import VERTICAL, ActionLocation, ModelAdmin, TabularInline, action, site, slot
from django_formwork.search import SEARCH_PAGE_SIZE

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def admin_page(page, live_server, settings, _e2e_settings, django_user_model):
    settings.ROOT_URLCONF = "admin_app.urls"
    django_user_model.objects.create_superuser("ada", password="pw-12345")
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on("console", lambda msg: errors.append(msg.text) if msg.type in {"error", "warning"} else None)
    page.goto(f"{live_server.url}/admin/login/")
    page.fill("[name=username]", "ada")
    page.fill("[name=password]", "pw-12345")
    page.click("button[type=submit]")
    expect(page).to_have_url(f"{live_server.url}/admin/")
    page.errors = errors
    return page


@pytest.fixture
def kitchen():
    return Category.objects.create(name="Kitchen", slug="kitchen")


@pytest.mark.usefixtures("_e2e_settings")
def test_the_login_card_sits_in_the_middle_of_the_window_with_the_logo_in_view_above_it(page, live_server, settings):
    settings.ROOT_URLCONF = "admin_app.urls"
    page.set_viewport_size({"width": 1280, "height": 900})
    page.goto(f"{live_server.url}/admin/login/")
    logo = page.locator("main > :first-child")
    card = page.locator("main .card")

    box = card.bounding_box()
    assert box["y"] + box["height"] / 2 == pytest.approx(450, abs=1)
    assert logo.bounding_box()["y"] + logo.bounding_box()["height"] < box["y"]

    page.set_viewport_size({"width": 1280, "height": 480})
    assert logo.bounding_box()["y"] >= 0
    assert logo.bounding_box()["y"] + logo.bounding_box()["height"] < card.bounding_box()["y"]


def test_selection_works_after_a_search_swap(admin_page, live_server, kitchen):
    for name in ("Kettle", "Toaster", "Kettle lid"):
        Item.objects.create(name=name, category=kitchen)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")

    admin_page.locator("[data-search] input:not([type=hidden])").fill("kettle")
    expect(admin_page).to_have_url(re.compile(r"\?q=kettle$"))
    expect(admin_page.locator("#changelist tbody tr")).to_have_count(2)
    admin_page.locator("#changelist tbody input[type=checkbox]").first.click()

    expect(admin_page.locator("#changelist-actions")).to_contain_text("1 selected")
    assert admin_page.errors == []


def test_a_sorted_list_starts_with_nothing_selected(admin_page, live_server, kitchen):
    for name in ("Kettle", "Toaster"):
        Item.objects.create(name=name, category=kitchen)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    admin_page.locator("#changelist tbody input[type=checkbox]").first.click()
    expect(admin_page.locator("#changelist-actions")).to_contain_text("1 selected")

    admin_page.locator("#changelist-table thead a", has_text="Name").click()

    expect(admin_page).to_have_url(re.compile(r"\?o="))
    expect(admin_page.locator("#changelist tbody input[type=checkbox]:checked")).to_have_count(0)
    expect(admin_page.locator("#changelist-actions")).to_contain_text("0 selected")
    assert admin_page.errors == []


def test_a_search_says_what_the_list_shows_in_the_same_live_region(admin_page, live_server, kitchen):
    for name in ("Kettle", "Toaster"):
        Item.objects.create(name=name, category=kitchen)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    status = admin_page.locator("#changelist-status")
    expect(status).to_have_text("2 results")
    region = status.element_handle()

    admin_page.locator("[data-search] input:not([type=hidden])").fill("kettle")
    expect(status).to_have_text("1 result")
    admin_page.locator("[data-search] input:not([type=hidden])").fill("nothing")
    expect(status).to_have_text("No items found")

    assert region.evaluate("region => region.isConnected")
    expect(admin_page.locator("#changelist tbody input[type=checkbox]")).to_have_count(0)
    assert admin_page.errors == []


@pytest.mark.parametrize("name", ["Account", "Export", "More filters", "Actions"])
def test_a_menu_button_says_whether_its_menu_is_open(admin_page, live_server, kitchen, name):
    Item.objects.create(name="Kettle", category=kitchen)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    admin_page.locator("#changelist tbody input[type=checkbox]").first.click()
    button = admin_page.get_by_role("button", name=name, exact=True)
    expect(button).to_have_attribute("aria-expanded", "false")

    button.click()
    expect(button).to_have_attribute("aria-expanded", "true")
    admin_page.keyboard.press("Tab")
    expect(button).to_have_attribute("aria-expanded", "true")

    admin_page.locator("h1").click()
    expect(button).to_have_attribute("aria-expanded", "false")
    assert admin_page.errors == []


def test_a_menu_that_stays_open_through_a_filter_change_still_says_so(admin_page, live_server, kitchen, monkeypatch):
    monkeypatch.setattr(site.get_model_admin(Item), "show_facets", ShowFacets.ALLOW)
    Item.objects.create(name="Kettle", category=kitchen)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    button = admin_page.get_by_role("button", name="More filters")
    button.click()

    admin_page.get_by_label("Show counts").check()

    expect(admin_page).to_have_url(re.compile("_facets=True"))
    expect(admin_page.get_by_label("Show counts")).to_be_visible()
    expect(button).to_have_attribute("aria-expanded", "true")
    assert admin_page.errors == []


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_a_contrast_theme_keeps_the_icons(admin_page, live_server, kitchen, scheme):
    Item.objects.create(name="Kettle", category=kitchen, is_featured=True)
    admin_page.emulate_media(forced_colors="active", color_scheme=scheme)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")

    for icon in (
        admin_page.locator("#changelist-table tbody .icon-circle-check"),
        admin_page.locator("h1 ~ button .icon"),
    ):
        shot = Image.open(io.BytesIO(icon.screenshot())).convert("L")
        darkest, lightest = shot.getextrema()
        assert lightest - darkest > 100


def test_a_page_size_picked_under_the_list_stays_through_a_search(admin_page, live_server, kitchen, monkeypatch):
    item_admin = site.get_model_admin(Item)
    monkeypatch.setattr(item_admin, "list_per_page", 1)
    monkeypatch.setattr(item_admin, "list_per_page_options", (2,))
    for name in ("Kettle", "Toaster", "Kettle lid"):
        Item.objects.create(name=name, category=kitchen)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    rows = admin_page.locator("#changelist tbody tr")
    expect(rows).to_have_count(1)

    admin_page.get_by_label("Rows per page").click()
    admin_page.get_by_role("option", name="2", exact=True).click()
    expect(admin_page).to_have_url(re.compile(r"\?per_page=2$"))
    expect(rows).to_have_count(2)

    admin_page.locator("[data-search] input:not([type=hidden])").fill("kettle")
    expect(admin_page).to_have_url(re.compile(r"\?(?=.*q=kettle)(?=.*per_page=2)"))
    expect(rows).to_have_count(2)
    assert admin_page.errors == []


def test_a_date_filter_preset_filters_the_list(admin_page, live_server, kitchen):
    today = timezone.localdate()
    Item.objects.create(name="Kettle", category=kitchen, released=today)
    Item.objects.create(name="Toaster", category=kitchen, released=today.replace(year=today.year - 1))
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")

    admin_page.get_by_role("button", name="More filters").click()
    admin_page.get_by_role("menuitem", name="Released").click()
    admin_page.get_by_role("button", name="This year").click()

    first, after = today.replace(month=1, day=1), today.replace(year=today.year + 1, month=1, day=1)
    expect(admin_page).to_have_url(re.compile(rf"\?released__gte={first}&released__lt={after}$"))
    expect(admin_page.locator("#changelist tbody tr")).to_have_count(1)
    expect(admin_page.locator("#changelist tbody")).to_contain_text("Kettle")
    assert admin_page.errors == []


def test_a_filter_value_narrows_the_list_until_clear_in_the_menu_resets_it(
    admin_page, live_server, kitchen, monkeypatch
):
    monkeypatch.setattr(site.get_model_admin(Item), "list_filter", [django_filters.RangeFilter(field_name="quantity")])
    monkeypatch.setattr(site.get_model_admin(Item), "show_facets", ShowFacets.NEVER)
    Item.objects.create(name="Kettle", category=kitchen, quantity=5)
    Item.objects.create(name="Toaster", category=kitchen, quantity=40)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    rows = admin_page.locator("#changelist tbody tr")
    at_least = admin_page.locator("[name=quantity__gte]")
    marked = admin_page.locator("[data-filter=quantity].formwork-dirty")
    options = admin_page.get_by_role("button", name="Filter options")
    clear = admin_page.get_by_role("link", name="Clear all filters")
    options.click()
    expect(clear).to_have_attribute("aria-disabled", "true")

    at_least.fill("10")
    at_least.blur()

    expect(admin_page).to_have_url(re.compile(r"\?quantity__gte=10$"))
    expect(rows).to_have_count(1)
    expect(marked).to_be_visible()
    options.click()
    expect(clear).to_have_attribute("href", "/admin/admin_app/item/")

    clear.click()
    expect(admin_page).to_have_url(f"{live_server.url}/admin/admin_app/item/")
    expect(rows).to_have_count(2)
    expect(at_least).to_have_value("")
    expect(marked).to_have_count(0)
    expect(clear).to_be_hidden()
    options.click()
    expect(clear).to_have_attribute("aria-disabled", "true")
    assert admin_page.errors == []


def expect_filters(page, *labels):
    """The filters in the search row, in order."""
    row = page.locator("#changelist-filter-bar [data-filter]:visible")
    expect(row).to_have_text([re.compile(rf"^\s*{label}") for label in labels])


def test_a_filter_picked_from_more_opens_in_the_row_and_stays_while_it_has_a_value(admin_page, live_server, kitchen):
    Item.objects.create(name="Kettle", category=kitchen, quantity=5)
    Item.objects.create(name="Toaster", category=kitchen, quantity=40)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    more = admin_page.get_by_role("button", name="More filters")
    expect_filters(admin_page, "Status", "Category")
    expect(more.locator("[data-more-count]")).to_have_text("4")

    more.click()
    admin_page.get_by_role("menuitem", name="Stock").click()

    expect(admin_page.locator("#id_stock_wrapper")).to_have_attribute("open", "")
    expect_filters(admin_page, "Status", "Stock")
    expect(more.locator("[data-more-count]")).to_have_text("4")

    admin_page.get_by_role("option", name="Low", exact=True).click()
    expect(admin_page).to_have_url(re.compile(r"\?stock=low$"))
    expect(admin_page.locator("#changelist tbody tr")).to_have_count(1)
    expect_filters(admin_page, "Status", "Stock")

    more.click()
    admin_page.get_by_role("link", name="Clear all filters").click()
    expect(admin_page).to_have_url(f"{live_server.url}/admin/admin_app/item/")
    expect_filters(admin_page, "Status", "Category")

    admin_page.go_back()
    expect(admin_page).to_have_url(re.compile(r"\?stock=low$"))
    expect_filters(admin_page, "Status", "Stock")
    assert admin_page.errors == []


@pytest.mark.parametrize("leave", ["pointer", "keyboard"])
def test_an_empty_filter_picked_from_more_stays_in_the_row_while_it_has_the_focus(
    admin_page, live_server, kitchen, leave
):
    Item.objects.create(name="Kettle", category=kitchen)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")

    admin_page.get_by_role("button", name="More filters").click()
    admin_page.get_by_role("menuitem", name="Tags").click()
    expect(admin_page.locator("#id_tags__id__exact_wrapper")).to_have_attribute("open", "")
    admin_page.set_viewport_size({"width": 1300, "height": 720})
    admin_page.evaluate("() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))")
    expect_filters(admin_page, "Status", "Tags")

    admin_page.keyboard.press("Escape")
    if leave == "pointer":
        admin_page.locator("h1").click()
    else:
        admin_page.keyboard.press("Tab")

    expect_filters(admin_page, "Status", "Category")
    assert admin_page.errors == []


def test_a_wide_list_shows_three_filters_and_a_narrower_one_shows_those_that_fit(admin_page, live_server, kitchen):
    Item.objects.create(name="Kettle", category=kitchen)
    admin_page.set_viewport_size({"width": 1920, "height": 720})
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    bar = admin_page.locator("#changelist-filter-bar")
    waiting = admin_page.get_by_role("button", name="More filters").locator("[data-more-count]")
    expect_filters(admin_page, "Status", "Category", "Is featured")
    expect(waiting).to_have_text("3")

    admin_page.set_viewport_size({"width": 1300, "height": 720})
    expect_filters(admin_page, "Status", "Category")
    expect(waiting).to_have_text("4")
    expect(bar).not_to_have_attribute("data-stacked", "")
    assert admin_page.errors == []


@pytest.mark.parametrize(
    ("query", "labels"),
    [
        ("?stock=low", ["Status", "Category", "Stock"]),
        (
            "?status__exact=active&is_featured__exact=1&released__gte=2026-01-01&stock=low",
            ["Status", "Is featured", "Released", "Stock"],
        ),
        ("?tags__id__exact=999", ["Status", "Category", "Tags"]),
    ],
)
def test_a_wide_list_shows_every_filter_with_a_value_and_fills_the_row_up_to_three(
    admin_page, live_server, kitchen, query, labels
):
    Item.objects.create(name="Kettle", category=kitchen)
    admin_page.set_viewport_size({"width": 1920, "height": 720})
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/{query}")

    expect_filters(admin_page, *labels)
    assert admin_page.errors == []


def test_a_filter_with_a_long_option_keeps_its_width(admin_page, live_server):
    Item.objects.create(name="Kettle", category=Category.objects.create(name="Kitchen and household appliances"))
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    category = admin_page.locator("#changelist-filter-bar [data-filter=category__id__exact]")
    trigger = category.locator("summary")
    expect(trigger).to_be_visible()

    assert trigger.bounding_box()["width"] <= category.bounding_box()["width"]
    assert admin_page.errors == []


def test_a_narrow_list_gives_the_filters_a_row_of_their_own(admin_page, live_server, kitchen):
    Item.objects.create(name="Kettle", category=kitchen)
    admin_page.set_viewport_size({"width": 390, "height": 800})
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    bar = admin_page.locator("#changelist-filter-bar")
    expect(bar).to_have_attribute("data-stacked", "")
    search = bar.locator("[data-search]").bounding_box()
    below = search["y"] + search["height"]

    assert bar.get_by_role("button", name="More filters").bounding_box()["y"] < below
    assert bar.get_by_role("link", name="Add item").bounding_box()["y"] < below
    assert bar.locator("[data-filter=status__exact]").bounding_box()["y"] >= below
    assert admin_page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    assert admin_page.errors == []


MANY_FILTERS = [
    "status",
    "category",
    "is_featured",
    "released",
    LowStockFilter,
    "tags",
    "available_from",
    ("website", EmptyFieldListFilter),
    ("notes", EmptyFieldListFilter),
    django_filters.RangeFilter(field_name="quantity"),
    django_filters.RangeFilter(field_name="price"),
]


def test_the_more_menu_finds_a_filter_by_name_and_enter_puts_it_in_the_row(
    admin_page, live_server, kitchen, monkeypatch
):
    monkeypatch.setattr(site.get_model_admin(Item), "list_filter", MANY_FILTERS)
    Item.objects.create(name="Kettle", category=kitchen)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    found = admin_page.get_by_role("menu", name="More filters").get_by_role("menuitem")

    admin_page.get_by_role("button", name="More filters").click()
    find = admin_page.get_by_role("searchbox", name="Find a filter")
    expect(find).to_be_focused()
    find.fill("zz")
    expect(found).to_have_count(0)
    expect(admin_page.get_by_text("No filter matches.")).to_be_visible()

    find.fill("pri")
    expect(found).to_have_text(["Price"])
    find.press("Enter")

    expect(admin_page.locator("[name=price__gte]")).to_be_focused()
    expect_filters(admin_page, "Status", "Price")
    assert admin_page.errors == []


def test_a_list_whose_filters_all_fit_keeps_the_counts_switch_behind_an_options_button(
    admin_page, live_server, kitchen, monkeypatch
):
    monkeypatch.setattr(site.get_model_admin(Item), "list_filter", ["status", "is_featured"])
    Item.objects.create(name="Kettle", category=kitchen, status="active")
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    options = admin_page.get_by_role("button", name="Filter options")
    expect(admin_page.get_by_role("button", name="More filters")).to_have_count(0)

    options.click()
    admin_page.get_by_label("Show counts").check()

    expect(admin_page).to_have_url(re.compile(r"\?_facets=True$"))
    expect(options).to_be_visible()
    expect(options.locator("[data-more-count]")).to_be_hidden()
    admin_page.locator("#id_status__exact").click()
    expect(admin_page.get_by_role("option", name="Active")).to_contain_text("1")
    assert admin_page.errors == []


def test_the_filters_fit_the_row_in_the_first_frame(admin_page, live_server, kitchen):
    """A held admin.js keeps the page from DOMContentLoaded, as a slow connection does."""
    Item.objects.create(name="Kettle", category=kitchen)
    held = []

    def hold(route):
        held.append(route)

    admin_page.route("**/formwork_admin/admin.js", hold)
    admin_page.add_init_script(
        """requestAnimationFrame(() => setTimeout(() => {
            const filters = [...document.querySelectorAll("#changelist-filter-bar [data-filter]")];
            window.firstFrame = filters.filter((filter) => filter.checkVisibility()).length;
        }))"""
    )

    admin_page.goto(f"{live_server.url}/admin/admin_app/item/", wait_until="commit")
    admin_page.wait_for_function("window.firstFrame !== undefined")
    first_frame = admin_page.evaluate("window.firstFrame")
    for route in held:
        route.continue_()
    admin_page.wait_for_load_state()

    assert first_frame == 2
    expect_filters(admin_page, "Status", "Category")
    assert admin_page.errors == []


def test_a_page_that_stops_parsing_inside_the_more_menu_fits_the_filters_without_an_error(
    admin_page, live_server, kitchen
):
    """A script held inside the More menu lets the next frame come before the parser reaches the menu's count."""
    Item.objects.create(name="Kettle", category=kitchen)
    url = f"{live_server.url}/admin/admin_app/item/"
    held = []

    def stop_in_more(route):
        response = route.fetch()
        body = response.text().replace("data-filter-more>", 'data-filter-more><script src="/held.js"></script>', 1)
        route.fulfill(response=response, body=body)

    def hold(route):
        held.append(route)

    admin_page.route(url, stop_in_more)
    admin_page.route("**/held.js", hold)
    admin_page.goto(url, wait_until="commit")
    admin_page.wait_for_function("document.querySelector('[data-filter-more] script')", polling=50)
    for route in held:
        route.fulfill(body="", content_type="text/javascript")
    admin_page.wait_for_load_state()

    expect_filters(admin_page, "Status", "Category")
    assert admin_page.errors == []


def test_a_list_that_a_link_loads_shows_only_the_filters_that_fit_from_its_first_frame(
    admin_page, live_server, kitchen
):
    Item.objects.create(name="Kettle", category=kitchen)
    admin_page.goto(f"{live_server.url}/admin/")
    admin_page.evaluate("""() => {
        window.filters = [];
        const sample = () => {
            const filters = [...document.querySelectorAll("#changelist-filter-bar [data-filter]")];
            if (filters.length) window.filters.push(filters.filter((filter) => filter.checkVisibility()).length);
            requestAnimationFrame(sample);
        };
        requestAnimationFrame(sample);
        window.swapped = new Promise((resolve) => document.addEventListener("htmx:after:swap", resolve, { once: true }));
    }""")

    model_list(admin_page).get_by_role("link", name="Items").click()

    admin_page.evaluate(
        "window.swapped.then(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))))"
    )
    expect_filters(admin_page, "Status", "Category")
    assert set(admin_page.evaluate("window.filters")) == {2}
    assert admin_page.errors == []


def test_info_dialog_keeps_its_content_after_a_search_swap(admin_page, live_server, kitchen):
    Item.objects.create(name="Kettle", category=kitchen)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    info = admin_page.get_by_role("button", name="About items")
    body = admin_page.locator("#changelist-info-body")
    info.click()
    expect(body).to_contain_text("Rows")
    admin_page.keyboard.press("Escape")

    admin_page.locator("[data-search] input:not([type=hidden])").fill("kettle")
    expect(admin_page).to_have_url(re.compile(r"\?q=kettle$"))
    info.click()

    expect(body).to_contain_text("Rows")
    assert admin_page.errors == []


def test_columns_that_do_not_fit_hide_behind_a_toggle(admin_page, live_server, kitchen):
    Item.objects.create(name="Kettle", category=kitchen)
    admin_page.set_viewport_size({"width": 480, "height": 800})
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    released = admin_page.locator("#changelist-table thead th", has_text="Released")
    toggle = admin_page.locator("#changelist-table [data-col-toggle] button")
    expect(released).to_be_hidden()
    expect(admin_page.locator("#changelist-table thead th", has_text="Name")).to_be_visible()
    expect(toggle).to_have_attribute("title", re.compile("Released"))

    toggle.click()
    expect(released).to_be_visible()
    expect(toggle).to_have_attribute("aria-expanded", "true")

    admin_page.reload()
    expect(released).to_be_visible()

    toggle.click()
    expect(released).to_be_hidden()
    expect(toggle).to_have_attribute("aria-expanded", "false")
    assert admin_page.errors == []


def test_a_header_help_tip_opens_over_the_column_toggle_inside_the_list(admin_page, live_server, kitchen, monkeypatch):
    for name in ("name", "category", "status", "price", "quantity"):
        monkeypatch.setattr(
            Item._meta.get_field(name), "help_text", "As printed on the shelf label and in the catalog."
        )
    Item.objects.create(name="Kettle", category=kitchen)
    admin_page.set_viewport_size({"width": 480, "height": 800})
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    expect(admin_page.locator("#changelist-table [data-col-toggle] button")).to_be_visible()
    tip = admin_page.locator("#changelist-table thead th[data-col]:visible").last.locator(".formwork-help-tip")

    tip.locator(".icon-info").hover()

    content = tip.locator(".tooltip-content")
    expect(content).to_have_css("opacity", "1")
    box = admin_page.locator("#changelist-scroll").bounding_box()
    rect = content.bounding_box()
    assert box["x"] <= rect["x"]
    assert rect["x"] + rect["width"] <= box["x"] + box["width"]
    end = [rect["x"] + rect["width"] - 4, rect["y"] + rect["height"] / 2]
    on_top = "(el, [x, y]) => { el.style.pointerEvents = 'auto'; return el.contains(document.elementFromPoint(x, y)); }"
    assert content.evaluate(on_top, end)
    assert admin_page.errors == []


def test_a_sort_keeps_the_fit_and_leaves_the_pinned_columns_rules_alone(admin_page, live_server, kitchen):
    """A change to the pins' rules restyles every cell, so measuring the sorted rows keeps them."""
    for name in ("Kettle", "Toaster"):
        Item.objects.create(name=name, category=kitchen)
    admin_page.set_viewport_size({"width": 480, "height": 800})
    admin_page.add_init_script("""
        window.pinWrites = 0;
        const replace = CSSStyleSheet.prototype.replaceSync;
        CSSStyleSheet.prototype.replaceSync = function (text) {
            if (text.includes("inset-inline-start")) window.pinWrites += 1;
            return replace.call(this, text);
        };
    """)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    name = admin_page.locator("#changelist-table > tbody > tr > td[data-field=name]").first
    released = admin_page.locator("#changelist-table thead th", has_text="Released")
    expect(name).to_have_text("Toaster")
    expect(released).to_be_hidden()
    writes = admin_page.evaluate("window.pinWrites")

    admin_page.locator("#changelist-table thead a", has_text="Name").click()

    expect(name).to_have_text("Kettle")
    expect(released).to_be_hidden()
    expect(name).to_have_css("position", "sticky")
    assert admin_page.evaluate("window.pinWrites") == writes
    assert admin_page.errors == []


def test_a_cell_that_a_script_widens_before_the_page_loads_fits_the_columns_again(admin_page, live_server, kitchen):
    """A script that fills a cell after the table is parsed gets the columns fitted to it on load."""
    Item.objects.create(name="Kettle", category=kitchen)
    admin_page.set_viewport_size({"width": 1280, "height": 800})
    url = f"{live_server.url}/admin/admin_app/item/"
    released = admin_page.locator("#changelist-table thead th", has_text="Released")
    admin_page.goto(url)
    expect(released).to_be_visible()
    script = "<script>document.querySelector('#changelist-table > tbody a').textContent = 'K'.repeat(160);</script>"

    def widen(route):
        response = route.fetch()
        route.fulfill(response=response, body=response.text().replace("</body>", f"{script}</body>"))

    admin_page.route(url, widen)
    admin_page.goto(url)

    expect(released).to_be_hidden()
    assert admin_page.errors == []


def test_a_font_loaded_mid_parse_waits_for_the_whole_table(admin_page, live_server, kitchen):
    for name in ("Kettle", "Toaster"):
        Item.objects.create(name=name, category=kitchen)
    admin_page.set_viewport_size({"width": 1280, "height": 800})
    url = f"{live_server.url}/admin/admin_app/item/"
    admin_page.add_init_script("""
        window.partial = 0;
        const replace = CSSStyleSheet.prototype.replaceSync;
        CSSStyleSheet.prototype.replaceSync = function (text) {
            if (text.startsWith("#changelist-table { width: 0 }") && !document.getElementById("changelist-footer")) {
                window.partial += 1;
            }
            return replace.call(this, text);
        };
    """)
    script = "<script>document.fonts.dispatchEvent(new Event('loadingdone'));</script>"

    def font_loads(route):
        text = route.fetch().text()
        end = text.index("</tbody>", text.index('id="changelist-row-0"')) + len("</tbody>")
        route.fulfill(body=text[:end] + script + text[end:], content_type="text/html")

    admin_page.route(url, font_loads)
    admin_page.goto(url)

    expect(admin_page.locator("#changelist-table thead th", has_text="Released")).to_be_visible()
    assert admin_page.evaluate("window.partial") == 0
    assert admin_page.errors == []


def test_a_saved_row_that_widens_a_column_fits_the_columns_again(admin_page, live_server, kitchen):
    """No frame after the save shows the table wider than its box."""
    item = Item.objects.create(name="Kettle", category=kitchen, quantity=3)
    admin_page.set_viewport_size({"width": 1280, "height": 800})
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    released = admin_page.locator("#changelist-table thead th", has_text="Released")
    expect(released).to_be_visible()
    admin_page.evaluate("""() => {
        window.overflows = [];
        const sample = () => {
            const box = document.getElementById("changelist-scroll");
            window.overflows.push(box.querySelector("table").getBoundingClientRect().width > box.clientWidth + 1);
            requestAnimationFrame(sample);
        };
        requestAnimationFrame(sample);
    }""")
    admin_page.locator("#changelist-table [data-editable] input").first.fill("4")
    Item.objects.filter(pk=item.pk).update(name="K" * 60)

    admin_page.locator("[data-save-bar]").get_by_role("button", name="Save", exact=True).click()

    expect(admin_page.locator("#changelist-table > tbody a").first).to_have_text("K" * 60)
    expect(released).to_be_hidden()
    assert True not in admin_page.evaluate("window.overflows")
    assert admin_page.errors == []


def test_a_list_that_a_link_loads_shows_only_the_columns_that_fit_from_its_first_frame(
    admin_page, live_server, kitchen
):
    """No frame of the crossfade to the list shows a column that then hides."""
    Item.objects.create(name="Kettle", category=kitchen)
    admin_page.set_viewport_size({"width": 480, "height": 800})
    admin_page.goto(f"{live_server.url}/admin/")
    admin_page.evaluate("""() => {
        window.columns = [];
        const sample = () => {
            const cells = document.querySelectorAll("#changelist-table > thead > tr > th");
            if (cells.length) window.columns.push([...cells].filter((cell) => cell.checkVisibility()).length);
            requestAnimationFrame(sample);
        };
        requestAnimationFrame(sample);
        window.swapped = new Promise((resolve) => document.addEventListener("htmx:after:swap", resolve, { once: true }));
    }""")
    admin_page.locator("label.drawer-button").click()

    model_list(admin_page).get_by_role("link", name="Items").click()

    admin_page.evaluate(
        "window.swapped.then(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))))"
    )
    expect(admin_page.locator("#changelist-table thead th", has_text="Released")).to_be_hidden()
    assert len(set(admin_page.evaluate("window.columns"))) == 1
    assert admin_page.errors == []


def test_changed_cells_are_counted_above_the_list_until_discarded(admin_page, live_server, kitchen):
    for name in ("Kettle", "Toaster"):
        Item.objects.create(name=name, category=kitchen, quantity=3)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    bar = admin_page.locator("[data-save-bar]")
    count = bar.locator("[data-change-count]")
    save = bar.get_by_role("button", name="Save", exact=True)
    discard = bar.get_by_role("button", name="Discard")
    quantities = admin_page.locator("#changelist-table [data-editable] input")
    expect(count).to_have_text("0")
    expect(save).to_be_disabled()
    expect(discard).to_be_disabled()

    quantities.nth(0).fill("5")
    quantities.nth(1).fill("7")
    expect(count).to_have_text("2")
    expect(save).to_be_enabled()
    expect(admin_page.locator("#changelist-table td.formwork-dirty")).to_have_count(2)

    quantities.nth(1).fill("3")
    expect(count).to_have_text("1")

    discard.click()
    expect(count).to_have_text("0")
    expect(save).to_be_disabled()
    expect(quantities.nth(0)).to_have_value("3")
    expect(admin_page.locator("#changelist-table td.formwork-dirty")).to_have_count(0)
    assert admin_page.errors == []


def quantity(page, name):
    return page.locator("#changelist-table tbody", has_text=name).locator("[data-editable] input")


def test_an_edit_made_while_the_list_saves_stays_marked_and_goes_out_with_the_next_save(
    admin_page, live_server, kitchen
):
    for name in ("Kettle", "Lamp", "Toaster"):
        Item.objects.create(name=name, category=kitchen, quantity=3)
    url = f"{live_server.url}/admin/admin_app/item/"
    admin_page.goto(url)
    save = admin_page.get_by_role("button", name="Save", exact=True)
    quantity(admin_page, "Kettle").fill("5")
    quantity(admin_page, "Lamp").fill("5")
    routes = hold(admin_page, url)
    with admin_page.expect_request(url):
        save.click()

    quantity(admin_page, "Lamp").fill("3")
    quantity(admin_page, "Toaster").fill("7")
    quantity(admin_page, "Toaster").blur()
    for route in routes:
        route.continue_()
    admin_page.unroute(url)

    expect(admin_page.get_by_role("status").filter(has_text="2 items were changed successfully")).to_be_visible()
    expect(admin_page.locator("[data-change-count]")).to_have_text("2")
    expect(quantity(admin_page, "Lamp")).to_have_value("3")
    expect(quantity(admin_page, "Toaster")).to_have_value("7")
    with admin_page.expect_response(url):
        save.click()
    expect(admin_page.locator("[data-change-count]")).to_have_text("0")
    assert dict(Item.objects.values_list("name", "quantity")) == {"Kettle": 5, "Lamp": 3, "Toaster": 7}
    assert admin_page.errors == []


def test_text_typed_while_a_sort_loads_does_not_reach_the_record_that_takes_the_row(admin_page, live_server, kitchen):
    for name, count in (("Kettle", 1), ("Lamp", 2), ("Toaster", 3)):
        Item.objects.create(name=name, category=kitchen, quantity=count)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/?o=1")
    before = admin_page.locator("#changelist-table tbody").first.inner_text()
    first = admin_page.locator("#changelist-table tbody").first.locator("[data-editable] input")
    routes = hold(admin_page, re.compile(r"\?o="))
    with admin_page.expect_request(re.compile(r"\?o=")):
        admin_page.locator("#changelist-table thead a", has_text="Name").first.click()

    first.fill("9")
    first.press("End")
    for route in routes:
        route.continue_()

    expect(admin_page.locator("#changelist-table tbody").first).not_to_have_text(before)
    admin_page.keyboard.type("0")
    expect(admin_page.locator("[data-change-count]")).to_have_text("0")
    shown = {name: quantity(admin_page, name).input_value() for name in ("Kettle", "Lamp", "Toaster")}
    assert shown == {"Kettle": "1", "Lamp": "2", "Toaster": "3"}
    assert admin_page.errors == []


@pytest.mark.parametrize("deleted", [False, True], ids=["saved", "deleted"])
def test_a_late_answer_to_a_list_save_leaves_the_records_that_a_sort_put_in_its_rows(
    admin_page, live_server, kitchen, deleted
):
    for name, count in (("Kettle", 1), ("Lamp", 2), ("Toaster", 3)):
        Item.objects.create(name=name, category=kitchen, quantity=count)
    url = f"{live_server.url}/admin/admin_app/item/?o=1"
    admin_page.goto(url)
    admin_page.on("dialog", lambda prompt: prompt.accept())
    if deleted:
        Item.objects.get(name="Kettle").delete()
        Item.objects.create(name="Mixer", category=kitchen, quantity=4)
    quantity(admin_page, "Kettle").fill("5")
    routes = hold(admin_page, url)
    with admin_page.expect_request(url):
        admin_page.get_by_role("button", name="Save", exact=True).click()
    admin_page.locator("#changelist-table thead a", has_text="Name").first.click()
    rows = admin_page.locator("#changelist-table tbody tr[data-pk]")
    expect(rows.first).to_contain_text("Toaster")
    quantity(admin_page, "Toaster").fill("8")

    for route in routes:
        route.continue_()

    message = "no longer" if deleted else "was changed successfully"
    expect(admin_page.locator("#changelist-messages")).to_contain_text(message)
    expect(rows).to_have_count(3)
    expect(rows.first).to_contain_text("Toaster")
    expect(quantity(admin_page, "Toaster")).to_have_value("8")
    assert admin_page.errors == []


def test_a_value_put_back_after_a_refused_save_is_not_posted(admin_page, live_server, kitchen):
    for name in ("Kettle", "Lamp"):
        Item.objects.create(name=name, category=kitchen, quantity=3)
    url = f"{live_server.url}/admin/admin_app/item/"
    admin_page.goto(url)
    save = admin_page.get_by_role("button", name="Save", exact=True)
    quantity(admin_page, "Kettle").fill("5")
    admin_page.route(url, lambda route: route.fulfill(status=403))
    save.click()
    expect(admin_page.get_by_text("The server refused the request (error 403).")).to_be_visible()
    admin_page.unroute(url)

    quantity(admin_page, "Kettle").fill("3")
    quantity(admin_page, "Lamp").fill("7")
    lamp = quantity(admin_page, "Lamp").get_attribute("name")
    with admin_page.expect_request(url) as saved:
        save.click()

    assert [name for name in parse_qs(saved.value.post_data) if name.endswith("-quantity")] == [lamp]


@pytest.mark.parametrize("answer", [500, None], ids=["error", "no answer"])
def test_back_to_a_page_that_does_not_come_loads_it_as_a_whole(admin_page, live_server, kitchen, answer):
    item = Item.objects.create(name="Kettle", category=kitchen)
    lists = f"{live_server.url}/admin/admin_app/item/"
    admin_page.goto(lists)
    admin_page.locator("#changelist-table").get_by_role("link", name="Kettle").click()
    expect(admin_page).to_have_url(f"{lists}{item.pk}/change/")

    def fail(route):
        if "hx-history-restore-request" not in route.request.headers:
            route.continue_()
        elif answer:
            route.fulfill(status=answer, body="<body>Broken</body>")
        else:
            route.abort()

    admin_page.route(lists, fail)
    admin_page.evaluate("history.back()")

    expect(admin_page.locator("#changelist-table")).to_contain_text("Kettle")
    expect(admin_page).to_have_url(lists)
    expect(admin_page.locator("[name=name]")).to_have_count(0)


def test_a_form_does_not_post_to_the_page_that_back_still_loads(admin_page, live_server, kitchen):
    item = Item.objects.create(name="Kettle", category=kitchen)
    lists = f"{live_server.url}/admin/admin_app/item/"
    admin_page.goto(lists)
    admin_page.locator("#changelist-table").get_by_role("link", name="Kettle").click()
    expect(admin_page).to_have_url(f"{lists}{item.pk}/change/")
    posts = []
    admin_page.on("request", lambda request: posts.append(request.url) if request.method == "POST" else None)
    routes = hold(admin_page, lists)
    with admin_page.expect_request(lists):
        admin_page.evaluate("history.back()")

    admin_page.locator("[name=name]").evaluate("field => field.form.requestSubmit()")
    for route in routes:
        route.continue_()

    expect(admin_page.locator("#changelist-table")).to_contain_text("Kettle")
    assert posts == []
    assert admin_page.errors == []


def test_a_value_that_the_browser_restores_after_back_counts_as_a_change(admin_page, live_server, kitchen):
    Item.objects.create(name="Kettle", category=kitchen, quantity=3)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    admin_page.on("dialog", lambda prompt: prompt.accept())
    quantity(admin_page, "Kettle").press_sequentially("5")
    restored = quantity(admin_page, "Kettle").input_value()

    admin_page.goto(f"{live_server.url}/admin/admin_app/category/")
    admin_page.go_back()

    expect(quantity(admin_page, "Kettle")).to_have_value(restored)
    expect(admin_page.locator("[data-change-count]")).to_have_text("1")
    admin_page.get_by_role("button", name="Save", exact=True).click()
    expect(admin_page.get_by_role("status").filter(has_text="was changed successfully")).to_be_visible()
    assert Item.objects.get().quantity == int(restored)
    assert admin_page.errors == []


def test_save_as_new_copies_the_rows_of_a_tabular_inline(admin_page, live_server, kitchen, monkeypatch):
    monkeypatch.setattr(site.get_model_admin(Item), "save_as", True)
    kettle = Item.objects.create(name="Kettle", category=kitchen)
    for name in ("Lid", "Base"):
        Part.objects.create(item=kettle, name=name, quantity=2)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/{kettle.pk}/change/")
    admin_page.locator("[name=name]").fill("Kettle copy")

    admin_page.get_by_role("button", name="More ways to save").click()
    admin_page.get_by_role("menuitem", name="Save as new").click()

    expect(admin_page.get_by_role("status").filter(has_text="was added successfully")).to_be_visible()
    copy = Item.objects.get(name="Kettle copy")
    assert sorted(copy.parts.values_list("name", "quantity")) == [("Base", 2), ("Lid", 2)]
    assert admin_page.errors == []


@pytest.mark.parametrize("view", ["change", "list"])
def test_a_form_kept_after_back_still_saves(admin_page, live_server, kitchen, view):
    """Back has changed the address by the time the page asks, and the form posts to the address."""
    item = Item.objects.create(name="Kettle", category=kitchen, quantity=3)
    lists = f"{live_server.url}/admin/admin_app/item/"
    if view == "change":
        admin_page.goto(lists)
        admin_page.locator("#changelist-table").get_by_role("link", name="Kettle").click()
        url = f"{lists}{item.pk}/change/"
        field = admin_page.locator("[name=quantity]")
    else:
        admin_page.goto(f"{live_server.url}/admin/")
        model_list(admin_page).get_by_role("link", name="Items").click()
        url = lists
        field = quantity(admin_page, "Kettle")
    expect(admin_page).to_have_url(url)
    field.fill("5")
    questions = []

    def stay(dialog):
        questions.append(dialog.message)
        dialog.dismiss()

    admin_page.on("dialog", stay)
    with admin_page.expect_event("dialog"):
        admin_page.evaluate("history.back()")

    expect(admin_page).to_have_url(url)
    expect(field).to_have_value("5")
    admin_page.get_by_role("button", name="Save", exact=True).click()
    expect(admin_page.get_by_role("status").filter(has_text="was changed successfully")).to_be_visible()
    item.refresh_from_db()
    assert item.quantity == 5
    assert len(questions) == 1
    assert admin_page.errors == []


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        (500, "The server could not answer the request (error 500)."),
        (403, "The server refused the request (error 403)."),
        (None, "The server did not answer."),
    ],
)
def test_a_list_save_that_fails_keeps_the_changes_and_says_so(admin_page, live_server, kitchen, answer, message):
    Item.objects.create(name="Kettle", category=kitchen, quantity=3)
    url = f"{live_server.url}/admin/admin_app/item/"
    admin_page.goto(url)
    quantity(admin_page, "Kettle").fill("5")
    save = admin_page.get_by_role("button", name="Save", exact=True)
    admin_page.route(url, lambda route: route.fulfill(status=answer, body="<h1>Oh</h1>") if answer else route.abort())

    save.click()

    alert = admin_page.locator("#changelist-messages").get_by_role("alert")
    expect(alert).to_contain_text(message)
    expect(alert).to_contain_text("Your changes are still on this page, but they are not saved.")
    expect(quantity(admin_page, "Kettle")).to_have_value("5")
    admin_page.unroute(url)
    save.click()
    expect(admin_page.get_by_role("status").filter(has_text="was changed successfully")).to_be_visible()
    expect(alert).to_have_count(0)
    assert Item.objects.get().quantity == 5


def test_a_failed_search_keeps_the_rows_and_can_run_again(admin_page, live_server, kitchen):
    for name in ("Kettle", "Toaster"):
        Item.objects.create(name=name, category=kitchen)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    search = admin_page.locator("[data-search] input:not([type=hidden])")
    rows = admin_page.locator("#changelist tbody tr")
    admin_page.route("**/item/?q=*", lambda route: route.fulfill(status=500, body="<h1>Oh</h1>"))

    search.fill("kettle")

    expect(admin_page.locator("#changelist").get_by_role("alert")).to_contain_text("(error 500)")
    expect(rows).to_have_count(2)
    admin_page.unroute("**/item/?q=*")
    search.press("Enter")
    expect(rows).to_have_count(1)


def test_a_search_that_the_user_calls_off_goes_back_to_the_text_of_the_rows_on_screen(admin_page, live_server, kitchen):
    for name in ("Kettle", "Toaster"):
        Item.objects.create(name=name, category=kitchen, quantity=3)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/?q=t")
    quantity(admin_page, "Kettle").fill("5")
    search = admin_page.locator("[data-search] input:not([type=hidden])")
    admin_page.on("dialog", lambda dialog: dialog.dismiss())

    with admin_page.expect_event("dialog"):
        search.fill("toaster")

    expect(search).to_have_value("t")
    expect(quantity(admin_page, "Kettle")).to_have_value("5")
    assert admin_page.errors == []


def test_rows_that_the_browser_ticks_again_after_back_are_selected(admin_page, live_server, kitchen):
    for name in ("Kettle", "Toaster"):
        Item.objects.create(name=name, category=kitchen)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    boxes = admin_page.locator("#changelist tbody input[type=checkbox]")
    boxes.first.click()
    admin_page.get_by_role("button", name="Delete", exact=True).click()
    expect(admin_page.get_by_role("heading", name="Delete 1 item?")).to_be_visible()

    admin_page.go_back()

    ticked = admin_page.locator("#changelist tbody input[type=checkbox]:checked")
    expect(ticked).to_have_count(1)
    expect(admin_page.locator("#changelist-actions")).to_contain_text("1 selected")
    assert admin_page.errors == []


@pytest.mark.parametrize("key", ["Enter", "Control+s"])
def test_a_key_pressed_twice_on_the_add_page_adds_one_object(admin_page, live_server, key):
    url = f"{live_server.url}/admin/admin_app/tag/add/"
    admin_page.goto(url)
    name = admin_page.locator("[name=name]")
    name.fill("eco")
    routes = hold(admin_page, url)
    with admin_page.expect_request(url):
        admin_page.keyboard.press(key)

    admin_page.keyboard.press(key)
    admin_page.wait_for_timeout(200)
    assert len(routes) == 1
    routes[0].continue_()

    expect(admin_page.get_by_role("status").filter(has_text="was added successfully")).to_be_visible()
    assert Tag.objects.count() == 1
    assert admin_page.errors == []


def test_list_actions_wait_until_the_changes_are_saved(admin_page, live_server, kitchen):
    item = Item.objects.create(name="Kettle", category=kitchen, quantity=3)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    actions = admin_page.locator("#changelist-actions")
    delete = actions.get_by_role("button", name="Delete", exact=True)
    menu = actions.get_by_role("button", name="Actions")
    expect(delete).to_be_disabled()
    expect(menu).to_have_attribute("aria-disabled", "true")
    admin_page.locator("#changelist tbody input[type=checkbox]").click()
    expect(delete).to_be_enabled()
    expect(menu).to_have_attribute("aria-disabled", "false")

    admin_page.locator("#changelist-table [data-editable] input").fill("5")
    expect(delete).to_be_disabled()
    expect(menu).to_have_attribute("aria-disabled", "true")

    admin_page.get_by_role("button", name="Save", exact=True).click()
    expect(admin_page.get_by_role("status").filter(has_text="was changed successfully")).to_be_visible()
    item.refresh_from_db()
    assert item.quantity == 5
    assert admin_page.errors == []


def test_the_page_size_select_works_after_a_search_adds_all_to_it(admin_page, live_server, kitchen, monkeypatch):
    item_admin = site.get_model_admin(Item)
    monkeypatch.setattr(item_admin, "list_per_page", 1)
    monkeypatch.setattr(item_admin, "list_per_page_options", (2,))
    monkeypatch.setattr(item_admin, "list_max_show_all", 3)
    for name in ("Kettle", "Toaster", "Kettle lid", "Kettle base"):
        Item.objects.create(name=name, category=kitchen)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")

    admin_page.locator("[data-search] input:not([type=hidden])").fill("kettle")
    expect(admin_page).to_have_url(re.compile(r"\?q=kettle$"))
    admin_page.get_by_label("Rows per page").click()
    admin_page.get_by_role("option", name="All").click()

    expect(admin_page.locator("#changelist tbody tr")).to_have_count(3)
    assert admin_page.errors == []


def test_selecting_rows_shows_the_controls_after_the_actions_and_moves_no_button(
    admin_page, live_server, kitchen, monkeypatch
):
    """Clear takes its room before a row is selected, and the count keeps the width of its longest text."""
    monkeypatch.setattr(site.get_model_admin(Item), "list_per_page", 9)
    Item.objects.bulk_create(Item(name=f"Kettle {i}", category=kitchen, quantity=3) for i in range(12))
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    actions = admin_page.locator("#changelist-actions")
    delete = actions.get_by_role("button", name="Delete", exact=True)
    clear = actions.locator("button[aria-label='Clear selection']")
    select_all = actions.get_by_role("button", name="Select all 12")
    rows = admin_page.locator("#changelist-table tbody input[type=checkbox]:checked")
    places = [delete.bounding_box(), clear.bounding_box()]
    assert None not in places
    expect(clear).to_be_hidden()
    expect(select_all).to_be_hidden()

    admin_page.locator("#changelist-table thead input[type=checkbox]").check()
    expect(clear).to_be_visible()
    select_all.click()
    expect(actions.locator("[name=select_across]")).to_have_value("1")
    expect(actions.get_by_text("12 selected", exact=True).filter(visible=True)).to_have_count(1)
    expect(select_all).to_be_hidden()
    assert [delete.bounding_box(), clear.bounding_box()] == places

    clear.click()
    expect(rows).to_have_count(0)
    expect(actions.locator("[name=select_across]")).to_have_value("0")
    expect(clear).to_be_hidden()
    assert admin_page.errors == []


def test_a_list_save_that_failed_saves_after_the_fix(admin_page, live_server, kitchen):
    item = Item.objects.create(name="Kettle", category=kitchen, quantity=3)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    quantity = admin_page.locator("#changelist-table [data-editable] input")
    save = admin_page.get_by_role("button", name="Save", exact=True)
    quantity.fill("-1")
    save.click()
    expect(quantity).to_have_attribute("aria-invalid", "true")
    expect(admin_page.locator("[data-change-count]")).to_have_text("1")
    expect(save).to_be_enabled()
    alert = admin_page.get_by_text("Please correct the error below.")
    expect(alert).to_be_visible()

    quantity.fill("4")
    save.click()

    expect(admin_page.get_by_role("status").filter(has_text="was changed successfully")).to_be_visible()
    expect(alert).to_have_count(0)
    item.refresh_from_db()
    assert item.quantity == 4
    assert admin_page.errors == []


def test_an_edit_of_a_row_that_got_locked_or_left_the_list_does_not_stay_on_the_page(
    admin_page, live_server, kitchen, monkeypatch
):
    """Both happen while the list is open. The locked row keeps its height, and the selection follows the rows."""
    mug, toaster, kettle = (
        Item.objects.create(name=name, category=kitchen, quantity=3) for name in ("Mug", "Toaster", "Kettle")
    )
    allowed = lambda request, obj=None: obj != toaster  # noqa: E731
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    row = {item: admin_page.locator(f"#changelist-table tr[data-pk='{item.pk}']") for item in (kettle, toaster, mug)}
    count = admin_page.locator("[data-change-count]")
    selected = admin_page.locator("#changelist-actions [x-text=count]").first
    height = row[toaster].bounding_box()["height"]
    for item, quantity in ((kettle, "4"), (toaster, "5"), (mug, "6")):
        row[item].locator("[data-editable] input").fill(quantity)
    row[mug].locator("input[data-index]").check()
    expect(count).to_have_text("3")
    monkeypatch.setattr(site.get_model_admin(Item), "has_change_permission", allowed)
    Item.objects.filter(pk=mug.pk).delete()

    row[mug].locator("[data-editable] input").press("Enter")

    messages = admin_page.locator("#changelist-messages")
    expect(messages).to_contain_text("1 item was not saved: you may not change it.")
    expect(messages).to_contain_text("1 item was not saved: it is no longer in this list.")
    expect(messages).to_contain_text("1 item was changed successfully.")
    expect(row[mug]).to_have_count(0)
    expect(row[toaster].locator("td[data-field=quantity]")).to_have_text("3")
    expect(row[toaster].locator("td[data-field=quantity] input")).to_have_count(0)
    expect(row[kettle].locator("[data-editable] input")).to_have_value("4")
    assert row[toaster].bounding_box()["height"] == height
    expect(count).to_have_text("0")
    expect(admin_page.locator("[data-save]")).to_be_disabled()
    expect(selected).to_have_text("0")
    admin_page.locator("#changelist-table thead input[type=checkbox]").check()
    expect(selected).to_have_text("2")
    assert dict(Item.objects.values_list("name", "quantity")) == {"Kettle": 4, "Toaster": 3}
    assert admin_page.errors == []


def test_the_messages_of_a_list_save_show_in_the_stuck_toolbar_until_the_next_save(admin_page, live_server, kitchen):
    Item.objects.bulk_create(Item(name=f"Kettle {n:02}", category=kitchen, quantity=3) for n in range(40))
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    toolbar = admin_page.locator("#changelist-toolbar")
    message = toolbar.locator("#changelist-messages .alert")
    cells = admin_page.locator("#changelist-table td[data-field=quantity] input")
    height = toolbar.bounding_box()["height"]
    cells.nth(30).scroll_into_view_if_needed()
    place = cells.nth(30).bounding_box()["y"]

    cells.nth(30).fill("4")
    admin_page.locator("[data-save]").click()
    expect(message).to_have_text("1 item was changed successfully.")
    expect(message).to_be_in_viewport(ratio=1)
    head = admin_page.locator("#changelist-table thead th").first
    bar = toolbar.bounding_box()
    assert head.bounding_box()["y"] == pytest.approx(bar["y"] + bar["height"], abs=1)
    assert bar["height"] > height
    assert cells.nth(30).bounding_box()["y"] == pytest.approx(place, abs=1)

    cells.nth(30).fill("5")
    cells.nth(31).fill("5")
    cells.nth(31).press("Enter")
    expect(message).to_have_text("2 items were changed successfully.")

    message.get_by_role("button", name="Dismiss").click()
    expect(message).to_have_count(0)
    expect(admin_page.locator("#content")).to_be_focused()
    assert toolbar.bounding_box()["height"] == height
    assert cells.nth(30).bounding_box()["y"] == pytest.approx(place, abs=1)
    assert admin_page.errors == []


def test_a_list_save_without_the_permission_says_so_and_leaves_no_change_on_the_page(
    admin_page, live_server, kitchen, monkeypatch
):
    """The user loses the permission while the list is open. The actions wait for unsaved changes, and none are left."""
    item = Item.objects.create(name="Kettle", category=kitchen, quantity=3)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    quantity = admin_page.locator("#changelist-table td[data-field=quantity]")
    quantity.locator("input").fill("4")
    monkeypatch.setattr(site.get_model_admin(Item), "has_change_permission", lambda request, obj=None: False)

    quantity.locator("input").press("Enter")

    messages = admin_page.locator("#changelist-messages")
    expect(messages).to_contain_text("1 item was not saved: you may not change it.")
    expect(quantity).to_have_text("3")
    admin_page.locator("#changelist-table input[data-index]").check()
    expect(admin_page.get_by_role("button", name="Delete", exact=True)).to_be_enabled()
    item.refresh_from_db()
    assert item.quantity == 3
    assert admin_page.errors == []


def test_a_list_save_names_a_stored_relation_the_form_no_longer_offers_until_the_user_picks_another(
    admin_page, live_server, kitchen, monkeypatch
):
    class OpenItemForm(FormworkModelForm):
        category = forms.ModelChoiceField(Category.objects.exclude(slug="attic"))

    model_admin = site.get_model_admin(Item)
    monkeypatch.setattr(
        model_admin, "get_changelist_form", partial(ModelAdmin.get_changelist_form, model_admin, form=OpenItemForm)
    )
    monkeypatch.setattr(model_admin, "list_editable", ["category", "quantity"])
    attic = Category.objects.create(name="Attic", slug="attic")
    item = Item.objects.create(name="Kettle", category=attic, quantity=3)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    save = admin_page.get_by_role("button", name="Save", exact=True)
    admin_page.locator("#changelist-table [name$=-quantity]").fill("4")
    cell = admin_page.locator("#changelist-table td[data-field=category][data-invalid]")
    for _save in range(2):
        with admin_page.expect_response(lambda response: response.request.method == "POST"):
            save.click()
        cell.hover()
        expect(cell.get_by_role("tooltip")).to_contain_text("The stored value “Attic” is no longer valid.")
        expect(cell.locator("option:checked")).to_have_text("Attic")
    item.refresh_from_db()
    assert (item.category, item.quantity) == (attic, 3)

    cell.locator("select").select_option("Kitchen")
    save.click()

    expect(admin_page.get_by_role("status").filter(has_text="was changed successfully")).to_be_visible()
    item.refresh_from_db()
    assert (item.category, item.quantity) == (kitchen, 4)
    assert admin_page.errors == []


def test_a_list_cell_error_shows_in_a_tooltip_and_keeps_the_row_height(admin_page, live_server, kitchen):
    Item.objects.create(name="Kettle", category=kitchen, quantity=3)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    row = admin_page.locator("#changelist-table tbody tr[data-pk]")
    quantity = row.locator("[data-editable] input")
    height = row.bounding_box()["height"]
    quantity.fill("-1")
    admin_page.get_by_role("button", name="Save", exact=True).click()

    tooltip = admin_page.get_by_role("tooltip")
    expect(quantity).to_be_focused()
    expect(tooltip).to_contain_text("greater than")
    expect(tooltip).to_have_css("opacity", "1")
    assert tooltip.bounding_box()["y"] >= quantity.bounding_box()["y"] + quantity.bounding_box()["height"]
    assert row.bounding_box()["height"] == height

    admin_page.keyboard.press("Escape")
    expect(tooltip).to_be_hidden()
    quantity.hover()
    expect(tooltip).to_have_css("opacity", "1")
    assert admin_page.errors == []


def test_an_editable_list_shows_the_fields_of_the_hovered_row_and_of_changed_cells(
    admin_page, live_server, kitchen, monkeypatch
):
    monkeypatch.setattr(site.get_model_admin(Item), "list_editable", ["status", "quantity"])
    Item.objects.create(name="Kettle", category=kitchen, quantity=3)
    Item.objects.create(name="Mug", category=kitchen, quantity=5)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    rows = admin_page.locator("#changelist-table tbody tr[data-pk]")
    kettle = rows.filter(has_text="Kettle")
    status = kettle.locator("summary")
    quantity = kettle.locator("[name$=-quantity]")
    no_border = "rgba(0, 0, 0, 0)"
    admin_page.mouse.move(0, 0)
    expect(status).to_have_css("border-top-color", no_border)
    expect(quantity).to_have_css("border-top-color", no_border)

    kettle.get_by_role("link", name="Kettle").hover()
    expect(status).not_to_have_css("border-top-color", no_border)

    quantity.fill("4")
    quantity.blur()
    rows.filter(has_text="Mug").get_by_role("link", name="Mug").hover()
    expect(status).to_have_css("border-top-color", no_border)
    expect(quantity).not_to_have_css("border-top-color", no_border)
    assert admin_page.errors == []


def test_an_editable_value_lines_up_with_its_column_header(admin_page, live_server, kitchen, monkeypatch):
    monkeypatch.setattr(site.get_model_admin(Item), "list_editable", ["status", "quantity", "is_featured"])
    Item.objects.create(name="Kettle", category=kitchen, quantity=3)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    head = admin_page.locator("#changelist-table thead")
    row = admin_page.locator("#changelist-table tbody tr[data-pk]")
    status = row.locator("summary .formwork-autowidth-stack > span:first-child .badge").bounding_box()
    quantity_end = row.locator("[name$=-quantity]").evaluate(
        "el => el.getBoundingClientRect().right - parseFloat(getComputedStyle(el).borderRightWidth) - parseFloat(getComputedStyle(el).paddingRight)"
    )
    featured = row.locator("[name$=-is_featured]").bounding_box()
    status_head = head.get_by_role("link", name="Status").bounding_box()
    quantity_head = head.get_by_role("link", name="Quantity").bounding_box()
    featured_head = head.get_by_role("link", name="Is featured").bounding_box()

    assert status["x"] == pytest.approx(status_head["x"], abs=0.5)
    assert quantity_end == pytest.approx(quantity_head["x"] + quantity_head["width"], abs=0.5)
    assert featured["x"] == pytest.approx(featured_head["x"], abs=0.5)


@pytest.fixture
def status_cell(admin_page, live_server, kitchen, monkeypatch):
    monkeypatch.setattr(site.get_model_admin(Item), "list_editable", ["status", "quantity"])
    Item.objects.create(name="Kettle", category=kitchen, quantity=3)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    cell = admin_page.locator("#changelist-table tbody tr[data-pk] td:has([name$=-status])")
    expect(cell.locator("[data-formwork-stub]")).to_be_attached()
    return cell


def test_a_select_stub_opens_as_the_full_select_on_the_first_press_at_its_width(admin_page, status_cell):
    held = []
    admin_page.route("**/cells/**", lambda route: held.append(route))  # noqa: PLW0108 (Playwright reads the handler's signature, which a builtin lacks)
    summary = status_cell.locator("summary")
    width = summary.bounding_box()["width"]

    summary.click()
    held[0].continue_()

    expect(status_cell.get_by_role("option", name="Active")).to_be_visible()
    assert summary.bounding_box()["width"] == pytest.approx(width, abs=0.5)
    status_cell.get_by_role("option", name="Active").click()
    expect(status_cell.locator("[name$=-status]")).to_have_value("active")
    assert admin_page.errors == []


def test_a_select_stub_hands_its_focus_to_the_full_select(admin_page, status_cell):
    status_cell.locator("summary").focus()

    expect(status_cell.locator("[x-data=formworkSelect]")).to_be_attached()
    expect(status_cell.locator("summary")).to_be_focused()
    admin_page.keyboard.press("Enter")
    expect(status_cell.get_by_role("option", name="Active")).to_be_visible()
    assert admin_page.errors == []


def test_a_pointer_resting_on_a_select_stub_loads_the_closed_select(admin_page, status_cell):
    status_cell.locator("summary").hover()

    expect(status_cell.locator("[x-data=formworkSelect]")).to_be_attached()
    expect(status_cell.get_by_role("option", name="Active")).to_be_hidden()
    assert admin_page.errors == []


def test_a_select_that_loads_during_a_sort_shows_the_record_that_took_its_row(
    admin_page, live_server, kitchen, monkeypatch
):
    monkeypatch.setattr(site.get_model_admin(Item), "list_editable", ["status"])
    Item.objects.create(name="Kettle", category=kitchen, status="draft")
    Item.objects.create(name="Lamp", category=kitchen, status="archived")
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/?o=1")
    first = admin_page.locator("#changelist-table tbody").first
    held = []
    admin_page.route("**/cells/**", lambda route: held.append(route))  # noqa: PLW0108 (Playwright reads the handler's signature, which a builtin lacks)
    with admin_page.expect_request("**/cells/**"):
        first.locator("summary").first.focus()
    admin_page.locator("#changelist-table thead a", has_text="Name").first.click()
    expect(first).to_contain_text("Lamp")

    with admin_page.expect_response("**/cells/**"):
        held[0].continue_()
    admin_page.unroute("**/cells/**")
    expect(first.locator("[name$=-status]")).to_have_value("archived")
    first.locator("summary").first.focus()

    expect(first.locator("[x-data=formworkSelect]")).to_be_attached()
    expect(first.locator("[name$=-status]")).to_have_value("archived")
    expect(admin_page.locator("[data-change-count]")).to_have_text("0")
    assert admin_page.errors == []


@pytest.mark.parametrize("name", ["status", "tags"])
def test_a_pick_made_while_the_list_saves_stays(admin_page, live_server, kitchen, monkeypatch, name):
    model_admin = site.get_model_admin(Item)
    monkeypatch.setattr(model_admin, "list_editable", ["status", "tags"])
    monkeypatch.setattr(model_admin, "list_display", ["name", "status", "tags"])
    monkeypatch.setattr(model_admin, "autocomplete_fields", ["tags"])
    for tag in ("Active", "Archived"):
        Tag.objects.create(name=tag)
    Item.objects.create(name="Kettle", category=kitchen)
    url = f"{live_server.url}/admin/admin_app/item/"
    admin_page.goto(url)
    cell = admin_page.locator(f"#changelist-table td[data-field={name}]")
    summary = cell.locator("summary").first
    summary.click()
    cell.get_by_role("option", name="Active").click()
    if name == "tags":
        admin_page.keyboard.press("Escape")
    routes = hold(admin_page, url)
    with admin_page.expect_request(url):
        admin_page.get_by_role("button", name="Save", exact=True).click()

    summary.click()
    cell.get_by_role("option", name="Archived").click()
    if name == "tags":
        admin_page.keyboard.press("Escape")
    for route in routes:
        route.continue_()

    expect(admin_page.get_by_role("status").filter(has_text="was changed successfully")).to_be_visible()
    expect(summary).to_contain_text("Archived")
    expect(admin_page.locator("[data-change-count]")).to_have_text("1")
    assert admin_page.errors == []


class _NativeCategoryForm(FormworkModelForm):
    category = forms.ModelChoiceField(Category.objects.all())


def test_a_native_select_at_rest_shows_its_label_where_the_arrow_was(admin_page, live_server, kitchen, monkeypatch):
    model_admin = site.get_model_admin(Item)
    monkeypatch.setattr(
        model_admin,
        "get_changelist_form",
        partial(ModelAdmin.get_changelist_form, model_admin, form=_NativeCategoryForm),
    )
    monkeypatch.setattr(model_admin, "list_editable", ["category"])
    Item.objects.create(name="Kettle", category=kitchen)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    select = admin_page.locator("#changelist-table select[name$=-category]")
    select.evaluate(
        """el => {
            el.style.width = "160px";
            el.replaceChildren(new Option("A"), new Option("Garden furniture and outdoor lighting (closed)"));
        }"""
    )

    def arrow():
        box = select.bounding_box()
        return admin_page.screenshot(
            clip={"x": box["x"] + box["width"] - 28, "y": box["y"], "width": 27, "height": box["height"]}
        )

    short = arrow()
    select.evaluate("el => { el.selectedIndex = 1 }")
    assert arrow() != short


def test_a_long_option_in_a_list_cell_wraps_inside_its_list(admin_page, live_server, kitchen, monkeypatch):
    monkeypatch.setattr(site.get_model_admin(Item), "list_editable", ["category"])
    Category.objects.bulk_create(Category(name=f"Shelf {n}", slug=f"shelf-{n}") for n in range(SEARCH_PAGE_SIZE))
    Category.objects.create(name="Kitchen tools, cups, kettles and the other things of a shared office", slug="long")
    Item.objects.create(name="Kettle", category=kitchen)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    cell = admin_page.locator("#changelist-table tbody tr[data-pk] td:has([name$=-category])")

    cell.locator("summary").click()

    expect(cell.get_by_role("option", name="Kitchen tools", exact=False)).to_be_visible()
    panel = cell.locator("[x-ref=panel]")
    assert panel.evaluate("el => el.scrollWidth <= el.clientWidth")
    assert admin_page.errors == []


def test_text_typed_into_a_date_stub_carries_over_to_the_full_picker(admin_page, live_server, kitchen, monkeypatch):
    monkeypatch.setattr(site.get_model_admin(Item), "list_editable", ["released"])
    Item.objects.create(name="Kettle", category=kitchen)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    held = []
    admin_page.route("**/cells/**", lambda route: held.append(route))  # noqa: PLW0108 (Playwright reads the handler's signature, which a builtin lacks)
    released = admin_page.locator("#changelist-table [name$=-released]")

    released.press_sequentially("2026-02-03")
    held[0].continue_()

    expect(admin_page.locator("#changelist-table [x-data=formworkDatePicker]")).to_be_attached()
    expect(released).to_have_value("2026-02-03")
    expect(released).to_be_focused()
    assert admin_page.errors == []


def test_a_failed_list_save_keeps_the_stubs_of_the_fields_without_errors(admin_page, status_cell):
    quantity = admin_page.locator("#changelist-table [name$=-quantity]")
    save = admin_page.get_by_role("button", name="Save", exact=True)
    quantity.fill("-1")
    save.click()
    expect(quantity).to_have_attribute("aria-invalid", "true")
    expect(status_cell.locator("[data-formwork-stub]")).to_be_attached()

    status_cell.locator("summary").click()
    status_cell.get_by_role("option", name="Active").click()
    quantity.fill("4")
    save.click()

    expect(admin_page.get_by_role("status").filter(has_text="was changed successfully")).to_be_visible()
    expect(status_cell.locator("[data-formwork-stub] summary")).to_contain_text("Active")
    assert admin_page.errors == []


def test_a_list_saved_with_enter_in_a_date_picker_keeps_the_focus_in_it(admin_page, live_server, kitchen, monkeypatch):
    monkeypatch.setattr(site.get_model_admin(Item), "list_editable", ["released"])
    Item.objects.create(name="Kettle", category=kitchen)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    released = admin_page.locator("#changelist-table [name$=-released]")
    released.press_sequentially("2026-02-03")
    expect(admin_page.locator("#changelist-table [x-data=formworkDatePicker]")).to_be_attached()

    released.press("Enter")

    expect(admin_page.get_by_role("status").filter(has_text="was changed successfully")).to_be_visible()
    expect(released).to_be_focused()
    expect(released).to_have_value("2026-02-03")
    assert admin_page.errors == []


def test_a_tabular_inline_shows_the_fields_of_the_hovered_row_and_of_a_new_row(admin_page, live_server, kitchen):
    item = Item.objects.create(name="Kettle", category=kitchen)
    Part.objects.create(item=item, name="Lid")
    Part.objects.create(item=item, name="Handle")
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/{item.pk}/change/")
    lid = admin_page.locator("[name=parts-0-name]")
    handle = admin_page.locator("[name=parts-1-name]")
    new = admin_page.locator("[name=parts-2-name]")
    no_border = "rgba(0, 0, 0, 0)"
    admin_page.mouse.move(0, 0)
    expect(lid).to_have_css("border-top-color", no_border)
    expect(handle).to_have_css("border-top-color", no_border)
    expect(new).not_to_have_css("border-top-color", no_border)

    handle.hover()
    expect(handle).not_to_have_css("border-top-color", no_border)
    expect(lid).to_have_css("border-top-color", no_border)
    assert admin_page.errors == []


def test_a_tabular_inline_value_lines_up_with_its_header_and_the_card_title(admin_page, live_server, kitchen):
    item = Item.objects.create(name="Kettle", category=kitchen)
    Part.objects.create(item=item, name="Lid")
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/{item.pk}/change/")
    group = admin_page.locator("#parts-group")
    text_start = "el => el.getBoundingClientRect().left + parseFloat(getComputedStyle(el).borderLeftWidth) + parseFloat(getComputedStyle(el).paddingLeft)"
    title = group.locator("h2").bounding_box()["x"]
    name = admin_page.locator("[name=parts-0-name]").evaluate(text_start)
    quantity = admin_page.locator("[name=parts-0-quantity]").evaluate(text_start)
    name_head = group.get_by_role("columnheader", name="Name").evaluate(text_start)
    quantity_head = group.get_by_role("columnheader", name="Quantity").evaluate(text_start)

    assert name == pytest.approx(title, abs=0.5)
    assert name_head == pytest.approx(title, abs=0.5)
    assert quantity == pytest.approx(quantity_head, abs=0.5)


def test_an_inline_cell_error_shows_in_a_tooltip(admin_page, live_server, kitchen):
    item = Item.objects.create(name="Kettle", category=kitchen)
    Part.objects.create(item=item, name="Lid")
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/{item.pk}/change/")
    quantity = admin_page.locator("[name=parts-0-quantity]")
    row = admin_page.locator("[data-formset-row=parts-0] tr")
    height = row.bounding_box()["height"]
    quantity.fill("-1")
    admin_page.get_by_role("button", name="Save", exact=True).click()

    expect(quantity).to_have_attribute("aria-invalid", "true")
    tooltip = admin_page.get_by_role("tooltip")
    quantity.hover()
    expect(tooltip).to_contain_text("greater than")
    expect(tooltip).to_have_css("opacity", "1")
    assert row.bounding_box()["height"] == height
    assert admin_page.errors == []


def test_other_results_ask_before_they_replace_the_changes(admin_page, live_server, kitchen):
    Item.objects.create(name="Kettle", category=kitchen, quantity=3)
    url = f"{live_server.url}/admin/admin_app/item/"
    admin_page.goto(url)
    quantity = admin_page.locator("#changelist-table [data-editable] input")
    sort = admin_page.locator("#changelist-table thead a", has_text="Price")
    quantity.fill("5")

    admin_page.once("dialog", lambda prompt: prompt.dismiss())
    with admin_page.expect_event("dialog") as prompt:
        sort.click()
    assert prompt.value.type == "confirm"
    admin_page.wait_for_load_state("networkidle")
    expect(admin_page).to_have_url(url)
    expect(quantity).to_have_value("5")

    admin_page.once("dialog", lambda prompt: prompt.accept())
    sort.click()
    expect(admin_page).to_have_url(re.compile(r"\?o=4$"))
    expect(quantity).to_have_value("3")
    assert admin_page.errors == []


def test_a_long_list_scrolls_with_the_page_and_its_toolbar_and_header_stick_under_the_top_bar(
    admin_page, live_server, kitchen
):
    Item.objects.bulk_create(Item(name=f"Kettle {i}", category=kitchen) for i in range(40))
    admin_page.set_viewport_size({"width": 1280, "height": 720})
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    header = admin_page.locator("#changelist-table thead th", has_text="Name")
    bar = admin_page.locator(".drawer-content > header").bounding_box()
    top_row = admin_page.locator("#changelist-table tbody tr", has_text="Kettle 39")
    expect(top_row).to_be_in_viewport()

    admin_page.mouse.wheel(0, 600)

    expect(top_row).not_to_be_in_viewport()
    assert admin_page.evaluate("window.scrollY") > 0
    strip = admin_page.locator("#changelist-toolbar")
    toolbar = strip.bounding_box()
    assert toolbar["y"] == bar["y"] + bar["height"]
    assert strip.locator("> div").bounding_box()["y"] > toolbar["y"]
    assert header.bounding_box()["y"] == toolbar["y"] + toolbar["height"]
    covers = "el => getComputedStyle(el).backgroundColor === getComputedStyle(document.body).backgroundColor"
    assert strip.evaluate(covers)
    assert admin_page.errors == []


def test_a_list_without_a_toolbar_keeps_its_header_color_inside_the_rounded_corners(
    admin_page, live_server, kitchen, monkeypatch
):
    monkeypatch.setattr(ItemAdmin, "actions", None)
    monkeypatch.setattr(ItemAdmin, "list_editable", [])
    Item.objects.create(name="Kettle", category=kitchen)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    expect(admin_page.locator("#changelist-toolbar")).not_to_be_attached()
    box = admin_page.locator("#changelist-scroll").bounding_box()
    header = admin_page.locator("#changelist-table thead tr").bounding_box()

    def pixel(x, y):
        png = admin_page.screenshot(clip={"x": x, "y": y, "width": 1, "height": 1})
        return Image.open(io.BytesIO(png)).convert("RGB").getpixel((0, 0))

    assert pixel(box["x"], box["y"]) != pixel(box["x"] + 2, box["y"] + header["height"] / 2)
    assert admin_page.errors == []


def test_a_list_with_all_columns_shown_keeps_its_header_on_top_of_its_rows(admin_page, live_server, kitchen):
    """The table then scrolls sideways in its box, where the header cannot stick to the page."""
    Item.objects.create(name="Kettle", category=kitchen)
    admin_page.set_viewport_size({"width": 480, "height": 800})
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")

    admin_page.locator("#changelist-table [data-col-toggle] button").click()

    expect(admin_page.locator("#changelist-table thead th", has_text="Released")).to_be_visible()
    toolbar = admin_page.locator("#changelist-toolbar").bounding_box()
    header = admin_page.locator("#changelist-table thead th", has_text="Name").bounding_box()
    row = admin_page.locator("#changelist-table tbody tr").bounding_box()
    assert header["y"] == pytest.approx(toolbar["y"] + toolbar["height"], abs=1)
    assert row["y"] == pytest.approx(header["y"] + header["height"], abs=1)
    assert admin_page.errors == []


def rows_slot(**options):
    def rows(self, request, queryset):
        return format_html("<p data-rows>{} rows</p>", queryset.count())

    return slot(**options)(rows)


def test_a_lazy_slot_at_the_bottom_loads_as_it_scrolls_into_view(admin_page, live_server, kitchen, monkeypatch):
    monkeypatch.setattr(ItemAdmin, "list_bottom", rows_slot(lazy=True))
    Item.objects.bulk_create(Item(name=f"Kettle {i}", category=kitchen) for i in range(40))
    admin_page.set_viewport_size({"width": 1280, "height": 720})
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    admin_page.wait_for_load_state("networkidle")
    bottom = admin_page.locator("#changelist-bottom")
    expect(bottom.locator("[data-slot-skeleton]")).to_be_attached()

    bottom.scroll_into_view_if_needed()

    expect(bottom.locator("[data-rows]")).to_have_text("40 rows")
    expect(bottom.locator("[data-slot-skeleton]")).not_to_be_attached()
    assert admin_page.errors == []


@pytest.fixture
def lazy_details_row(admin_page, live_server, kitchen, monkeypatch):
    def notes(self, request, obj):
        return format_html("<p data-notes>{} notes</p>", obj.name)

    monkeypatch.setattr(ItemAdmin, "row_details", slot(lazy=True)(notes))
    Item.objects.create(name="Kettle", category=kitchen)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    admin_page.wait_for_load_state("networkidle")
    return admin_page.locator("#changelist-table > tbody").filter(has_text="Kettle")


def test_lazy_row_details_open_once_their_html_is_in(admin_page, lazy_details_row):
    held = []
    admin_page.route("**/details/", lambda route: held.append(route))  # noqa: PLW0108 (Playwright reads the handler's signature, which a builtin lacks)
    summary = lazy_details_row.locator("summary[aria-controls]")
    details = lazy_details_row.locator("tr[data-row-details]")

    summary.click()

    expect(summary).to_have_attribute("aria-busy", "true")
    expect(details).to_be_hidden()
    held[0].continue_()
    expect(details).to_be_visible()
    expect(details.locator("[data-notes]")).to_have_text("Kettle notes")
    expect(summary).not_to_have_attribute("aria-busy", "true")
    assert admin_page.errors == []


def test_a_pointer_resting_on_a_row_loads_its_details_before_the_click(admin_page, lazy_details_row):
    requests = []
    admin_page.on("request", lambda request: requests.append(request.url) if "/details/" in request.url else None)
    details = lazy_details_row.locator("tr[data-row-details]")

    lazy_details_row.locator("summary[aria-controls]").hover()
    expect(details.locator("[data-notes]")).to_be_attached()
    expect(details).to_be_hidden()
    lazy_details_row.locator("summary[aria-controls]").click()

    expect(details).to_be_visible()
    assert len(requests) == 1
    assert admin_page.errors == []


def test_a_row_with_details_shows_the_pointer_and_no_line_above_them(admin_page, lazy_details_row):
    value = lazy_details_row.locator("tr:not([data-row-details]) > td[data-field=name]")

    expect(value).to_have_css("cursor", "pointer")
    expect(value).to_have_css("border-bottom-width", "0px")
    assert admin_page.errors == []


def test_the_top_slot_stays_closed_over_a_reload_and_loads_the_searched_rows_when_it_opens(
    admin_page, live_server, kitchen, monkeypatch
):
    monkeypatch.setattr(ItemAdmin, "list_top", rows_slot())
    for name in ("Kettle", "Toaster", "Kettle lid"):
        Item.objects.create(name=name, category=kitchen)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    top = admin_page.locator("#changelist-top")
    toggle = admin_page.locator("[data-slot-toggle] button")
    expect(top.locator("[data-rows]")).to_have_text("3 rows")

    with admin_page.expect_response(re.compile(r"/slots/top/")):
        toggle.click()
    expect(top).to_be_hidden()
    admin_page.reload()
    expect(toggle).to_have_attribute("aria-expanded", "false")
    expect(top).to_be_hidden()
    admin_page.locator("[data-search] input:not([type=hidden])").fill("kettle")
    expect(admin_page.locator("#changelist tbody tr")).to_have_count(2)
    expect(top).to_be_hidden()
    toggle.click()

    expect(top.locator("[data-rows]")).to_have_text("2 rows")
    expect(toggle).to_have_attribute("aria-expanded", "true")
    assert admin_page.errors == []


def test_a_lazy_slot_loads_again_for_a_search_and_keeps_its_content_meanwhile(
    admin_page, live_server, kitchen, monkeypatch
):
    monkeypatch.setattr(ItemAdmin, "list_top", rows_slot(lazy=True))
    for name in ("Kettle", "Toaster", "Kettle lid"):
        Item.objects.create(name=name, category=kitchen)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    top = admin_page.locator("#changelist-top")
    expect(top.locator("[data-rows]")).to_have_text("3 rows")
    held = []

    def hold(route):
        held.append(route)

    admin_page.route(re.compile(r"/slots/top/"), hold)

    admin_page.locator("#changelist-table thead a", has_text="Name").click()
    expect(admin_page).to_have_url(re.compile(r"\?o="))
    admin_page.locator("[data-search] input:not([type=hidden])").fill("kettle")
    expect(admin_page.locator("#changelist tbody tr")).to_have_count(2)

    expect(top).to_have_css("opacity", "0.5")
    expect(top.locator("[data-rows]")).to_have_text("3 rows")
    assert len(held) == 1
    held[0].continue_()
    expect(top.locator("[data-rows]")).to_have_text("2 rows")
    expect(top).to_have_css("opacity", "1")
    assert admin_page.errors == []


def test_a_list_save_keeps_the_top_slot_while_it_loads_the_saved_figures(admin_page, live_server, kitchen, monkeypatch):
    def stock(self, request, queryset):
        return format_html("<p data-stock>{} in stock</p>", sum(queryset.values_list("quantity", flat=True)))

    monkeypatch.setattr(ItemAdmin, "list_top", slot(lazy=True)(stock))
    Item.objects.create(name="Kettle", category=kitchen, quantity=3)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    top = admin_page.locator("#changelist-top")
    expect(top.locator("[data-stock]")).to_have_text("3 in stock")
    held = []

    def hold(route):
        held.append(route)

    admin_page.route(re.compile(r"/slots/top/"), hold)

    admin_page.locator("#changelist-table [data-editable] input").fill("4")
    with admin_page.expect_request(re.compile(r"/slots/top/")):
        admin_page.get_by_role("button", name="Save", exact=True).click()

    expect(admin_page.get_by_role("status").filter(has_text="was changed successfully")).to_be_visible()
    expect(top.locator("[data-slot-skeleton]")).not_to_be_attached()
    expect(top.locator("[data-stock]")).to_have_text("3 in stock")
    expect(admin_page.locator("[data-change-count]")).to_have_text("0")
    held[0].continue_()
    expect(top.locator("[data-stock]")).to_have_text("4 in stock")
    assert admin_page.errors == []


def test_a_long_list_on_a_phone_keeps_the_selection_and_the_save_in_view(admin_page, live_server, kitchen):
    """A phone scrolls the page past the rows, and the toolbar above them stays under the top bar."""
    Item.objects.bulk_create(Item(name=f"Kettle {i}", category=kitchen, quantity=3) for i in range(40))
    admin_page.set_viewport_size({"width": 390, "height": 700})
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    actions = admin_page.locator("#changelist-actions")
    delete = actions.get_by_role("button", name="Delete", exact=True)
    save = admin_page.locator("[data-save-bar]").get_by_role("button", name="Save", exact=True)
    first = admin_page.locator("#changelist-table input[data-index='0']")
    first.check()

    admin_page.mouse.wheel(0, 900)

    expect(first).not_to_be_in_viewport()
    expect(actions).to_contain_text("1 selected")
    expect(delete).to_be_in_viewport(ratio=1)
    expect(delete).to_be_enabled()
    expect(save).to_be_in_viewport(ratio=1)
    assert admin_page.errors == []


def test_a_long_name_wraps_on_the_delete_page_of_a_phone(admin_page, live_server, kitchen):
    item = Item.objects.create(name="kettle_" * 14, category=kitchen, quantity=3)
    Part.objects.create(item=item, name="lid_" * 20)
    admin_page.set_viewport_size({"width": 390, "height": 800})
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/{item.pk}/delete/")

    expect(admin_page.get_by_role("main")).to_contain_text(item.name)
    assert admin_page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")


def test_a_menu_button_says_whether_its_menu_is_open(admin_page, live_server, kitchen):
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    account = admin_page.get_by_role("button", name="Account")
    expect(account).to_have_attribute("aria-expanded", "false")

    account.focus()
    expect(account).to_have_attribute("aria-expanded", "true")
    admin_page.keyboard.press("Tab")
    expect(admin_page.locator(".dropdown-content a:focus")).to_be_visible()
    expect(account).to_have_attribute("aria-expanded", "true")

    admin_page.get_by_role("searchbox", name="Search").first.focus()
    expect(account).to_have_attribute("aria-expanded", "false")
    assert admin_page.errors == []


def test_ctrl_k_opens_the_navigation_filter_on_a_phone(admin_page, live_server):
    admin_page.set_viewport_size({"width": 390, "height": 800})
    admin_page.goto(f"{live_server.url}/admin/")

    admin_page.keyboard.press("Control+k")
    expect(admin_page.locator("#formwork-admin-nav-filter")).to_be_focused()
    assert admin_page.errors == []


def model_list(page):
    return page.get_by_role("navigation", name="Models").locator("div:has(> ul[data-nav-app])")


def test_a_sidebar_link_changes_the_page_and_leaves_the_sidebar_where_it_was(admin_page, live_server):
    admin_page.set_viewport_size({"width": 1280, "height": 320})
    admin_page.goto(f"{live_server.url}/admin/")
    models = model_list(admin_page)
    models.evaluate("(el) => el.scrollTo(0, el.scrollHeight)")
    top = models.evaluate("(el) => el.scrollTop")
    admin_page.evaluate("window.unloaded = false")

    models.get_by_role("link", name="Items").click()

    expect(admin_page.locator("h1")).to_have_text("Items")
    expect(admin_page).to_have_url(f"{live_server.url}/admin/admin_app/item/")
    expect(admin_page).to_have_title(re.compile(r"^Items"))
    expect(models.locator("[aria-current=page]")).to_have_text("Items")
    assert models.evaluate("(el) => el.scrollTop") == top > 0
    assert admin_page.evaluate("window.unloaded") is False

    admin_page.go_back()
    expect(admin_page.locator("h1")).to_have_text("Dashboard")
    assert models.evaluate("(el) => el.scrollTop") == top
    assert admin_page.errors == []


def test_a_sidebar_link_starts_the_next_list_without_the_last_selection(admin_page, live_server, kitchen):
    item = Item.objects.create(name="Kettle", category=kitchen)
    Tag.objects.create(pk=item.pk, name="eco")
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    admin_page.locator("#changelist tbody input[type=checkbox]").click()
    expect(admin_page.locator("#changelist-actions")).to_contain_text("1 selected")
    admin_page.evaluate("window.unloaded = false")

    model_list(admin_page).get_by_role("link", name="Tags").click()

    expect(admin_page.locator("#changelist tbody")).to_contain_text("eco")
    expect(admin_page.locator("#changelist tbody input[type=checkbox]")).not_to_be_checked()
    expect(admin_page.locator("#changelist-actions")).to_contain_text("0 selected")
    assert admin_page.evaluate("window.unloaded") is False
    assert admin_page.errors == []


def forbidden(self, request):
    raise PermissionDenied


@pytest.mark.parametrize("change", ["files", "error"])
def test_a_sidebar_link_loads_the_whole_page_when_it_needs_new_files_or_fails(
    admin_page, live_server, monkeypatch, change
):
    """A page with files of its own, or an error page, is not morphed into this one."""
    if change == "files":
        media = forms.Media(js=[forms.Script("e2e/extra.js", type="module")])
        monkeypatch.setattr(TagAdmin, "media", property(lambda self: media))
    else:
        monkeypatch.setattr(TagAdmin, "get_queryset", forbidden)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    admin_page.evaluate("window.unloaded = false")

    model_list(admin_page).get_by_role("link", name="Tags").click()

    expect(admin_page).to_have_url(f"{live_server.url}/admin/admin_app/tag/")
    admin_page.wait_for_function("window.unloaded === undefined", timeout=5000)


def hold(page, url):
    """Holds the responses for url until each held route continues."""
    routes = []

    def keep(route):
        routes.append(route)

    page.route(url, keep)
    return routes


@pytest.mark.parametrize("slow", [False, True], ids=["fast", "slow"])
def test_a_sidebar_link_on_a_phone_closes_the_navigation(admin_page, live_server, slow):
    """The navigation closes at the tap, so a slow page shows its skeleton; the page then takes the focus."""
    admin_page.set_viewport_size({"width": 390, "height": 800})
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")
    admin_page.locator("label.drawer-button").click()
    models = model_list(admin_page)
    routes = hold(admin_page, f"{live_server.url}/admin/admin_app/tag/") if slow else []

    models.get_by_role("link", name="Tags").click()

    if slow:
        expect(models).to_be_hidden()
        expect(admin_page.locator("#content")).to_have_attribute("aria-busy", "true")
    for route in routes:
        route.continue_()
    expect(admin_page.locator("h1")).to_have_text("Tags")
    expect(models).to_be_hidden()
    expect(admin_page.locator("#content")).to_be_focused()
    assert admin_page.errors == []


def test_the_sidebar_shows_the_current_model_on_a_page_load(admin_page, live_server):
    admin_page.set_viewport_size({"width": 1280, "height": 320})

    admin_page.goto(f"{live_server.url}/admin/admin_app/tag/")

    expect(model_list(admin_page).locator("[aria-current=page]")).to_be_in_viewport(ratio=1)
    assert admin_page.errors == []


SKELETON_PAGES = {
    "list": ("/admin/", '[data-nav-app] a[href="/admin/admin_app/item/"]', "", "Items"),
    "change": ("/admin/admin_app/item/", "#changelist tbody a", "{pk}/change/", ""),
    "add": ("/admin/admin_app/item/", '#content a[href="/admin/admin_app/item/add/"]', "add/", ""),
}


@pytest.mark.parametrize("kind", SKELETON_PAGES)
def test_a_slow_page_shows_its_skeleton_until_it_arrives(admin_page, live_server, kitchen, kind):
    start, link, target, heading = SKELETON_PAGES[kind]
    item = Item.objects.create(name="Kettle", category=kitchen)
    url = f"{live_server.url}/admin/admin_app/item/{target.format(pk=item.pk)}"
    admin_page.goto(f"{live_server.url}{start}")
    routes = hold(admin_page, url)
    content = admin_page.locator("#content")

    admin_page.locator(link).click()

    expect(content).to_have_attribute("aria-busy", "true")
    expect(content.locator("h1")).to_have_text(heading)
    expect(content.locator("[data-skeleton-icon] .icon")).to_be_visible()
    expect(model_list(admin_page).locator("[aria-current=page]")).to_have_text("Items")
    for route in routes:
        route.continue_()
    expect(admin_page).to_have_url(url)
    expect(content.locator("[data-skeleton-icon]")).to_have_count(0)
    expect(content).not_to_have_attribute("aria-busy", "true")
    assert admin_page.errors == []


def test_a_link_under_the_pointer_loads_its_page_before_the_click(admin_page, live_server):
    """The click takes the loaded page, and no skeleton shows, then or later."""
    url = f"{live_server.url}/admin/admin_app/tag/"
    admin_page.goto(f"{live_server.url}/admin/")
    requests = []
    admin_page.on("request", lambda request: requests.append(request) if request.url == url else None)
    link = model_list(admin_page).get_by_role("link", name="Tags")
    with admin_page.expect_response(url):
        link.hover()
    admin_page.evaluate(
        "new MutationObserver(() => { window.busy = true }).observe(document.getElementById('content'), {attributeFilter: ['aria-busy']})"
    )

    link.click()

    expect(admin_page.locator("h1")).to_have_text("Tags")
    admin_page.wait_for_timeout(300)
    assert len(requests) == 1
    assert admin_page.evaluate("window.busy") is None
    assert admin_page.errors == []


def test_a_link_that_a_form_with_changes_holds_back_leaves_the_sidebar(admin_page, live_server, kitchen):
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/add/")
    admin_page.locator("[name=name]").fill("Kettle")
    models = model_list(admin_page)

    admin_page.once("dialog", lambda prompt: prompt.dismiss())
    models.get_by_role("link", name="Tags").click()

    expect(models.locator("[aria-current=page]")).to_have_text("Items")
    expect(admin_page.locator("[name=name]")).to_have_value("Kettle")
    assert admin_page.errors == []


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_scrollbar_gutter_takes_the_page_color(admin_page, live_server, scheme):
    admin_page.emulate_media(color_scheme=scheme)
    admin_page.goto(f"{live_server.url}/admin/")

    colors = admin_page.evaluate(
        "[document.documentElement, document.body].map((el) => getComputedStyle(el).backgroundColor)"
    )
    assert colors[0] == colors[1]


def related_dialog(page):
    return page.locator("dialog[open] iframe").content_frame.locator("body")


def test_a_category_added_in_the_dialog_is_chosen_and_saved(admin_page, live_server, kitchen):
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/add/")
    field = admin_page.locator("#id_category_field")

    field.get_by_role("link", name="Add another category").click()
    dialog = related_dialog(admin_page)
    expect(dialog.locator("[name=name]")).to_be_focused()
    dialog.locator("[name=name]").fill("Garden")
    dialog.get_by_role("button", name="Save", exact=True).click()

    expect(admin_page.locator("dialog")).to_have_count(0)
    garden = Category.objects.get(name="Garden")
    expect(field.locator("summary")).to_match_aria_snapshot("- text: Garden")
    expect(field.get_by_role("link", name="Edit selected category")).to_have_attribute(
        "href", f"/admin/admin_app/category/{garden.pk}/change/"
    )
    admin_page.locator("[name=name]").fill("Spade")
    admin_page.get_by_role("button", name="Save", exact=True).click()
    expect(admin_page).to_have_url(f"{live_server.url}/admin/admin_app/item/")
    assert Item.objects.get(name="Spade").category == garden
    assert admin_page.errors == []


def test_a_category_added_in_the_dialog_is_chosen_in_a_radio_list(admin_page, live_server, kitchen, monkeypatch):
    monkeypatch.setattr(site.get_model_admin(Item), "radio_fields", {"category": VERTICAL})
    Category.objects.create(name="Workshop", slug="workshop")
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/add/")
    field = admin_page.locator("#id_category_field")
    field.get_by_label("Workshop").check()

    field.get_by_role("link", name="Add another category").click()
    dialog = related_dialog(admin_page)
    dialog.locator("[name=name]").fill("Garden")
    dialog.get_by_role("button", name="Save", exact=True).click()

    expect(admin_page.locator("dialog")).to_have_count(0)
    expect(field.get_by_label("Garden")).to_be_checked()
    expect(field.get_by_label("Workshop")).not_to_be_checked()
    garden = Category.objects.get(name="Garden")
    expect(field.get_by_role("link", name="Edit selected category")).to_have_attribute(
        "href", f"/admin/admin_app/category/{garden.pk}/change/"
    )
    admin_page.locator("[name=name]").fill("Spade")
    admin_page.get_by_role("button", name="Save", exact=True).click()
    expect(admin_page).to_have_url(f"{live_server.url}/admin/admin_app/item/")
    assert Item.objects.get(name="Spade").category == garden
    assert admin_page.errors == []


def test_a_category_added_in_the_dialog_is_chosen_in_a_native_select(admin_page, live_server, kitchen, monkeypatch):
    overrides = {ForeignKey: {"widget": forms.Select}}
    monkeypatch.setattr(site.get_model_admin(Item), "formfield_overrides", overrides)
    item = Item.objects.create(name="Spade", category=Category.objects.create(name="Workshop", slug="workshop"))
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/{item.pk}/change/")
    select = admin_page.locator("#id_category_field select")
    select.select_option(label="Kitchen")

    admin_page.get_by_role("link", name="Add another category").click()
    dialog = related_dialog(admin_page)
    dialog.locator("[name=name]").fill("Patio")
    dialog.get_by_role("button", name="Save", exact=True).click()

    expect(admin_page.locator("dialog")).to_have_count(0)
    patio = Category.objects.get(name="Patio")
    expect(select).to_have_value(str(patio.pk))
    admin_page.get_by_role("button", name="Save", exact=True).click()
    expect(admin_page).to_have_url(f"{live_server.url}/admin/admin_app/item/")
    item.refresh_from_db()
    assert item.category == patio
    assert admin_page.errors == []


def test_a_category_looked_up_in_the_dialog_is_chosen_and_saved(admin_page, live_server, kitchen, monkeypatch):
    """The dialog's list still picks after its search morphed the rows."""
    monkeypatch.setattr(site.get_model_admin(Item), "raw_id_fields", ["category"])
    garden = Category.objects.create(name="Garden", slug="garden")
    item = Item.objects.create(name="Spade", category=kitchen)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/{item.pk}/change/")
    field = admin_page.locator("#id_category_field")

    field.get_by_role("link", name="Look up category").click()
    dialog = related_dialog(admin_page)
    dialog.locator("[data-search] input:not([type=hidden])").fill("gard")
    expect(dialog.locator("#changelist tbody tr")).to_have_count(1)
    dialog.get_by_role("link", name="Garden").click()

    expect(admin_page.locator("dialog")).to_have_count(0)
    expect(field.locator("summary")).to_match_aria_snapshot("- text: Garden")
    admin_page.get_by_role("button", name="Save", exact=True).click()
    expect(admin_page).to_have_url(f"{live_server.url}/admin/admin_app/item/")
    item.refresh_from_db()
    assert item.category == garden
    assert admin_page.errors == []


def test_a_category_added_from_the_empty_lookup_dialog_is_chosen(admin_page, live_server, monkeypatch):
    monkeypatch.setattr(site.get_model_admin(Item), "raw_id_fields", ["category"])
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/add/")
    field = admin_page.locator("#id_category_field")

    field.get_by_role("link", name="Look up category").click()
    dialog = related_dialog(admin_page)
    dialog.locator("#changelist-table").get_by_role("link", name="Add category").click()
    dialog.locator("[name=name]").fill("Garden")
    dialog.get_by_role("button", name="Save", exact=True).click()

    expect(admin_page.locator("dialog")).to_have_count(0)
    expect(field.locator("summary")).to_match_aria_snapshot("- text: Garden")
    assert admin_page.errors == []


def test_a_row_added_in_the_dialog_replaces_the_empty_list(admin_page, live_server):
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/add/")
    field = admin_page.locator("#id_category_field")

    field.get_by_role("link", name="Add another category").click()
    dialog = related_dialog(admin_page)
    dialog.locator("[name=name]").fill("Garden")
    dialog.get_by_role("button", name="Save", exact=True).click()
    expect(admin_page.locator("dialog")).to_have_count(0)
    field.locator("summary").click()

    expect(field.get_by_role("option")).to_have_text(["Garden"])
    expect(field.get_by_role("option", name="Garden")).to_have_attribute("aria-selected", "true")
    expect(field.get_by_role("status")).to_have_count(0)
    assert admin_page.errors == []


def test_a_tag_added_in_the_dialog_joins_the_picked_tags(admin_page, live_server, kitchen):
    Tag.objects.create(name="sale")
    item = Item.objects.create(name="Kettle", category=kitchen)
    item.tags.add(Tag.objects.get(name="sale"))
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/{item.pk}/change/")
    field = admin_page.locator("#id_tags_field")

    def hold_the_refresh(route):
        if route.request.headers.get("hx-request") != "true":
            route.continue_()

    admin_page.route(f"{live_server.url}/admin/admin_app/item/{item.pk}/change/", hold_the_refresh)
    field.get_by_role("link", name="Add another tag").click()
    dialog = related_dialog(admin_page)
    dialog.locator("[name=name]").fill("eco")
    dialog.get_by_role("button", name="Save", exact=True).click()
    expect(admin_page.locator("dialog")).to_have_count(0)
    admin_page.get_by_role("button", name="Save", exact=True).click()

    expect(admin_page).to_have_url(f"{live_server.url}/admin/admin_app/item/")
    assert sorted(item.tags.values_list("name", flat=True)) == ["eco", "sale"]
    assert admin_page.errors == []


class ItemInline(TabularInline):
    model = Item
    fields = ["name", "status", "tags"]
    extra = 0


def test_a_tag_added_in_the_dialog_shows_in_inline_rows_added_after(admin_page, live_server, kitchen, monkeypatch):
    monkeypatch.setattr(site.get_model_admin(Category), "inlines", [ItemInline])
    admin_page.goto(f"{live_server.url}/admin/admin_app/category/{kitchen.pk}/change/")
    group = admin_page.locator("#items-group")
    add = group.get_by_role("button", name=re.compile("Add another item"))
    add.click()
    group.locator("[name=items-0-name]").fill("Kettle")

    group.locator("[data-formset-row=items-0]").get_by_role("link", name="Add another tag").click()
    dialog = related_dialog(admin_page)
    dialog.locator("[name=name]").fill("eco")
    dialog.get_by_role("button", name="Save", exact=True).click()
    expect(admin_page.locator("dialog")).to_have_count(0)
    expect(group.locator("[data-formset-row=items-0] [data-related] summary")).to_match_aria_snapshot("- text: eco")
    add.click()
    group.locator("[name=items-1-name]").fill("Toaster")
    tags = group.locator("[data-formset-row=items-1] [data-related]")
    tags.locator("summary").click()
    tags.get_by_role("option", name="eco").click()
    admin_page.get_by_role("button", name="Save", exact=True).click()

    expect(admin_page).to_have_url(f"{live_server.url}/admin/admin_app/category/")
    assert sorted(Item.objects.filter(tags__name="eco").values_list("name", flat=True)) == ["Kettle", "Toaster"]
    assert admin_page.errors == []


def test_a_select_stub_in_an_inline_row_loads_the_full_select_and_saves_its_choice(
    admin_page, live_server, kitchen, monkeypatch
):
    monkeypatch.setattr(site.get_model_admin(Category), "inlines", [ItemInline])
    kettle = Item.objects.create(name="Kettle", category=kitchen)
    admin_page.goto(f"{live_server.url}/admin/admin_app/category/{kitchen.pk}/change/")
    status = admin_page.locator("#items-group [data-formset-row=items-0] td:has([name$=-status])")
    expect(status.locator("[data-formwork-stub]")).to_be_attached()

    status.locator("summary").click()
    expect(status.get_by_role("option", name="Active")).to_be_visible()
    expect(admin_page.locator("#items-group .formwork-dirty")).to_have_count(0)
    status.get_by_role("option", name="Active").click()
    expect(admin_page.locator("#items-group .formwork-dirty")).to_have_count(1)
    admin_page.get_by_role("button", name="Save", exact=True).click()

    expect(admin_page).to_have_url(f"{live_server.url}/admin/admin_app/category/")
    kettle.refresh_from_db()
    assert kettle.status == Item.Status.ACTIVE
    assert admin_page.errors == []


class TagRowsInline(TabularInline):
    model = Item.tags.through
    extra = 0


def test_a_tag_added_in_the_dialog_from_the_stub_of_an_inline_row_is_chosen_and_saved(
    admin_page, live_server, kitchen, monkeypatch
):
    model_admin = site.get_model_admin(Item)
    monkeypatch.setattr(model_admin, "fieldsets", [(None, {"fields": ["name", "category"]})])
    monkeypatch.setattr(model_admin, "inlines", [TagRowsInline])
    kettle = Item.objects.create(name="Kettle", category=kitchen)
    kettle.tags.add(Tag.objects.create(name="sale"))
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/{kettle.pk}/change/")
    tag = admin_page.locator('td:has([name$="-0-tag"])')
    expect(tag.locator("[data-related] [data-formwork-stub]")).to_be_attached()

    tag.get_by_role("link", name="Add another tag").click()
    dialog = related_dialog(admin_page)
    dialog.locator("[name=name]").fill("eco")
    dialog.get_by_role("button", name="Save", exact=True).click()
    expect(admin_page.locator("dialog")).to_have_count(0)
    expect(tag.locator("summary")).to_match_aria_snapshot("- text: eco")
    admin_page.get_by_role("button", name="Save", exact=True).click()

    expect(admin_page).to_have_url(f"{live_server.url}/admin/admin_app/item/")
    assert list(kettle.tags.values_list("name", flat=True)) == ["eco"]
    assert admin_page.errors == []


class SlugInline(TabularInline):
    model = Item
    fields = ["name", "slug"]
    prepopulated_fields = {"slug": ["name"]}
    extra = 0


def test_inline_rows_fill_their_own_slug_and_a_saved_row_keeps_its_slug(admin_page, live_server, kitchen, monkeypatch):
    """The third row moves up after the second leaves, and still fills its slug."""
    monkeypatch.setattr(site.get_model_admin(Category), "inlines", [SlugInline])
    Item.objects.create(name="Kettle", slug="kettle-classic", category=kitchen)
    admin_page.goto(f"{live_server.url}/admin/admin_app/category/{kitchen.pk}/change/")
    group = admin_page.locator("#items-group")
    add = group.get_by_role("button", name=re.compile("Add another item"))

    group.locator("[name=items-0-name]").fill("Kettle Pro")
    add.click()
    add.click()
    group.locator("[name=items-1-name]").fill("Tea Pot")
    group.locator("[data-formset-row=items-1]").get_by_role("button", name="Remove").click()
    group.locator("[name=items-1-name]").fill("Mug Set")

    expect(group.locator("[name=items-0-slug]")).to_have_value("kettle-classic")
    expect(group.locator("[name=items-1-slug]")).to_have_value("mug-set")
    assert admin_page.errors == []


def test_escape_in_the_dialog_closes_it_unless_the_form_has_changes(admin_page, live_server):
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/add/")
    add = admin_page.get_by_role("link", name="Add another category")

    add.click()
    expect(related_dialog(admin_page).locator("[name=name]")).to_be_focused()
    admin_page.keyboard.press("Escape")
    expect(admin_page.locator("dialog")).to_have_count(0)
    expect(add).to_be_focused()

    add.click()
    name = related_dialog(admin_page).locator("[name=name]")
    name.fill("Garden")
    admin_page.once("dialog", lambda prompt: prompt.dismiss())
    with admin_page.expect_event("dialog") as prompt:
        admin_page.keyboard.press("Escape")
    assert prompt.value.type == "beforeunload"
    expect(name).to_have_value("Garden")
    assert admin_page.errors == []


def test_leaving_the_form_asks_first_after_a_pick_in_a_dropdown(admin_page, live_server, kitchen):
    url = f"{live_server.url}/admin/admin_app/item/add/"
    admin_page.goto(url)
    field = admin_page.locator("#id_category_field")
    field.locator("summary").click()
    field.get_by_role("option", name="Kitchen").click()

    admin_page.once("dialog", lambda prompt: prompt.dismiss())
    with admin_page.expect_event("dialog") as prompt:
        admin_page.get_by_label("Breadcrumbs").get_by_role("link", name="Items").click()
    assert prompt.value.type == "confirm"
    expect(admin_page).to_have_url(url)
    assert admin_page.errors == []


def test_leaving_the_form_without_a_change_asks_nothing(admin_page, live_server, kitchen):
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/add/")
    prompts = []
    admin_page.on("dialog", lambda prompt: (prompts.append(prompt.type), prompt.dismiss()))
    field = admin_page.locator("#id_category_field")
    field.locator("summary").click()
    admin_page.keyboard.press("Escape")

    admin_page.get_by_label("Breadcrumbs").get_by_role("link", name="Items").click()
    expect(admin_page).to_have_url(f"{live_server.url}/admin/admin_app/item/")
    assert prompts == []
    assert admin_page.errors == []


@pytest.mark.parametrize("featured", [True, False])
def test_a_changed_switch_takes_the_color_of_a_changed_text_field(admin_page, live_server, kitchen, featured):
    """A switch turned off is marked as well as one turned on."""
    item = Item.objects.create(name="Kettle", category=kitchen, is_featured=featured)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/{item.pk}/change/")
    name = admin_page.locator("[name=name]")
    switch = admin_page.locator("[name=is_featured]")
    rest = switch.evaluate("el => getComputedStyle(el).borderColor")

    name.fill("Kettle 2")
    switch.click()

    expect(switch.locator("xpath=ancestor::fieldset[1]")).to_have_class(re.compile(r"\bformwork-dirty\b"))
    admin_page.wait_for_function(
        "([a, b]) => getComputedStyle(a).borderColor === getComputedStyle(b).borderColor",
        arg=[switch.element_handle(), name.element_handle()],
    )
    assert switch.evaluate("el => getComputedStyle(el).borderColor") != rest
    assert admin_page.errors == []


def test_a_switch_put_back_after_a_failed_save_loses_its_mark(admin_page, live_server, kitchen):
    """The server sends what the switch held at first, so the page sees the change undone."""
    item = Item.objects.create(name="Kettle", category=kitchen, is_featured=False)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/{item.pk}/change/")
    switch = admin_page.locator("[name=is_featured]")
    field = switch.locator("xpath=ancestor::fieldset[1]")
    marked = re.compile(r"\bformwork-dirty-option\b")
    switch.click()
    admin_page.locator("[name=quantity]").fill("-1")
    admin_page.get_by_role("button", name="Save", exact=True).click()
    expect(admin_page.locator("[name=quantity]")).to_have_attribute("aria-invalid", "true")
    expect(switch).to_have_class(marked)

    switch.click()

    expect(switch).not_to_have_class(marked)
    expect(field).not_to_have_class(re.compile(r"\bformwork-dirty\b"))
    assert admin_page.errors == []


def test_the_save_bar_stays_in_view_while_the_form_has_changes(admin_page, live_server, kitchen):
    item = Item.objects.create(name="Kettle", category=kitchen)
    admin_page.set_viewport_size({"width": 1280, "height": 480})
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/{item.pk}/change/")
    bar = admin_page.locator("[data-save-bar]")
    name = admin_page.locator("[name=name]")
    expect(bar).not_to_be_in_viewport()

    name.fill("Kettle 2")
    expect(bar).to_be_in_viewport()
    expect(bar.locator("[data-change-count]")).to_have_text("1")

    name.fill("Kettle")
    expect(bar).not_to_be_in_viewport()

    name.fill("Kettle 2")
    bar.get_by_role("button", name="Discard").click()
    expect(name).to_have_value("Kettle")
    expect(bar).not_to_be_in_viewport()
    prompts = []
    admin_page.on("dialog", lambda prompt: (prompts.append(prompt.type), prompt.dismiss()))
    admin_page.get_by_label("Breadcrumbs").get_by_role("link", name="Items").click()
    expect(admin_page).to_have_url(f"{live_server.url}/admin/admin_app/item/")
    assert prompts == []
    assert admin_page.errors == []


def test_a_way_to_save_from_the_menu_comes_first_next_time_but_not_from_the_shortcut(admin_page, live_server, kitchen):
    item = Item.objects.create(name="Kettle", category=kitchen)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/{item.pk}/change/")
    main = admin_page.locator("[data-save]")
    name = admin_page.locator("[name=name]")

    name.fill("Kettle 2")
    with admin_page.expect_navigation():
        admin_page.keyboard.press("ControlOrMeta+s")
    expect(name).to_have_value("Kettle 2")
    expect(main).to_have_attribute("name", "_save")

    name.fill("Kettle 3")
    admin_page.get_by_role("button", name="More ways to save").click()
    with admin_page.expect_navigation():
        admin_page.get_by_role("menuitem", name="Save and continue editing").click()
    expect(main).to_have_attribute("name", "_continue")
    expect(main).to_have_text("Save and continue editing")
    item.refresh_from_db()
    assert item.name == "Kettle 3"
    assert admin_page.errors == []


def test_an_inline_row_marked_for_deletion_counts_as_a_change(admin_page, live_server, kitchen):
    item = Item.objects.create(name="Kettle", category=kitchen)
    Part.objects.create(item=item, name="Lid")
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/{item.pk}/change/")
    count = admin_page.locator("[data-save-bar] [data-change-count]")

    admin_page.locator("[name=parts-0-DELETE]").check(force=True)

    expect(count).to_have_text("1")
    assert admin_page.errors == []


def test_another_inline_page_asks_before_it_drops_the_changes_on_this_one(
    admin_page, live_server, kitchen, monkeypatch
):
    monkeypatch.setattr(PartInline, "per_page", 2)
    item = Item.objects.create(name="Kettle", category=kitchen)
    for name in ["Lid", "Handle", "Spout"]:
        Part.objects.create(item=item, name=name)
    url = f"{live_server.url}/admin/admin_app/item/{item.pk}/change/"
    admin_page.goto(url)
    first = admin_page.locator("[name=parts-0-name]")
    count = admin_page.locator("[data-save-bar] [data-change-count]")
    first.fill("Cap")

    admin_page.once("dialog", lambda prompt: prompt.dismiss())
    with admin_page.expect_event("dialog"):
        admin_page.locator("#parts-page-next").click()
    expect(admin_page).to_have_url(url)
    expect(first).to_have_value("Cap")

    admin_page.once("dialog", lambda prompt: prompt.accept())
    admin_page.locator("#parts-page-next").click()
    expect(admin_page).to_have_url(f"{url}?parts-page=2")
    expect(first).to_have_value("Spout")
    expect(admin_page.locator("#parts-page-2")).to_be_focused()
    expect(count).to_have_text("0")

    admin_page.locator("#parts-page-prev").click()
    expect(admin_page).to_have_url(url)
    expect(first).to_have_value("Lid")
    assert admin_page.errors == []


def test_text_typed_while_a_page_of_stacked_rows_loads_does_not_reach_the_next_record(
    admin_page, live_server, kitchen, monkeypatch
):
    monkeypatch.setattr(ReviewInline, "per_page", 1)
    item = Item.objects.create(name="Kettle", category=kitchen)
    for author in ("Ada", "Grace"):
        Review.objects.create(item=item, author=author)
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/{item.pk}/change/")
    author = admin_page.locator("[name=reviews-0-author]")
    shown = author.input_value()
    page_url = re.compile(r"reviews-page=2")
    routes = hold(admin_page, page_url)
    with admin_page.expect_request(page_url):
        admin_page.locator("#reviews-page-next").click()

    author.fill("Changed")
    for route in routes:
        route.continue_()

    expect(author).to_have_value(({"Ada", "Grace"} - {shown}).pop())
    expect(admin_page.locator("[data-save-bar] [data-change-count]")).to_have_text("0")
    assert admin_page.errors == []


@pytest.fixture
def paged_kettle(live_server, kitchen, monkeypatch):
    monkeypatch.setattr(PartInline, "per_page", 2)
    monkeypatch.setattr(PartInline, "extra", 0)
    item = Item.objects.create(name="Kettle", category=kitchen)
    for name in ["Lid", "Handle", "Spout"]:
        Part.objects.create(item=item, name=name)
    return f"{live_server.url}/admin/admin_app/item/{item.pk}/change/"


def test_inline_pager_keeps_its_place_next_to_a_shorter_page(admin_page, paged_kettle):
    admin_page.set_viewport_size({"width": 1280, "height": 400})
    admin_page.goto(paged_kettle)
    pager = admin_page.locator("#parts-group [data-inline-pages]")
    first = admin_page.locator("[name=parts-0-name]")
    pager.evaluate("pager => pager.scrollIntoView({block: 'end'})")
    top = pager.bounding_box()["y"]

    admin_page.locator("#parts-page-next").click()
    expect(first).to_have_value("Spout")
    assert pager.bounding_box()["y"] == pytest.approx(top, abs=1)

    admin_page.locator("#parts-page-prev").click()
    expect(first).to_have_value("Lid")
    assert pager.bounding_box()["y"] == pytest.approx(top, abs=1)
    assert admin_page.errors == []


def test_another_inline_page_adds_after_its_own_rows_and_discard_stays_on_it(admin_page, paged_kettle):
    admin_page.goto(paged_kettle)
    admin_page.locator("#parts-page-next").click()
    expect(admin_page.locator("[name=parts-0-name]")).to_have_value("Spout")

    admin_page.locator("#parts-group").get_by_role("button", name="Add another").click()
    added = admin_page.locator("[name=parts-1-name]")
    added.fill("Base")
    admin_page.locator("[data-discard]").click()

    expect(added).to_have_count(0)
    expect(admin_page).to_have_url(f"{paged_kettle}?parts-page=2")
    expect(admin_page.locator("[name=parts-0-name]")).to_have_value("Spout")
    assert admin_page.errors == []


@action(description="Archive this %(verbose_name)s", location=ActionLocation.CHANGE_FORM)
def archive(modeladmin, request, queryset):
    queryset.update(status=Item.Status.ARCHIVED)
    modeladmin.message_user(request, "Archived.")


def test_change_form_actions_wait_until_the_changes_are_saved(admin_page, live_server, kitchen, monkeypatch):
    monkeypatch.setattr(type(site.get_model_admin(Item)), "actions", [archive])
    item = Item.objects.create(name="Kettle", category=kitchen)
    url = f"{live_server.url}/admin/admin_app/item/{item.pk}/change/"
    admin_page.goto(url)
    menu = admin_page.get_by_role("button", name="Actions")

    admin_page.locator("[name=name]").fill("Kettle 2")
    expect(menu).to_have_attribute("aria-disabled", "true")
    tip = menu.locator("xpath=ancestor::*[@data-tip][1]")
    expect(tip).to_have_attribute("data-tip", "Save your changes first")
    expect(tip).to_have_class(re.compile(r"\btooltip\b"))

    admin_page.keyboard.press("ControlOrMeta+s")
    expect(admin_page.get_by_role("status").filter(has_text="was changed successfully")).to_be_visible()
    menu.click()
    admin_page.get_by_role("menuitem", name="Archive this item").click()

    expect(admin_page.get_by_role("status").filter(has_text="Archived.")).to_be_visible()
    expect(admin_page).to_have_url(url)
    item.refresh_from_db()
    assert (item.name, item.status) == ("Kettle 2", Item.Status.ARCHIVED)
    assert admin_page.errors == []


def test_inline_rows_stay_contiguous_after_a_removal(admin_page, live_server, kitchen):
    item = Item.objects.create(name="Kettle", category=kitchen)
    Part.objects.create(item=item, name="Lid")
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/{item.pk}/change/")
    group = admin_page.locator("#parts-group")
    add = group.get_by_role("button", name=re.compile("Add another part"))
    initial = int(group.locator("[name=parts-TOTAL_FORMS]").input_value())

    add.click()
    add.click()
    group.locator(f"[data-formset-row=parts-{initial}]").get_by_role("button", name="Remove").click()
    group.locator(f"[name=parts-{initial}-name]").fill("Handle")
    admin_page.get_by_role("button", name="Save", exact=True).click()

    expect(admin_page.locator("#formwork-admin-messages .alert").first).to_be_visible()
    assert sorted(item.parts.values_list("name", flat=True)) == ["Handle", "Lid"]
    assert admin_page.errors == []


def test_an_import_checks_the_file_then_saves_it(admin_page, live_server, kitchen, tmp_path):
    kettle = Item.objects.create(name="Kettle", category=kitchen, quantity=1)
    path = tmp_path / "items.csv"
    path.write_text(f"id,name,category__name,quantity\n{kettle.pk},Kettle,Kitchen,5\n,Toaster,Kitchen,2\n")
    admin_page.goto(f"{live_server.url}/admin/admin_app/item/")

    admin_page.get_by_role("link", name="Import").click()
    admin_page.locator("input[type=file]").set_input_files(path)
    admin_page.get_by_role("button", name="Check file").click()
    expect(admin_page.locator("section[id^=import-preview] tbody")).to_contain_text("Toaster")
    admin_page.get_by_role("button", name="Import 2 rows").click()

    expect(admin_page).to_have_url(f"{live_server.url}/admin/admin_app/item/")
    expect(admin_page.locator("#formwork-admin-messages")).to_contain_text("Imported 2 items: 1 added, 1 changed.")
    kettle.refresh_from_db()
    assert kettle.quantity == 5
    assert Item.objects.get(name="Toaster").category == kitchen
    assert admin_page.errors == []


def test_theme_menu_shows_the_sites_own_light_and_dark_theme(admin_page, monkeypatch):
    monkeypatch.setattr(site, "themes", ("cupcake", "coffee"))
    root = admin_page.locator("html")
    admin_page.emulate_media(color_scheme="dark")
    admin_page.reload()
    expect(root).to_have_attribute("data-theme", "coffee")
    admin_page.get_by_role("button", name="Account").click()
    admin_page.get_by_role("button", name="Light").click()
    expect(root).to_have_attribute("data-theme", "cupcake")
    admin_page.reload()
    expect(root).to_have_attribute("data-theme", "cupcake")
