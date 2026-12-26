"""Server search: registration at class creation and the endpoint that serves every key.

This module enables postponed annotations on purpose: the registry must read the
string annotations of ``_group_members`` as the param types they name.
"""

from __future__ import annotations

import inspect
from functools import partial
from operator import attrgetter
from types import ModuleType
from typing import TYPE_CHECKING, Any, cast

import pytest
from bs4 import BeautifulSoup
from django import forms
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import Group, User
from django.core.checks import Tags, run_checks
from django.core.exceptions import ImproperlyConfigured
from django.db import connection
from django.db.models import FETCH_RAISE
from django.forms import modelform_factory
from django.test import Client
from django.urls import reverse
from e2e.models import City, Region

from django_formwork import views
from django_formwork.forms import FormworkForm, FormworkModelForm
from django_formwork.search import SEARCH_PAGE_SIZE, search_url
from django_formwork.widgets import ComboBox, Select, SelectMultiple
from django_formwork.widgets.select import ChoiceLabel, share_choices, shared_pages

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from django.db.models import QuerySet
    from django.http import HttpRequest


@pytest.fixture(autouse=True)
def _search_urls(settings: Any) -> None:
    settings.ROOT_URLCONF = "e2e.urls"


def _make_users(count: int, prefix: str = "user") -> list[User]:
    return User.objects.bulk_create(
        User(username=f"{prefix}{i}", email=f"{prefix}{i}@example.com") for i in range(count)
    )


def _rows(response: Any, selector: str = "[data-value]") -> list[str]:
    soup = BeautifulSoup(response.content.decode(), "html.parser")
    return [str(el["data-value"]) for el in soup.select(selector)]


def _key(form_cls: type[forms.Form], name: str) -> str:
    key = form_cls.base_fields[name].widget.search_key
    assert key is not None
    return key


@pytest.fixture
def auth_middleware(settings: Any) -> None:
    settings.MIDDLEWARE = [*settings.MIDDLEWARE, "django.contrib.auth.middleware.AuthenticationMiddleware"]


def _users(request: HttpRequest) -> QuerySet[User]:
    return User.objects.order_by("pk")


class _StyledUserField(forms.ModelChoiceField):
    def label_from_instance(self, obj: User) -> ChoiceLabel:  # type: ignore[override]
        return ChoiceLabel(obj.email, icon='<i class="icon icon-user"></i>')


class _UserSearchForm(FormworkForm):
    """Registers its search at import, as a project form does."""

    user = _StyledUserField(
        queryset=User.objects.all(),
        widget=Select(search_fields=["email"], search_queryset=_users, search_decorator=None),
    )


class _ClearableUserForm(FormworkForm):
    """An optional field whose search offers a clear row when the widget asks for one."""

    people = forms.ModelChoiceField(
        queryset=User.objects.all(),
        required=False,
        empty_label="Not set",
        widget=Select(search_fields=["email"], search_queryset=_users, search_decorator=None),
    )


class _PlaceholderClearUserForm(FormworkForm):
    """An optional field that leaves Django's blank label, so its clear row shows the placeholder."""

    people = forms.ModelChoiceField(
        queryset=User.objects.all(),
        required=False,
        widget=Select(
            search_fields=["email"], search_queryset=_users, search_decorator=None, attrs={"placeholder": "Anyone"}
        ),
    )


class _NewestFirstUserForm(FormworkForm):
    """Lists its users newest first, while its search pages them oldest first."""

    user = forms.ModelChoiceField(
        queryset=User.objects.order_by("-pk"),
        widget=Select(search_fields=["email"], search_queryset=_users, search_decorator=None),
    )


class _ManyUsersForm(FormworkForm):
    users = forms.ModelMultipleChoiceField(
        queryset=User.objects.order_by("pk"),
        widget=SelectMultiple(search_fields=["email"], search_queryset=_users, search_decorator=None),
    )


class _OwnUserForm(FormworkForm):
    """Offers each row only the user it starts with."""

    user = forms.ModelChoiceField(
        queryset=User.objects.all(),
        widget=Select(search_fields=["email"], search_queryset=_users, search_decorator=None),
    )

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        cast("forms.ModelChoiceField[User]", self.fields["user"]).queryset = User.objects.filter(
            pk=self.initial["user"]
        )


def _group_members(request: HttpRequest, *, group: int) -> QuerySet[User]:
    return User.objects.filter(groups=group).order_by("pk")


