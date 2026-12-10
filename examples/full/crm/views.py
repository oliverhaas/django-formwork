"""The company pages of the app: a list, and a page per company with its whole profile."""

from __future__ import annotations

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render

from .forms import CompanyForm
from .models import Company

PER_PAGE = 20


@login_required
def company_list(request):
    companies = Company.objects.select_related("account_manager")
    page = Paginator(companies, PER_PAGE).get_page(request.GET.get("page"))
    return render(request, "crm/company_list.html", {"page": page})


@login_required
def company_detail(request, pk):
    company = get_object_or_404(Company, pk=pk)
    if request.method == "POST":
        form = CompanyForm(request.POST, instance=company)
        if form.is_valid():
            form.save()
            messages.success(request, f"{company} saved.")
            return redirect("company_detail", pk)
    else:
        form = CompanyForm(instance=company)
    me = getattr(request.user, "member", None)
    return render(request, "crm/company_detail.html", {"company": company, "form": form, "me": me})
