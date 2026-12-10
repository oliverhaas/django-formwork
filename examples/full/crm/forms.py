"""Forms for the company pages of the app."""

from __future__ import annotations

from typing import TYPE_CHECKING

from django import forms
from django.contrib.auth.decorators import login_required
from taskmanager.forms import search_members

from django_formwork import ChoiceLabel, DisplayField, FormworkModelForm
from django_formwork.widgets import DatePicker, Select, TextInput, ToggleInput

from .models import Company
from .widgets import WebsiteInput

if TYPE_CHECKING:
    from django.db.models import QuerySet
    from django.http import HttpRequest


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
