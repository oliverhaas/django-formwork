"""Companies, their contacts, the deals in the pipeline and the activity log."""

from __future__ import annotations

from django.contrib.contenttypes.fields import GenericForeignKey, GenericRelation
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator
from django.db import models
from django.utils import timezone
from taskmanager.models import Member, Profile

Country = Profile.Country


class Currency(models.TextChoices):
    EUR = "EUR", "Euro"
    USD = "USD", "US dollar"
    GBP = "GBP", "Pound sterling"


class Company(models.Model):
    class Industry(models.TextChoices):
        SOFTWARE = "software", "Software"
        NONPROFIT = "nonprofit", "Nonprofit"
        MANUFACTURING = "manufacturing", "Manufacturing"
        FINANCE = "finance", "Finance"
        HEALTHCARE = "healthcare", "Healthcare"
        EDUCATION = "education", "Education"
        ENERGY = "energy", "Energy"
        MEDIA = "media", "Media"

    class Size(models.TextChoices):
        XS = "xs", "1-10"
        S = "s", "11-50"
        M = "m", "51-250"
        L = "l", "251-1000"
        XL = "xl", "1000+"

    class Tier(models.TextChoices):
        STANDARD = "standard", "Standard"
        GROWTH = "growth", "Growth"
        KEY = "key", "Key account"
        STRATEGIC = "strategic", "Strategic"

    TIER_COLORS = {Tier.STANDARD: "neutral", Tier.GROWTH: "info", Tier.KEY: "primary", Tier.STRATEGIC: "accent"}

    class Source(models.TextChoices):
        REFERRAL = "referral", "Referral"
        EVENT = "event", "Event"
        WEBSITE = "website", "Website"
        OUTBOUND = "outbound", "Outbound"
        PARTNER = "partner", "Partner"

    class TimeZone(models.TextChoices):
        LOS_ANGELES = "America/Los_Angeles", "Los Angeles (UTC-8)"
        DENVER = "America/Denver", "Denver (UTC-7)"
        CHICAGO = "America/Chicago", "Chicago (UTC-6)"
        NEW_YORK = "America/New_York", "New York (UTC-5)"
        LONDON = "Europe/London", "London (UTC+0)"
        BERLIN = "Europe/Berlin", "Berlin (UTC+1)"
        TOKYO = "Asia/Tokyo", "Tokyo (UTC+9)"
        SYDNEY = "Australia/Sydney", "Sydney (UTC+10)"

    class PaymentTerms(models.TextChoices):
        PREPAID = "prepaid", "Prepaid"
        NET_14 = "net14", "Net 14"
        NET_30 = "net30", "Net 30"
        NET_60 = "net60", "Net 60"

    name = models.CharField(max_length=120, unique=True)
    legal_name = models.CharField(max_length=160, blank=True, help_text="As on the commercial register.")
    website = models.URLField(blank=True)
    industry = models.CharField(max_length=20, choices=Industry.choices)
    size = models.CharField(max_length=4, choices=Size.choices)
    founded = models.PositiveSmallIntegerField(null=True, blank=True, help_text="The year.")
    parent = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="subsidiaries",
        verbose_name="parent company",
    )
    tier = models.CharField(max_length=10, choices=Tier.choices, default=Tier.STANDARD)
    source = models.CharField("lead source", max_length=10, choices=Source.choices, blank=True)

    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, blank=True)
    street = models.CharField(max_length=120, blank=True)
    postal_code = models.CharField(max_length=12, blank=True)
    city = models.CharField(max_length=80, blank=True)
    country = models.CharField(max_length=2, choices=Country.choices)
    time_zone = models.CharField(max_length=40, choices=TimeZone.choices, blank=True)

    registration_number = models.CharField(max_length=40, blank=True)
    vat_id = models.CharField("VAT ID", max_length=20, blank=True)
    billing_email = models.EmailField(blank=True, help_text="Invoices go here. Leave empty to use the main email.")
    currency = models.CharField(max_length=3, choices=Currency.choices, default=Currency.EUR)
    payment_terms = models.CharField(max_length=10, choices=PaymentTerms.choices, default=PaymentTerms.NET_30)
    credit_limit = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    annual_revenue = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)

    account_manager = models.ForeignKey(
        Member, null=True, blank=True, on_delete=models.SET_NULL, related_name="accounts"
    )
    customer_since = models.DateField(null=True, blank=True)
    renewal_date = models.DateField(null=True, blank=True)
    do_not_contact = models.BooleanField(default=False, help_text="No calls, emails or event invitations.")
    created_at = models.DateTimeField(default=timezone.now)
    notes = models.TextField(blank=True)
    follow_ups = GenericRelation("FollowUp")

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "companies"

    def __str__(self):
        return self.name

    def clean(self):
        if self.parent_id is not None and self.parent_id == self.pk:
            raise ValidationError({"parent": "A company can't be its own parent."})