class _GroupMembersForm(FormworkForm):
    """Builds one field per group in ``__init__`` from a template field's search."""

    members_template = forms.ModelMultipleChoiceField(
        queryset=User.objects.none(),
        widget=SelectMultiple(search_fields=["email"], search_queryset=_group_members, search_decorator=None),
    )

    def __init__(
        self,
        *args: Any,
        groups: Sequence[Group],
        widget_class: type[Select | SelectMultiple],
        **kwargs: Any,
    ) -> None:
        super().__init__(*args, **kwargs)
        key = self.fields.pop("members_template").widget.search_key
        for group in groups:
            self.fields[f"group_{group.pk}"] = forms.ModelMultipleChoiceField(
                queryset=User.objects.filter(groups=group),
                widget=widget_class(search_key=key, search_params={"group": group.pk}),
            )


def _member_of(user: User, *, group: int) -> str:
    return f"{user.username} of group {group}"


class _LabelledMembersForm(FormworkForm):
    members = forms.ModelMultipleChoiceField(
        queryset=User.objects.none(),
        widget=SelectMultiple(search_queryset=_group_members, search_label=_member_of, search_decorator=None),
    )


@pytest.mark.django_db
def test_search_label_names_a_row_with_the_params_of_the_search() -> None:
    group = Group.objects.create(name="Editors")
    group.user_set.add(User.objects.create(username="ada"))
    url = search_url(_key(_LabelledMembersForm, "members"), {"group": group.pk}, widget="select_multiple")

    response = Client().get(url)

    soup = BeautifulSoup(response.content.decode(), "html.parser")
    assert [row["data-label"] for row in soup.select("input[data-label]")] == [f"ada of group {group.pk}"]


def test_search_fields_without_search_queryset_is_rejected() -> None:
    with pytest.raises(ImproperlyConfigured, match="search_queryset"):

        class _F(FormworkForm):
            user = forms.ModelChoiceField(
                queryset=User.objects.all(),
                widget=Select(search_fields=["email"], search_decorator=None),
            )


@pytest.mark.parametrize("widget_class", [Select, SelectMultiple, ComboBox])
def test_search_queryset_without_search_decorator_is_rejected(widget_class: type[forms.Widget]) -> None:
    with pytest.raises(ImproperlyConfigured, match="search_decorator"):

        class _F(FormworkForm):
            user = forms.CharField(widget=widget_class(search_queryset=_users))


def _groups(request: HttpRequest) -> QuerySet[Group]:
    return Group.objects.order_by("name")


def _ranked_form() -> type[FormworkForm]:
    class _RankedGroupForm(FormworkForm):
        group = forms.ModelChoiceField(
            queryset=Group.objects.all(),
            widget=Select(search_fields=["name"], search_queryset=_groups, search_decorator=None, search_ranked=True),
        )

    return _RankedGroupForm


@pytest.mark.skipif(connection.vendor == "postgresql", reason="the ranked search runs on PostgreSQL")
def test_ranked_search_is_refused_on_other_databases() -> None:
    with pytest.raises(ImproperlyConfigured, match=f"needs PostgreSQL.*{connection.vendor}"):
        _ranked_form()


def test_ranked_search_needs_search_fields() -> None:
    with pytest.raises(ImproperlyConfigured, match="search_fields"):

        class _F(FormworkModelForm):
            class Meta:
                model = Group
                fields = ["name"]
                widgets = {"name": ComboBox(search_queryset=_groups, search_decorator=None, search_ranked=True)}


def _positional(request: HttpRequest, group: int) -> QuerySet[User]:
    return User.objects.none()


def _float_param(request: HttpRequest, *, group: float) -> QuerySet[User]:
    return User.objects.none()


def _reserved_param(request: HttpRequest, *, offset: int) -> QuerySet[User]:
    return User.objects.none()


@pytest.mark.parametrize("queryset", [_positional, _float_param, _reserved_param])
def test_queryset_params_must_be_keyword_only_int_or_str(queryset: Callable[..., Any]) -> None:
    with pytest.raises(ImproperlyConfigured, match="keyword-only int or str"):

        class _F(FormworkForm):
            user = forms.ModelChoiceField(
                queryset=User.objects.all(),
                widget=Select(search_queryset=queryset, search_decorator=None),
            )


def test_search_queryset_must_be_callable() -> None:
    with pytest.raises(ImproperlyConfigured, match="must be a callable"):

        class _F(FormworkForm):
            user = forms.ModelChoiceField(
                queryset=User.objects.all(),
                widget=Select(search_queryset=User.objects.all(), search_decorator=None),
            )


