"""The starter layout: formwork/base.html, its macros and the page shells."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from bs4 import BeautifulSoup
from django import forms
from django.contrib.auth.models import User
from django.contrib.messages import constants
from django.contrib.messages.storage.base import Message
from django.contrib.messages.storage.session import SessionStorage
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.template import engines
from django.template.loader import render_to_string
from django.test import Client, RequestFactory
from django.urls import path

from django_formwork.forms import FormworkForm


def _view(request):
    return HttpResponse()


def _base_page(request):
    return HttpResponse(render_to_string("formwork/base.html", request=request))


urlpatterns = [
    path("projects/", _view, name="project-list"),
    path("logout/", _view, name="logout"),
    path("page/", _base_page),
]


class ProjectFilter(FormworkForm):
    q = forms.CharField(required=False)


def _render(source, context, request=None):
    imports = '{% from "formwork/components.html" import message_list, nav_link, pagination, user_menu with context %}'
    html = engines["jinja2"].from_string(imports + source).render(context, request)
    return BeautifulSoup(html, "html.parser")


def _page(template, context, request=None):
    return BeautifulSoup(render_to_string(template, context, request), "html.parser")


@pytest.mark.unit
@pytest.mark.parametrize(
    ("target", "exact", "path", "current"),
    [
        ("/projects/", False, "/projects/", True),
        ("/projects/", False, "/projects/7/edit/", True),
        ("/projects/", True, "/projects/", True),
        ("/projects/", True, "/projects/7/edit/", False),
        ("/projects/", False, "/people/", False),
        ("/projects", False, "/projects-archive/", False),
        ("project-list", False, "/projects/7/", True),
        ("/", False, "/", True),
        ("/", False, "/projects/", False),
    ],
)
def test_nav_link_marks_the_link_of_the_current_page(settings, target, exact, path, current):
    """A link is current on its page and below it; an exact link only on its page, and "/" only on itself."""
    settings.ROOT_URLCONF = __name__
    request = RequestFactory().get(path)
    soup = _render('{{ nav_link(target, "Projects", exact=exact) }}', {"target": target, "exact": exact}, request)
    assert soup.a.has_attr("aria-current") is current


@pytest.mark.unit
def test_pagination_links_keep_the_query_string(rf):
    page = Paginator(range(100), 10).page(2)
    soup = _render("{{ pagination(page) }}", {"page": page}, rf.get("/projects/", {"q": "oak", "page": "2"}))
    assert soup.select_one("a[rel=next]")["href"] == "?q=oak&page=3"


@pytest.mark.unit
def test_pagination_shows_nothing_for_a_list_that_fits_one_page(rf):
    soup = _render("{{ pagination(page) }}", {"page": Paginator(range(5), 10).page(1)}, rf.get("/projects/"))
    assert soup.nav is None


@pytest.mark.unit
@pytest.mark.parametrize(
    ("level", "role", "color"),
    [
        (constants.ERROR, "alert", "alert-error"),
        (constants.WARNING, "alert", "alert-warning"),
        (constants.SUCCESS, "status", "alert-success"),
        (constants.INFO, "status", "alert-info"),
        (constants.DEBUG, "status", "alert-info"),
    ],
)
def test_the_level_of_a_message_decides_its_look_whatever_its_tag(settings, level, role, color):
    settings.MESSAGE_TAGS = {constants.ERROR: "danger"}
    soup = _render("{{ message_list(messages) }}", {"messages": [Message(level, "Saved")]})
    message = soup.select_one(".alert")
    assert (message["role"], color in message["class"]) == (role, True)


@pytest.mark.unit
@pytest.mark.parametrize(
    ("block", "place"),
    [
        ("{% block content %}<p>Hi</p>{% endblock %}", "main > #formwork-messages:has(.alert) + div h1"),
        (
            '{% block page %}<main id="content"><p>Hi</p></main>{% endblock %}',
            "div:has(+ main) > #formwork-messages .alert",
        ),
        (
            "{% block messages %}{% endblock %}{% block content %}{{ message_list(get_messages(request)) }}{% endblock %}",
            "main > div:has(h1) + #formwork-messages .alert",
        ),
    ],
    ids=["above the heading", "above a page of its own", "where the page puts them"],
)
def test_the_layout_shows_each_message_once(rf, block, place):
    request = rf.get("/")
    request.session = {}
    request._messages = SessionStorage(request)
    request._messages.add(constants.SUCCESS, "Saved.")
    html = engines["jinja2"].from_string('{% extends "formwork/base.html" %}' + block).render({"title": "Hi"}, request)
    soup = BeautifulSoup(html, "html.parser")
    assert soup.select_one(place) is not None
    assert len(soup.select(".alert")) == 1


@pytest.mark.unit
@pytest.mark.parametrize(("urlconf", "actions"), [(__name__, ["/logout/"]), ("e2e.urls", [])])
def test_user_menu_offers_a_logout_where_the_project_routes_one(rf, settings, urlconf, actions):
    settings.ROOT_URLCONF = urlconf
    request = rf.get("/")
    request.user = User(username="ada")
    soup = _render("{{ user_menu(request.user) }}", {}, request)
    assert [form["action"] for form in soup.select("form")] == actions


@pytest.mark.unit
def test_user_menu_lists_the_callers_links_above_log_out(rf, settings):
    settings.ROOT_URLCONF = __name__
    request = rf.get("/")
    request.user = User(username="ada")
    source = '{% call user_menu(request.user) %}<li><a href="/settings/">Settings</a></li>{% endcall %}'
    soup = _render(source, {}, request)
    assert [item.get_text(strip=True) for item in soup.select(".menu li")] == ["Settings", "Log out"]


@pytest.mark.unit
@pytest.mark.parametrize(
    ("name", "avatar_url", "avatar"),
    [("", "", "a"), ("Ada Byron King", "", "AK"), ("Ada", "/media/ada.png", "/media/ada.png")],
)
def test_user_menu_avatar_shows_the_picture_or_the_initials(rf, settings, name, avatar_url, avatar):
    settings.ROOT_URLCONF = __name__
    request = rf.get("/")
    request.user = User(username="ada")
    soup = _render("{{ user_menu(request.user, name=name, avatar_url=avatar_url) }}", locals(), request)
    button = soup.select_one("[role=button]")
    assert (button.img["src"] if button.img else button.span.get_text(strip=True)) == avatar


@pytest.mark.unit
@pytest.mark.parametrize("compact", [False, True])
def test_user_menu_names_a_user_whose_model_has_only_a_username(rf, settings, compact):
    settings.ROOT_URLCONF = __name__
    request = rf.get("/")
    request.user = SimpleNamespace(get_username=lambda: "ada")
    soup = _render("{{ user_menu(request.user, compact=compact) }}", {"compact": compact}, request)
    assert soup.select_one(".dropdown-content p").get_text(strip=True) == "ada"


@pytest.mark.integration
def test_page_with_full_width_sections_replaces_the_main_column(rf):
    source = '{% extends "formwork/base.html" %}{% block page %}<main id="content">Hero</main>{% endblock %}'
    html = engines["jinja2"].from_string(source).render({}, rf.get("/"))
    assert [main.get_text(strip=True) for main in BeautifulSoup(html, "html.parser").select("main")] == ["Hero"]


@pytest.mark.unit
@pytest.mark.parametrize(
    ("setting", "context", "pair"),
    [
        (None, {}, ["light", "dark"]),
        (("cupcake", "coffee"), {}, ["cupcake", "coffee"]),
        (("cupcake", "coffee"), {"theme_pair": ("nord", "dim")}, ["nord", "dim"]),
    ],
)
def test_base_page_names_the_light_and_the_dark_theme_of_its_menu(rf, settings, setting, context, pair):
    """FORMWORK_THEMES names the pair, and a page's theme_pair, as a context processor gives it per site, wins."""
    if setting:
        settings.FORMWORK_THEMES = setting
    html = engines["jinja2"].from_string('{% extends "formwork/base.html" %}').render(context, rf.get("/"))
    root = BeautifulSoup(html, "html.parser").html
    assert [root["data-light-theme"], root["data-dark-theme"]] == pair


