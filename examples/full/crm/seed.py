from __future__ import annotations

import random
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.utils import timezone
from taskmanager import sample_data as fake
from taskmanager.models import Member

from .models import Activity, Company, Contact, Deal, FollowUp

TITLES = [
    "CEO",
    "CTO",
    "Head of Operations",
    "Procurement lead",
    "IT manager",
    "Finance director",
    "Office manager",
    "",
]
DEAL_KINDS = ["Annual licence", "Pilot", "Expansion", "Renewal", "Onboarding package", "Support upgrade"]
SUBJECTS = {
    Activity.Kind.CALL: ["Discovery call", "Pricing questions", "Follow-up call", "Renewal check-in"],
    Activity.Kind.EMAIL: [
        "Sent proposal",
        "Shared case study",
        "Answered security questionnaire",
        "Sent contract draft",
    ],
    Activity.Kind.MEETING: ["Onsite demo", "Quarterly review", "Kickoff meeting", "Workshop with IT"],
    Activity.Kind.NOTE: [
        "Budget approved for Q3",
        "Champion changed roles",
        "Competitor in the room",
        "Waiting for legal",
    ],
}

FOLLOW_UPS = [
    "Call back about the pilot",
    "Send the meeting notes",
    "Check in after the demo",
    "Ask for the security review",
    "Confirm the kickoff date",
    "Share the case study",
    "Introduce the support team",
    "Chase the signed contract",
]


# Per country: the legal form, the phone prefix, the time zones and the currency.
LOCALE = {
    "de": ("GmbH", "+49", ["Europe/Berlin"], "EUR"),
    "gb": ("Ltd", "+44", ["Europe/London"], "GBP"),
    "fr": ("SAS", "+33", ["Europe/Berlin"], "EUR"),
    "nl": ("B.V.", "+31", ["Europe/Berlin"], "EUR"),
    "se": ("AB", "+46", ["Europe/Berlin"], "EUR"),
    "es": ("S.L.", "+34", ["Europe/Berlin"], "EUR"),
    "it": ("S.r.l.", "+39", ["Europe/Berlin"], "EUR"),
    "pl": ("Sp. z o.o.", "+48", ["Europe/Berlin"], "EUR"),
    "us": ("Inc.", "+1", ["America/New_York", "America/Chicago", "America/Denver", "America/Los_Angeles"], "USD"),
    "ca": ("Inc.", "+1", ["America/New_York", "America/Los_Angeles"], "USD"),
    "jp": ("K.K.", "+81", ["Asia/Tokyo"], "USD"),
    "au": ("Pty Ltd", "+61", ["Australia/Sydney"], "USD"),
}
EU = {"de", "fr", "nl", "se", "es", "it", "pl"}


def new_company(rng: random.Random, name: str, managers: list[Member]) -> Company:
    country = rng.choice(list(fake.CITIES))
    legal_form, prefix, zones, currency = LOCALE[country]
    domain = f"{name.split(maxsplit=1)[0].lower()}{rng.randint(1, 99)}.example"
    created_at = fake.moment(rng, 1100)
    customer_since = fake.day(rng, (timezone.now() - created_at).days) if rng.random() < 0.6 else None
    renewal_date = fake.day(rng, 0, 365) if customer_since else None
    tier = rng.choices(list(Company.Tier), weights=[6, 3, 2, 1])[0] if customer_since else Company.Tier.STANDARD
    return Company(
        name=name,
        legal_name=f"{name} {legal_form}" if rng.random() < 0.8 else "",
        website=f"https://{domain}" if rng.random() < 0.85 else "",
        industry=rng.choice(list(Company.Industry)),
        size=rng.choices(list(Company.Size), weights=[3, 5, 4, 2, 1])[0],
        founded=rng.randint(1952, 2023) if rng.random() < 0.8 else None,
        tier=tier,
        source=rng.choice(list(Company.Source)) if rng.random() < 0.75 else "",
        email=f"hello@{domain}" if rng.random() < 0.8 else "",
        phone=f"{prefix} {rng.randint(10, 99)} {rng.randint(100000, 9999999)}" if rng.random() < 0.8 else "",
        street=f"{rng.choice(fake.STREETS)} {rng.randint(1, 180)}",
        postal_code=str(rng.randint(10000, 99999)),
        city=rng.choice(fake.CITIES[country]),
        country=country,
        time_zone=rng.choice(zones),
        registration_number=f"{country.upper()}-{rng.randint(100000, 999999)}" if rng.random() < 0.7 else "",
        vat_id=f"{'GB' if country == 'gb' else country.upper()}{rng.randint(100000000, 999999999)}"
        if country in EU | {"gb"} and rng.random() < 0.8
        else "",
        billing_email=f"billing@{domain}" if rng.random() < 0.5 else "",
        currency=currency,
        payment_terms=rng.choices(list(Company.PaymentTerms), weights=[1, 2, 5, 2])[0],
        credit_limit=Decimal(rng.choice([5, 10, 25, 50, 100, 250]) * 1000) if customer_since else None,
        annual_revenue=fake.money(rng, 2e5, 9e7) if rng.random() < 0.7 else None,
        account_manager=rng.choice(managers) if rng.random() < 0.9 else None,
        customer_since=customer_since,
        renewal_date=renewal_date,
        do_not_contact=rng.random() < 0.05,
        created_at=created_at,
        notes=fake.paragraphs(rng, 1) if rng.random() < 0.3 else "",
    )


