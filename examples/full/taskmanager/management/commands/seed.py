"""Reset the example database and fill every app with sample data."""

from __future__ import annotations

import random
from importlib import import_module

from allauth.account.models import EmailAddress
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import Group, Permission, User
from django.core.management.base import BaseCommand
from django.db import transaction

from taskmanager.models import Member, Profile

APPS = ["taskmanager", "people", "crm", "billing", "helpdesk", "recruiting", "events", "content"]
# Groups with every permission of their apps.
GROUPS = {"Sales": ["crm"], "Support": ["helpdesk"], "Editors": ["content"]}
# The password of every member's login.
PASSWORD = "taskwork"


class Command(BaseCommand):
    help = "Reset the database and populate every example app with sample data."

    def add_arguments(self, parser):
        parser.add_argument(
            "--scale", type=float, default=1.0, help="Multiply the row counts, e.g. 0.1 for a small set."
        )
        parser.add_argument("--seed", type=int, default=1, help="Random seed, so two runs give the same data.")

    @transaction.atomic
    def handle(self, *args, scale: float, seed: int, **options):  # noqa: ARG002
        modules = [import_module(f"{app}.seed") for app in APPS]
        for module in reversed(modules):
            module.clear()
        rng = random.Random(seed)  # noqa: S311
        for app, module in zip(APPS, modules, strict=True):
            self.stdout.write(f"{app}: {module.seed(rng, scale)}")
        for name, app_labels in GROUPS.items():
            group, _ = Group.objects.get_or_create(name=name)
            group.permissions.set(Permission.objects.filter(content_type__app_label__in=app_labels))
        self.accounts()
        self.stdout.write(
            self.style.SUCCESS(
                f"Done. Log in to the app as devon@example.com, password {PASSWORD}, "
                "and to /admin/ as admin, password admin."
            )
        )

    def accounts(self) -> None:
        """A user per member, who signs in with the member's email. The admin is a support agent."""
        User.objects.filter(is_superuser=False).delete()
        admin = User.objects.filter(username="admin").first() or User.objects.create_superuser("admin", "", "admin")
        # The admin answers tickets as a support agent, so a ticket's replies show which are their own.
        agent = Member.objects.filter(employee__department__code="CS").first()
        admin.email = agent.email if agent else "admin@example.com"
        admin.save(update_fields=["email"])
        if agent:
            agent.user = admin
            agent.save(update_fields=["user"])
        members = list(Member.objects.filter(user=None).order_by("pk"))
        password = make_password(PASSWORD)
        users = User.objects.bulk_create(User(username=m.email, email=m.email, password=password) for m in members)
        for member, user in zip(members, users, strict=True):
            member.user = user
        Member.objects.bulk_update(members, ["user"])
        EmailAddress.objects.bulk_create(
            EmailAddress(user=user, email=user.email, verified=True, primary=True) for user in users
        )
        # The login the README names starts with a filled-in settings page.
        if devon := User.objects.filter(email="devon@example.com").first():
            Profile.objects.create(
                user=devon, phone="+1 415 5550123", country=Profile.Country.US, favourite_food="Ramen", satisfaction=4
            )