class _PartialSearchForm(FormworkForm):
    members = forms.ModelMultipleChoiceField(
        queryset=User.objects.none(),
        widget=SelectMultiple(search_queryset=partial(_group_members), search_decorator=None),
    )


def test_wrong_params_for_a_partial_search_are_rejected() -> None:
    with pytest.raises(ImproperlyConfigured, match="takes"):
        Select(search_key=_key(_PartialSearchForm, "members"), search_params={})


@pytest.mark.parametrize("routed", [True, False])
def test_system_check_reports_an_unrouted_search_endpoint(settings: Any, routed: bool) -> None:  # noqa: FBT001
    unrouted = ModuleType("urls_without_formwork")
    unrouted.urlpatterns = []  # type: ignore[attr-defined]
    settings.ROOT_URLCONF = "e2e.urls" if routed else unrouted

    ids = {error.id for error in run_checks(tags=[Tags.urls])}

    assert ("django_formwork.E001" in ids) is not routed


def test_postponed_annotations_declare_the_param_type(db: None) -> None:
    assert inspect.get_annotations(_group_members)["group"] == "int"
    crew = Group.objects.create(name="crew")
    members = _make_users(2)
    crew.user_set.add(*members)
    url = search_url(_key(_GroupMembersForm, "members_template"), {"group": crew.pk}, widget="select")

    response = Client().get(url)

    assert _rows(response) == [str(member.pk) for member in members]


@pytest.mark.parametrize("widget_class", [Select, ComboBox])
@pytest.mark.parametrize(
    ("registered", "params"),
    [
        (False, {"group": 1}),
        (True, {}),
        (True, {"team": 1}),
    ],
)
def test_search_key_is_checked_where_the_widget_is_built(
    widget_class: type[forms.Widget],
    registered: bool,  # noqa: FBT001
    params: dict[str, int],
) -> None:
    key = _key(_GroupMembersForm, "members_template") if registered else "not-a-key"

    with pytest.raises(ImproperlyConfigured):
        widget_class(search_key=key, search_params=params)


def _build_form() -> type[FormworkForm]:
    class _Rebuilt(FormworkForm):
        user = forms.ModelChoiceField(
            queryset=User.objects.all(),
            widget=Select(search_fields=["email"], search_queryset=_users, search_decorator=None),
        )

    return _Rebuilt


def test_a_rebuilt_form_gets_the_same_key() -> None:
    assert _key(_build_form(), "user") == _key(_build_form(), "user")


def test_a_search_keeps_its_key_when_a_deploy_moves_or_edits_other_lines() -> None:
    source = """
def _towns(request):
    return Region.objects.filter(name__in={"North", "South", "East", "West"})
"""
    keys = []
    for before in ("", "\n\n# A comment above it.\n"):
        namespace: dict[str, Any] = {"__name__": __name__, "Region": Region}
        exec(before + source, namespace)  # noqa: S102
        keys.append(_key(_city_form(namespace["_towns"]), "region"))

    assert keys[0] == keys[1]


def _city_form(search_queryset: Callable[..., Any]) -> type[forms.ModelForm]:
    widget = Select(search_fields=["name"], search_queryset=search_queryset, search_decorator=None)
    return modelform_factory(City, form=FormworkModelForm, fields=["region"], widgets={"region": widget})


def _north(request: HttpRequest) -> QuerySet[Region]:
    return Region.objects.filter(name="North")


def _south(request: HttpRequest) -> QuerySet[Region]:
    return Region.objects.filter(name="South")


@pytest.mark.django_db
def test_factory_built_forms_over_one_model_keep_their_own_search() -> None:
    north_form = _city_form(_north)
    _city_form(_south)
    north = Region.objects.create(name="North")
    south = Region.objects.create(name="South")

    rows = _rows(Client().get(search_url(_key(north_form, "region"), {}, widget="select")))

    assert str(north.pk) in rows
    assert str(south.pk) not in rows


def test_factory_form_closing_over_other_data_is_rejected() -> None:
    def build(name: str) -> type[forms.ModelForm]:
        return _city_form(lambda request: Region.objects.filter(name=name))

    build("North")
    with pytest.raises(ImproperlyConfigured, match="request"):
        build("South")


def _staff(request: HttpRequest) -> QuerySet[User]:
    return User.objects.filter(is_staff=True)


