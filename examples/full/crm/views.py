"""The company pages of the app: a list, and a page per company with its whole profile."""

from __future__ import annotations

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.views import View

from django_formwork import FormworkCellMixin, FormworkRowSaveMixin

from .forms import CompanyFilterForm, CompanyForm, CompanyRowForm, CompanyRowFormSet
from .models import Company

PER_PAGE = 20


@login_required
def company_list(request):
    filter_form = CompanyFilterForm(request.GET)
    companies = Company.objects.all()
    if filter_form.is_valid():
        companies = filter_form.filter(companies)
    page = Paginator(companies, PER_PAGE).get_page(request.GET.get("page"))
    formset = CompanyRowFormSet(queryset=page.object_list)
    table = formset.as_rows(reverse("company_row_save"), flush=True, cell_url=reverse("company_cell"))
    return render(request, "crm/company_list.html", {"filter_form": filter_form, "page_obj": page, "table": table})


@method_decorator(login_required, name="dispatch")
class CompanyRowSave(FormworkRowSaveMixin, View):
    """Saves a row of the company list when one of its cells changes."""

    form_class = CompanyRowForm
    queryset = Company.objects.all()
    http_method_names = ["post"]


@method_decorator(login_required, name="dispatch")
class CompanyCell(FormworkCellMixin, View):
    """Loads the full widget of a cell of the company list when the pointer rests on it or it takes the focus."""

    formset_class = CompanyRowFormSet
    queryset = Company.objects.all()
    http_method_names = ["get"]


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
