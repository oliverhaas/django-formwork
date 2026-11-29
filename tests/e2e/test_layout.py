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