class _StaffForm(FormworkForm):
    user = forms.ModelChoiceField(
        queryset=User.objects.all(),
        widget=Select(search_fields=["email"], search_queryset=_staff, search_decorator=None),
    )
    backup = forms.ModelChoiceField(
        queryset=User.objects.all(),
        widget=Select(search_fields=["email"], search_queryset=_users, search_decorator=None),
    )


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("form_cls", "name", "expected"),
    [
        (_UserSearchForm, "user", ["staff0", "user0"]),
        (_StaffForm, "user", ["staff0"]),
        (_StaffForm, "backup", ["staff0", "user0"]),
    ],
)
def test_each_form_field_serves_its_own_search(form_cls: type[forms.Form], name: str, expected: list[str]) -> None:
    User.objects.create(username="staff0", email="staff0@example.com", is_staff=True)
    _make_users(1)
    url = search_url(_key(form_cls, name), {}, widget="select")

    response = Client().get(url)

    usernames = User.objects.filter(pk__in=_rows(response)).values_list("username", flat=True)
    assert sorted(usernames) == expected


@pytest.mark.django_db
def test_endpoint_serves_the_request_scoped_queryset_not_the_field_one() -> None:
    def scoped(request: HttpRequest) -> QuerySet[User]:
        return User.objects.none()

    class _F(FormworkForm):
        user = forms.ModelChoiceField(
            queryset=User.objects.all(),
            widget=Select(search_fields=["email"], search_queryset=scoped, search_decorator=None),
        )

    _make_users(1)

    response = Client().get(search_url(_key(_F, "user"), {}, widget="select"))

    assert response.status_code == 200
    assert _rows(response) == []


def _starting_with_query(request: HttpRequest) -> QuerySet[User]:
    return User.objects.filter(username__startswith=request.GET.get("q", "")).order_by("pk")


class _OwnRankingForm(FormworkForm):
    """No ``search_fields``: the queryset reads ``q`` itself."""

    user = forms.ModelChoiceField(
        queryset=User.objects.all(),
        widget=Select(search_queryset=_starting_with_query, search_decorator=None),
    )


@pytest.mark.django_db
def test_without_search_fields_the_queryset_alone_filters() -> None:
    ada = User.objects.create(username="ada", email="x@example.com")
    User.objects.create(username="bob", email="ada@example.com")
    url = search_url(_key(_OwnRankingForm, "user"), {}, widget="select")

    response = Client().get(f"{url}&q=ad")

    assert _rows(response) == [str(ada.pk)]


@pytest.mark.django_db
def test_unknown_key_redirects_an_anonymous_request_to_login() -> None:
    response = Client().get(reverse("formwork:search", kwargs={"key": "nope"}))

    assert response.status_code == 302
    assert response.headers["location"].startswith("/accounts/login/")


@pytest.mark.django_db
@pytest.mark.usefixtures("auth_middleware")
def test_unknown_key_is_not_found_for_a_signed_in_user() -> None:
    client = Client()
    client.force_login(User.objects.create(username="ada"))

    response = client.get(reverse("formwork:search", kwargs={"key": "nope"}))

    assert response.status_code == 404


def test_unknown_key_is_not_found_without_auth(monkeypatch: pytest.MonkeyPatch) -> None:
    installed = views.apps.is_installed
    monkeypatch.setattr(views.apps, "is_installed", lambda name: name != "django.contrib.auth" and installed(name))

    response = Client().get(reverse("formwork:search", kwargs={"key": "nope"}))

    assert response.status_code == 404


class _MembersOnlyForm(FormworkForm):
    user = forms.ModelChoiceField(
        queryset=User.objects.all(),
        widget=Select(search_fields=["email"], search_queryset=_users, search_decorator=login_required),
    )


@pytest.mark.django_db
@pytest.mark.usefixtures("auth_middleware")
@pytest.mark.parametrize(("signed_in", "status"), [(False, 302), (True, 200)])
def test_search_decorator_guards_the_endpoint(signed_in: bool, status: int) -> None:  # noqa: FBT001
    client = Client()
    if signed_in:
        client.force_login(User.objects.create(username="ada"))

    response = client.get(search_url(_key(_MembersOnlyForm, "user"), {}, widget="select"))

    assert response.status_code == status


@pytest.fixture
def user_search_url() -> str:
    return search_url(_key(_UserSearchForm, "user"), {}, widget="select")


