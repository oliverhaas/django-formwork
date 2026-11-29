"""Keep a member's email the same as the primary email of their account."""

from __future__ import annotations

from allauth.account.signals import email_changed
from django.dispatch import receiver

from .models import Member


@receiver(email_changed)
def follow_primary_email(sender, request, user, from_email_address, to_email_address, **kwargs):  # noqa: ARG001
    Member.objects.filter(user=user).update(email=to_email_address.email)