@pytest.mark.integration
def test_base_page_gives_its_htmx_requests_the_csrf_token(settings):
    settings.ROOT_URLCONF = __name__
    settings.MIDDLEWARE = [*settings.MIDDLEWARE, "django.middleware.csrf.CsrfViewMiddleware"]
    client = Client(enforce_csrf_checks=True)
    body = BeautifulSoup(client.get("/page/").content, "html.parser").body
    headers = json.loads(body["hx-headers:inherited"])
    assert [client.post("/projects/").status_code, client.post("/projects/", headers=headers).status_code] == [403, 200]


@pytest.mark.integration
@pytest.mark.parametrize(("objects", "cells", "empty"), [(["Oak", "Ash"], ["Oak", "Ash"], False), ([], [], True)])
def test_list_shell_shows_a_row_per_object_or_the_empty_state(rf, objects, cells, empty):
    soup = _page("formwork/pages/list.html", {"object_list": objects}, rf.get("/projects/"))
    assert [cell.get_text(strip=True) for cell in soup.select("tbody td")] == cells
    assert ("Nothing here" in soup.main.get_text()) is empty


@pytest.mark.integration
@pytest.mark.parametrize(("data", "clear"), [(None, False), ({"q": ""}, False), ({"q": "oak"}, True)])
def test_list_shell_offers_clear_while_a_filter_is_on(rf, data, clear):
    request = rf.get("/projects/", data or {})
    soup = _page("formwork/pages/list.html", {"filter_form": ProjectFilter(data), "object_list": []}, request)
    assert (soup.select_one("form[role=search] a") is not None) is clear


