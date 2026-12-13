"""Tests for the company pages: the list and a company's profile."""

from __future__ import annotations

import datetime as dt
import re

import pytest
from crm.models import Company
from crm.views import PER_PAGE
from django.test import Client
from django.urls import reverse


def _company(name="Granite Systems", **fields):
    return Company.objects.create(name=name, industry="software", size="m", country="fr", **fields)


def _listed(page):
    """The names the company list links to their pages."""
    return re.findall(r'href="/app/companies/\d+/">([^<]+)</a>', page)


def _post(company, **changes):
    """The profile form as the page posts it, with `changes` applied."""
    data = {
        "name": company.name,
        "industry": company.industry,
        "size": company.size,
        "tier": company.tier,
        "country": company.country,
        "currency": company.currency,
        "payment_terms": company.payment_terms,
    }
    return data | changes


@pytest.mark.parametrize("name", ["company_list", "company_detail"])
def test_company_pages_send_a_visitor_to_log_in(client, db, name):
    company = _company()
    response = client.get(reverse(name, args=[company.pk] if name == "company_detail" else []))
    assert response.status_code == 302
    assert response["Location"].startswith(reverse("account_login"))


def test_the_company_list_pages_through_the_companies(client, me):
    for index in range(PER_PAGE + 1):
        _company(f"Company {index:02}")

    first = client.get(reverse("company_list")).content.decode()
    second = client.get(reverse("company_list"), {"page": 2}).content.decode()

    assert len(_listed(first)) == PER_PAGE
    assert _listed(second) == [f"Company {PER_PAGE:02}"]


def test_the_company_list_filters_by_the_query_in_the_url(client, me):
    _company("Granite Systems", city="Lyon", tier=Company.Tier.KEY)
    _company("Harbor Health", city="Lyon")
    _company("Lyon Robotics", tier=Company.Tier.KEY, account_manager=me)
    _company("Delta Works", city="Berlin", tier=Company.Tier.KEY)

    by_text_and_tier = client.get(reverse("company_list"), {"q": "lyon", "tier": "key"}).content.decode()
    by_manager = client.get(reverse("company_list"), {"account_manager": me.pk}).content.decode()

    assert _listed(by_text_and_tier) == ["Granite Systems", "Lyon Robotics"]
    assert _listed(by_manager) == ["Lyon Robotics"]


def test_a_row_of_the_company_list_saves_with_the_csrf_token_of_the_page(me, user):
    company = _company()
    browser = Client(enforce_csrf_checks=True)
    browser.force_login(user)

    page = browser.get(reverse("company_list")).content.decode()
    token = re.search(r'"X-CSRFToken": "([^"]+)"', page).group(1)
    response = browser.post(
        reverse("company_row_save"),
        {
            "_formwork_prefix": "form-0",
            "form-0-id": company.pk,
            "form-0-tier": Company.Tier.KEY,
            "form-0-account_manager": me.pk,
            "form-0-renewal_date": "2028-01-15",
        },
        headers={"X-CSRFToken": token},
    )

    assert response.status_code == 200
    company.refresh_from_db()
    assert (company.tier, company.account_manager, company.renewal_date) == (
        Company.Tier.KEY,
        me,
        dt.date(2028, 1, 15),
    )


def test_the_company_page_lists_the_profile_a_line_per_field_and_saves_it(client, me):
    company = _company()
    url = reverse("company_detail", args=[company.pk])

    page = client.get(url).content.decode()
    response = client.post(url, _post(company, city="Lyon", vat_id="FR123456789"))

    rows = re.findall(r'class="formwork-compact-row" data-field="(\w+)"', page)
    assert rows[:3] == ["name", "legal_name", "website"]
    assert rows[-1] == "created_at"
    assert response.status_code == 302
    company.refresh_from_db()
    assert (company.city, company.vat_id) == ("Lyon", "FR123456789")


def test_a_company_cannot_be_its_own_parent(client, me):
    company = _company()

    response = client.post(reverse("company_detail", args=[company.pk]), _post(company, parent=company.pk))

    assert response.status_code == 200
    assert "A company can&#39;t be its own parent." in response.content.decode()
    company.refresh_from_db()
    assert company.parent is None
