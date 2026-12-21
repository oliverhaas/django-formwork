import re
from pathlib import Path

from django.contrib.staticfiles.finders import find

import django_formwork

FORMWORK_CSS = Path(django_formwork.__file__).parent / "tailwind" / "formwork.css"


class TestStaticFiles:
    def test_css_file_not_empty(self):
        assert FORMWORK_CSS.stat().st_size > 0

    def test_css_icons_are_inline_so_the_built_css_works_from_any_static_path(self):
        assert set(re.findall(r"url\((.{6})", FORMWORK_CSS.read_text())) == {'"data:'}

    def test_css_has_errorlist_reset(self):
        content = FORMWORK_CSS.read_text()
        assert ".errorlist" in content

    def test_js_file_findable(self):
        result = find("formwork/formwork.js")
        assert result is not None

    def test_js_file_not_empty(self):
        result = find("formwork/formwork.js")
        assert result is not None
        path = Path(result)
        assert path.stat().st_size > 0

    def test_core_registers_htmx_morph_extension(self):
        result = find("formwork/formwork-core.js")
        assert result is not None
        content = Path(result).read_text()
        assert "htmx.registerExtension" in content
        assert "htmx_before_morph_node" in content

    def test_core_blocks_x_data(self):
        result = find("formwork/formwork-core.js")
        assert result is not None
        content = Path(result).read_text()
        assert "x-data" in content

    def test_core_preserves_details_open(self):
        result = find("formwork/formwork-core.js")
        assert result is not None
        content = Path(result).read_text()
        # `open` is added to htmx.config.morphIgnore so the user-toggled
        # state of <details> dropdowns is preserved across morph swaps.
        assert '"open"' in content

    def test_css_has_btn_icon(self):
        content = FORMWORK_CSS.read_text()
        assert ".btn-icon::before" in content

    def test_css_has_btn_icon_end(self):
        content = FORMWORK_CSS.read_text()
        assert ".btn-icon-end::after" in content

    def test_css_has_btn_loading_variants(self):
        content = FORMWORK_CSS.read_text()
        for variant in ("dots", "ring", "ball", "bars", "infinity"):
            assert f".btn-loading-{variant}" in content, f"Missing btn-loading-{variant}"

    def test_css_has_alert_icon(self):
        content = FORMWORK_CSS.read_text()
        assert ".alert-icon::before" in content

    def test_css_has_alert_col(self):
        content = FORMWORK_CSS.read_text()
        assert ".alert.alert-col" in content

    def test_css_has_form_control_soft_variant(self):
        content = FORMWORK_CSS.read_text()
        # `-soft` fill variant for form controls (DaisyUI ships none for
        # select/input/textarea), keyed off --input-color so it composes
        # with the color modifiers and the aria-invalid error state.
        for base in ("select-soft", "input-soft", "textarea-soft"):
            assert base in content, f"Missing {base}"
        assert "--select-soft-bg" in content

    def test_css_safelists_form_control_colors(self):
        content = FORMWORK_CSS.read_text()
        # DaisyUI color modifiers are injected via widget attrs at render
        # time, so Tailwind's static scan never sees the token. formwork.css
        # safelists them with `@source inline(...)` so `select-accent`,
        # `input-error`, etc. compile for every consumer out of the box.
        assert "@source inline(" in content
        assert "{select,input,textarea}-{primary,secondary,accent" in content
