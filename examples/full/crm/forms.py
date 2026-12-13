"""Forms for the company pages of the app."""

from __future__ import annotations

from typing import TYPE_CHECKING

from django import forms
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.urls import reverse
from django.utils.html import format_html
from taskmanager.forms import search_members
from taskmanager.models import Member

from django_formwork import ChoiceLabel, DisplayField, FormworkForm, FormworkModelForm, formwork_modelformset_factory
from django_formwork.widgets import DatePicker, Select, TextInput, ToggleInput

from .models import Company
from .widgets import WebsiteInput

if TYPE_CHECKING:
    from django.db.models import QuerySet
    from django.http import HttpRequest
    from django.utils.safestring import SafeString


def search_companies(_request: HttpRequest) -> QuerySet[Company]:
    """The rows the parent company search offers."""
    return Company.objects.all()


TIER_CHOICES = [(value, ChoiceLabel(label, color=Company.TIER_COLORS[value])) for value, label in Company.Tier.choices]


class CompanyForm(FormworkModelForm):
    """The company page: the whole profile, rendered with ``as_compact()``."""

    tier = forms.ChoiceField(choices=TIER_CHOICES, widget=Select(badges=True))
    created_at = DisplayField(label="Added")

    class Meta:
        model = Company
        fields = [
            "name",
            "legal_name",
            "website",
            "industry",
            "size",
            "founded",
            "parent",
            "tier",
            "source",
            "email",
            "phone",
            "street",
            "postal_code",
            "city",
            "country",
            "time_zone",
            "registration_number",
            "vat_id",
            "billing_email",
            "currency",
            "payment_terms",
            "credit_limit",
            "annual_revenue",
            "account_manager",
            "customer_since",
            "renewal_date",
            "do_not_contact",
            "created_at",
        ]
        widgets = {
            "website": WebsiteInput,
            "industry": Select,
            "size": Select,
            "parent": Select(search_fields=["name"], search_queryset=search_companies, search_decorator=login_required),
            "source": Select,
            "phone": TextInput(attrs={"type": "tel", "autocomplete": "tel"}),
            "country": Select,
            "time_zone": Select,
            "currency": Select,
            "payment_terms": Select,
            "account_manager": Select(
                search_fields=["name", "email"], search_queryset=search_members, search_decorator=login_required
            ),
            "customer_since": DatePicker,
            "renewal_date": DatePicker,
            "do_not_contact": ToggleInput,
        }


class CompanyFilterForm(FormworkForm):
    """The filters of the company list. They come from the URL, so a filtered list can be shared."""

    q = forms.CharField(
        label="Search", required=False, widget=TextInput(attrs={"type": "search", "placeholder": "Name or city"})
    )
    tier = forms.ChoiceField(
        choices=[("", "Any tier"), *Company.Tier.choices],
        required=False,
        widget=Select(attrs={"placeholder": "Any tier"}),
    )
    account_manager = forms.ModelChoiceField(
        queryset=Member.objects.all(),
        required=False,
        empty_label="Anyone",
        widget=Select(
            search_fields=["name", "email"],
            search_queryset=search_members,
            search_decorator=login_required,
            attrs={"placeholder": "Anyone"},
        ),
    )

    def filter(self, companies: QuerySet[Company]) -> QuerySet[Company]:
        """``companies`` narrowed to the valid filters."""
        data = self.cleaned_data
        if data["q"]:
            companies = companies.filter(Q(name__icontains=data["q"]) | Q(city__icontains=data["q"]))
        if data["tier"]:
            companies = companies.filter(tier=data["tier"])
        if data["account_manager"]:
            companies = companies.filter(account_manager=data["account_manager"])
        return companies


def company_link(company: Company) -> SafeString:
    """The company's name, linked to its page."""
    return format_html(
        '<a class="link link-hover link-primary font-medium" href="{}">{}</a>',
        reverse("company_detail", args=[company.pk]),
        company,
    )


class CompanyRowForm(FormworkModelForm):
    """A row of the company list. The name links to the company's page, and a change saves the row."""

    name = DisplayField(source=company_link)
    tier = forms.ChoiceField(choices=TIER_CHOICES, widget=Select(badges=True))
    industry = DisplayField()
    city = DisplayField()

    class Meta:
        model = Company
        fields = ["name", "tier", "industry", "city", "account_manager", "renewal_date"]
        widgets = {
            "account_manager": Select(
                search_fields=["name", "email"], search_queryset=search_members, search_decorator=login_required
            ),
            "renewal_date": DatePicker,
        }


CompanyRowFormSet = formwork_modelformset_factory(Company, form=CompanyRowForm, extra=0, edit_only=True)
