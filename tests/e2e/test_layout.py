from __future__ import annotations

import pytest
from playwright.sync_api import expect

from .conftest import _navigate


def _pick_theme(page, name):
    page.get_by_role("button", name="Theme").click()
    page.get_by_role("button", name=name).click()


@pytest.mark.e2e
@pytest.mark.parametrize(("choice", "theme"), [("Dark", "dark"), ("System", None)])
def test_theme_menu_keeps_the_picked_theme_on_the_next_page(page, live_server, choice, theme):
    """A theme applies at once and again on the next page; System gives the page back to the browser's scheme."""
    _navigate(page, live_server, "/layout/")
    _pick_theme(page, "Light")
    expect(page.locator("html")).to_have_attribute("data-theme", "light")
    _pick_theme(page, choice)
    _navigate(page, live_server, "/layout/")
    assert page.evaluate("document.documentElement.dataset.theme ?? null") == theme
    page.get_by_role("button", name="Theme").click()
    expect(page.get_by_role("button", name=choice)).to_have_attribute("aria-pressed", "true")


@pytest.mark.e2e
@pytest.mark.parametrize(
    "close",
    [lambda page: page.keyboard.press("Escape"), lambda page: page.get_by_role("link", name="End").click()],
    ids=["escape", "followed-link"],
)
def test_menu_button_shows_the_links_on_a_narrow_screen(page, live_server, close):
    """On a phone the links hide behind the menu button, which opens them. Escape or a followed link closes them."""
    page.set_viewport_size({"width": 390, "height": 844})
    _navigate(page, live_server, "/layout/")
    link = page.get_by_role("link", name="Layout")
    expect(link).to_be_hidden()
    page.get_by_role("button", name="Menu").click()
    expect(link).to_be_visible()
    close(page)
    expect(link).to_be_hidden()


@pytest.mark.e2e
def test_long_site_name_shrinks_instead_of_widening_the_page(page, live_server):
    """On a phone a long site name ends in an ellipsis, so the page fits the screen and the menu button stays on it."""
    page.set_viewport_size({"width": 390, "height": 844})
    _navigate(page, live_server, "/layout/?brand=Klassenkamerad:in%20Treffpunkt%20Nord")
    width = page.evaluate("document.documentElement.clientWidth")
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    menu = page.get_by_role("button", name="Menu").bounding_box()
    assert menu["x"] + menu["width"] <= width
    name = page.get_by_title("Klassenkamerad:in Treffpunkt Nord")
    assert name.evaluate("el => el.scrollWidth > el.clientWidth")


@pytest.mark.e2e
def test_theme_menu_shows_the_projects_own_light_and_dark_theme(page, live_server, settings):
    """Light and Dark map to FORMWORK_THEMES, and System picks between them by the color scheme, also on page load."""
    settings.FORMWORK_THEMES = ("cupcake", "coffee")
    root = page.locator("html")
    page.emulate_media(color_scheme="light")
    _navigate(page, live_server, "/layout/")
    expect(root).to_have_attribute("data-theme", "cupcake")
    page.emulate_media(color_scheme="dark")
    expect(root).to_have_attribute("data-theme", "coffee")
    _pick_theme(page, "Light")
    expect(root).to_have_attribute("data-theme", "cupcake")
    page.reload()
    expect(root).to_have_attribute("data-theme", "cupcake")
    _pick_theme(page, "Dark")
    expect(root).to_have_attribute("data-theme", "coffee")
    _pick_theme(page, "System")
    expect(root).to_have_attribute("data-theme", "coffee")