class Contact(models.Model):
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="contacts")
    first_name = models.CharField(max_length=60)
    last_name = models.CharField(max_length=60)
    email = models.EmailField(unique=True)
    phone = models.CharField(max_length=30, blank=True)
    job_title = models.CharField(max_length=80, blank=True)
    is_primary = models.BooleanField("primary contact", default=False)
    newsletter = models.BooleanField(default=False)
    last_contacted = models.DateTimeField(null=True, blank=True)
    follow_ups = GenericRelation("FollowUp")

    class Meta:
        ordering = ["last_name", "first_name"]

    def __str__(self):
        return f"{self.first_name} {self.last_name}"


class Deal(models.Model):
    class Stage(models.TextChoices):
        LEAD = "lead", "Lead"
        QUALIFIED = "qualified", "Qualified"
        PROPOSAL = "proposal", "Proposal"
        NEGOTIATION = "negotiation", "Negotiation"
        WON = "won", "Won"
        LOST = "lost", "Lost"

    STAGE_COLORS = {
        Stage.LEAD: "neutral",
        Stage.QUALIFIED: "info",
        Stage.PROPOSAL: "primary",
        Stage.NEGOTIATION: "accent",
        Stage.WON: "success",
        Stage.LOST: "error",
    }
    OPEN_STAGES = [Stage.LEAD, Stage.QUALIFIED, Stage.PROPOSAL, Stage.NEGOTIATION]

    name = models.CharField(max_length=160)
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="deals")
    contact = models.ForeignKey(Contact, null=True, blank=True, on_delete=models.SET_NULL, related_name="deals")
    owner = models.ForeignKey(Member, null=True, blank=True, on_delete=models.SET_NULL, related_name="deals")
    stage = models.CharField(max_length=20, choices=Stage.choices, default=Stage.LEAD)
    value = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, choices=Currency.choices, default=Currency.EUR)
    probability = models.PositiveSmallIntegerField(
        default=10, validators=[MaxValueValidator(100)], help_text="In percent."
    )
    expected_close = models.DateField(null=True, blank=True)
    closed_on = models.DateField(null=True, blank=True)
    lost_reason = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    follow_ups = GenericRelation("FollowUp")

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.name


class Activity(models.Model):
    class Kind(models.TextChoices):
        CALL = "call", "Call"
        EMAIL = "email", "Email"
        MEETING = "meeting", "Meeting"
        NOTE = "note", "Note"

    KIND_COLORS = {Kind.CALL: "info", Kind.EMAIL: "neutral", Kind.MEETING: "accent", Kind.NOTE: "secondary"}

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="activities")
    deal = models.ForeignKey(Deal, null=True, blank=True, on_delete=models.SET_NULL, related_name="activities")
    contact = models.ForeignKey(Contact, null=True, blank=True, on_delete=models.SET_NULL, related_name="activities")
    kind = models.CharField(max_length=10, choices=Kind.choices)
    subject = models.CharField(max_length=200)
    body = models.TextField(blank=True)
    occurred_at = models.DateTimeField(default=timezone.now)
    duration = models.DurationField(null=True, blank=True, help_text="For calls and meetings, as HH:MM:SS.")
    logged_by = models.ForeignKey(Member, null=True, blank=True, on_delete=models.SET_NULL, related_name="activities")

    class Meta:
        ordering = ["-occurred_at"]
        verbose_name_plural = "activities"

    def __str__(self):
        return self.subject


class FollowUp(models.Model):
    """A to-do on a company, a contact or a deal, which it points at through a generic foreign key."""

    content_type = models.ForeignKey(
        ContentType,
        on_delete=models.CASCADE,
        limit_choices_to={"app_label": "crm", "model__in": ["company", "contact", "deal"]},
    )
    object_id = models.PositiveBigIntegerField()
    regarding = GenericForeignKey("content_type", "object_id")
    title = models.CharField(max_length=160)
    due_at = models.DateTimeField("due")
    owner = models.ForeignKey(Member, null=True, blank=True, on_delete=models.SET_NULL, related_name="follow_ups")
    done = models.BooleanField(default=False)

    class Meta:
        ordering = ["due_at"]
        indexes = [models.Index(fields=["content_type", "object_id"])]
        verbose_name = "follow-up"
        verbose_name_plural = "follow-ups"

    def __str__(self):
        return self.title