def clear() -> None:
    FollowUp.objects.all().delete()
    Activity.objects.all().delete()
    Deal.objects.all().delete()
    Contact.objects.all().delete()
    Company.objects.all().delete()


def seed(rng: random.Random, scale: float) -> str:
    managers = list(Member.objects.filter(employee__department__code__in=["SAL", "CS"])) or list(Member.objects.all())

    names: set[str] = set()
    while len(names) < fake.scaled(80, scale):
        names.add(fake.company_name(rng))
    Company.objects.bulk_create(new_company(rng, name, managers) for name in sorted(names))
    companies = list(Company.objects.all())
    # A few subsidiaries, each under a company that has none above it.
    parents = rng.sample(companies, max(1, len(companies) // 12))
    subsidiaries = rng.sample([c for c in companies if c not in parents], max(1, len(companies) // 8))
    for subsidiary in subsidiaries:
        subsidiary.parent = rng.choice(parents)
    Company.objects.bulk_update(subsidiaries, ["parent"])

    contacts = []
    emails: set[str] = set()
    for company in companies:
        domain = company.name.split()[0].lower()
        for index in range(rng.randint(1, 6)):
            first, last = fake.person(rng)
            email = f"{first}.{last}@{domain}.example".lower()
            if email in emails:
                continue
            emails.add(email)
            contacts.append(
                Contact(
                    company=company,
                    first_name=first,
                    last_name=last,
                    email=email,
                    phone=f"+49 30 {rng.randint(1000000, 9999999)}" if rng.random() < 0.6 else "",
                    job_title=rng.choice(TITLES),
                    is_primary=index == 0,
                    newsletter=rng.random() < 0.4,
                    last_contacted=fake.moment(rng, 200) if rng.random() < 0.7 else None,
                )
            )
    Contact.objects.bulk_create(contacts)
    contacts_by_company: dict[int, list[Contact]] = {}
    for contact in Contact.objects.all():
        contacts_by_company.setdefault(contact.company_id, []).append(contact)

    deals = []
    for _ in range(fake.scaled(320, scale)):
        company = rng.choice(companies)
        stage = rng.choices(list(Deal.Stage), weights=[5, 4, 3, 2, 4, 3])[0]
        created_at = fake.moment(rng, 400)
        closed_on = None
        expected_close = fake.day(rng, 30, 180)
        if stage in (Deal.Stage.WON, Deal.Stage.LOST):
            closed_on = fake.day(rng, (timezone.now() - created_at).days)
            expected_close = closed_on + timedelta(days=rng.randint(0, 20))
        deals.append(
            Deal(
                name=f"{company.name.split()[0]} {rng.choice(DEAL_KINDS).lower()}",
                company=company,
                contact=rng.choice(contacts_by_company.get(company.pk, [None])),
                owner=company.account_manager or rng.choice(managers),
                stage=stage,
                value=fake.money(rng, 1_500, 240_000),
                currency=rng.choices(["EUR", "USD", "GBP"], weights=[6, 3, 1])[0],
                probability={"lead": 10, "qualified": 25, "proposal": 50, "negotiation": 75, "won": 100, "lost": 0}[
                    stage
                ],
                expected_close=expected_close,
                closed_on=closed_on,
                lost_reason=rng.choice(["Budget", "Went with a competitor", "No decision", "Timing"])
                if stage == Deal.Stage.LOST
                else "",
                created_at=created_at,
            )
        )
    Deal.objects.bulk_create(deals)
    deals = list(Deal.objects.all())

    activities = []
    for _ in range(fake.scaled(900, scale)):
        deal = rng.choice(deals)
        kind = rng.choice(list(Activity.Kind))
        activities.append(
            Activity(
                company_id=deal.company_id,
                deal=deal if rng.random() < 0.8 else None,
                contact=deal.contact,
                kind=kind,
                subject=rng.choice(SUBJECTS[kind]),
                body=fake.paragraphs(rng, 1) if rng.random() < 0.5 else "",
                occurred_at=fake.moment(rng, 300),
                duration=timedelta(minutes=rng.choice([15, 30, 45, 60, 90])) if kind in ("call", "meeting") else None,
                logged_by=deal.owner,
            )
        )
    Activity.objects.bulk_create(activities)

    # Follow-ups on a share of the companies, the contacts and the open deals, owned by whoever looks after them.
    targets = (
        [(company, company.account_manager_id, 0.3) for company in companies]
        + [(contact, contact.company.account_manager_id, 0.1) for contact in Contact.objects.select_related("company")]
        + [(deal, deal.owner_id, 0.4) for deal in deals if deal.stage in Deal.OPEN_STAGES]
    )
    now = timezone.now()
    follow_ups = []
    for target, owner_id, share in targets:
        if rng.random() >= share:
            continue
        due_at = timezone.make_aware(
            datetime.combine(fake.day(rng, 14, 30), time(rng.choice([9, 10, 11, 14, 15, 16]), rng.choice([0, 30])))
        )
        follow_ups.append(
            FollowUp(
                regarding=target,
                title=rng.choice(FOLLOW_UPS),
                due_at=due_at,
                owner_id=owner_id,
                done=due_at < now and rng.random() < 0.7,
            )
        )
    FollowUp.objects.bulk_create(follow_ups)
    return (
        f"{len(companies)} companies, {len(contacts)} contacts, {len(deals)} deals, {len(activities)} activities, "
        f"{len(follow_ups)} follow-ups"
    )