@pytest.mark.django_db
def test_row_carries_the_choice_icon(user_search_url: str) -> None:
    User.objects.create(username="ada", email="ada@example.com")

    response = Client().get(f"{user_search_url}&q=ada")

    row = BeautifulSoup(response.content.decode(), "html.parser").select_one("[data-value]")
    assert row is not None
    assert "icon-user" in str(row.get("data-icon"))


@pytest.mark.django_db
def test_no_match_swaps_in_the_no_results_row(user_search_url: str) -> None:
    User.objects.create(username="ada", email="ada@example.com")

    response = Client().get(f"{user_search_url}&q=nobody")

    soup = BeautifulSoup(response.content.decode(), "html.parser")
    assert soup.select_one("[data-value]") is None
    assert soup.select_one('[role="status"]') is not None


@pytest.mark.django_db
def test_capped_page_loads_the_next_one_until_none_is_left() -> None:
    _make_users(41)
    url: str | None = search_url(_key(_ClearableUserForm, "people"), {}, widget="select", allow_clear=True) + "&q=%40"

    pages = []
    while url:
        soup = BeautifulSoup(Client().get(url).content.decode(), "html.parser")
        pages.append([str(el["data-value"]) for el in soup.select("[data-value]")])
        more = soup.select_one("button[hx-get]")
        assert (more is not None) is (len(pages) < 3)
        url = str(more["hx-get"]) if more else None

    assert [len(page) for page in pages] == [21, 20, 1]
    assert pages[0][0] == ""
    assert len({value for page in pages for value in page}) == 42


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("widget_class", "row"),
    [
        (Select, "button[data-value]"),
        (SelectMultiple, "input[type=checkbox][data-value]"),
    ],
)
def test_search_serves_the_rows_of_the_bound_param(widget_class: type[Select | SelectMultiple], row: str) -> None:
    crew = Group.objects.create(name="crew")
    member = User.objects.create(username="ada", email="ada@example.com")
    crew.user_set.add(member, *_make_users(20))
    outsider = User.objects.create(username="ada2", email="ada@other.example.com")
    outsider.groups.add(Group.objects.create(name="other"))
    form = _GroupMembersForm(groups=[crew], widget_class=widget_class)

    rendered = BeautifulSoup(str(form[f"group_{crew.pk}"]), "html.parser")
    search = rendered.select_one("[hx-get]")
    assert search is not None
    response = Client().get(f"{search['hx-get']}&q=ada")

    assert _rows(response, row) == [str(member.pk)]


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("group", "suffix"),
    [
        ("crew", ""),
        ("1", "&offset=-20"),
        ("1", "&offset=next"),
        ("1", f"&offset={2**63}"),
        (str(2**63), ""),
        ("1", "&widget=table"),
    ],
)
def test_malformed_param_is_not_found(group: str, suffix: str) -> None:
    url = search_url(_key(_GroupMembersForm, "members_template"), {"group": group}, widget="select")

    response = Client().get(f"{url}{suffix}")

    assert response.status_code == 404


@pytest.mark.django_db
def test_clear_row_shows_the_placeholder_in_place_of_djangos_blank_label() -> None:
    User.objects.create(username="ada", email="ada@example.com")
    url = search_url(_key(_PlaceholderClearUserForm, "people"), {}, widget="select", allow_clear=True)

    response = Client().get(url)

    row = BeautifulSoup(response.content.decode(), "html.parser").select_one('button[data-value=""]')
    assert row.get_text(strip=True) == "Anyone"


@pytest.mark.django_db
def test_the_urls_of_a_searched_list_do_not_grow_with_the_selection() -> None:
    """A server refuses a long URL, by default past some thousand characters."""
    users = _make_users(SEARCH_PAGE_SIZE + 200)

    urls = []
    for selected in ([], users):
        soup = BeautifulSoup(str(_ManyUsersForm(initial={"users": selected})["users"]), "html.parser")
        urls.append([row["hx-get"] for row in soup.select("li[hx-get], button[hx-get]")])

    assert len(urls[0]) == 2
    assert urls[0] == urls[1]


