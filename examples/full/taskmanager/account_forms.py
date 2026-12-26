"""allauth's forms that the example changes, set in ``ACCOUNT_FORMS``.

The labels are in sentence case like the example's own, and the password fields get formwork's ``PasswordInput``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from allauth.account import forms as allauth_forms
from allauth.account.fields import PasswordField, SetPasswordField
from django import forms
from django.contrib import messages

from django_formwork.widgets import OTPInput, PasswordInput

from .models import Member

if TYPE_CHECKING:
    from django.contrib.auth.base_user import AbstractBaseUser
    from django.http import HttpRequest


LISTED_ALREADY = "A teammate already listed you with this address. Confirm it to get your name and your tasks."


class RevealPasswords:
    """Gives each password field formwork's ``PasswordInput``, whose button shows what you typed.

    allauth's password fields build their own widget, so the swap happens after the form has its fields.
    """

    fields: dict[str, forms.Field]

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if isinstance(field, PasswordField):
                widget = PasswordInput(attrs=field.widget.attrs, render_value=field.widget.render_value)
                widget.is_required = field.required
                field.widget = widget


class LoginForm(RevealPasswords, allauth_forms.LoginForm):
    remember = forms.BooleanField(label="Remember me", required=False)


class SignupForm(RevealPasswords, allauth_forms.SignupForm):
    """Sign-up asks for your name too: the name of the member you become."""

    name = forms.CharField(max_length=100, help_text="How the team sees you on tasks and comments.")
    field_order = ["name", "email", "password1"]

    def signup(self, request: HttpRequest, user: AbstractBaseUser) -> None:
        if Member.claim(user, self.cleaned_data["name"]) is None:
            messages.info(request, LISTED_ALREADY)


class ChangePasswordForm(RevealPasswords, allauth_forms.ChangePasswordForm):
    oldpassword = PasswordField(show_reset_help=True, label="Current password", autocomplete="current-password")
    password1 = SetPasswordField(label="New password")
    password2 = PasswordField(label="New password (again)", autocomplete="new-password")


class SetPasswordForm(RevealPasswords, allauth_forms.SetPasswordForm):
    """For an account that has no password yet, such as one an admin made without one."""


class ResetPasswordKeyForm(RevealPasswords, allauth_forms.ResetPasswordKeyForm):
    """The form behind the link in the password reset email."""

    password1 = SetPasswordField(label="New password")
    password2 = PasswordField(label="New password (again)", autocomplete="new-password")


class ConfirmLoginCodeForm(allauth_forms.ConfirmLoginCodeForm):
    """The code from the sign-in email, one box per digit."""

    code = forms.CharField(label="Code", widget=OTPInput(length=6))
