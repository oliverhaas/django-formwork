import pytest
from allauth.account.models import EmailAddress

from taskmanager.models import Member

PASSWORD = "a-long-test-password"


@pytest.fixture(autouse=True)
def _raise_on_nplus1(settings):
    settings.NPLUS1_RAISE = True


@pytest.fixture(autouse=True)
def _allow_many_emails(settings):
    """allauth counts the emails to an address in the cache, which the tests share."""
    settings.ACCOUNT_RATE_LIMITS = False


@pytest.fixture
def user(django_user_model):
    """An account with a confirmed address, as the seed and sign-up make them."""
    account = django_user_model.objects.create_user("devon@example.com", "devon@example.com", PASSWORD)
    EmailAddress.objects.create(user=account, email=account.email, primary=True, verified=True)
    return account


@pytest.fixture
def me(client, user):
    """The member of the signed-in user."""
    client.force_login(user)
    return Member.objects.create(name="Devon Vega", email=user.email, user=user)