@pytest.mark.django_db
def test_a_list_longer_than_a_page_labels_only_its_selected_row() -> None:
    """The browser loads the page's rows, and the closed select still shows the selected one."""
    newest = _make_users(SEARCH_PAGE_SIZE + 5)[-1]
    form = _NewestFirstUserForm(initial={"user": newest.pk})
    labelled = []
    form.fields["user"].label_from_instance = lambda obj: labelled.append(obj.pk) or f"Label of {obj.username}"

    rendered = BeautifulSoup(str(form["user"]), "html.parser")

    assert labelled == [newest.pk]
    assert f"Label of {newest.username}" in rendered.select_one("summary").get_text()
    assert rendered.select_one("li[hx-trigger=revealed]")


@pytest.mark.django_db
def test_selects_that_share_their_pages_load_each_queryset_once(django_assert_num_queries: Any) -> None:
    first, second = _make_users(2)
    users = User.objects.order_by("pk")
    one, other = users.filter(pk=first.pk), users.filter(pk=second.pk)
    querysets = [users, users.none(), one, other, users.exclude(pk=first.pk), users.all()]
    fields = []
    for queryset in querysets:
        form = _NewestFirstUserForm()
        form.fields["user"].queryset = queryset
        fields.append(form["user"])

    with shared_pages(), django_assert_num_queries(4):
        rendered = [BeautifulSoup(str(field), "html.parser") for field in fields]

    rows = [[int(row["data-value"]) for row in soup.select("li[role=option] [data-value]")] for soup in rendered]
    assert rows == [[first.pk, second.pk], [], [first.pk], [second.pk], [second.pk], [first.pk, second.pk]]


def _cities(request: HttpRequest) -> QuerySet[City]:
    return City.objects.all()


class _CityForm(FormworkForm):
    city = forms.ModelChoiceField(
        queryset=City.objects.all(),
        widget=Select(search_fields=["name"], search_queryset=_cities, search_decorator=None),
    )


class _CityInRegionField(forms.ModelChoiceField):
    def label_from_instance(self, obj: Any) -> str:
        return f"{obj.name} in {obj.region}"


class _CityInRegionForm(FormworkForm):
    searched = _CityInRegionField(
        queryset=City.objects.all(),
        widget=Select(search_fields=["name"], search_queryset=_cities, search_decorator=None),
    )
    listed = _CityInRegionField(queryset=City.objects.all(), widget=Select())


def _cities_in_regions(count: int) -> None:
    for number in range(count):
        City.objects.create(name=f"City {number}", region=Region.objects.create(name=f"Region {number}"))


@pytest.mark.django_db
@pytest.mark.nplus1
@pytest.mark.parametrize("name", ["searched", "listed"])
def test_select_options_load_the_relation_of_their_labels_for_all_rows_at_once(name: str) -> None:
    _cities_in_regions(3)

    rendered = str(_CityInRegionForm()[name])

    assert "City 2 in Region 2" in rendered


@pytest.mark.django_db
@pytest.mark.nplus1
def test_search_loads_the_relation_of_its_labels_for_all_rows_at_once() -> None:
    _cities_in_regions(3)

    response = Client().get(search_url(_key(_CityInRegionForm, "searched"), {}, widget="select"))

    assert "City 2 in Region 2" in response.content.decode()


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("first", "second"),
    [
        (lambda: City.objects.fetch_mode(FETCH_RAISE), City.objects.all),
        (City.objects.all, lambda: City.objects.prefetch_related("region")),
    ],
    ids=["fetch_mode", "prefetch"],
)
def test_selects_that_share_their_pages_load_the_rows_as_each_queryset_asks(
    django_assert_num_queries: Any, first: Callable[[], QuerySet[City]], second: Callable[[], QuerySet[City]]
) -> None:
    """A select whose rows load their relations otherwise does not get the rows of another select."""
    region = Region.objects.create(name="North")
    City.objects.bulk_create(City(name=f"City {number}", region=region) for number in range(5))
    fields = []
    for queryset, label in ((first(), attrgetter("name")), (second(), lambda city: f"{city.name} in {city.region}")):
        form = _CityForm()
        form.fields["city"].queryset = queryset
        form.fields["city"].label_from_instance = label
        fields.append(form["city"])

    with shared_pages():
        str(fields[0])
        with django_assert_num_queries(2):
            rendered = str(fields[1])

    assert "City 4 in North" in rendered


@pytest.mark.django_db
def test_selects_that_share_their_pages_load_a_selected_row_once(django_assert_num_queries: Any) -> None:
    """Three selects of a long list: one query for the page and one for each selected row past it."""
    oldest, older = _make_users(SEARCH_PAGE_SIZE + 5)[:2]
    fields = [_NewestFirstUserForm(initial={"user": user.pk})["user"] for user in (oldest, older, oldest)]

    with shared_pages(), django_assert_num_queries(3):
        rendered = [BeautifulSoup(str(field), "html.parser") for field in fields]

    picked = [soup.select_one("summary").get_text(strip=True) for soup in rendered]
    assert picked == [oldest.username, older.username, oldest.username]


