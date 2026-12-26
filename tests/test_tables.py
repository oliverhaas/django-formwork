"""Tests for editable table rendering: ``form.as_row`` / ``formset.as_rows`` and row saving."""

from __future__ import annotations

import copy
import datetime as dt
from urllib.parse import parse_qs, urlsplit

import jinja2
import pytest
from admin_app.models import Category, Item, Tag
from bs4 import BeautifulSoup
from django import forms
from django.core.exceptions import ImproperlyConfigured
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.validators import MaxLengthValidator
from django.db import connection, models, transaction
from django.forms.models import model_to_dict, modelformset_factory
from django.http import Http404
from django.test import RequestFactory
from django.test.utils import CaptureQueriesContext
from django.utils.datastructures import MultiValueDict
from django.utils.html import format_html
from e2e.models import BasicFormData, City, DatedCode, DirtyTrackedData, DirtyUniquePair, Region, UniqueCode

from django_formwork import (
    ColorField,
    DateRange,
    DateRangeField,
    DisplayField,
    FormworkBaseModelFormSet,
    FormworkCellMixin,
    FormworkForm,
    FormworkModelForm,
    FormworkRowSaveMixin,
    formwork_modelformset_factory,
)
from django_formwork.checks import check_unchanged_cells
from django_formwork.forms import PREFIX_INPUT_NAME, UNCHANGED_INPUT_NAME
from django_formwork.renderers import engine
from django_formwork.search import SEARCH_PAGE_SIZE
from django_formwork.widgets import (
    CardRadioSelect,
    CheckboxSelectMultiple,
    ChoiceLabel,
    ComboBox,
    ComboBoxMultiple,
    Select,
    SelectMultiple,
    TimePicker,
)

pytestmark = pytest.mark.django_db


