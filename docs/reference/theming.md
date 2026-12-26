# Themes and Layout

Formwork's templates and styles take their colors, lines, corners and shadows
from the DaisyUI theme, so a theme restyles every widget and page:

| Theme value | What follows it |
|---|---|
| `--color-*` | Every color. Templates use DaisyUI's semantic colors, such as `primary`, `base-100` and `error`, and no fixed colors. |
| `--border` | The width of every line: fields, cards, tables and the lines between rows and sections. |
| `--radius-box`, `--radius-field`, `--radius-selector` | The corners of cards and popovers, of fields, buttons and small swatches, and of checkboxes and badges. |
| `--depth` | Every shadow, and the light on top of cards and buttons. A theme with depth 0, such as `corporate`, is flat. |
| `--size-field`, `--size-selector` | The height of fields and buttons. See [Density](#density). |

`formwork.css` sets Tailwind's bare `border`, `divide-x`, `divide-y` and `ring`
classes to the theme's `--border` width, and fades the `shadow-*`,
`inset-shadow-*` and `drop-shadow-*` classes with `--depth`. Your own templates
then follow the theme too. A class with its own width or shadow color, such as
`border-2` or `shadow-black/5`, keeps it.

## Pick a theme

`formwork.css` loads every DaisyUI theme. A page without `data-theme` shows the
`light` theme, or `dark` when the browser prefers a dark color scheme. Set
`data-theme` on `<html>` to use another theme:

```html
<html lang="en" data-theme="corporate">
```

The [DaisyUI theme list](https://daisyui.com/docs/themes/) shows each theme.

## Let the user switch

An input with DaisyUI's `theme-controller` class switches the page to the
theme in its `value` while it is checked. A row of buttons needs no script:

```html
<div class="join">
  <input type="radio" name="theme" value="light" class="join-item btn btn-sm theme-controller" aria-label="Light">
  <input type="radio" name="theme" value="dark" class="join-item btn btn-sm theme-controller" aria-label="Dark">
</div>
```

The choice lasts until the next page load. To keep it, store it in a cookie and
render `data-theme` and the checked button from the cookie. Until the user picks
a theme, the page follows the browser's color scheme:

```html
<html lang="en"{% if request.COOKIES.theme %} data-theme="{{ request.COOKIES.theme }}"{% endif %}>
...
<div class="join" x-data @change="document.cookie = `theme=${$event.target.value}; path=/; max-age=31536000; samesite=lax`">
  <input type="radio" name="theme" value="light" class="join-item btn btn-sm theme-controller" aria-label="Light"{% if request.COOKIES.theme == "light" %} checked{% endif %}>
  <input type="radio" name="theme" value="dark" class="join-item btn btn-sm theme-controller" aria-label="Dark"{% if request.COOKIES.theme == "dark" %} checked{% endif %}>
</div>
```

The [page layout](layout.md#theme-and-user-menus) and the
[admin](admin.md#the-site) have a theme menu that the browser remembers. Its
Light and Dark show a pair of themes: `FORMWORK_THEMES` for the layout, the
site's `themes` for the admin.

## Your own theme

DaisyUI's `daisyui/theme` plugin adds a theme or changes one. Write it after the
import of `formwork.css`. A theme with the name of a built-in theme changes only
the values it lists:

```css
@import "path/to/site-packages/django_formwork/tailwind/formwork.css";

@plugin "daisyui/theme" {
  name: "light";
  default: true;
  --color-primary: oklch(52% 0.2 300);
  --color-primary-content: oklch(98% 0.01 300);
}
```

A theme with a new name works in `data-theme` and in a theme controller. Each
value it leaves out comes from the page's default theme, so list every color.
DaisyUI's
[theme generator](https://daisyui.com/theme-generator/) writes the full block.

`--formwork-focus-color` colors the border of a focused or open field and its
floating label. It is `var(--color-primary)` unless a theme or a page sets it:

```css
:root {
  --formwork-focus-color: var(--color-secondary);
}
```

The colors of a changed field have
[variables of their own](forms.md#changed-field-highlight).

## Density

DaisyUI sizes its fields from the theme's `--size-field`, `0.25rem` in the
built-in themes. A field of size `md` is 10 times as high, 40px. Every formwork
widget follows it, so one value makes all forms denser:

```css
@plugin "daisyui/theme" {
  name: "light";
  default: true;
  --size-field: 0.1875rem;
}
```

The variable also works on a part of the page, such as a filter bar:

```css
.filters {
  --size-field: 0.1875rem;
}
```

For one field, use a size class such as `input-sm`. See
[Sizes](widgets.md#sizes).

## Lay out a form

`{{ form }}` writes no element around the fields, and a field group has no outer
margin. The element around the fields lays them out with Tailwind's grid
classes.

One column:

```html
<div class="grid gap-2">{{ form }}</div>
```

Two columns, with a wide field across both. `items-start` keeps each field
group at its own height, so a field does not stretch to the height of its
neighbor's help text:

```html
<div class="grid items-start gap-x-6 gap-y-2 sm:grid-cols-2">
  {{ form.full_name.as_field_group }}
  {{ form.email.as_field_group }}
  <div class="sm:col-span-2">{{ form.bio.as_field_group }}</div>
  {{ form.team.as_field_group }}
  {{ form.start.as_field_group }}
</div>
```

`{{ form }}` in the same grid puts its fields in the columns in order. The
alert with the form's own errors spans every column.

A row of filters, with the controls and the button lined up at the bottom when
a label wraps. `mb-1` on the button matches the padding below a field group:

```html
<form method="get" class="grid items-end gap-x-3 gap-y-2 sm:grid-cols-4">
  {{ filter_form }}
  <button class="btn mb-1">Filter</button>
</form>
```

For a table of fields, see `as_table()` and `as_control()` under
[Layouts](forms.md#layouts).

## Icons on buttons and alerts

formwork's CSS has a few classes of its own for DaisyUI's `btn` and `alert`:

| Class | Effect |
|---|---|
| `btn-icon`, `btn-icon-end` | An icon before or after the button's label, in the button's size |
| `alert-icon` | An icon at the start of an alert, Lucide's info unless you name another |
| `alert-col` | Icon, text and buttons of an alert below each other, with a large icon |
| `btn-loading-dots`, `-ring`, `-ball`, `-bars`, `-infinity` | Another of DaisyUI's loading animations while the button's request runs |
| `btn-loading-none` | No animation, for a button whose request leaves the page as it is, such as a download |

```html
<button class="btn btn-primary btn-icon icon-upload">Upload</button>
<div class="alert alert-warning alert-icon icon-triangle-exclamation-point">Your trial ends tomorrow.</div>
```

These classes work with `icon-upload`, `icon-pencil`, `icon-chevron-right`, `icon-search`, `icon-info`,
`icon-circle-exclamation-point`, `icon-circle-check`, `icon-circle-x` and
`icon-triangle-exclamation-point`. For any other icon, put `<i class="icon icon-plus"></i>` in the
button.
