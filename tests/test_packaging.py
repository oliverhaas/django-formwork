import json
import os
import re
import subprocess
import sys
from base64 import b64encode
from hashlib import sha384
from pathlib import Path

import pytest
from bs4 import BeautifulSoup
from django.core.management import call_command

import django_formwork
from django_formwork._cdn import INTEGRITY, LOCAL_COPIES


@pytest.mark.unit
def test_py_typed_marker_exists():
    """py.typed marker file exists for PEP 561 compliance."""
    marker = Path(__file__).parent.parent / "django_formwork" / "py.typed"
    assert marker.exists()


# ---------------------------------------------------------------------------
# Top-level import surface (lazy re-exports via module __getattr__)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_all_public_names_resolve_from_top_level():
    """Every name in __all__ resolves from the package root."""
    import django_formwork

    for name in django_formwork.__all__:
        assert getattr(django_formwork, name) is not None


@pytest.mark.unit
def test_all_matches_lazy_export_map():
    """__all__ and the lazy _EXPORTS map stay in sync."""
    import django_formwork

    assert set(django_formwork.__all__) == {"__version__", *django_formwork._EXPORTS}


@pytest.mark.unit
def test_top_level_names_match_submodule_objects():
    """Lazy re-exports are the same objects as their submodule originals."""
    import django_formwork
    from django_formwork import fields, forms, formsets, models, renderers, views

    assert django_formwork.DateRange is fields.DateRange
    assert django_formwork.DateRangeField is fields.DateRangeField
    assert django_formwork.DateTimeRange is fields.DateTimeRange
    assert django_formwork.DateTimeRangeField is fields.DateTimeRangeField
    assert django_formwork.MultipleFileField is fields.MultipleFileField
    assert django_formwork.FormworkForm is forms.FormworkForm
    assert django_formwork.FormworkModelForm is forms.FormworkModelForm
    assert django_formwork.FormworkModel is models.FormworkModel
    assert django_formwork.FormworkRenderer is renderers.FormworkRenderer
    assert django_formwork.FormworkBaseModelFormSet is formsets.FormworkBaseModelFormSet
    assert django_formwork.formwork_modelformset_factory is formsets.formwork_modelformset_factory
    assert django_formwork.FormworkSearchView is views.FormworkSearchView
    assert django_formwork.FormworkValidateView is views.FormworkValidateView


@pytest.mark.unit
def test_async_mixins_resolve_from_top_level():
    from django_formwork import AsyncFormMixin, AsyncModelFormMixin, async_forms

    assert AsyncFormMixin is async_forms.AsyncFormMixin
    assert AsyncModelFormMixin is async_forms.AsyncModelFormMixin


@pytest.mark.unit
def test_unknown_attribute_raises_attribute_error():
    import django_formwork

    with pytest.raises(AttributeError, match="does_not_exist"):
        django_formwork.does_not_exist  # noqa: B018


@pytest.mark.unit
def test_dir_lists_lazy_exports():
    """dir() advertises the lazy names even before first access."""
    import django_formwork

    listing = dir(django_formwork)
    assert "FormworkModel" in listing
    assert "FormworkForm" in listing
    assert "formwork_inlineformset_factory" in listing


@pytest.mark.unit
def test_form_renderer_setting_path_resolves():
    """FORM_RENDERER = "django_formwork.FormworkRenderer" works via import_string."""
    from django.utils.module_loading import import_string

    from django_formwork.renderers import FormworkRenderer

    assert import_string("django_formwork.FormworkRenderer") is FormworkRenderer


@pytest.mark.unit
def test_import_without_django_setup():
    """`import django_formwork` succeeds in a subprocess with no
    DJANGO_SETTINGS_MODULE (lazy exports keep FormworkModel out of import time).
    """
    env = {k: v for k, v in os.environ.items() if k != "DJANGO_SETTINGS_MODULE"}
    result = subprocess.run(
        [sys.executable, "-c", "import django_formwork; print(django_formwork.__version__)"],
        capture_output=True,
        text=True,
        env=env,
        cwd=Path(__file__).parent.parent,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip()


@pytest.mark.unit
@pytest.mark.parametrize("cdn_url", list(LOCAL_COPIES))
def test_formworks_copy_of_each_script_is_the_npm_build_the_tests_run(cdn_url):
    """The copy behind FORMWORK_LOCAL_SCRIPTS is the file the CDN serves, which is the one npm installs."""
    repo = Path(__file__).parent.parent
    package, version, dist_path = re.fullmatch(r"https://[^/]+/(?:npm/)?(@?[^@]+)@([^/]+)/dist/(.+)", cdn_url).groups()
    installed = repo / "node_modules" / package
    if not installed.exists():
        pytest.skip("Run npm ci to compare the copies with the npm builds")

    assert json.loads((installed / "package.json").read_text())["version"] == version
    copy = repo / "django_formwork" / "static" / LOCAL_COPIES[cdn_url]
    assert copy.read_bytes() == (installed / "dist" / dist_path).read_bytes()


@pytest.mark.unit
@pytest.mark.parametrize(("cdn_url", "integrity"), list(INTEGRITY.items()))
def test_the_integrity_hash_of_each_script_matches_formworks_copy(cdn_url, integrity):
    copy = Path(django_formwork.__file__).parent / "static" / LOCAL_COPIES[cdn_url]

    assert integrity == f"sha384-{b64encode(sha384(copy.read_bytes()).digest()).decode()}"


@pytest.mark.unit
@pytest.mark.parametrize(
    "path", ["docs/getting-started/installation.md", "examples/full/jinja2/formwork/base_site.html"]
)
def test_the_script_tags_to_copy_name_the_hashes_that_formwork_checks(path):
    text = (Path(__file__).parent.parent / path).read_text()
    tags = BeautifulSoup("".join(re.findall(r"<script [^>]*https://[^>]*></script>", text)), "html.parser")

    assert {script["src"]: script.get("integrity") for script in tags.find_all("script")}.items() <= INTEGRITY.items()


@pytest.mark.integration
def test_collectstatic_with_hashed_names_takes_every_static_file(settings, tmp_path):
    package = Path(django_formwork.__file__).parent
    settings.STATICFILES_FINDERS = ["django.contrib.staticfiles.finders.FileSystemFinder"]
    settings.STATICFILES_DIRS = [package / "static", package / "admin" / "static"]
    settings.STATIC_ROOT = tmp_path
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.ManifestStaticFilesStorage"},
    }

    call_command(
        "collectstatic", interactive=False, verbosity=0, ignore_patterns=["formwork-dist.css", "icons", "iconx"]
    )

    paths = json.loads((tmp_path / "staticfiles.json").read_text())["paths"]
    assert {"formwork/formwork.js", "formwork_admin/fonts/ibm-plex-sans.css"} <= paths.keys()