@pytest.mark.integration
def test_list_shell_shows_a_filter_error_that_belongs_to_no_field(rf):
    class RangeFilter(ProjectFilter):
        sort = forms.CharField(widget=forms.HiddenInput)

        def clean(self):
            raise ValidationError("Pick an earlier start.")

    data = {"q": "oak", "sort": "name"}
    soup = _page(
        "formwork/pages/list.html", {"filter_form": RangeFilter(data), "object_list": []}, rf.get("/projects/", data)
    )
    form = soup.select_one("form[role=search]")
    assert "Pick an earlier start." in form.get_text()
    assert [field["value"] for field in form.select("input[name=sort]")] == ["name"]


@pytest.mark.integration
def test_list_shell_puts_the_table_block_between_the_filters_and_the_pages(rf):
    source = '{% extends "formwork/pages/list.html" %}{% block table %}<table id="rows"></table>{% endblock %}'
    context = {
        "filter_form": ProjectFilter({"q": "oak"}),
        "object_list": [],
        "page_obj": Paginator(range(30), 10).page(2),
    }
    html = engines["jinja2"].from_string(source).render(context, rf.get("/projects/", {"q": "oak", "page": "2"}))
    card = BeautifulSoup(html, "html.parser").select_one("main .card")
    assert [child.name for child in card.find_all(recursive=False)] == ["form", "table", "div"]


@pytest.mark.integration
@pytest.mark.parametrize(
    ("context", "hrefs"),
    [
        ({"cancel_url": "/back/"}, ["/back/"]),
        ({"view": SimpleNamespace(success_url="/projects/")}, ["/projects/"]),
        ({"cancel_url": "/back/", "view": SimpleNamespace(success_url="/projects/")}, ["/back/"]),
        ({"view": SimpleNamespace(success_url="/teams/{id}/", object=SimpleNamespace(id=7))}, ["/teams/7/"]),
        ({"view": SimpleNamespace(success_url="/teams/{id}/", object=None)}, []),
        ({}, []),
    ],
)
def test_form_shell_cancels_to_the_cancel_url_or_the_views_success_url(context, hrefs):
    soup = _page("formwork/pages/form.html", {"form": ProjectFilter(), **context})
    assert [link["href"] for link in soup.select("main form a")] == hrefs
