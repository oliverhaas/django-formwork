"""Tests for the landing page and its contact form."""

from __future__ import annotations

import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db

MESSAGE = {"name": "Ada Lovelace", "email": "ada@example.com", "topic": "plans", "message": "We are twelve people."}


@pytest.mark.parametrize(("signed_in", "app_links"), [(False, 0), (True, 2)])
def test_landing_opens_the_app_for_a_member(client, user, signed_in, app_links):
    """A member gets Open Taskwork in the top bar and the hero; a visitor gets the sign-up instead."""
    if signed_in:
        client.force_login(user)
    content = client.get(reverse("landing")).content.decode()
    assert content.count(f'href="{reverse("dashboard")}"') == app_links


def test_contact_form_emails_support_and_answers_the_sender(client, mailoutbox, settings):
    settings.SUPPORT_EMAIL = "help@example.org"
    response = client.post(reverse("landing"), MESSAGE)
    assert response.status_code == 302
    [mail] = mailoutbox
    assert (mail.to, mail.reply_to) == (["help@example.org"], ["ada@example.com"])
    assert "We are twelve people." in mail.body


def test_contact_form_with_a_wrong_address_sends_nothing(client, mailoutbox):
    response = client.post(reverse("landing"), {**MESSAGE, "email": "ada at example"})
    assert response.status_code == 200
    assert mailoutbox == []
