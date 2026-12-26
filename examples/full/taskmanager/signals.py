"""Tie members to accounts by the addresses that their users confirmed."""

from __future__ import annotations

from allauth.account.signals import email_changed, email_confirmed
from django.dispatch import receiver

from .models import Member


@receiver(email_confirmed)
def take_over_listed_member(sender, request, email_address, **kwargs):  # noqa: ARG001
    """Give a user without a member the one that a teammate listed with the address they just confirmed."""
    if not Member.objects.filter(user=email_address.user).exists():
        Member.objects.filter(email__iexact=email_address.email, user=None).update(user=email_address.user)


@receiver(email_changed)
def follow_primary_email(sender, request, user, from_email_address, to_email_address, **kwargs):  # noqa: ARG001
    Member.objects.filter(user=user).update(email=to_email_address.email)
