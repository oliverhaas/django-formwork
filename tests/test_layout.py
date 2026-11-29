"""The starter layout: formwork/base.html, the tags that fill its sidebar, its partials and the page shells."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from bs4 import BeautifulSoup
from django import forms
from django.contrib.auth.models import User
from django.contrib.messages import constants
from django.contrib.messages.storage.base import Message
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.template import engines
from django.template.loader import render_to_string
from django.urls import path

from django_formwork.forms import FormworkForm


def _view(request):
    return HttpResponse()


urlpatterns = [
    path("projects/", _view, name="project-list"),
    path("logout/", _view, name="logout"),
]


class ProjectFilter(FormworkForm):
    q = forms.CharField(required=False)


def _render(source, context, request=None):
    html = engines["django"].from_string("{% load formwork %}" + source).render(context, request)
    return BeautifulSoup(html, "html.parser")


def _page(template, context, request=None):
    return BeautifulSoup(render_to_string(template, context, request), "html.parser")


@pytest.mark.unit
@pytest.mark.parametrize(
    ("target", "path", "current"),
    [
        ("/projects/", "/projects/", True),
        ("/projects/", "/projects/7/edit/", True),
        ("/projects/", "/people/", False),
        ("/projects", "/projects-archive/", False),
        ("project-list", "/projects/7/", True),
        ("/", "/", True),
        ("/", "/projects/", False),
    ],
)
def test_nav_link_marks_its_page_and_the_pages_below_it_as_current(rf, settings, target, path, current):
    settings.ROOT_URLCONF = __name__
    soup = _render('{% nav_link target "Projects" %}', {"target": target}, rf.get(path))
    assert soup.a.has_attr("aria-current") is current


@pytest.mark.unit
def test_pagination_links_keep_the_query_string(rf):
    page = Paginator(range(100), 10).page(2)
    soup = _render("{% pagination page %}", {"page": page}, rf.get("/projects/", {"q": "oak", "page": "2"}))
    assert soup.select_one("a[rel=next]")["href"] == "?q=oak&page=3"


@pytest.mark.unit
def test_pagination_shows_nothing_for_a_list_that_fits_one_page(rf):
    soup = _render("{% pagination page %}", {"page": Paginator(range(5), 10).page(1)}, rf.get("/projects/"))
    assert soup.nav is None


@pytest.mark.unit
@pytest.mark.parametrize(
    ("level", "role", "sticky"),
    [
        (constants.ERROR, "alert", True),
        (constants.WARNING, "alert", True),
        (constants.SUCCESS, "status", False),
        (constants.INFO, "status", False),
    ],
)
def test_toast_of_an_error_or_a_warning_stays_until_dismissed(level, role, sticky):
    soup = _page("formwork/components.html#toasts", {"messages": [Message(level, "Saved")]})
    toast = soup.select_one("[x-data=formworkToast]")
    assert (toast["role"], toast.has_attr("data-sticky")) == (role, sticky)


@pytest.mark.unit
@pytest.mark.parametrize(("urlconf", "actions"), [(__name__, ["/logout/"]), ("e2e.urls", [])])
def test_user_menu_offers_a_logout_where_the_project_routes_one(rf, settings, urlconf, actions):
    settings.ROOT_URLCONF = urlconf
    request = rf.get("/")
    request.user = User(username="ada")
    soup = _page("formwork/components.html#user_menu", {}, request)
    assert [form["action"] for form in soup.select("form")] == actions


@pytest.mark.integration
@pytest.mark.parametrize(("objects", "cells", "empty"), [(["Oak", "Ash"], ["Oak", "Ash"], False), ([], [], True)])
def test_list_shell_shows_a_row_per_object_or_the_empty_state(objects, cells, empty):
    soup = _page("formwork/pages/list.html", {"object_list": objects})
    assert [cell.get_text(strip=True) for cell in soup.select("tbody td")] == cells
    assert ("Nothing here" in soup.main.get_text()) is empty


@pytest.mark.integration
@pytest.mark.parametrize(("data", "clear"), [(None, False), ({"q": ""}, False), ({"q": "oak"}, True)])
def test_list_shell_offers_clear_while_a_filter_is_on(data, clear):
    soup = _page("formwork/pages/list.html", {"filter_form": ProjectFilter(data), "object_list": []})
    assert (soup.select_one("form[role=search] a") is not None) is clear


@pytest.mark.integration
@pytest.mark.parametrize(
    ("context", "hrefs"),
    [
        ({"cancel_url": "/back/"}, ["/back/"]),
        ({"view": SimpleNamespace(success_url="/projects/")}, ["/projects/"]),
        ({"cancel_url": "/back/", "view": SimpleNamespace(success_url="/projects/")}, ["/back/"]),
        ({}, []),
    ],
)
def test_form_shell_cancels_to_the_cancel_url_or_the_views_success_url(context, hrefs):
    soup = _page("formwork/pages/form.html", {"form": ProjectFilter(), **context})
    assert [link["href"] for link in soup.select("main form a")] == hrefs
