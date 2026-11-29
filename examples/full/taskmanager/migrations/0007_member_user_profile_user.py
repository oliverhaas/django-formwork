import django.core.validators
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    """Accounts: a member can have a user, and each user has a profile instead of the one local row."""

    dependencies = [
        ("taskmanager", "0006_activity_profile_member"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="member",
            name="user",
            field=models.OneToOneField(
                blank=True,
                help_text="The account that signs in as this member.",
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="member",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.DeleteModel(name="Profile"),
        migrations.CreateModel(
            name="Profile",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                (
                    "user",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="profile",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "phone",
                    models.CharField(
                        blank=True,
                        default="",
                        max_length=30,
                        validators=[
                            django.core.validators.RegexValidator(
                                "^\\+\\d{1,4} [\\d ()/-]{3,20}$",
                                "Enter a dial code and number, e.g. '+49 171 1234567'.",
                            ),
                        ],
                    ),
                ),
                (
                    "country",
                    models.CharField(
                        blank=True,
                        choices=[
                            ("us", "🇺🇸 United States"),
                            ("gb", "🇬🇧 United Kingdom"),
                            ("de", "🇩🇪 Germany"),
                            ("fr", "🇫🇷 France"),
                            ("es", "🇪🇸 Spain"),
                            ("it", "🇮🇹 Italy"),
                            ("nl", "🇳🇱 Netherlands"),
                            ("se", "🇸🇪 Sweden"),
                            ("pl", "🇵🇱 Poland"),
                            ("ca", "🇨🇦 Canada"),
                            ("br", "🇧🇷 Brazil"),
                            ("mx", "🇲🇽 Mexico"),
                            ("jp", "🇯🇵 Japan"),
                            ("kr", "🇰🇷 South Korea"),
                            ("cn", "🇨🇳 China"),
                            ("in", "🇮🇳 India"),
                            ("au", "🇦🇺 Australia"),
                            ("za", "🇿🇦 South Africa"),
                            ("ng", "🇳🇬 Nigeria"),
                        ],
                        default="",
                        max_length=2,
                    ),
                ),
                ("avatar", models.ImageField(blank=True, null=True, upload_to="avatars/")),
                ("favourite_food", models.CharField(blank=True, default="", max_length=50)),
                (
                    "satisfaction",
                    models.PositiveSmallIntegerField(
                        blank=True,
                        null=True,
                        validators=[
                            django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(5),
                        ],
                    ),
                ),
            ],
        ),
    ]