@pytest.mark.django_db
def test_rows_of_a_formset_load_a_page_and_their_selected_rows_once(django_assert_num_queries: Any) -> None:
    users = _make_users(SEARCH_PAGE_SIZE + 5)
    initial = [{"user": user.pk} for user in (users[0], users[1], users[-1], users[0])]
    formset_class = forms.formset_factory(_NewestFirstUserForm, extra=0)
    alone = [str(form["user"]) for form in formset_class(initial=initial)]
    formset = formset_class(initial=initial)
    share_choices(formset)

    with django_assert_num_queries(2):
        shared = [str(form["user"]) for form in formset]

    assert shared == alone


@pytest.mark.django_db
def test_rows_whose_form_narrows_their_choices_keep_their_own() -> None:
    first, second = _make_users(2)
    formset = forms.formset_factory(_OwnUserForm, extra=0)(initial=[{"user": first.pk}, {"user": second.pk}])
    share_choices(formset)

    rendered = [BeautifulSoup(str(form["user"]), "html.parser") for form in formset]

    rows = [[int(row["data-value"]) for row in soup.select("li[role=option] [data-value]")] for soup in rendered]
    assert rows == [[first.pk], [second.pk]]


@pytest.mark.django_db
@pytest.mark.parametrize("allow_clear", [True, False])
def test_clear_row_follows_the_allow_clear_flag(allow_clear: bool) -> None:  # noqa: FBT001
    User.objects.create(username="ada", email="ada@example.com")
    url = search_url(_key(_ClearableUserForm, "people"), {}, widget="select", allow_clear=allow_clear)

    response = Client().get(url)

    assert (_rows(response)[0] == "") is allow_clear
    assert ("Not set" in response.content.decode()) is allow_clear


@pytest.mark.django_db
def test_a_required_field_never_offers_a_clear_row() -> None:
    User.objects.create(username="ada", email="ada@example.com")
    url = search_url(_key(_UserSearchForm, "user"), {}, widget="select", allow_clear=True)

    response = Client().get(url)

    assert "" not in _rows(response)


class _BadgeUserField(forms.ModelChoiceField):
    def label_from_instance(self, obj: User) -> ChoiceLabel:  # type: ignore[override]
        return ChoiceLabel(obj.username, color="info")


class _BadgeUserForm(FormworkForm):
    """A select with badges, whose rows come from the search."""

    user = _BadgeUserField(
        queryset=User.objects.all(),
        widget=Select(search_fields=["username"], search_queryset=_users, search_decorator=None, badges=True),
    )


@pytest.mark.django_db
def test_search_rows_of_a_select_with_badges_are_badges() -> None:
    User.objects.create(username="ada")
    url = search_url(_key(_BadgeUserForm, "user"), {}, widget="select")

    response = Client().get(url)

    soup = BeautifulSoup(response.content.decode(), "html.parser")
    assert [badge.get_text() for badge in soup.select("[data-value] .badge.badge-info")] == ["ada"]


def _labelled(user: User) -> ChoiceLabel:
    return ChoiceLabel(user.username.title(), icon="*")


class _ComboForm(FormworkForm):
    """A free-text field: the widget names the label of each suggestion row."""

    name = forms.CharField(
        widget=ComboBox(
            search_fields=["username"],
            search_queryset=_users,
            search_decorator=None,
            label_from_instance=_labelled,
        ),
    )


@pytest.mark.django_db
def test_combo_box_rows_take_the_widget_label() -> None:
    User.objects.create(username="ada")
    url = search_url(_key(_ComboForm, "name"), {}, widget="combo_box")

    response = Client().get(url)

    soup = BeautifulSoup(response.content.decode(), "html.parser")
    assert [li["data-label"] for li in soup.select("li[role=option]")] == ["Ada"]