class CodeRowForm(FormworkModelForm):
    class Meta:
        model = UniqueCode
        fields = ["code", "label"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["label"].disabled = True


def test_as_row_renders_tbody_with_autosave_wiring():
    obj = UniqueCode.objects.create(code="A", label="alpha")
    html = CodeRowForm(instance=obj).as_row(save_url="/save/")

    assert html.startswith("<tbody")
    assert 'hx-post="/save/"' in html
    assert 'hx-swap="outerMorph"' in html
    assert f'name="{PREFIX_INPUT_NAME}"' in html
    assert 'name="code"' in html
    assert 'name="label"' not in html
    assert "alpha" in html


@pytest.mark.parametrize("save_url", ["", "/save/"])
@pytest.mark.parametrize("files", [False, True])
def test_only_a_row_that_saves_a_file_by_itself_posts_as_multipart(save_url, files):
    class RowForm(FormworkForm):
        note = forms.FileField() if files else forms.CharField()

    row = BeautifulSoup(RowForm().as_row(save_url=save_url), "html.parser").tbody

    assert row.get("hx-encoding") == ("multipart/form-data" if save_url and files else None)


def test_as_row_without_save_url_is_static():
    obj = UniqueCode.objects.create(code="A", label="alpha")
    html = CodeRowForm(instance=obj).as_row()
    assert "hx-post" not in html
    assert f'name="{PREFIX_INPUT_NAME}"' not in html


def test_as_rows_renders_table_with_header_and_one_tbody_per_row():
    UniqueCode.objects.create(code="A", label="alpha")
    UniqueCode.objects.create(code="B", label="beta")
    formset_cls = formwork_modelformset_factory(UniqueCode, form=CodeRowForm, extra=0)
    formset = formset_cls(queryset=UniqueCode.objects.order_by("code"))

    soup = BeautifulSoup(formset.as_rows(save_url="/save/"), "html.parser")

    assert "Code" in soup.thead.get_text()
    assert len(soup.select("table > tbody")) == 2
    assert "alpha" in soup.get_text() and "beta" in soup.get_text()


def test_disabled_multiple_choice_cell_shows_the_chosen_labels():
    class TagsForm(FormworkForm):
        tags = forms.MultipleChoiceField(choices=[("a", "Apples"), ("b", "Bananas")], disabled=True)

    html = TagsForm(initial={"tags": ["a", "b"]}).as_row()

    assert "Apples, Bananas" in html


def test_a_display_column_shows_the_value_of_its_source_as_text():
    UniqueCode.objects.create(code="A", label="alpha")
    form = type("CodeForm", (CodeRowForm,), {"summary": DisplayField(source=lambda obj: [obj.code, obj.label])})
    formset = formwork_modelformset_factory(UniqueCode, form=form, extra=0)(queryset=UniqueCode.objects.all())

    cell = BeautifulSoup(formset.as_rows(), "html.parser").find("td", attrs={"data-field": "summary"})

    assert cell.get_text(strip=True) == "A, alpha"
    assert cell.find("input") is None


def test_row_url_gives_a_row_an_open_link():
    first = UniqueCode.objects.create(code="A")
    UniqueCode.objects.create(code="B")

    class LinkedRows(CodeFormSet):
        can_add = False
        can_delete = False

        def row_url(self, form):
            return f"/codes/{form.instance.pk}/" if form.instance == first else ""

    html = LinkedRows(queryset=UniqueCode.objects.order_by("code")).as_rows()

    linked, plain = BeautifulSoup(html, "html.parser").select("table > tbody")
    assert linked.find("a", attrs={"aria-label": "Open"})["href"] == f"/codes/{first.pk}/"
    assert plain.find("a", attrs={"aria-label": "Open"}) is None


class DetailedRows(formwork_modelformset_factory(UniqueCode, form=CodeRowForm, extra=0)):
    def row_details(self, form):
        return form.instance.label or None


def test_row_details_open_under_their_row_and_a_row_without_any_keeps_the_column():
    UniqueCode.objects.create(code="A", label="alpha")
    UniqueCode.objects.create(code="B")

    soup = BeautifulSoup(DetailedRows(queryset=UniqueCode.objects.order_by("code")).as_rows(), "html.parser")

    detailed, plain = soup.select("table > tbody")
    toggle = detailed.select_one("details[data-row-toggle] summary")
    assert detailed.find(id=toggle["aria-controls"]).get_text(strip=True) == "alpha"
    assert plain.select("[data-row-toggle], [data-row-details]") == []
    assert len(soup.thead.find_all("th")) == len(plain.tr.find_all("td"))


@pytest.mark.parametrize(
    ("label", "bold"), [("<b>alpha</b>", False), (format_html("<b>{}</b>", "alpha"), True)], ids=["text", "html"]
)
def test_row_details_show_as_text_unless_marked_safe(label, bold):
    UniqueCode.objects.create(code="A")

    class Rows(DetailedRows):
        def row_details(self, form):
            return label

    details = BeautifulSoup(Rows(queryset=UniqueCode.objects.all()).as_rows(), "html.parser").select_one(
        "[data-row-details]"
    )

    assert (details.find("b") is not None) is bold


def test_an_autosaved_table_has_no_row_details():
    UniqueCode.objects.create(code="A", label="alpha")

    html = DetailedRows(queryset=UniqueCode.objects.all()).as_rows(save_url="/save/")

    assert BeautifulSoup(html, "html.parser").select("[data-row-toggle], [data-row-details]") == []


def test_as_rows_renders_a_plain_model_form():
    class PlainForm(forms.ModelForm):
        class Meta:
            model = UniqueCode
            fields = ["code"]

    UniqueCode.objects.create(code="A")
    formset = formwork_modelformset_factory(UniqueCode, form=PlainForm, extra=0)(queryset=UniqueCode.objects.all())

    cell = BeautifulSoup(formset.as_rows(), "html.parser").find("td", attrs={"data-field": "code"})

    assert cell.find("input")["value"] == "A"


def test_an_app_listed_first_overrides_the_row_template(settings, tmp_path, monkeypatch):
    app = tmp_path / "row_override"
    override = app / "jinja2" / "formwork" / "tables" / "row.html"
    override.parent.mkdir(parents=True)
    (app / "__init__.py").write_text("")
    override.write_text("<tbody>project row</tbody>")
    monkeypatch.syspath_prepend(tmp_path)
    settings.INSTALLED_APPS = ["row_override", *settings.INSTALLED_APPS]

    html = CodeRowForm(instance=UniqueCode.objects.create(code="A")).as_row()

    assert "project row" in html


def test_a_django_template_renders_the_rows_of_a_form_that_names_one(settings, tmp_path):
    (tmp_path / "rows").mkdir()
    (tmp_path / "rows" / "code.html").write_text("<tbody>{{ form.code.value }} in a project row</tbody>")
    settings.TEMPLATES = [{**settings.TEMPLATES[0], "DIRS": [tmp_path]}]

    class ProjectRowForm(CodeRowForm):
        template_name_row = "rows/code.html"

    html = ProjectRowForm(instance=UniqueCode.objects.create(code="A")).as_row()

    assert "A in a project row" in html


def test_row_save_updates_only_editable_fields():
    obj = UniqueCode.objects.create(code="A", label="alpha")

    class SaveView(FormworkRowSaveMixin):
        form_class = CodeRowForm
        queryset = UniqueCode.objects.all()

    request = RequestFactory().post(
        "/save/",
        {"code": "Z", "label": "IGNORED", "id": str(obj.pk), PREFIX_INPUT_NAME: ""},
    )
    response = SaveView().post(request)

    obj.refresh_from_db()
    assert obj.code == "Z"
    assert obj.label == "alpha"
    assert b"<tbody" in response.content
    assert b"Z" in response.content


def test_row_save_malformed_pk_raises_404_not_500():
    class SaveView(FormworkRowSaveMixin):
        form_class = CodeRowForm
        queryset = UniqueCode.objects.all()

    request = RequestFactory().post(
        "/save/",
        {"code": "Z", "id": "not-a-number", PREFIX_INPUT_NAME: ""},
    )
    with pytest.raises(Http404):
        SaveView().post(request)


def test_row_save_rerenders_pk_so_the_next_edit_finds_it():
    # A prefixed (formset) row saved once must re-render its pk, or the next autosave 404s / KeyErrors.
    obj = UniqueCode.objects.create(code="A", label="alpha")

    class SaveView(FormworkRowSaveMixin):
        form_class = CodeRowForm
        queryset = UniqueCode.objects.all()

    request = RequestFactory().post(
        "/save/",
        {"form-0-code": "Z", "form-0-id": str(obj.pk), PREFIX_INPUT_NAME: "form-0"},
    )
    response = SaveView().post(request)

    assert b'name="form-0-id"' in response.content
    assert f'value="{obj.pk}"'.encode() in response.content


def test_row_save_cannot_reach_a_row_outside_the_queryset():
    obj = UniqueCode.objects.create(code="A", label="alpha")

    class SaveView(FormworkRowSaveMixin):
        form_class = CodeRowForm
        queryset = UniqueCode.objects.exclude(pk=obj.pk)

    request = RequestFactory().post("/save/", {"code": "Z", "id": str(obj.pk), PREFIX_INPUT_NAME: ""})
    with pytest.raises(Http404):
        SaveView().post(request)

    obj.refresh_from_db()
    assert obj.code == "A"


def test_row_save_without_a_queryset_is_rejected():
    obj = UniqueCode.objects.create(code="A", label="alpha")

    class SaveView(FormworkRowSaveMixin):
        form_class = CodeRowForm

    request = RequestFactory().post("/save/", {"code": "Z", "id": str(obj.pk), PREFIX_INPUT_NAME: ""})
    with pytest.raises(ImproperlyConfigured, match="queryset"):
        SaveView().post(request)


class CodeLabelSave(FormworkRowSaveMixin):
    form_class = type(
        "CodeLabelForm",
        (FormworkModelForm,),
        {"Meta": type("Meta", (), {"model": UniqueCode, "fields": ["code", "label"]})},
    )
    queryset = UniqueCode.objects.all()


@pytest.mark.parametrize("code", ["Z", ""])
def test_a_self_saving_row_keeps_what_someone_else_saved_in_an_unchanged_cell(code):
    obj = UniqueCode.objects.create(code="A", label="alpha")
    marker = BeautifulSoup(CodeLabelSave.form_class(instance=obj).as_row("/save/"), "html.parser").find(
        attrs={"data-formwork-unchanged": True}
    )
    UniqueCode.objects.update(label="from someone else")

    response = CodeLabelSave().post(
        RequestFactory().post(
            "/save/", {"code": code, marker["name"]: "label", "id": str(obj.pk), PREFIX_INPUT_NAME: ""}
        )
    )

    obj.refresh_from_db()
    assert marker["data-formwork-unchanged"] == "code label"
    assert (obj.code, obj.label) == (code or "A", "from someone else")
    row = BeautifulSoup(response.content, "html.parser")
    assert row.find("input", attrs={"name": "label"})["value"] == "from someone else"
    assert row.find("input", attrs={"name": marker["name"]})["data-formwork-unchanged"] == "code label"


def test_a_self_saving_row_that_names_no_cell_posts_in_full():
    obj = UniqueCode.objects.create(code="A", label="alpha")

    CodeLabelSave().post(
        RequestFactory().post(
            "/save/", {"code": "Z", "label": "", UNCHANGED_INPUT_NAME: "", "id": str(obj.pk), PREFIX_INPUT_NAME: ""}
        )
    )

    obj.refresh_from_db()
    assert (obj.code, obj.label) == ("Z", "")


def test_a_row_saves_by_itself_while_force_async_is_on(settings):
    settings.FORMWORK_FORCE_ASYNC = True
    obj = UniqueCode.objects.create(code="A", label="alpha")

    CodeLabelSave().post(RequestFactory().post("/save/", {"code": "Z", "id": str(obj.pk), PREFIX_INPUT_NAME: ""}))

    obj.refresh_from_db()
    assert obj.code == "Z"


class AttachmentRowForm(CodeRowForm):
    attachment = forms.FileField()


def test_row_save_passes_uploaded_files_to_the_form():
    obj = UniqueCode.objects.create(code="A", label="alpha")

    class SaveView(FormworkRowSaveMixin):
        form_class = AttachmentRowForm
        queryset = UniqueCode.objects.all()

    upload = SimpleUploadedFile("note.txt", b"hi")
    request = RequestFactory().post(
        "/save/",
        {"code": "Z", "id": str(obj.pk), PREFIX_INPUT_NAME: "", "attachment": upload},
    )
    SaveView().post(request)

    obj.refresh_from_db()
    assert obj.code == "Z"


class HelpRowForm(FormworkModelForm):
    class Meta:
        model = UniqueCode
        fields = ["code", "label"]
        help_texts = {"label": "Shown in lists"}


CodeFormSet = formwork_modelformset_factory(UniqueCode, form=HelpRowForm, extra=0, can_delete=True)


def posted_inputs(html):
    soup = BeautifulSoup(html, "html.parser")
    inputs = [field for field in soup.find_all("input") if not field.find_parent("template")]
    return {
        field["name"]: field.get("value", "")
        for field in inputs
        if field.get("type") != "checkbox" or field.has_attr("checked")
    }


def test_as_rows_posts_back_as_a_valid_formset():
    UniqueCode.objects.create(code="A", label="alpha")
    queryset = UniqueCode.objects.all()

    formset = CodeFormSet(posted_inputs(CodeFormSet(queryset=queryset).as_rows()), queryset=queryset)

    assert formset.is_valid(), formset.errors


@pytest.mark.parametrize(
    ("attrs", "save_url", "can_add"),
    [({}, "", True), ({}, "/save/", False), ({"can_add": False}, "", False), ({"edit_only": True}, "", False)],
)
def test_add_another_needs_a_formset_that_grows_on_one_save(attrs, save_url, can_add):
    formset = type("Rows", (CodeFormSet,), attrs)(queryset=UniqueCode.objects.none())

    soup = BeautifulSoup(formset.as_rows(save_url), "html.parser")

    template = soup.find("template")
    assert (
        template is not None and template.find("input", attrs={"name": "form-__prefix__-code"}) is not None
    ) is can_add
    assert ("Add another" in soup.get_text()) is can_add


def test_a_saved_row_has_a_delete_toggle_and_a_new_row_a_remove_button():
    UniqueCode.objects.create(code="A")
    formset = formwork_modelformset_factory(UniqueCode, form=HelpRowForm, extra=1, can_delete=True)(
        queryset=UniqueCode.objects.all()
    )

    soup = BeautifulSoup(formset.as_rows(), "html.parser")

    saved, new = soup.select("table > tbody")
    assert saved.find("input", attrs={"name": "form-0-DELETE", "type": "checkbox"}) is not None
    assert new.find("input", attrs={"name": "form-1-DELETE"}) is None
    assert new.find("button", attrs={"aria-label": "Remove"}) is not None
    assert "Delete" not in soup.thead.get_text()


def test_a_required_column_has_the_asterisk_and_help_text_shows_in_the_header():
    formset = CodeFormSet(queryset=UniqueCode.objects.none())

    code, label = BeautifulSoup(formset.as_rows(), "html.parser").thead.find_all("th")[:2]

    assert code.find(string="*") is not None
    assert label.find(string="*") is None
    tip = label.select_one(".formwork-help-tip > .tooltip-content")
    assert (tip.get_text(), tip["aria-hidden"]) == ("Shown in lists", "true")
    assert label["aria-describedby"] == tip["id"]


def test_an_invalid_row_keeps_its_changed_marks_and_describes_the_error():
    UniqueCode.objects.create(code="A", label="alpha")
    queryset = UniqueCode.objects.all()
    data = {**posted_inputs(CodeFormSet(queryset=queryset).as_rows()), "form-0-code": ""}
    formset = CodeFormSet(data, queryset=queryset)
    assert not formset.is_valid()

    soup = BeautifulSoup(formset.as_rows(), "html.parser")

    code = soup.find("td", attrs={"data-field": "code"})
    label = soup.find("td", attrs={"data-field": "label"})
    assert code.has_attr("data-formwork-changed")
    assert not label.has_attr("data-formwork-changed")
    error = code.find(attrs={"role": "tooltip"})
    assert error["id"] in code.find("input", attrs={"name": "form-0-code"})["aria-describedby"].split()
    assert "required" in error.get_text()


@pytest.mark.parametrize(("code", "marked"), [("Z", False), ("", True)])
def test_row_save_drops_the_changed_marks_only_when_the_row_saved(code, marked):
    obj = UniqueCode.objects.create(code="A", label="alpha")

    class SaveView(FormworkRowSaveMixin):
        form_class = CodeRowForm
        queryset = UniqueCode.objects.all()

    response = SaveView().post(
        RequestFactory().post("/save/", {"code": code, "id": str(obj.pk), PREFIX_INPUT_NAME: ""})
    )

    assert (b"data-formwork-changed" in response.content) is marked


def test_formset_media_loads_the_table_script():
    formset = CodeFormSet(queryset=UniqueCode.objects.none())

    assert "formwork/tables.js" in str(formset.media)


class CityRowForm(FormworkModelForm):
    class Meta:
        model = City
        fields = ["name", "region"]
        widgets = {"region": Select()}


CityFormSet = formwork_modelformset_factory(City, form=CityRowForm, extra=1)


class CityCell(FormworkCellMixin):
    formset_class = CityFormSet
    queryset = City.objects.all()


@pytest.fixture
def cities():
    north, south = Region.objects.create(name="North"), Region.objects.create(name="South")
    return [City.objects.create(name="Aberdeen", region=north), City.objects.create(name="Brighton", region=south)]


def _cell(view, **query):
    return BeautifulSoup(view().get(RequestFactory().get("/cells/", query)).content, "html.parser")


def test_as_rows_with_a_cell_url_renders_the_selects_of_the_saved_rows_as_stubs(cities):
    html = CityFormSet(queryset=City.objects.all()).as_rows(cell_url="/cells/?table=cities")

    soup = BeautifulSoup(html, "html.parser")
    stubs = [parse_qs(urlsplit(stub["data-formwork-stub"]).query) for stub in soup.select("[data-formwork-stub]")]
    assert stubs == [
        {"table": ["cities"], "field": ["region"], "pk": [str(city.pk)], "prefix": [f"form-{index}"]}
        for index, city in enumerate(cities)
    ]
    assert soup.select_one("[x-data=formworkSelect] [name=form-2-region]") is not None


@pytest.mark.parametrize("cell_url", ["", "/cells/"])
def test_as_rows_runs_the_same_queries_for_more_rows(cities, cell_url):
    def queries():
        formset = CityFormSet(queryset=City.objects.all())
        with CaptureQueriesContext(connection) as captured:
            formset.as_rows(cell_url=cell_url)
        return len(captured)

    two_rows = queries()
    for name in ["Cardiff", "Dover", "Exeter"]:
        City.objects.create(name=name, region=Region.objects.create(name=f"{name} region"))

    assert queries() == two_rows


def test_the_select_stubs_of_as_rows_label_a_chosen_row_once_for_all_rows_that_hold_it(cities, monkeypatch):
    labelled = []
    label_from_instance = forms.ModelChoiceField.label_from_instance
    monkeypatch.setattr(
        forms.ModelChoiceField,
        "label_from_instance",
        lambda field, obj: labelled.append(obj) or label_from_instance(field, obj),
    )

    def render():
        labelled.clear()
        soup = BeautifulSoup(CityFormSet(queryset=City.objects.all()).as_rows(cell_url="/cells/"), "html.parser")
        labels = soup.select("[data-formwork-stub] .formwork-autowidth-stack > span:not(.formwork-autowidth)")
        return len(labelled), [label.get_text(strip=True) for label in labels]

    two_rows, _ = render()
    north = cities[0].region
    City.objects.bulk_create(City(name=name, region=north) for name in ["Cardiff", "Dover", "Exeter"])
    five_rows, shown = render()

    assert five_rows == two_rows
    assert shown == ["North", "South", "North", "North", "North"]


def test_the_selects_of_as_rows_copy_every_choice_from_one_list_of_their_column(cities):
    soup = BeautifulSoup(CityFormSet(queryset=City.objects.order_by("pk")).as_rows(), "html.parser")

    selects = soup.select("[x-data=formworkSelect]")
    (source,) = {select.select_one("[role=listbox]").get("data-options") for select in selects}
    labels = [option["data-label"] for option in soup.find("template", id=source).select("[role=option]")]
    assert not soup.select("[x-data=formworkSelect] [role=option]")
    assert {"North", "South"} <= set(labels)
    assert [select["data-value"] for select in selects] == [str(city.region_id) for city in cities] + [""]


class SizeRowForm(CityRowForm):
    size = forms.ChoiceField(choices=[("s", "Small"), ("l", "Large")], widget=Select())


class OwnSizeRowForm(SizeRowForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["size"].choices = [*self.fields["size"].choices, ("own", self.instance.name)]


@pytest.mark.parametrize(
    ("form", "own", "copied"),
    [(SizeRowForm, [], ["Small", "Large"]), (OwnSizeRowForm, ["Small", "Large", "Brighton"], [])],
)
def test_the_selects_of_fixed_choices_copy_them_from_their_column_unless_a_row_can_change_them(
    cities, form, own, copied
):
    formset = formwork_modelformset_factory(City, form=form, extra=0)(queryset=City.objects.order_by("pk"))

    soup = BeautifulSoup(formset.as_rows(), "html.parser")

    assert [option["data-label"] for option in soup.select("[data-name=form-1-size] [role=option]")] == own
    templates = soup.find_all("template", id="form-size-options")
    assert [option["data-label"] for template in templates for option in template.select("[role=option]")] == copied


def test_a_cell_answers_with_the_full_select_for_the_value_its_stub_holds(cities):
    south = cities[1].region

    soup = _cell(CityCell, field="region", pk=cities[0].pk, prefix="form-0", **{"form-0-region": south.pk})

    value = soup.select_one("[x-data=formworkSelect] input[type=hidden]")
    assert (value["name"], value["value"]) == ("form-0-region", str(south.pk))


class NorthOnlyFormSet(FormworkBaseModelFormSet):
    def add_fields(self, form, index):
        super().add_fields(form, index)
        form.fields["region"].queryset = Region.objects.filter(name="North")


def test_a_cell_gives_its_row_the_choices_that_a_hook_of_the_formset_gives_it(cities):
    class Cell(CityCell):
        formset_class = formwork_modelformset_factory(City, form=CityRowForm, formset=NorthOnlyFormSet, extra=0)

    soup = _cell(Cell, field="region", pk=cities[1].pk, prefix="form-1")

    labels = {option.get_text(strip=True) for option in soup.select("[role=option]")}
    assert "North" in labels
    assert "South" not in labels


@pytest.mark.parametrize(("field", "pk"), [("country", None), ("region", "not-a-number"), ("region", 0)])
def test_a_cell_of_an_unknown_field_or_of_a_row_outside_the_queryset_is_not_found(cities, field, pk):
    with pytest.raises(Http404):
        _cell(CityCell, field=field, pk=cities[0].pk if pk is None else pk, prefix="form-0")


class TagsRowForm(FormworkModelForm):
    class Meta:
        model = Item
        fields = ["name", "tags"]
        widgets = {"tags": SelectMultiple()}


TagsFormSet = formwork_modelformset_factory(Item, form=TagsRowForm, extra=0)


class TagsCell(FormworkCellMixin):
    formset_class = TagsFormSet
    queryset = Item.objects.all()


@pytest.fixture
def tagged():
    kitchen = Category.objects.create(name="Kitchen", slug="kitchen")
    tags = [Tag.objects.create(name=name) for name in ("eco", "new", "sale", "used")]
    for name, count in [("Kettle", 0), ("Lamp", 2), ("Toaster", 4)]:
        Item.objects.create(name=name, category=kitchen).tags.set(tags[:count])
    return tags


def _rows(*, cell_url=""):
    formset = TagsFormSet(queryset=Item.objects.order_by("pk").prefetch_related("tags"))
    return BeautifulSoup(formset.as_rows(cell_url=cell_url), "html.parser")


def _closed(soup, selector):
    elements = soup.select(selector)
    for tag in [*elements, *(child for element in elements for child in element.find_all())]:
        tag.attrs = {
            name: value for name, value in tag.attrs.items() if not name.startswith((":", "x-", "@", "aria-controls"))
        }
    return [str(element) for element in elements]


def test_the_select_multiple_stubs_of_as_rows_show_the_closed_toggles_of_the_full_selects(tagged):
    """The first stub holds the labels that size the column, for all three rows."""
    stubs = _rows(cell_url="/cells/")
    full = _rows()
    toggles = "details:has([name$=-tags]) > summary"
    for labels in full.select(f"{toggles} .formwork-autowidth")[1:]:
        labels.decompose()

    assert len(stubs.select("[data-formwork-stub]:has([name$=-tags])")) == 3
    assert len(set(_closed(stubs, toggles))) == 3
    assert _closed(stubs, toggles) == _closed(full, toggles)


@pytest.mark.parametrize(
    ("labels", "copies"),
    [(["Draft", "Active", "Archived"], 1), ([ChoiceLabel("Draft", icon="\u270f"), "Active", "Archived"], 3)],
)
def test_the_select_stubs_of_a_column_hold_its_labels_once_unless_an_option_has_an_icon(tagged, labels, copies):
    """An icon sits beside the labels and widens the trigger of its own row alone."""

    class StatusRowForm(FormworkModelForm):
        status = forms.ChoiceField(choices=list(zip(Item.Status.values, labels, strict=True)), widget=Select())

        class Meta:
            model = Item
            fields = ["status"]

    formset = formwork_modelformset_factory(Item, form=StatusRowForm, extra=0)(queryset=Item.objects.order_by("pk"))
    soup = BeautifulSoup(formset.as_rows(cell_url="/cells/"), "html.parser")

    assert len(soup.select("[data-formwork-stub]")) == 3
    assert len(soup.select("[data-formwork-stub] .formwork-autowidth")) == copies


@pytest.mark.parametrize("cell_url", ["", "/cells/"])
def test_the_select_multiples_of_as_rows_post_the_values_of_their_rows(tagged, cell_url):
    data = MultiValueDict()
    for element in _rows(cell_url=cell_url).select("input[name]"):
        if element.find_parent("template") or (element.get("type") == "checkbox" and not element.has_attr("checked")):
            continue
        data.appendlist(element["name"], element.get("value", ""))

    formset = TagsFormSet(data, queryset=Item.objects.order_by("pk"))

    assert formset.is_valid()
    assert not formset.has_changed()


@pytest.mark.parametrize("cell_url", ["", "/cells/"])
def test_the_select_multiples_of_as_rows_run_the_same_queries_for_more_rows(tagged, cell_url):
    def queries():
        with CaptureQueriesContext(connection) as captured:
            _rows(cell_url=cell_url)
        return len(captured)

    three_rows = queries()
    for name in ["Grill", "Iron"]:
        Item.objects.create(name=name, category=Category.objects.get()).tags.set(tagged[1:])

    assert queries() == three_rows


def test_a_select_multiple_cell_answers_with_the_full_select_for_the_values_its_stub_holds(tagged):
    lamp = Item.objects.get(name="Lamp")
    eco, _new, sale, used = tagged

    soup = _cell(TagsCell, field="tags", pk=lamp.pk, prefix="form-1", **{"form-1-tags": ["", sale.pk, used.pk]})

    checked = soup.select("[x-data=formworkSelectMultiple] input[type=checkbox][checked]")
    assert [box["value"] for box in checked] == [str(sale.pk), str(used.pk)]
    assert eco.name in soup.select_one(".formwork-autowidth").get_text()


class DoverRowForm(SizeRowForm):
    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get("name") == "Dover":
            self.add_error("region", "No ferries.")
        return cleaned_data


class NamedSelect(Select):
    template_name = "cells/named.html"


class NamedSelectRowForm(CityRowForm):
    class Meta(CityRowForm.Meta):
        widgets = {"region": NamedSelect()}


@pytest.fixture
def towns(cities):
    north = cities[0].region
    City.objects.bulk_create(City(name=name, region=north) for name in ["Cardiff", "Dover", "Exeter"])


@pytest.fixture
def more_tagged(tagged):
    category = Category.objects.get()
    Item.objects.create(name="Grill", category=category, price=5, is_featured=True).tags.set(tagged[:2])
    Item.objects.create(name="Iron", category=category, price=5)


def _posted_cities(form=DoverRowForm):
    rows = list(City.objects.order_by("pk"))
    data = {"form-TOTAL_FORMS": len(rows), "form-INITIAL_FORMS": len(rows)}
    for index, city in enumerate(rows):
        data |= {
            f"form-{index}-id": city.pk,
            f"form-{index}-name": city.name,
            f"form-{index}-region": city.region_id,
            f"form-{index}-size": "s",
        }
    formset_class = formwork_modelformset_factory(City, form=form, extra=0)
    return formset_class(data, queryset=City.objects.order_by("pk"))


def _tagged_items():
    return TagsFormSet(queryset=Item.objects.order_by("pk").prefetch_related("tags"))


class StockRowForm(FormworkModelForm):
    class Meta:
        model = Item
        fields = ["name", "price", "is_featured"]


StockFormSet = formwork_modelformset_factory(Item, form=StockRowForm, extra=0)


def _stock():
    return StockFormSet(queryset=Item.objects.order_by("pk"))


@pytest.mark.parametrize("cell_url", ["", "/cells/"])
@pytest.mark.parametrize("rows", [_posted_cities, _tagged_items, _stock])
def test_the_columns_of_as_rows_render_the_html_of_rows_rendered_one_by_one(
    towns, more_tagged, monkeypatch, rows, cell_url
):
    cached = str(rows().as_rows(cell_url=cell_url))

    monkeypatch.setattr("django_formwork.formsets.cache_cells", lambda formset: None)

    assert str(rows().as_rows(cell_url=cell_url)) == cached


@pytest.mark.parametrize("cell_url", ["", "/cells/"])
@pytest.mark.parametrize("posted", [False, True])
def test_the_selects_of_as_rows_build_the_widget_of_a_value_once_for_all_rows_that_hold_it(
    cities, monkeypatch, cell_url, posted
):
    """The stub that sizes its column renders apart from the others, so the first rows hold a value in both."""
    built = []
    for method in ("get_context", "get_stub_context"):
        original = getattr(Select, method)
        monkeypatch.setattr(
            Select, method, lambda select, *args, _original=original: built.append(args) or _original(select, *args)
        )

    def render():
        built.clear()
        formset = _posted_cities(SizeRowForm) if posted else CityFormSet(queryset=City.objects.all())
        formset.as_rows(cell_url=cell_url)
        return len(built)

    north = cities[0].region
    City.objects.create(name="Cardiff", region=north)
    three_rows = render()
    City.objects.bulk_create(City(name=name, region=north) for name in ["Dover", "Exeter", "Falmouth"])

    assert render() == three_rows


@pytest.mark.parametrize("widget", [forms.NumberInput, forms.CheckboxInput])
def test_the_number_and_checkbox_columns_of_as_rows_build_the_widget_of_a_value_once(tagged, monkeypatch, widget):
    built = []
    original = widget.get_context
    monkeypatch.setattr(widget, "get_context", lambda self, *args: built.append(args) or original(self, *args))

    def render():
        built.clear()
        _stock().as_rows()
        return len(built)

    three_rows = render()
    Item.objects.create(name="Grill", category=Category.objects.get())

    assert render() == three_rows


class MandatoryRowForm(StockRowForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.name == "Toaster":
            self.mandatory.add("is_featured")


class MandatoryFormSet(formwork_modelformset_factory(Item, form=MandatoryRowForm, extra=0)):
    def get_form_kwargs(self, index):
        return {**super().get_form_kwargs(index), "use_required_attribute": True}


def test_the_rows_of_a_column_mark_the_field_where_their_form_makes_it_mandatory(tagged):
    soup = BeautifulSoup(MandatoryFormSet(queryset=Item.objects.order_by("pk")).as_rows(), "html.parser")

    assert [box.get("aria-required") for box in soup.select("input[name$=-is_featured]")] == [None, None, "true"]


@pytest.mark.parametrize(
    "name",
    [
        "widget.name|upper if widget.selected_label == 'South' else widget.name",
        "widget.name|tojson if widget.selected_label == 'South' else widget.name",
        "widget.name|replace('-', '_')",
    ],
)
def test_a_select_whose_template_changes_its_name_renders_the_name_of_each_row(towns, monkeypatch, name):
    env = engine().env
    template = jinja2.DictLoader({"cells/named.html": f"<i data-name>{{{{ {name} }}}}</i>"})
    monkeypatch.setattr(env, "loader", jinja2.ChoiceLoader([template, env.loader]))
    formset_class = formwork_modelformset_factory(City, form=NamedSelectRowForm, extra=0)

    def names():
        html = formset_class(queryset=City.objects.order_by("pk")).as_rows()
        return [tag.get_text() for tag in BeautifulSoup(html, "html.parser").select("i[data-name]")]

    cached = names()
    monkeypatch.setattr("django_formwork.formsets.cache_cells", lambda formset: None)

    assert cached == names()
    assert len(set(cached)) == City.objects.count()


class PeriodRowForm(FormworkModelForm):
    period = DateRangeField(required=False)

    class Meta:
        model = Item
        fields = ["name"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        released = self.instance.released
        self.initial["period"] = DateRange(released, released and released + dt.timedelta(days=6))


PeriodFormSet = formwork_modelformset_factory(Item, form=PeriodRowForm, extra=0)


class PeriodCell(FormworkCellMixin):
    formset_class = PeriodFormSet
    queryset = Item.objects.all()


@pytest.fixture
def released():
    kitchen = Category.objects.create(name="Kitchen", slug="kitchen")
    return [
        Item.objects.create(name=name, category=kitchen, released=day)
        for name, day in [("Kettle", None), ("Lamp", dt.date(2026, 3, 4))]
    ]


def _periods(*, cell_url=""):
    return BeautifulSoup(PeriodFormSet(queryset=Item.objects.order_by("pk")).as_rows(cell_url=cell_url), "html.parser")


def test_the_date_range_stubs_of_as_rows_show_the_closed_fields_of_the_full_pickers(released):
    stubs = _periods(cell_url="/cells/")

    assert len(stubs.select("[data-formwork-stub] [role=group]")) == 2
    assert _closed(stubs, ".date-range-picker [role=group]") == _closed(_periods(), ".date-range-picker [role=group]")


def test_the_date_range_stubs_of_as_rows_post_the_ranges_of_their_rows(released):
    stubs = _periods(cell_url="/cells/").select("input[name]")

    formset = PeriodFormSet(
        {stub["name"]: stub.get("value", "") for stub in stubs}, queryset=Item.objects.order_by("pk")
    )

    assert formset.is_valid()
    assert not formset.has_changed()


def test_a_date_range_cell_answers_with_the_full_picker_for_the_range_its_stub_holds(released):
    query = {"form-1-period_0": "2026-05-01", "form-1-period_1": "2026-05-09"}

    soup = _cell(PeriodCell, field="period", pk=released[1].pk, prefix="form-1", **query)

    picker = soup.select_one("[x-data=formworkDateRangePicker]")
    assert (picker["data-start"], picker["data-end"]) == ("2026-05-01", "2026-05-09")


class OpensRowForm(FormworkModelForm):
    opens = forms.TimeField(widget=TimePicker, required=False)

    class Meta:
        model = Item
        fields = ["name"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        available_from = self.instance.available_from
        self.initial["opens"] = available_from and available_from.time()


OpensFormSet = formwork_modelformset_factory(Item, form=OpensRowForm, extra=0)


@pytest.fixture
def opening():
    kitchen = Category.objects.create(name="Kitchen", slug="kitchen")
    for name, available_from in [("Kettle", None), ("Lamp", dt.datetime(2026, 3, 4, 21, 30, 15, tzinfo=dt.UTC))]:
        Item.objects.create(name=name, category=kitchen, available_from=available_from)


def _opens(*, cell_url=""):
    return BeautifulSoup(OpensFormSet(queryset=Item.objects.order_by("pk")).as_rows(cell_url=cell_url), "html.parser")


@pytest.mark.usefixtures("opening")
def test_the_time_picker_stubs_of_as_rows_show_the_closed_boxes_of_the_full_pickers():
    stubs = _opens(cell_url="/cells/")

    assert len(stubs.select("[data-formwork-stub].date-picker")) == 2
    assert _closed(stubs, ".date-picker-label") == _closed(_opens(), ".date-picker-label")


@pytest.mark.usefixtures("opening")
def test_the_time_picker_stubs_of_as_rows_post_the_times_of_their_rows():
    """A time with seconds posts them, so the row reads as unchanged."""
    stubs = _opens(cell_url="/cells/").select("input[name]")

    formset = OpensFormSet(
        {stub["name"]: stub.get("value", "") for stub in stubs}, queryset=Item.objects.order_by("pk")
    )

    assert formset.is_valid()
    assert not formset.has_changed()


class PaintRowForm(FormworkModelForm):
    color = ColorField(required=False)

    class Meta:
        model = Item
        fields = ["name"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial["color"] = {"Lamp": "#3B82F6"}.get(self.instance.name)


PaintFormSet = formwork_modelformset_factory(Item, form=PaintRowForm, extra=0)


def _paints(*, cell_url=""):
    return BeautifulSoup(PaintFormSet(queryset=Item.objects.order_by("pk")).as_rows(cell_url=cell_url), "html.parser")


@pytest.mark.usefixtures("opening")
def test_the_color_picker_stubs_of_as_rows_show_the_closed_boxes_of_the_full_pickers():
    stubs = _paints(cell_url="/cells/")

    assert len(stubs.select("[data-formwork-stub].date-picker")) == 2
    assert _closed(stubs, ".date-picker-label") == _closed(_paints(), ".date-picker-label")


@pytest.mark.usefixtures("opening")
def test_the_color_picker_stubs_of_as_rows_leave_a_color_stored_in_capitals_unchanged():
    stubs = _paints(cell_url="/cells/").select("input[name]")

    formset = PaintFormSet(
        {stub["name"]: stub.get("value", "") for stub in stubs}, queryset=Item.objects.order_by("pk")
    )

    assert formset.is_valid()
    assert not formset.has_changed()


_NAMES = [ChoiceLabel("Lamp", icon="\U0001f4a1"), "Kettle", "Toaster"]


class NamedRowForm(FormworkModelForm):
    class Meta:
        model = Item
        fields = ["name", "notes"]
        widgets = {"name": ComboBox(suggestions=_NAMES), "notes": ComboBoxMultiple(suggestions=_NAMES)}


NamedFormSet = formwork_modelformset_factory(Item, form=NamedRowForm, extra=0)


@pytest.fixture
def named():
    kitchen = Category.objects.create(name="Kitchen", slug="kitchen")
    for name, notes in [("Kettle", ""), ("Lamp", "Lamp, Kettle"), ("Sink", "Sink")]:
        Item.objects.create(name=name, category=kitchen, notes=notes)


def _named(*, cell_url=""):
    return BeautifulSoup(NamedFormSet(queryset=Item.objects.order_by("pk")).as_rows(cell_url=cell_url), "html.parser")


def test_the_combo_box_stubs_of_as_rows_size_their_inputs_by_the_suggestions_of_the_full_combo_boxes(named):
    stubs = _named(cell_url="/cells/")

    assert len(stubs.select("[data-formwork-stub].formwork-combobox")) == 6
    copies = ".formwork-combobox > .formwork-autowidth"
    assert _closed(stubs, copies) == _closed(_named(), copies)


def test_the_combo_box_stubs_of_as_rows_post_the_values_of_their_rows(named):
    stubs = _named(cell_url="/cells/").select("input[name]")

    formset = NamedFormSet(
        {stub["name"]: stub.get("value", "") for stub in stubs}, queryset=Item.objects.order_by("pk")
    )

    assert formset.is_valid()
    assert not formset.has_changed()


def test_a_combo_box_stub_shows_its_value_with_the_icon_of_its_suggestion(named):
    stubs = _named(cell_url="/cells/").select(".formwork-combobox:has([name$=-name])")

    displays = [stub.select_one(".combobox-display") for stub in stubs]

    shown = ["", "\U0001f4a1Lamp", ""]
    assert [display.get_text() if display else "" for display in displays] == shown
    assert [bool(stub.select(".text-transparent")) for stub in stubs] == [bool(text) for text in shown]


def test_a_combo_box_multiple_stub_shows_its_values_as_chips_with_the_icons_of_its_suggestions(named):
    stubs = _named(cell_url="/cells/").select(".formwork-combobox:has([name$=-notes])")

    chips = [[chip.get_text() for chip in stub.select("[data-chip]")] for stub in stubs]

    assert chips == [[], ["\U0001f4a1Lamp", "Kettle"], ["Sink"]]


@pytest.fixture
def stock():
    category = Category.objects.create(name="Kitchen", slug="kitchen")
    return [Item.objects.create(name=name, category=category, price=4, is_featured=True) for name in ("Kettle", "Lamp")]


class NoLamps:
    def clean(self):
        if self.instance.name == "Lamp":
            raise forms.ValidationError("No lamps.")
        return super().clean()


class LamplessRowForm(NoLamps, StockRowForm):
    pass


class PlainLamplessRowForm(NoLamps, forms.ModelForm):
    class Meta:
        model = Item
        fields = ["name", "price", "is_featured"]


@pytest.mark.parametrize(
    ("form", "lamp_posts"), [(LamplessRowForm, False), (LamplessRowForm, True), (PlainLamplessRowForm, False)]
)
def test_a_saved_row_that_changes_nothing_is_neither_validated_nor_saved(stock, form, lamp_posts):
    kettle, lamp = stock
    Item.objects.filter(pk=lamp.pk).update(price=12)
    data = {
        "form-TOTAL_FORMS": "2",
        "form-INITIAL_FORMS": "2",
        "form-0-id": kettle.pk,
        "form-0-name": "Kettle",
        "form-0-price": "5",
        "form-0-is_featured": "on",
        **({"form-1-id": lamp.pk, f"form-1-{UNCHANGED_INPUT_NAME}": "name price is_featured"} if lamp_posts else {}),
    }
    formset = formwork_modelformset_factory(Item, form=form, extra=0)(data, queryset=Item.objects.all())

    assert formset.is_valid(), formset.errors
    assert formset.save() == [kettle]
    assert list(Item.objects.order_by("pk").values_list("price", "is_featured")) == [(5, True), (12, True)]


def test_an_edited_row_saves_the_cells_it_posts_and_keeps_the_stored_values_of_the_ones_it_names(stock):
    kettle, _ = stock
    Item.objects.filter(pk=kettle.pk).update(name="Kettle XL")
    data = {
        "form-TOTAL_FORMS": "1",
        "form-INITIAL_FORMS": "1",
        "form-0-id": kettle.pk,
        "form-0-price": "5",
        f"form-0-{UNCHANGED_INPUT_NAME}": "name",
    }
    formset = StockFormSet(data, queryset=Item.objects.all())

    assert formset.is_valid(), formset.errors
    formset.save()
    kettle.refresh_from_db()
    assert (kettle.name, kettle.price, kettle.is_featured) == ("Kettle XL", 5, False)
    assert formset.forms[0].changed_data == ["price", "is_featured"]


def _kettle_without_price(kettle):
    return {
        "form-TOTAL_FORMS": "2",
        "form-INITIAL_FORMS": "2",
        "form-0-id": kettle.pk,
        "form-0-price": "",
        f"form-0-{UNCHANGED_INPUT_NAME}": "name is_featured",
    }


def test_a_failed_save_shows_the_stored_values_of_the_cells_and_rows_the_post_leaves_out(stock):
    kettle, lamp = stock
    Item.objects.filter(pk=lamp.pk).update(name="Lamp XL")
    formset = StockFormSet(_kettle_without_price(kettle), queryset=Item.objects.order_by("pk"))
    assert not formset.is_valid()

    soup = BeautifulSoup(formset.as_rows(), "html.parser")

    assert [cell["value"] for cell in soup.select("input[name$=-id]")] == [str(kettle.pk), str(lamp.pk)]
    assert [cell["value"] for cell in soup.select("input[name$=-name]")] == ["Kettle", "Lamp XL"]
    assert [cell.has_attr("checked") for cell in soup.select("input[name$=-is_featured]")] == [True, True]


def test_a_failed_save_leaves_out_a_row_deleted_since_the_page_loaded(stock):
    kettle, lamp = stock
    lamp.delete()
    formset = StockFormSet(_kettle_without_price(kettle), queryset=Item.objects.order_by("pk"))
    assert not formset.is_valid()

    soup = BeautifulSoup(formset.as_rows(), "html.parser")

    assert [cell["value"] for cell in soup.select("input[name$=-name]")] == ["Kettle"]


@pytest.mark.parametrize("lamp_posts", [False, True])
def test_an_ordered_formset_reads_the_order_of_every_row(stock, lamp_posts):
    kettle, lamp = stock
    data = {
        "form-TOTAL_FORMS": "2",
        "form-INITIAL_FORMS": "2",
        "form-0-id": kettle.pk,
        "form-0-price": "5",
        "form-0-ORDER": "3",
        f"form-0-{UNCHANGED_INPUT_NAME}": "name is_featured",
        **(
            {"form-1-id": lamp.pk, "form-1-ORDER": "2", f"form-1-{UNCHANGED_INPUT_NAME}": "name price is_featured"}
            if lamp_posts
            else {}
        ),
    }
    formset = formwork_modelformset_factory(Item, form=StockRowForm, extra=0, can_order=True)(
        data, queryset=Item.objects.order_by("pk")
    )

    assert formset.is_valid() is lamp_posts
    if lamp_posts:
        assert [form.instance for form in formset.ordered_forms] == [lamp, kettle]


class ReasonRowForm(StockRowForm):
    reason = forms.CharField()


@pytest.mark.parametrize(("initial", "omitted"), [(1, "reason"), (0, "price")])
def test_a_post_can_leave_out_only_the_model_fields_of_a_saved_row(stock, initial, omitted):
    cells = {"name": "Kettle", "price": "5", "reason": "Restocked"}
    del cells[omitted]
    data = {
        "form-TOTAL_FORMS": "1",
        "form-INITIAL_FORMS": str(initial),
        "form-0-id": stock[0].pk if initial else "",
        **{f"form-0-{name}": value for name, value in cells.items()},
        f"form-0-{UNCHANGED_INPUT_NAME}": omitted,
    }
    formset = formwork_modelformset_factory(Item, form=ReasonRowForm, extra=0)(data, queryset=Item.objects.all())

    assert not formset.is_valid()
    assert list(formset.errors[0]) == [omitted]


def _submit(page, changes, *, leave_out=True, cell_url=""):
    """The bound formset of the post that a browser sends for the table of ``page`` after these changes.

    It leaves out the unchanged cells and names them. Without ``leave_out`` it posts every cell.
    """
    soup = BeautifulSoup(f"{page.management_form}{page.as_rows(cell_url=cell_url)}", "html.parser")
    data = MultiValueDict()
    for cell in soup.select("input[name], textarea[name], option[selected]"):
        if cell.get("type") not in ("checkbox", "radio", "file") or cell.has_attr("checked"):
            control = cell.find_parent("select") or cell
            data.appendlist(control["name"], cell.get("value", cell.get_text().removeprefix("\n")))
    for name, value in changes.items():
        data.setlist(name, value if isinstance(value, list) else [value])
    for marker in soup.select("[data-formwork-unchanged]") if leave_out else ():
        prefix = marker["name"].removesuffix(UNCHANGED_INPUT_NAME)
        changed = {cell["data-field"] for cell in marker.find_parent("tbody").select("td[data-formwork-changed]")}
        changed |= {name.removeprefix(prefix) for name in changes}
        named = [name for name in marker["data-formwork-unchanged"].split() if name not in changed]
        for name in named:
            data.pop(f"{prefix}{name}", None)
        data[marker["name"]] = " ".join(named)
    return type(page)(data, queryset=page.queryset.all())


@pytest.mark.parametrize(
    ("posted_id", "message"),
    [
        (None, "(Hidden field id) This field is required."),
        (str(2**31 - 1), "This row is no longer in the list. Someone may have deleted it."),
        (str(2**70), "This row is no longer in the list. Someone may have deleted it."),
        ("abc", "This row is no longer in the list. Someone may have deleted it."),
    ],
    ids=["missing", "deleted", "too-large", "no-key"],
)
def test_an_edited_row_without_a_stored_row_gets_the_error_of_django_and_shows_it(stock, posted_id, message):
    data = {"form-TOTAL_FORMS": 2, "form-INITIAL_FORMS": 2, "form-1-name": "Torch", "form-1-price": "5"}
    if posted_id is not None:
        data["form-1-id"] = posted_id
    formset = StockFormSet(data)
    django = modelformset_factory(Item, form=StockRowForm, extra=0)(data)

    assert not formset.is_valid()

    assert formset.errors[1] == django.errors[1]
    rows = BeautifulSoup(formset.as_rows(), "html.parser").select("tbody")
    assert message in rows[1].get_text()
    assert "text-error" not in str(rows[0])


def _edit(form, stored, changes, *, leave_out=True):
    """The bound formset of the post for a table with the row ``stored`` alone."""
    formset_class = formwork_modelformset_factory(type(stored), form=form, extra=0)
    page = formset_class(queryset=type(stored).objects.filter(pk=stored.pk))
    return _submit(page, {f"form-0-{name}": value for name, value in changes.items()}, leave_out=leave_out)


def _outcome(formset):
    """The errors, ``cleaned_data`` and stored row that a save of the formset's only row gives, which is undone."""
    (form,) = formset.forms
    with transaction.atomic():
        if formset.is_valid():
            formset.save()
        outcome = {
            "errors": form.errors.get_json_data(),
            "cleaned": {
                name: list(value) if isinstance(value, models.QuerySet) else value
                for name, value in form.cleaned_data.items()
            },
            "stored": model_to_dict(type(form.instance).objects.get(pk=form.instance.pk)),
        }
        transaction.set_rollback(True)
    return outcome


class LoanRowForm(FormworkModelForm):
    class Meta:
        model = Item
        fields = ["price", "name", "category", "tags", "status", "released", "available_from", "data", "notes"]


class RejectingRowForm(LoanRowForm):
    def clean_released(self):
        if self.cleaned_data["price"] == 0:
            raise forms.ValidationError("A free item has no release date.", code="free")
        return self.cleaned_data["released"]


class DerivingRowForm(LoanRowForm):
    def clean(self):
        cleaned_data = super().clean()
        cleaned_data["released"] = dt.date(2026, 4, int(cleaned_data["price"]) + 1)
        cleaned_data["data"]["price"] = str(cleaned_data["price"])
        return cleaned_data


class RelatedRowForm(LoanRowForm):
    def clean(self):
        cleaned_data = super().clean()
        tags = ", ".join(tag.name for tag in cleaned_data["tags"])
        cleaned_data["notes"] = f"{cleaned_data['category'].slug}: {tags}"
        return cleaned_data


class MovingRowForm(LoanRowForm):
    def clean_category(self):
        return Category.objects.get(slug="garden")

    def clean_tags(self):
        return self.cleaned_data["tags"].exclude(name="eco")


class NormalizingRowForm(LoanRowForm):
    def clean_name(self):
        return self.cleaned_data["name"].upper()


class RefusingRowForm(LoanRowForm):
    def clean(self):
        super().clean()
        self.add_error("status", "An active item needs a price.")
        self.add_error(None, "Ask the owner.")


class ReasonedRowForm(LoanRowForm):
    reason = forms.CharField()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["notes"].disabled = True

    def clean_notes(self):
        return f"{self.cleaned_data['notes']} ({self.data[self.add_prefix('reason')]})"


class MomentsInput(forms.MultiWidget):
    def __init__(self, attrs=None):
        super().__init__([forms.SplitDateTimeWidget()], attrs)

    def decompress(self, value):
        return [value]


class MomentsField(forms.MultiValueField):
    """A field of fields that have several inputs too."""

    widget = MomentsInput

    def __init__(self, **kwargs):
        super().__init__([forms.SplitDateTimeField()], **kwargs)

    def compress(self, data_list):
        return data_list[0]


class MomentsRowForm(LoanRowForm):
    available_from = MomentsField()


class LabelingMixin(forms.ModelForm):
    def _save_m2m(self):
        super()._save_m2m()
        Item.objects.filter(pk=self.instance.pk).update(slug=self.cleaned_data["name"].lower())


class LabelingRowForm(LoanRowForm, LabelingMixin):
    pass


class EagerRowForm(LoanRowForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.price_changed = "price" in self.changed_data


@pytest.fixture
def loaned():
    kitchen = Category.objects.create(name="Kitchen", slug="kitchen")
    Category.objects.create(name="Garden", slug="garden")
    item = Item.objects.create(
        name="Kettle",
        category=kitchen,
        price=4,
        status="active",
        released=dt.date(2026, 3, 1),
        available_from=dt.datetime(2026, 3, 1, 8, 30, tzinfo=dt.UTC),
        data={"watts": 2000},
        notes="Steel",
    )
    item.tags.set([Tag.objects.create(name=name) for name in ("eco", "retro")])
    return item


@pytest.mark.parametrize(
    "form",
    [
        LoanRowForm,
        RejectingRowForm,
        DerivingRowForm,
        RelatedRowForm,
        MovingRowForm,
        NormalizingRowForm,
        RefusingRowForm,
        ReasonedRowForm,
        MomentsRowForm,
        LabelingRowForm,
        EagerRowForm,
    ],
)
@pytest.mark.parametrize("price", ["0", "5"])
def test_a_row_gives_the_same_result_with_its_unchanged_cells_left_out_as_with_all_cells_posted(loaned, form, price):
    changes = {"price": price, "reason": "Restocked"} if "reason" in form.base_fields else {"price": price}

    full = _outcome(_edit(form, loaned, changes, leave_out=False))
    partial = _outcome(_edit(form, loaned, changes))

    assert partial == full


def _cleaned(formset):
    """The ``cleaned_data`` of each form, with lists for querysets."""
    return [
        {name: list(value) if isinstance(value, models.QuerySet) else value for name, value in cleaned_data.items()}
        for cleaned_data in (form.cleaned_data for form in formset.forms)
    ]


class PlainLoanRowForm(forms.ModelForm):
    class Meta:
        model = Item
        fields = ["price", "name", "category", "tags", "released", "data"]


class CappedFormSet(FormworkBaseModelFormSet):
    def clean(self):
        super().clean()
        if sum(form.cleaned_data["price"] for form in self.forms if not form.cleaned_data["DELETE"]) > 20:
            raise forms.ValidationError("Too expensive.")


@pytest.mark.parametrize(
    ("form", "leaves_out"), [(LoanRowForm, "the cells"), (LoanRowForm, "the row"), (PlainLoanRowForm, "the row")]
)
def test_the_clean_of_a_formset_reads_the_stored_values_of_the_rows_the_post_leaves_alone(loaned, form, leaves_out):
    lamp = Item.objects.create(name="Lamp", category=loaned.category, price=12)
    lamp.tags.set(loaned.tags.all())
    formset_class = formwork_modelformset_factory(Item, form=form, formset=CappedFormSet, extra=0, can_delete=True)
    page = formset_class(queryset=Item.objects.order_by("pk"))

    def posted(price):
        whole = _submit(page, {"form-0-price": price}, leave_out=False).data
        data = {name: whole.getlist(name) for name in whole if not name.startswith("form-1-")}
        if leaves_out == "the cells":
            data |= {"form-1-id": [lamp.pk], f"form-1-{UNCHANGED_INPUT_NAME}": [" ".join(form.base_fields)]}
        queryset = page.queryset.all()
        return formset_class(whole, queryset=queryset), formset_class(MultiValueDict(data), queryset=queryset)

    whole, part = posted("9")
    assert whole.non_form_errors() == part.non_form_errors() == ["Too expensive."]
    assert _cleaned(whole) == _cleaned(part)
    assert posted("8")[1].is_valid()


def test_the_stored_values_of_the_rows_left_alone_load_with_the_same_queries_for_more_rows(loaned):
    formset_class = formwork_modelformset_factory(Item, form=LoanRowForm, extra=0)

    def queries():
        rows = Item.objects.count()
        data = {"form-TOTAL_FORMS": rows, "form-INITIAL_FORMS": rows}
        with CaptureQueriesContext(connection) as captured:
            formset = formset_class(data, queryset=Item.objects.order_by("pk"))
            assert formset.is_valid()
            assert {row["category"].slug for row in formset.cleaned_data} == {"kitchen", "garden"}
        return len(captured)

    garden = Category.objects.get(slug="garden")
    Item.objects.create(name="Rake", category=garden)
    few = queries()
    Item.objects.bulk_create(Item(name=f"Hoe {number}", category=garden) for number in range(5))

    assert queries() == few


def test_two_stored_rows_that_collide_do_not_block_a_change_to_another_row():
    day = dt.date(2026, 5, 4)
    DatedCode.objects.bulk_create(DatedCode(slug=slug, published=day) for slug in ("open", "open", "shut"))
    formset_class = formwork_modelformset_factory(DatedCode, fields=["slug", "published"], extra=0)
    page = formset_class(queryset=DatedCode.objects.order_by("pk"))

    assert _submit(page, {"form-2-slug": "ajar"}).is_valid()
    assert not _submit(page, {"form-2-slug": "open"}).is_valid()


class CandidateRowForm(FormworkModelForm):
    class Meta:
        model = BasicFormData
        fields = ["name", "attachment"]

    def clean_attachment(self):
        self.cleaned_data["name"] += f": {self.cleaned_data['attachment'].name}"
        return self.cleaned_data["attachment"]


class DetachingRowForm(CandidateRowForm):
    def clean_attachment(self):
        return False


@pytest.mark.parametrize(("form", "attachment"), [(CandidateRowForm, "cv.pdf"), (DetachingRowForm, "")])
def test_a_row_reads_the_stored_file_of_an_unchanged_cell(form, attachment):
    stored = BasicFormData.objects.create(name="Ada", email="ada@example.com", attachment="cv.pdf")

    full = _outcome(_edit(form, stored, {"name": "Bob"}, leave_out=False))
    partial = _outcome(_edit(form, stored, {"name": "Bob"}))

    assert partial == full
    assert partial["stored"]["attachment"].name == attachment


def test_a_row_reads_the_related_row_of_an_unchanged_cell_whose_column_is_no_relation():
    class LabelRowForm(FormworkModelForm):
        label = forms.ModelChoiceField(Category.objects.all(), to_field_name="slug")

        class Meta:
            model = UniqueCode
            fields = ["code", "label"]

    kitchen = Category.objects.create(name="Kitchen", slug="kitchen")
    stored = UniqueCode.objects.create(code="A", label="kitchen")

    outcome = _outcome(_edit(LabelRowForm, stored, {"code": "B"}))

    assert (outcome["errors"], outcome["cleaned"]["label"]) == ({}, kitchen)
    assert (outcome["stored"]["code"], outcome["stored"]["label"]) == ("B", "kitchen")


def test_a_row_keeps_the_errors_that_the_checks_of_the_model_fields_give_under_another_name(loaned, monkeypatch):
    check = Item.clean_fields

    def clean_fields(self, exclude=None):
        check(self, exclude=exclude)
        raise forms.ValidationError({"__all__": ["Ask the owner."], "status": ["An active item needs a price."]})

    monkeypatch.setattr(Item, "clean_fields", clean_fields)

    formset = _edit(LoanRowForm, loaned, {"price": "0"})

    assert formset.errors == [
        {
            "__all__": ["Ask the owner."],
            "status": ["The stored value “Active” is no longer valid. An active item needs a price."],
        }
    ]


class SwitchRowForm(LoanRowForm):
    """Changes the stored value in place."""

    def clean_data(self):
        self.cleaned_data["data"]["on"] = self.cleaned_data["data"]["on"] == 1
        return self.cleaned_data["data"]


def test_a_rule_can_change_the_json_of_an_unchanged_cell_from_1_to_true(loaned):
    Item.objects.filter(pk=loaned.pk).update(data={"on": 1})
    formset = _edit(SwitchRowForm, loaned, {"price": "5"})

    assert formset.is_valid(), formset.errors
    formset.save()

    loaned.refresh_from_db()
    assert loaned.data["on"] is True


def test_a_rule_that_changes_a_value_in_place_leaves_the_stored_one_in_the_failed_row(loaned):
    Item.objects.filter(pk=loaned.pk).update(data={"on": 1})
    formset = _edit(SwitchRowForm, loaned, {"price": "none"})

    assert list(formset.errors[0]) == ["price"]

    cell = formset.forms[0]["data"]
    assert cell.value() == '{"on": 1}'
    assert cell.initial["on"] is not True


def test_a_field_is_as_disabled_as_before_once_a_row_has_read_its_stored_value(loaned):
    class ClosingRowForm(LoanRowForm):
        available_from = forms.SplitDateTimeField()

        def clean_price(self):
            self.fields["available_from"].disabled = self.fields["available_from"].fields[1].disabled = True
            return self.cleaned_data["price"]

    formset = _edit(ClosingRowForm, loaned, {"price": "5"})

    assert formset.is_valid(), formset.errors
    field = formset.forms[0].fields["available_from"]
    assert [part.disabled for part in (field, *field.fields)] == [True, False, True]


def test_a_row_writes_only_the_cells_that_the_post_or_a_rule_changed(loaned):
    Item.objects.filter(pk=loaned.pk).update(name=" Kettle ")
    formset = _edit(LoanRowForm, loaned, {"price": "5"})
    assert formset.is_valid(), formset.errors

    with CaptureQueriesContext(connection) as captured:
        formset.save()

    loaned.refresh_from_db()
    assert (formset.forms[0].cleaned_data["name"], loaned.name, loaned.price) == ("Kettle", " Kettle ", 5)
    assert [query["sql"] for query in captured if "admin_app_item_tags" in query["sql"]] == []


@pytest.mark.parametrize("in_formset", [True, False])
def test_only_the_rows_of_a_formwork_formset_render_and_read_the_names_of_unchanged_cells(stock, in_formset):
    kettle, _ = stock
    data = {"name": "Kettle", "price": "5", UNCHANGED_INPUT_NAME: "is_featured"}
    if in_formset:
        # Django's own formset does not hand its forms what they need to clean the stored values.
        data = {f"form-0-{name}": value for name, value in data.items()}
        data |= {"form-TOTAL_FORMS": "1", "form-INITIAL_FORMS": "1", "form-0-id": kettle.pk}
        formset_class = modelformset_factory(Item, form=StockRowForm, extra=0)
        unbound, bound = formset_class(queryset=Item.objects.filter(pk=kettle.pk)).forms[0], formset_class(data)
    else:
        unbound, bound = StockRowForm(instance=kettle), StockRowForm(data, instance=kettle)

    assert UNCHANGED_INPUT_NAME not in unbound.as_row()
    assert UNCHANGED_INPUT_NAME in StockFormSet(queryset=Item.objects.all()).forms[0].as_row()
    assert bound.is_valid(), bound.errors
    bound.save()
    kettle.refresh_from_db()
    assert (kettle.price, kettle.is_featured) == (5, False)


def _in_2026(value):
    if value.year > 2026:
        # Django takes the values of a message as a tuple too.
        raise forms.ValidationError("Not after %s.", code="late", params=(2026,))


def _short(value):
    if len(value) > 60:
        raise forms.ValidationError("Too long.", code="long")


class OpenRowForm(FormworkModelForm):
    """Offers less than the rows can hold."""

    category = forms.ModelChoiceField(Category.objects.exclude(slug="garden"), widget=Select())
    tags = forms.ModelMultipleChoiceField(Tag.objects.exclude(name="retro"), required=False, widget=SelectMultiple())
    status = forms.ChoiceField(choices=[("draft", "Draft"), ("active", "Active")], widget=Select())
    released = forms.DateField(validators=[_in_2026])
    notes = forms.CharField(validators=[_short])

    class Meta:
        model = Item
        fields = ["price", "category", "tags", "status", "released", "notes"]


class CountedCategoryField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f"{obj.name} ({obj.item_count})"


class CountingRowForm(OpenRowForm):
    category = CountedCategoryField(
        Category.objects.exclude(slug="garden").annotate(item_count=models.Count("items")), widget=Select()
    )


class SecretRowForm(OpenRowForm):
    notes = forms.CharField(validators=[MaxLengthValidator(60, "“%(value)s” is too long.")], widget=forms.PasswordInput)


class RevealingInput(forms.TextInput):
    """Stands for a widget that wraps another one, as formwork's own do, in ``widget``."""

    widget = forms.PasswordInput()


class RevealedRowForm(SecretRowForm):
    notes = forms.CharField(validators=SecretRowForm.base_fields["notes"].validators, widget=RevealingInput)


NO_CHOICE = "Select a valid choice. That choice is not one of the available choices."
NO_SUCH = "Select a valid choice. %s is not one of the available choices."


@pytest.mark.parametrize(
    ("form", "stored", "code", "message"),
    [
        (OpenRowForm, {"category": "garden"}, "invalid_choice", f"“Garden” is no longer valid. {NO_CHOICE}"),
        (OpenRowForm, {"tags": ["eco", "retro"]}, "invalid_choice", f"“retro” is no longer valid. {NO_SUCH % 'retro'}"),
        (
            OpenRowForm,
            {"status": "archived"},
            "invalid_choice",
            f"“Archived” is no longer valid. {NO_SUCH % 'Archived'}",
        ),
        (CountingRowForm, {"category": "garden"}, "invalid_choice", f"“Garden” is no longer valid. {NO_CHOICE}"),
        (OpenRowForm, {"released": dt.date(2027, 3, 1)}, "late", "“March 1, 2027” is no longer valid. Not after 2026."),
        (OpenRowForm, {"notes": "Steel " * 11}, "long", f"“{'Steel ' * 8}S…” is no longer valid. Too long."),
        (SecretRowForm, {"notes": "Steel " * 11}, "max_length", "is no longer valid."),
        (RevealedRowForm, {"notes": "Steel " * 11}, "max_length", "is no longer valid."),
        (OpenRowForm, {"notes": ""}, "required", "is empty. This field is required."),
    ],
    ids=[
        "foreign-key",
        "many-to-many",
        "choice",
        "label-with-annotation",
        "date",
        "long",
        "password",
        "wrapped-password",
        "empty",
    ],
)
def test_a_stored_value_that_is_no_longer_valid_blocks_the_row_and_is_named(loaned, form, stored, code, message):
    ((name, value),) = stored.items()
    loaned.tags.set(Tag.objects.filter(name__in=value if name == "tags" else []))
    if name != "tags":
        value = Category.objects.get(slug=value) if name == "category" else value
        Item.objects.filter(pk=loaned.pk).update(**{name: value})

    formset = _edit(form, loaned, {"price": "5"})

    assert not formset.is_valid()
    assert formset.errors[0].get_json_data() == {name: [{"message": f"The stored value {message}", "code": code}]}


def test_the_checks_of_the_model_field_name_the_stored_value_too_and_the_rules_of_the_model_do_not():
    class TrackedRowForm(FormworkModelForm):
        class Meta:
            model = DirtyTrackedData
            fields = ["name", "email", "note"]

    legacy = DirtyTrackedData.objects.create(name="LEGACY_BAD", email="ada@example.com")
    same = DirtyTrackedData.objects.create(name="ada@example.com", email="bob@example.com")

    by_field = _edit(TrackedRowForm, legacy, {"note": "Called"})
    by_rule = _edit(TrackedRowForm, same, {"email": "ada@example.com"})

    assert by_field.errors == [
        {"name": ["The stored value “LEGACY_BAD” is no longer valid. Legacy bad value not allowed."]}
    ]
    assert by_rule.errors == [{"name": ["Name must differ from email."]}]


def _open_categories(request):
    return Category.objects.exclude(name="<b>Attic</b>")


def _open_tags(request):
    return Tag.objects.exclude(name="<b>Attic</b>")


@pytest.mark.parametrize("cell_url", ["", "/cells/"])
@pytest.mark.parametrize(
    ("name", "widget"),
    [
        ("category", forms.Select()),
        ("category", forms.RadioSelect()),
        ("category", CardRadioSelect()),
        ("category", Select()),
        ("category", Select(search_queryset=_open_categories, search_fields=["name"], search_decorator=None)),
        ("tags", forms.SelectMultiple()),
        ("tags", CheckboxSelectMultiple()),
        ("tags", SelectMultiple()),
        ("tags", SelectMultiple(search_queryset=_open_tags, search_fields=["name"], search_decorator=None)),
    ],
    ids=["native", "radio", "card", "select", "search", "native-multiple", "checkbox", "multiple", "search-multiple"],
)
def test_a_rejected_stored_choice_stays_in_its_cell_until_the_user_changes_it(loaned, settings, name, widget, cell_url):
    settings.ROOT_URLCONF = "e2e.urls"
    model = Item._meta.get_field(name).related_model
    # More than a page of options, so that the search leaves some out.
    model.objects.bulk_create(
        model(name=f"No. {number}", **({"slug": number} if name == "category" else {}))
        for number in range(SEARCH_PAGE_SIZE)
    )
    attic = Category(name="<b>Attic</b>", slug="attic") if name == "category" else Tag(name="<b>Attic</b>")
    attic.save()
    other = Item.objects.create(name="Lamp", category=loaned.category)
    if name == "category":
        Item.objects.filter(pk=loaned.pk).update(category=attic)
    else:
        loaned.tags.add(attic)
    field_class = forms.ModelMultipleChoiceField if name == "tags" else forms.ModelChoiceField
    field = field_class(model.objects.exclude(pk=attic.pk), widget=widget, required=False)
    meta = type("Meta", (), {"model": Item, "fields": ["price", name]})
    form = type("OpenedRowForm", (FormworkModelForm,), {name: field, "Meta": meta})
    page = formwork_modelformset_factory(Item, form=form, extra=0)(queryset=Item.objects.order_by("pk"))
    key = f"form-0-{name}"

    failed = _submit(page, {"form-0-price": "5", "form-1-price": "6"}, cell_url=cell_url)
    again = _submit(failed, {}, cell_url=cell_url)
    posted = _submit(failed, {}, cell_url=cell_url, leave_out=False)
    soup = BeautifulSoup(failed.as_rows(cell_url=cell_url), "html.parser")
    cell = soup.select_one(f"tbody td[data-field={name}]").extract()

    assert [list(errors) for errors in failed.errors] == [[name], []]
    assert "The stored value “<b>Attic</b>” is no longer valid. Select a valid choice." in cell.get_text()
    assert (again.data, again.errors) == (failed.data, failed.errors)
    # The cell shows and lists the stored value. The form still rejects it when posted, and no other row offers it.
    assert str(attic.pk) in posted.data.getlist(key)
    options = cell.select("option, label, [role=option]")
    assert "<b>Attic</b>" in [option.get("data-label", option.get_text(strip=True)) for option in options]
    assert [list(errors) for errors in posted.errors] == [[name], []]
    assert "Attic" not in soup.decode()

    changed = _submit(failed, {key: [] if name == "tags" else str(other.category_id)}, cell_url=cell_url)
    assert changed.is_valid(), changed.errors
    changed.save()
    loaned.refresh_from_db()
    saved = list(loaned.tags.all()) if name == "tags" else loaned.category
    assert (loaned.price, saved) == (5, [] if name == "tags" else other.category)


class CoveredSelect(forms.Select):
    """Reads the related row of a choice, as Django's documentation shows."""

    def create_option(self, name, value, *args, **kwargs):
        option = super().create_option(name, value, *args, **kwargs)
        if value:
            option["attrs"]["data-slug"] = value.instance.slug
        return option


@pytest.mark.parametrize(
    ("field", "slug"),
    [
        (forms.ModelChoiceField(Category.objects.exclude(slug="garden"), widget=CoveredSelect()), "garden"),
        (forms.TypedChoiceField(choices=[("", "None")], coerce=int), None),
    ],
    ids=["model-choice", "choice"],
)
def test_the_option_for_a_rejected_related_row_is_one_of_the_field(loaned, field, slug):
    garden = Category.objects.get(slug="garden")
    Item.objects.filter(pk=loaned.pk).update(category=garden)
    meta = type("Meta", (), {"model": Item, "fields": ["price", "category"]})

    failed = _edit(type("Form", (FormworkModelForm,), {"category": field, "Meta": meta}), loaned, {"price": "5"})
    option = BeautifulSoup(failed.as_rows(), "html.parser").select_one("td[data-field=category] option[selected]")

    assert list(failed.errors[0]) == ["category"]
    assert (option["value"], option.get_text(), option.get("data-slug")) == (str(garden.pk), "Garden", slug)


def test_changed_cells_with_an_error_share_the_options_of_their_column(loaned):
    class FullRowForm(FormworkModelForm):
        class Meta:
            model = Item
            fields = ["category"]
            widgets = {"category": Select()}

        def clean_category(self):
            raise forms.ValidationError("The garden is full.")

    garden = Category.objects.get(slug="garden")
    formset_class = formwork_modelformset_factory(Item, form=FullRowForm, extra=0)
    counts = []
    for _ in range(2):
        page = formset_class(queryset=Item.objects.order_by("pk"))
        failed = _submit(page, {f"{form.prefix}-category": str(garden.pk) for form in page.forms})
        assert [list(errors) for errors in failed.errors] == [["category"]] * len(page.forms)
        with CaptureQueriesContext(connection) as captured:
            soup = BeautifulSoup(failed.as_rows(), "html.parser")
        counts.append(len(captured))
        assert len(soup.select("td[data-field=category] [data-options]")) == len(page.forms)
        Item.objects.bulk_create(Item(name=f"No. {number}", category=loaned.category) for number in range(3))

    assert counts[0] == counts[1]


def test_a_failed_row_shows_the_stored_choice_that_a_rule_replaced(loaned):
    class ReopeningRowForm(OpenRowForm):
        class Meta(OpenRowForm.Meta):
            unchanged_cells = "trust"

        def clean(self):
            cleaned_data = super().clean()
            return cleaned_data | {"status": "active", "category": Category.objects.get(slug="kitchen")}

        def _post_clean(self):
            super()._post_clean()
            self.add_error("status", "Ask the owner.")
            self.add_error("category", "Ask the owner.")

    garden = Category.objects.get(slug="garden")
    Item.objects.filter(pk=loaned.pk).update(status="archived", category=garden)

    soup = BeautifulSoup(_edit(ReopeningRowForm, loaned, {"price": "5"}).as_rows(), "html.parser")

    shown = [
        soup.select_one(f"td[data-field={name}] summary").get_text(" ", strip=True) for name in ("status", "category")
    ]
    assert ["Archived" in shown[0], "Garden" in shown[1]] == [True, True], shown


@pytest.mark.parametrize("leave_out", [True, False])
def test_a_copy_that_the_model_checks_in_its_clean_is_checked_itself(loaned, monkeypatch, leave_out):
    def clean(self):
        draft = copy.copy(self)
        draft.status = "unknown"
        with pytest.raises(forms.ValidationError) as caught:
            draft.clean_fields()
        assert list(caught.value.message_dict) == ["status"]

    monkeypatch.setattr(Item, "clean", clean)

    assert _edit(LoanRowForm, loaned, {"price": "5"}, leave_out=leave_out).errors == [{}]


def test_a_row_cleans_a_stored_value_that_python_cannot_copy(loaned):
    class BytesField(forms.CharField):
        def clean(self, value):
            return memoryview(super().clean(value).encode())

    class BytesRowForm(FormworkModelForm):
        notes = BytesField()

        class Meta:
            model = Item
            fields = ["price", "notes"]

    formset = _edit(BytesRowForm, loaned, {"price": "5"})

    assert formset.is_valid(), formset.errors
    assert formset.forms[0].cleaned_data["notes"] == b"Steel"


def test_a_select_without_a_blank_option_shows_that_the_stored_value_is_empty(loaned):
    class StatusRowForm(FormworkModelForm):
        status = forms.ChoiceField(choices=[("draft", "Draft"), ("active", "Active")])

        class Meta:
            model = Item
            fields = ["price", "status"]

    Item.objects.filter(pk=loaned.pk).update(status="")

    failed = _edit(StatusRowForm, loaned, {"price": "5"})
    options = BeautifulSoup(failed.as_rows(), "html.parser").select("option")

    assert failed.errors == [{"status": ["The stored value is empty. This field is required."]}]
    # The browser would show the first option, and the user could not pick it.
    assert [(option["value"], option.has_attr("selected")) for option in options] == [
        ("", True),
        ("draft", False),
        ("active", False),
    ]


def test_an_untouched_row_with_an_invalid_stored_value_does_not_block_the_table(loaned):
    stale = Item.objects.create(name="Lamp", category=Category.objects.get(slug="garden"), notes="Brass")
    loaned.tags.clear()
    names = "price category tags status released notes"
    data = {
        "form-TOTAL_FORMS": "2",
        "form-INITIAL_FORMS": "2",
        "form-0-id": loaned.pk,
        "form-0-price": "5",
        f"form-0-{UNCHANGED_INPUT_NAME}": names.removeprefix("price "),
        "form-1-id": stale.pk,
        f"form-1-{UNCHANGED_INPUT_NAME}": names,
    }
    formset_class = formwork_modelformset_factory(Item, form=OpenRowForm, extra=0, can_delete=True)

    formset = formset_class(data, queryset=Item.objects.order_by("pk"))
    assert formset.is_valid(), formset.errors
    assert formset.save() == [loaned]
    assert formset.forms[0].cleaned_data["category"] == loaned.category

    edit = {"form-1-price": "6", f"form-1-{UNCHANGED_INPUT_NAME}": names.removeprefix("price ")}
    edited = formset_class(data | edit, queryset=Item.objects.order_by("pk"))
    assert not edited.is_valid()

    deleted = formset_class(data | edit | {"form-1-DELETE": "on"}, queryset=Item.objects.order_by("pk"))
    assert deleted.is_valid(), deleted.errors
    deleted.save()
    assert list(Item.objects.all()) == [loaned]


@pytest.mark.parametrize(
    ("setting", "option", "trusts"),
    [
        (None, None, False),
        ("trust", None, True),
        ("validate", "trust", True),
        ("trust", "validate", False),
    ],
)
def test_a_project_or_a_form_can_trust_the_stored_values(loaned, settings, setting, option, trusts):
    if setting:
        settings.FORMWORK_UNCHANGED_CELLS = setting

    class Meta(OpenRowForm.Meta):
        pass

    if option:
        Meta.unchanged_cells = option
    garden = Category.objects.get(slug="garden")
    Item.objects.filter(pk=loaned.pk).update(category=garden, status="archived", released=dt.date(2027, 3, 1), notes="")
    formset = _edit(
        type("Form", (OpenRowForm,), {"Meta": Meta}),
        loaned,
        {"price": "5"},
    )

    assert formset.is_valid() is trusts
    if not trusts:
        assert set(formset.errors[0]) == {"category", "tags", "status", "released", "notes"}
        return
    cleaned_data = formset.forms[0].cleaned_data
    assert cleaned_data["category"] == garden
    assert [tag.name for tag in cleaned_data["tags"]] == ["eco", "retro"]
    assert (cleaned_data["status"], cleaned_data["released"], cleaned_data["notes"]) == (
        "archived",
        dt.date(2027, 3, 1),
        "",
    )
    formset.save()
    loaned.refresh_from_db()
    assert (loaned.price, loaned.category, loaned.status, loaned.tags.count()) == (5, garden, "archived", 2)


class TrustingRowForm(RejectingRowForm):
    category = forms.ModelChoiceField(Category.objects.none())

    class Meta(RejectingRowForm.Meta):
        unchanged_cells = "trust"

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data["price"] == 1:
            self.add_error("category", f"{cleaned_data['category'].name} takes no such item.")
        return cleaned_data


@pytest.mark.parametrize(
    ("price", "errors"),
    [
        ("0", {"released": ["A free item has no release date."]}),
        ("1", {"category": ["Kitchen takes no such item."]}),
    ],
)
def test_the_rules_of_the_form_run_on_a_trusted_stored_value(loaned, price, errors):
    formset = _edit(TrustingRowForm, loaned, {"price": price})

    assert formset.errors == [errors]


@pytest.mark.parametrize("unchanged_cells", ["validate", "trust"])
def test_an_edit_that_makes_an_unchanged_cell_part_of_a_duplicate_blocks_the_row(unchanged_cells):
    class PairRowForm(FormworkModelForm):
        class Meta:
            model = DirtyUniquePair
            fields = ["region", "slug"]

    PairRowForm.Meta.unchanged_cells = unchanged_cells
    region = Region.objects.create(name="North")
    _, second = [DirtyUniquePair.objects.create(region=region, slug=slug) for slug in ("hub", "depot")]
    formset = _edit(PairRowForm, second, {"slug": "hub"})

    assert formset.errors == [{"__all__": ["Dirty unique pair with this Region and Slug already exists."]}]
    assert formset.forms[0].cleaned_data["region"] == region


def test_validate_dirty_only_still_skips_the_unchanged_cells_of_a_row():
    class TrackedRowForm(FormworkModelForm):
        name = forms.CharField(max_length=3)

        class Meta:
            model = DirtyTrackedData
            fields = ["name", "region", "note"]

        def clean_region(self):
            raise forms.ValidationError("No region is right.")

    class DirtyOnlyRowForm(TrackedRowForm):
        class Meta(TrackedRowForm.Meta):
            validate_dirty_only = True

    region = Region.objects.create(name="North")
    stored = DirtyTrackedData.objects.create(name="LEGACY_BAD", email="ada@example.com", region=region)

    validated = _edit(TrackedRowForm, stored, {"note": "Called"})
    skipped = _edit(DirtyOnlyRowForm, stored, {"note": "Called"})

    assert set(validated.errors[0]) == {"name", "region"}
    assert skipped.is_valid(), skipped.errors
    assert skipped.forms[0].cleaned_data == {
        "id": stored.pk,
        "name": "LEGACY_BAD",
        "region": region.pk,
        "note": "Called",
    }


def test_an_unknown_value_for_the_unchanged_cells_fails_clearly(loaned, settings):
    with pytest.raises(ImproperlyConfigured, match=r"RowForm\.Meta\.unchanged_cells must be one of .*'keep'"):

        class RowForm(FormworkModelForm):
            class Meta:
                model = Item
                fields = ["name"]
                unchanged_cells = "keep"

    settings.FORMWORK_UNCHANGED_CELLS = "keep"
    with pytest.raises(ImproperlyConfigured, match=r"FORMWORK_UNCHANGED_CELLS must be one of .*'keep'"):
        _edit(LoanRowForm, loaned, {"price": "5"}).is_valid()
    assert [error.id for error in check_unchanged_cells(None)] == ["django_formwork.E003"]


@pytest.mark.parametrize("unchanged_cells", ["validate", "trust"])
def test_more_changed_rows_look_up_their_unchanged_foreign_keys_with_the_same_queries(unchanged_cells):
    class ReadingRowForm(FormworkModelForm):
        category = forms.ModelChoiceField(Category.objects.exclude(slug__startswith="closed"))

        class Meta:
            model = Item
            fields = ["price", "category"]

        def clean(self):
            cleaned_data = super().clean()
            if category := cleaned_data.get("category"):
                cleaned_data["price"] += len(category.slug)
            return cleaned_data

    ReadingRowForm.Meta.unchanged_cells = unchanged_cells
    formset_class = formwork_modelformset_factory(Item, form=ReadingRowForm, extra=0)
    counts = []
    for number in range(3):
        for state in ("open", "closed"):
            category = Category.objects.create(name=state, slug=f"{state}-{number}")
            Item.objects.create(name=state, category=category, price=4)
        items = Item.objects.order_by("pk")
        data = {"form-TOTAL_FORMS": str(len(items)), "form-INITIAL_FORMS": str(len(items))}
        for index, item in enumerate(items):
            data |= {f"form-{index}-id": item.pk, f"form-{index}-price": "5"}
            data[f"form-{index}-{UNCHANGED_INPUT_NAME}"] = "category"
        formset = formset_class(data, queryset=items.all())
        with CaptureQueriesContext(connection) as captured:
            valid = formset.is_valid()
        counts.append(len(captured))
        rejected = [form.instance.name for form in formset.forms if form.errors]
        assert (valid, rejected) == ((True, []) if unchanged_cells == "trust" else (False, ["closed"] * (number + 1)))

    assert counts[0] == counts[1] == counts[2]


class LockedCategoryForm(FormworkModelForm):
    category = forms.ModelChoiceField(Category.objects.exclude(slug__startswith="closed"), disabled=True)

    class Meta:
        model = Item
        fields = ["name", "category"]


def test_a_disabled_foreign_key_shows_and_validates_with_the_same_queries_for_more_rows():
    formset_class = formwork_modelformset_factory(Item, form=LockedCategoryForm, extra=0)
    stock_class = forms.modelformset_factory(Item, form=LockedCategoryForm, extra=0)
    shown, validated = [], []
    for number in range(2):
        for state in ("open", "closed"):
            category = Category.objects.create(name=f"{state} {number}", slug=f"{state}-{number}")
            Item.objects.create(name=state, category=category)
        items = Item.objects.order_by("pk")
        with CaptureQueriesContext(connection) as captured:
            soup = BeautifulSoup(formset_class(queryset=items.all()).as_rows(), "html.parser")
        cells = [cell.get_text(strip=True) for cell in soup.select("table td[data-field=category]")]
        assert cells[: len(items)] == [item.category.name for item in items]
        shown.append(len(captured))

        data = {"form-TOTAL_FORMS": str(len(items)), "form-INITIAL_FORMS": str(len(items))}
        for index, item in enumerate(items):
            data |= {f"form-{index}-id": item.pk, f"form-{index}-name": f"{item.name} box"}
        formset = formset_class(data, queryset=items.all())
        with CaptureQueriesContext(connection) as captured:
            assert not formset.is_valid()
        assert formset.errors == stock_class(data, queryset=items.all()).errors
        validated.append(len(captured))

    assert shown[0] == shown[1]
    assert validated[0] == validated[1]


def test_a_table_with_a_disabled_many_to_many_field_renders_its_empty_row():
    class LockedTagsForm(FormworkModelForm):
        tags = forms.ModelMultipleChoiceField(Tag.objects.all(), disabled=True)

        class Meta:
            model = Item
            fields = ["name", "tags"]

    item = Item.objects.create(name="Lamp", category=Category.objects.create(name="Light", slug="light"))
    item.tags.add(Tag.objects.create(name="eco"))

    html = formwork_modelformset_factory(Item, form=LockedTagsForm)(queryset=Item.objects.all()).as_rows()

    cells = BeautifulSoup(html, "html.parser").select("td[data-field=tags]")
    assert [cell.get_text(strip=True) for cell in cells] == ["eco", ""]
