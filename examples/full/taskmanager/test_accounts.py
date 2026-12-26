"""Tests for accounts: sign-up, the sign-in code, the account pages and the settings page."""

from __future__ import annotations

import re
from io import BytesIO

import pytest
from allauth.account.models import EmailAddress
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from taskmanager.conftest import PASSWORD
from taskmanager.models import Member, Profile


@pytest.fixture
def form_data():
    """The settings form, filled in."""
    return {
        "name": "Mira Chen",
        "phone_0": "+49",
        "phone_1": "171 1234567",
        "country": "de",
        "favourite_food": "Ramen",
        "satisfaction": "4",
    }


def _sign_up(client):
    response = client.post(
        reverse("account_signup"), {"name": "Mira Chen", "email": "mira@example.com", "password1": PASSWORD}
    )
    assert response.status_code == 302


def test_signup_makes_my_member(client, db):
    _sign_up(client)
    member = Member.objects.get(email="mira@example.com")
    assert (member.name, member.user.email) == ("Mira Chen", "mira@example.com")


def test_member_a_teammate_listed_is_mine_once_i_confirm_the_address(client, db, form_data, mailoutbox):
    """Anyone can sign up with an address, so the listed member and its tasks wait for the confirmation."""
    listed = Member.objects.create(name="M. Chen", email="Mira@example.com")

    _sign_up(client)
    assert client.post(reverse("settings"), form_data).status_code == 302
    listed.refresh_from_db()
    assert (listed.name, listed.user) == ("M. Chen", None)

    client.post(re.search(r"http://testserver(\S+)", mailoutbox[0].body).group(1))
    listed.refresh_from_db()
    assert (listed.name, listed.user.email) == ("M. Chen", "mira@example.com")


def test_sign_in_code_from_the_email_logs_me_in(client, user, mailoutbox):
    client.post(reverse("account_request_login_code"), {"email": user.email})
    page = client.get(reverse("account_confirm_login_code"))
    assert b'class="otp' in page.content
    code = re.search(r"^(\d{6})$", mailoutbox[0].body, re.MULTILINE).group(1)
    response = client.post(reverse("account_confirm_login_code"), {"code": code})
    assert response["Location"] == reverse("dashboard")


@pytest.mark.usefixtures("db")
@pytest.mark.parametrize(
    ("view", "signed_in", "keyword"),
    [
        (("account_login", {}), False, b"formworkPasswordInput"),
        (("account_signup", {}), False, b'name="name"'),
        (("account_reset_password", {}), False, b'name="email"'),
        (("account_reset_password_done", {}), False, b"Check your email"),
        (("account_reset_password_from_key", {"uidb36": "1", "key": "bad"}), False, b"Send a new link"),
        (("account_request_login_code", {}), False, b'name="email"'),
        (("account_inactive", {}), False, b"Account inactive"),
        (("account_confirm_email", {"key": "bad"}), False, b"Link expired"),
        (("account_email", {}), True, b'name="action_add"'),
        (("account_change_password", {}), True, b"formworkPasswordInput"),
        (("account_logout", {}), True, b"logged in as"),
    ],
    ids=lambda value: value[0] if isinstance(value, tuple) else None,
)
def test_account_pages_render(client, request, view, signed_in, keyword):
    if signed_in:
        request.getfixturevalue("me")
    name, kwargs = view
    response = client.get(reverse(name, kwargs=kwargs))
    assert response.status_code == 200
    assert keyword in response.content


def test_a_new_primary_address_becomes_my_member_email(client, me):
    EmailAddress.objects.create(user=me.user, email="devon@work.example.com", verified=True)
    response = client.post(reverse("account_email"), {"action_primary": "", "email": "devon@work.example.com"})
    assert response.status_code == 302
    me.refresh_from_db()
    assert me.email == "devon@work.example.com"


def test_settings_page_prefills_my_name(client, me):
    response = client.get(reverse("settings"))
    assert response.status_code == 200
    assert b'value="Devon Vega"' in response.content


def test_settings_post_saves_my_profile_and_renames_my_member(client, me, form_data):
    response = client.post(reverse("settings"), form_data)
    assert response.status_code == 302
    profile = Profile.objects.get(user=me.user)
    assert (profile.phone, profile.country, profile.favourite_food, profile.satisfaction) == (
        "+49 171 1234567",
        Profile.Country.DE,
        "Ramen",
        4,
    )
    me.refresh_from_db()
    assert me.name == "Mira Chen"


def test_settings_post_with_invalid_phone_shows_error_and_saves_nothing(client, me, form_data):
    response = client.post(reverse("settings"), {**form_data, "phone_1": "not a number"})
    assert response.status_code == 200
    assert b"dial code" in response.content
    me.refresh_from_db()
    assert me.name == "Devon Vega"
    assert Profile.objects.get(user=me.user).phone == ""


def test_settings_post_stores_the_avatar(client, me, form_data, settings, tmp_path):
    from PIL import Image

    settings.MEDIA_ROOT = tmp_path
    buffer = BytesIO()
    Image.new("RGB", (4, 4), "red").save(buffer, format="PNG")
    avatar = SimpleUploadedFile("avatar.png", buffer.getvalue(), content_type="image/png")

    response = client.post(reverse("settings"), {**form_data, "avatar": avatar})

    assert response.status_code == 302
    assert Profile.objects.get(user=me.user).avatar.name.startswith("avatars/")