@pytest.mark.django_db
@pytest.mark.skipif(connection.vendor != "postgresql", reason="the ranked search needs PostgreSQL")
@pytest.mark.parametrize(
    ("names", "query", "best"),
    [
        (["10/L", "104/L", "XL", "L"], "l", "L"),
        (["Baumwollmischung", "Bio-Baumwolle"], "baumwole", "Bio-Baumwolle"),
        (["Black", "Dunkelblau"], "blau", "Dunkelblau"),
        (["Rote", "Bordeaux Rot"], "rot", "Bordeaux Rot"),
    ],
)
def test_ranked_search_puts_the_best_match_first(names: list[str], query: str, best: str) -> None:
    Group.objects.bulk_create(Group(name=name) for name in names)
    url = search_url(_key(_ranked_form(), "group"), {}, widget="select")

    response = Client().get(f"{url}&q={query}")

    row = BeautifulSoup(response.content.decode(), "html.parser").select_one("[data-value]")
    assert row is not None
    assert row["data-label"] == best


@pytest.mark.django_db
@pytest.mark.parametrize(("users", "shown"), [(3, True), (21, False)], ids=["one_page", "paged"])
def test_option_counts_show_only_while_the_list_fits_one_page(users: int, shown: bool) -> None:  # noqa: FBT001
    last = _make_users(users)[-1]
    form = _UserSearchForm(initial={"user": last.pk})
    form.fields["user"].widget.counts = {last.pk: 7}

    soup = BeautifulSoup(str(form["user"]), "html.parser")

    assert ("7" in soup.select_one(f'[role=option] > [data-value="{last.pk}"]').get_text(" ").split()) is shown


def _regions(request: HttpRequest) -> QuerySet[Region]:
    return Region.objects.all()


def _region_form(*, ranked: bool) -> type[FormworkForm]:
    class _RegionForm(FormworkForm):
        region = forms.ModelChoiceField(
            queryset=Region.objects.all(),
            widget=Select(
                search_fields=["name", "cities__name"],
                search_queryset=_regions,
                search_decorator=None,
                search_ranked=ranked,
            ),
        )

    return _RegionForm


_RANKED = pytest.param(
    True, marks=pytest.mark.skipif(connection.vendor != "postgresql", reason="the ranked search needs PostgreSQL")
)


@pytest.mark.django_db
@pytest.mark.parametrize("ranked", [False, _RANKED])
@pytest.mark.parametrize("query", ["Ba", "Bad"])
def test_a_row_with_several_matching_related_rows_shows_once(ranked: bool, query: str) -> None:  # noqa: FBT001
    for region, cities in {"North": ["Baden", "Bad Aibling"], "South": ["Forbach", "Bad"], "West": ["Kiel"]}.items():
        created = Region.objects.create(name=region)
        City.objects.bulk_create(City(name=name, region=created) for name in cities)
    url = search_url(_key(_region_form(ranked=ranked), "region"), {}, widget="select")

    response = Client().get(f"{url}&q={query}")

    assert _rows(response, "button[data-label]") == [
        str(Region.objects.get(name=name).pk)
        for name in (["South", "North"] if ranked and query == "Bad" else ["North", "South"])
    ]


def _users_by_email(request: HttpRequest) -> QuerySet[User]:
    return User.objects.order_by("email")


class _TiedUserForm(FormworkForm):
    user = forms.ModelChoiceField(
        queryset=User.objects.all(),
        widget=Select(search_fields=["username"], search_queryset=_users_by_email, search_decorator=None),
    )


@pytest.mark.django_db
def test_pages_of_rows_with_equal_order_keys_show_each_row_once() -> None:
    """PostgreSQL returns ties in any order, and in another one after a write."""
    users = User.objects.bulk_create(User(username=f"user{number}", email="team@example.com") for number in range(70))
    url = search_url(_key(_TiedUserForm, "user"), {}, widget="select")

    shown: list[str] = []
    for offset in range(0, len(users), SEARCH_PAGE_SIZE):
        shown += _rows(Client().get(f"{url}&offset={offset}"), "button[data-label]")
        User.objects.filter(pk__in=shown[:3]).update(is_staff=True)

    assert shown == [str(user.pk) for user in users]


@pytest.mark.django_db
def test_a_submitted_pk_past_64_bits_is_an_invalid_choice() -> None:
    class _RegionForm(FormworkForm):
        region = forms.ModelChoiceField(
            queryset=Region.objects.all(),
            widget=Select(search_fields=["name"], search_queryset=_north, search_decorator=None),
        )

    Region.objects.bulk_create(Region(name=f"Region {number}") for number in range(SEARCH_PAGE_SIZE + 1))
    form = _RegionForm({"region": "9" * 23})

    assert "Select a valid choice." in form.as_div()
