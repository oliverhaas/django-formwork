"""Tests for the company pages: the list and a company's profile."""

from __future__ import annotations

import re

import pytest
from crm.models import Company
from crm.views import PER_PAGE
from django.urls import reverse


def _company(name="Granite Systems", **fields):
    return Company.objects.create(name=name, industry="software", size="m", country="fr", **fields)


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

    linked = re.compile(r'title="(Company \d+)"')
    assert len(linked.findall(first)) == PER_PAGE
    assert linked.findall(second) == [f"Company {PER_PAGE:02}"]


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
