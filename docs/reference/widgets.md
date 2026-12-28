# Widget Reference

All widgets are in `django_formwork.widgets`. Their names follow Django's and
shadow `django.forms` on purpose, so import the module:

```python
from django import forms

from django_formwork import widgets

country = forms.ChoiceField(choices=[("de", "Germany"), ("fr", "France")], widget=widgets.Select)
```

`TextInput`, `Textarea`, `PasswordInput`, `DateInput`, `CheckboxInput`,
`CheckboxSelectMultiple`, `Select`, `SelectMultiple` and `ClearableFileInput` are drop-ins for the
Django widgets of the same name: validation is unchanged. Formwork never
overrides a built-in widget template, so Django's own widgets keep their
markup and get their DaisyUI look from `formwork.css`.

DaisyUI component-layer classes (`alert`, `btn`, `loading`, `dropdown-content`) appear directly in
widget templates. Only the utility-layer DaisyUI classes (`.input`, `.select`)
are applied via `@apply` in `formwork.css`, because they live in
`@layer utilities` and would otherwise beat user component-layer overrides.

---

## Color variants

Every form-control widget accepts DaisyUI color modifiers through its `class`
attr. This works the same on the widgets that are not real `<select>` elements
(`Select` and `SelectMultiple` render a `<details>`/`<summary>`, `ComboBox`
renders a text `<input>`). The modifiers are safelisted in `formwork.css`, so
they compile even though the class is injected at render time and never appears
in a template that Tailwind scans.

The color class is keyed to the underlying DaisyUI base, not the widget name:

| Base | Widgets | Example class |
|---|---|---|
| `select-*` | `Select`, `SelectMultiple`, native `<select>` | `select-accent`, `select-soft` |
| `input-*` | `ComboBox`, `TextInput`, `DataList`, native text inputs | `input-accent`, `input-soft` |
| `textarea-*` | `Textarea`, `ValidatedTextarea`, native `<textarea>` | `textarea-accent`, `textarea-soft` |

`ComboBox` is an `.input`, so it takes `input-accent` / `input-soft`, not the
`select-` prefix, even though it behaves like a select.

### Border color (DaisyUI built-in)

The eight DaisyUI colors tint the control's border:

```python
city = forms.ChoiceField(
    widget=widgets.Select(attrs={"class": "select-accent"}),
    choices=CITIES,
)
```

### Soft fill (`-soft`)

`formwork.css` adds a `-soft` variant (DaisyUI ships none for form controls)
that colors the whole control: a light tinted background with colored text,
mirroring DaisyUI's `btn-soft` / `alert-soft` look. It composes with the color
modifiers:

```python
widgets.Select(attrs={"class": "select-soft select-accent"})
widgets.ComboBox(attrs={"class": "input-soft input-accent"})
```

`-soft` also follows the validation state: an `aria-invalid` control (or an
explicit `select-error`) renders a red-tinted fill, because both the error state
and `-soft` flow through the same `--input-color` variable. Used on its own (no
color modifier), `-soft` gives a readable neutral fill.

---

## Sizes

A widget takes the size class of the DaisyUI component it is built from, `xs`
to `xl`. `md` is the default:

```python
name = forms.CharField(widget=widgets.TextInput(attrs={"class": "input-sm"}))
city = forms.ChoiceField(choices=CITIES, widget=widgets.Select(attrs={"class": "select-sm"}))
```

| Size class | Widgets |
|---|---|
| `input-*` | `TextInput` and the other text inputs, `PasswordInput`, `SearchInput`, `DataList`, `ComboBox`, `ComboBoxMultiple`, `InputMask`, `StepperNumberInput`, `SuffixNumberInput`, `DatePicker`, `DateTimePicker`, `TimePicker`, `DateRangePicker`, `ColorPicker` |
| `select-*` | `Select`, `SelectMultiple` |
| `textarea-*` | `Textarea`, `ValidatedTextarea` |
| `otp-*` | `OTPInput` |
| `file-input-*` | `ClearableFileInput` |
| `checkbox-*` | `CheckboxInput`, `CheckboxSelectMultiple` |
| `radio-*` | `RadioSelect` |
| `toggle-*` | `ToggleInput` |
| `range-*` | `Range` |
| `rating-*` | `Rating` |

The parts around the box follow its size: icons, a suffix, the buttons of
`StepperNumberInput` and `ClearableFileInput`, and the panel of a dropdown. The
size classes are safelisted in `formwork.css`. A responsive variant such as
`input-sm md:input-md` compiles when Tailwind scans the Python file that names
it. `StepperNumberInput` with `trailing_buttons=True` gives its buttons the
`btn-*` class of the same size, so for `md:input-md` your sources also need
`md:btn-md`.

`OTPInput` is `otp-md`, and `otp-lg` from the `sm` breakpoint up, unless its
class has an `otp-*` size.

A theme's `--size-field` makes every field denser or roomier. See
[Density](theming.md#density).

---

## Floating labels

**Widgets:** `TextInput`, `Textarea`, `PasswordInput`, `Select`, `SelectMultiple`

Pass `floating=True` to reuse a control's placeholder as a
[DaisyUI floating label](https://daisyui.com/components/floating-label/): the
placeholder text sits inside the control when empty and floats above it on
focus or fill. The widget wraps the control in `<label class="floating-label">`
with a `<span>` that carries the label text, and that wrapper becomes the
accessible name, so CSS hides the redundant field legend. A floating widget
without a `placeholder` raises `ImproperlyConfigured`.

```python
nickname = forms.CharField(
    widget=widgets.TextInput(attrs={"placeholder": "Nickname"}, floating=True),
)
note = forms.CharField(
    widget=widgets.Textarea(attrs={"placeholder": "Note"}, floating=True),
)
role = forms.ChoiceField(
    choices=[("", ""), ("admin", "Admin"), ("user", "User")],
    widget=widgets.Select(attrs={"placeholder": "Role"}, floating=True),
)
```

On a select, the label always floats above the trigger. With `allow_clear`, the empty
trigger shows the label of the clearing row.

---

## ChoiceLabel

`ChoiceLabel` is a choice label whose `str()` is its text. The extras are
presentation only, so validation and `cleaned_data` see a plain label. It is
importable from `django_formwork` and from `django_formwork.widgets`.

| Parameter | Type | Default | Description |
|---|---|---|---|
| `label` | `str` | | The option text |
| `icon` | `str` | `""` | HTML before the text; mark it safe |
| `description` | `str` | `""` | A second line under the text |
| `label_html` | `str` | `""` | HTML that replaces the text in the row and the trigger; mark it safe |
| `color` | `BadgeColor` | `"neutral"` | Badge color in a widget with `badges=True` (`Select`, `SelectMultiple`, `Display`): one of the eight DaisyUI colors |
| `selected_toggle_class` | `str` | `""` | Classes that `Select` puts on its closed trigger while this option is selected |

Use it in `choices`, or return it from `label_from_instance` for a model field:

```python
from django.utils.html import format_html

from django_formwork import ChoiceLabel


priority = forms.ChoiceField(
    choices=[
        ("low", ChoiceLabel("Low", selected_toggle_class="select-success")),
        ("mid", ChoiceLabel("Medium", selected_toggle_class="select-warning")),
        ("high", ChoiceLabel("High", selected_toggle_class="select-error")),
    ],
    widget=widgets.Select,
)


class MemberChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return ChoiceLabel(
            obj.name,
            icon=format_html('<span class="badge badge-ghost badge-sm">{}</span>', obj.initials),
            description=obj.email,
        )
```

`selected_toggle_class` applies on the first render, after a validation error,
and on every pick in the browser, with no round-trip. Formwork passes the
string through unchanged, so any class works.

The class only styles the trigger if it exists in your compiled CSS.
`formwork.css` safelists every `{select,input,textarea}-{color}` and
`badge-{color}` class. A literal class name in a template or a Python file that
Tailwind scans compiles too. A class name that your code builds at render time
(`f"select-{level}"`) needs an `@source inline("...")` line in your Tailwind
entry point.

---

## Dropdowns

### Select

**Parent class:** `forms.Select`

Single-select dropdown: a `<details>`/`<summary>` trigger with a popover panel.
A hidden input posts the value, so the submitted value is a key from the
choices. The panel is at most 288px tall and scrolls. The trigger shows
DaisyUI's caret, the selected option's icon, and "Select…" while nothing is
selected. A disabled field greys the trigger out.

A search box appears past `search_threshold` (10) options and filters the list
in the browser. With a `search_queryset`, the widget searches on the server
instead; see [Server-side search](views.md#server-side-search). Without a search
box, letters open the list and move to the option that starts with them, as in a
native select.

| Parameter | Type | Default | Description |
|---|---|---|---|
| `attrs` | `dict \| None` | `None` | HTML attributes. `data-*` and `hx-*` go on the hidden input, which fires `change`; the others go on the trigger |
| `choices` | iterable | `()` | Choices, as for `forms.Select` |
| `show_search` | `bool \| None` | `None` | `True` or `False` forces the search box; `None` shows it past the threshold or when the list is truncated |
| `show_spinner` | `bool` | `True` | Spinner in the search box during a server search |
| `allow_clear` | `bool` | `False` | Offer the empty choice as a row that clears the value. A field's own `empty_label` labels the row; Django's default blank label gives way to the placeholder, in muted text |
| `floating` | `bool` | `False` | [Floating label](#floating-labels) |
| `search_queryset` | `callable \| None` | `None` | `callable(request, **params)` that returns the rows to search |
| `search_fields` | `Sequence[str] \| None` | `None` | Field paths the query matches |
| `search_decorator` | `callable \| None` | required with `search_queryset` | Access rule for the search; `None` for a public endpoint |
| `search_ranked` | `bool` | `False` | Rank the results on PostgreSQL |
| `search_key`, `search_params` | | `None` | Reuse a registered search with its own params |
| `search_label` | `callable \| None` | `None` | `callable(obj, **params)` that labels a row of the search in place of the field's `label_from_instance`, for a search that several fields reuse |
| `badges` | `bool` | `False` | Show each option as a badge in the `color` of its [`ChoiceLabel`](#choicelabel), in the list and in the closed trigger. A plain label gets a neutral badge. The empty choice and a label with `label_html` stay as they are |
| `counts` | `Mapping \| None` | `None` | A number in a badge at the end of each option, keyed by the option value, as faceted filters show; a value missing from the mapping shows 0, dimmed. A list that the server pages shows no counts |

```python
city = forms.ChoiceField(choices=CITIES, widget=widgets.Select)

assignee = MemberChoiceField(
    queryset=Member.objects.all(),
    required=False,
    empty_label="Unassigned",
    widget=widgets.Select(
        search_queryset=lambda request: Member.objects.all(),
        search_fields=["name", "email"],
        search_decorator=login_required,
        allow_clear=True,
    ),
)
```

`label_from_instance` of a `ModelChoiceField` can read a relation of the row, as in
`f"{city.name} in {city.region}"`. `Select` and `SelectMultiple` load the rows with
Django's `FETCH_PEERS` in place of the default `FETCH_ONE`, so the first label that
reads the relation loads it for all rows with one query. A queryset that sets another
fetch mode, such as `FETCH_RAISE`, keeps it.

Option groups render as headings. For a domain choice set, such as a country
select with flag icons, subclass `Select` in your project and set the choices;
formwork ships no domain widgets.

### SelectMultiple

**Parent class:** `forms.SelectMultiple`

Multi-select dropdown with a checkbox per option. It takes every parameter of
`Select`, plus `open_icon`. The closed trigger lists the selected labels with
their icons. Past `summary_threshold` (3) selections it shows a count ("4
selected") instead. With a server search, hidden inputs post the selected
values, because the list holds only one page.

| Parameter | Type | Default | Description |
|---|---|---|---|
| `open_icon` | `str \| None` | `None` | A Lucide icon name that replaces DaisyUI's caret on the trigger |

```python
languages = forms.MultipleChoiceField(
    choices=[("py", "Python"), ("js", "JavaScript")],
    widget=widgets.SelectMultiple,
)

tags = forms.ModelMultipleChoiceField(
    queryset=Tag.objects.all(),
    required=False,
    widget=widgets.SelectMultiple(
        search_queryset=lambda request: Tag.objects.all(),
        search_fields=["name"],
        search_decorator=login_required,
    ),
)
```

### ComboBox

**Parent class:** `forms.TextInput`

Text input with a suggestion dropdown. The submitted value is whatever the user
typed; the suggestions are hints.

| Parameter | Type | Default | Description |
|---|---|---|---|
| `attrs` | `dict \| None` | `None` | HTML attributes for the `<input>` |
| `suggestions` | sequence | `None` | Strings or `ChoiceLabel`s, flat or grouped as `[(group, [...])]` |
| `show_spinner` | `bool` | `True` | Spinner during a server search |
| `search_queryset`, `search_fields`, `search_decorator`, `search_ranked`, `search_key`, `search_params` | | | As on `Select`; the search fills the list on first focus and on typing |
| `label_from_instance` | `callable \| None` | `None` | Turns a searched row into the suggestion label when the field has no `label_from_instance` of its own, as on a `CharField`; `str()` otherwise |

```python
food = forms.CharField(
    widget=widgets.ComboBox(
        suggestions=[
            ChoiceLabel("Pizza", icon=PIZZA_ICON),
            "Pasta",
            ("Asian", ["Sushi", "Ramen", "Curry"]),
        ],
    ),
)
```

A picked suggestion's icon shows beside the text in the closed input.

Enter picks the suggestion that the arrow keys highlight, or the one that the typed
text spells out in any letter case. Other text stays as typed.

### ComboBoxMultiple

**Parent class:** `ComboBox`

`ComboBox` for a list of free-text values. Each value shows as a chip in the
box, and the field posts the values comma-separated, as `"pizza, sushi"`.

```python
tags = forms.CharField(widget=widgets.ComboBoxMultiple(suggestions=["pizza", "pasta", "sushi"]))
```

A picked suggestion adds its value, or removes it when the box holds it
already. Enter, a comma, a paste and leaving the widget add the typed text. The
box adds no value twice, in any letter case.

The comma separates the values, so a value cannot contain one. Write the suggestions
without a comma: "Washington DC" instead of "Washington, DC". For values with commas, use a
`SelectMultiple`, which posts each value on its own.

The box keeps the height of one input. Chips that do not fit on its line hide
behind a `+N` badge. With the focus, the box lies over the fields below it and
shows every chip, and the fields keep their place. An error message moves down
with the bottom of the box. Each chip has a remove
button. Backspace in the empty input takes the last value back for editing,
and the left arrow moves into the chips, where Backspace or Delete removes one.

The chips take the size of the box: `input-sm` gives `badge-sm` chips.

---

## Text

### TextInput

**Parent class:** `forms.TextInput`

| Parameter | Type | Default | Description |
|---|---|---|---|
| `attrs` | `dict \| None` | `None` | HTML attributes |
| `floating` | `bool` | `False` | [Floating label](#floating-labels) |
| `input_type` | `str` | `"text"` | The text-like type: `email`, `tel`, `url`, and so on |

`TextInput` mixes in [`PatternHintMixin`](#patternhintmixin).

### Textarea

**Parent class:** `forms.Textarea`. Takes `attrs` and `floating`.

### PasswordInput

**Parent class:** `forms.PasswordInput`

Password input with a button that shows the typed text.

| Parameter | Type | Default | Description |
|---|---|---|---|
| `attrs` | `dict \| None` | `None` | HTML attributes |
| `render_value` | `bool` | `False` | As on `forms.PasswordInput` |
| `floating` | `bool` | `False` | [Floating label](#floating-labels) |
| `reveal` | `bool` | `True` | `False` drops the show button |

### SearchInput

**Parent class:** `forms.TextInput`, with `input_type = "search"`

Search field with a leading magnifier, an htmx spinner while a request runs,
and a clear button. The default placeholder is "Search...".

| Parameter | Type | Default | Description |
|---|---|---|---|
| `attrs` | `dict \| None` | `None` | HTML attributes |
| `show_spinner` | `bool` | `True` | Swap the magnifier for a spinner during an htmx request |
| `show_clear` | `bool` | `True` | Show the clear button |
| `filter_items` | `str` | `""` | CSS selector: typing hides the matching rows whose `data-label` misses the query |

```python
q = forms.CharField(
    required=False,
    widget=widgets.SearchInput(filter_items="#task-list [data-label]"),
)
```

### DataList

**Parent class:** `forms.TextInput`

Text input with native `<datalist>` suggestions. The browser draws the list, so
it needs no JavaScript. The submitted value is free text.

```python
browser = forms.CharField(widget=widgets.DataList(suggestions=["Chrome", "Firefox", "Safari"]))
```

### InputMask

**Parent class:** `forms.TextInput`

Text input with a fixed-format mask that Alpine enforces as the user types.
Mask tokens: `#` is a digit, `A` a letter, `*` any character. The placeholder
shows the mask. A stored value that does not fit the mask, such as a foreign phone
number, shows as it is and is posted unchanged. The mask applies once the user has
edited the text into its format.

The mask formats the text and does not validate it. A half-typed value such as `(55` is
posted as it is. To accept only the full format, add a validator to the field:

```python
phone = forms.CharField(
    widget=widgets.InputMask(mask="(###) ###-####"),
    validators=[RegexValidator(r"^\(\d{3}\) \d{3}-\d{4}$", "Enter all ten digits.")],
)
```

### OTPInput

**Parent class:** `forms.TextInput`

One-time code of `length` digits (default 6) in a single input, drawn as one
box per digit. One real input keeps SMS autofill and paste working. It sets
`inputmode="numeric"`, `autocomplete="one-time-code"`, `maxlength` and a
`pattern`. Its script only takes the digits out of a pasted text such as `123 456`.

```python
code = forms.CharField(widget=widgets.OTPInput(length=6))
```

### ValidatedTextarea

**Parent class:** `forms.Textarea`

Textarea with server-side validation and highlighting. With `validate_url`,
htmx posts the text after a 500 ms pause in typing. The server returns
highlighted HTML (with `<mark>` tags around errors) that overlays the textarea,
plus the messages through an out-of-band swap. Without `validate_url`, it
renders a plain textarea.

The live validation needs an `id` on the textarea, because the htmx target
and the error area are built from it. A form field gets the `id` from the
form's `auto_id`. With `auto_id=False`, or when you render the widget yourself
without `attrs={"id": ...}`, the textarea sends no validation request.

```python
content = forms.CharField(
    widget=widgets.ValidatedTextarea(validate_url=reverse_lazy("spell-check")),
)
```

See [`FormworkValidateView`](views.md#formworkvalidateview) for the server
side. The live errors render in the widget's own tooltip, whatever the form's
[`error_display`](forms.md#error_display). A field-level error such as
`required` still renders where `error_display` puts it, so the two can show at
the same time.

---

## Numbers

### StepperNumberInput

**Parent class:** `forms.NumberInput`

Number input between a - and a + button that step it by its `step` attribute.
A typed value is clamped to the `min` and `max` attributes when the user commits it.

| Parameter | Type | Default | Description |
|---|---|---|---|
| `attrs` | `dict \| None` | `None` | HTML attributes, such as `step` and `max` |
| `integer` | `bool` | `False` | Drop the decimals |
| `min` | `float \| None` | `None` | Lower bound for the buttons, without a native `min` attribute. Typed text can go below it |
| `trailing_buttons` | `bool` | `False` | Put both buttons after the input |

```python
seats = forms.IntegerField(widget=widgets.StepperNumberInput(integer=True, min=1))
```

### SuffixNumberInput

**Parent class:** `forms.NumberInput`

Number input with a static unit, currency or percent sign inside the field.

```python
weight = forms.DecimalField(widget=widgets.SuffixNumberInput(suffix="kg"))
price = forms.DecimalField(widget=widgets.SuffixNumberInput(prefix="€"))
```

### Range

**Parent class:** `forms.NumberInput`, with `input_type = "range"`

```python
volume = forms.IntegerField(widget=widgets.Range(attrs={"min": 0, "max": 100, "step": 5}))
```

A slider always stands on a number, also for an empty field or a value outside
its bounds. The slider therefore has no name: a hidden input next to it posts
the stored value until the user moves the slider, so an optional field stays
empty. `data-*` and `hx-*` attrs go on the hidden input, which fires `input` and
`change`. The other attrs go on the slider.

---

## Dates and times

### DateInput

**Parent class:** `forms.DateInput`

Native date input. Django's own widget renders `type="text"` with a locale
format; the native control accepts only ISO, so `format` defaults to
`"%Y-%m-%d"`.

### DateRangePicker and DateRangeField

`DateRangePicker` shows a start and an end date as two text inputs in one
box. A click or the focus opens a calendar with two months side by side, one
on a phone. The first click on a day sets the start, the second the end, and
the days in between fill in while the pointer moves. A click before the start
begins the range again there. A click into the end input opens the calendar
to change the end alone. The footer counts the days and has a Clear button.

The inputs also take typed dates. A date an input can read moves the
calendar to its month and marks it, and Tab goes on from the start to the
end. An input reads the format it shows, the formats in `DATE_INPUT_FORMATS`
and ISO. Month names can be full or short, in any case, with or without the
dot, so `nov 8 2026` reads as November 8, 2026. When the focus leaves an
input, a date it read shows in the display format. Text that names no date
posts as typed: the field reports it and the input keeps the text. An end
typed before the start is not swapped, and the field reports the order.

Use it through `DateRangeField`, which cleans to a `DateRange(start, end)`
and uses the picker by default:

```python
from datetime import timedelta

from django_formwork import DateRangeField

period = DateRangeField(
    max_span=timedelta(days=90),
    error_messages={"max_span": "Pick at most 90 days."},
)
```

`required` demands both dates. The field rejects a start after the end
(`start_after_end`) and, with `max_span`, a range longer than that
(`max_span`).

The widget posts each date as ISO in a hidden input (`period_0`,
`period_1`). `format` sets how the inputs show them: a Django format
setting name or a format string, `DATE_FORMAT` by default. Month and
weekday names follow the active language, and the week starts on
`FIRST_DAY_OF_WEEK`. Each input is as wide as the longest date the format
writes, so the end keeps its place whatever the start holds. A short format
fits a narrow column:

```python
period = DateRangeField(widget=widgets.DateRangePicker(format="SHORT_DATE_FORMAT"))
```

`presets=True` adds four buttons under the calendar: Today, Past 7 days,
This month and This year. A preset picks its whole range and closes the
calendar. The days count in the current time zone, as in Django's admin date
filter, and Past 7 days is today and the six days before it. For other
ranges, pass a function that takes today and returns `(label, start, end)`
tuples. `DateRangePicker.default_presets` returns the four above:

```python
from datetime import timedelta

from django.utils.translation import gettext as _


def presets(today):
    past_30_days = (_("Past 30 days"), today - timedelta(days=29), today)
    return [*widgets.DateRangePicker.default_presets(today), past_30_days]


period = DateRangeField(widget=widgets.DateRangePicker(presets=presets))
```

`choices` adds `(value, label)` buttons next to the presets for an option that is not a
range, such as "No date". A choice clears both dates and posts its value as a third
hidden input, `period_2`. While neither input holds a date, the field shows the label of
the choice. A picked date clears the choice. `DateRangeField` reads only the two dates,
so a form that takes a choice needs a `MultiValueField` with a third subfield. The
admin's date filter uses one for No date and Has date.

The field label names the two inputs as a group. `data-*` and `hx-*` attrs
go on the end's hidden input, which fires one `change` when the range
changes. `aria-describedby`, `aria-invalid` and `aria-required` go on both
text inputs, and the other attrs on the start input.

### DateTimeRangePicker and DateTimeRangeField

`DateTimeRangeField` cleans to a `DateTimeRange(start, end)` of two
datetimes and uses `DateTimeRangePicker`. The calendar works as above, with
a start time and an end time under it and a Done button that closes it. The
times start at 00:00 and 23:59. The inputs post `YYYY-MM-DDTHH:MM` in the
current time zone, and an aware value shows in it.

A typed date can carry a time, in the display format or in a format from
`DATETIME_INPUT_FORMATS`: `3/1/2030 14:30` or `Mar. 1, 2030, 2:30 p.m.`. A
date typed without a time takes the time under the calendar. A preset picks
its days from 00:00 to 23:59.

```python
from django_formwork import DateTimeRangeField

stay = DateTimeRangeField(max_span=timedelta(days=14))
```

`format` defaults to `DATETIME_FORMAT`.

### Two native date inputs

`DateRangeField` also takes Django's own `MultiWidget`. With two `DateInput`s
it shows the browser's date controls side by side under one field label. The
label names the pair, so give each input an `aria-label`:

```python
from django import forms
from django.utils.translation import gettext_lazy as _
from django_formwork import DateRangeField, widgets

period = DateRangeField(
    widget=forms.MultiWidget(
        [
            widgets.DateInput(attrs={"aria-label": _("From")}),
            widgets.DateInput(attrs={"aria-label": _("To")}),
        ]
    ),
)
```

The inputs post `period_0` and `period_1`, like `DateRangePicker`.

### DatePicker

**Parent class:** `forms.DateInput`

Text date input with an Alpine calendar dropdown, for a page where the native
`DateInput` does not fit. `format` sets how the input shows the date, both
when the server renders it and after a pick in the calendar, and the
placeholder shows that format. The widget reads the format back, and also
`YYYY-MM-DD`, so the field needs no matching `input_formats`. The input is as
wide as the longest date the format writes or the placeholder, whatever it
holds, so a table column keeps its width while the user types.

```python
due_date = forms.DateField(widget=widgets.DatePicker)
delivery = forms.DateField(widget=widgets.DatePicker(format="%d.%m.%Y"))
```

A click on the month title switches to a month grid, and a click on the
year to a year grid. The arrow keys move a day or a week, Page Up and Page
Down a month, with Shift a year. The calendar follows the active language
and `FIRST_DAY_OF_WEEK`, like the range pickers, and has Today and Clear
buttons.

Month and weekday names (`%B`, `%b`, `%A`, `%a`) are the English ones that
Python's `strftime` writes.

### DateTimePicker

**Parent class:** `forms.Widget`

A day and a time in one text input, with a calendar and a time input under
it. Use it with Django's `DateTimeField`:

```python
starts_at = forms.DateTimeField(widget=widgets.DateTimePicker)
starts_at = forms.DateTimeField(widget=widgets.DateTimePicker(format="d.m.Y H:i"))
```

A picked day keeps the calendar open for the time. Done, Enter and leaving
the widget post the value. Now picks the current day and minute of the
browser's clock and closes the calendar. Clear empties the field.

`format` sets how the input shows the value: a Django format setting name or
a format string, `SHORT_DATETIME_FORMAT` by default. The placeholder spells
the format out, and the input is as wide as the longer of the placeholder and
the dates the format writes. The input reads typed text in that format and in the formats
of `DATETIME_INPUT_FORMATS` and `DATE_INPUT_FORMATS`, so `3/1/2030 2:30 pm`
and `2030-03-01 14:30` both work in English. A day typed without a time takes
the time under the calendar. Text that names no day posts as typed, and the
field reports it.

A hidden input posts `YYYY-MM-DDTHH:MM` in the current time zone, which
`DateTimeField` reads without extra `input_formats`. A stored value stays as it
is until the user edits the text or picks another day or time, also when the
format leaves out a part of it, and with its seconds. Microseconds are
dropped, as in Django's admin. `data-*` and `hx-*` attrs go on the hidden
input, which fires `change`. The other attrs go on the text input.

### TimePicker

**Parent class:** `forms.Widget`

A time of day in a text input, with lists of hours and minutes under it. Use
it with Django's `TimeField`:

```python
opens_at = forms.TimeField(widget=widgets.TimePicker)
closes_at = forms.TimeField(widget=widgets.TimePicker(format="H:i", minute_step=15))
```

A pick in one list keeps the rest of the time. A 12-hour format gets a third
list for a.m. and p.m. Done, Enter and leaving the widget post the value. Now
picks the current minute of the browser's clock, and Clear empties the field.
Down moves from the input into the hours, Up and Down move in a list, and
Left and Right go to the next list.

`format` sets how the input shows the time: a Django format setting name or a
format string, `TIME_FORMAT` by default. The placeholder spells the format
out, and the input is as wide as the longer of the placeholder and the times
the format writes. The input reads typed text in that format and in the
formats of `TIME_INPUT_FORMATS`, so `2:30 pm`, `noon` and `14:30` all work in
English. Text that names no time posts as typed, and the field reports it.

`minute_step` sets the minutes the list offers, 5 by default. A typed minute
off the step joins the list while it is picked.

A hidden input posts `HH:MM`, which `TimeField` reads without extra
`input_formats`. A stored value with seconds posts them back while its minute
stays the same. `data-*` and `hx-*` attrs go on the hidden input, which fires
`change`. The other attrs go on the text input.

---

## Colors

### ColorPicker and ColorField

**Parent class:** `forms.TextInput`

A color as hex text, with a swatch of it at the start of the input and a panel
under it. Use it through `ColorField`, which cleans the color:

```python
color = ColorField()
tint = ColorField(alpha=True)
label_color = ColorField(widget=widgets.ColorPicker(swatches=["#000000", ("#ffffff", _("Paper"))]))
```

The panel offers a row of swatches, an area of saturation and brightness, and
a hue bar. In Chrome and Edge, a pipette button picks a color anywhere on the
screen through the browser's EyeDropper; other browsers do not show it. A pick
in the panel writes the color into the input, and the panel stays open until
Escape, Enter or leaving the widget. Down moves from the input into the
swatches, where the arrow keys move between them. The arrow keys move the
point in the area by 1%, or 10% with Shift.

`ColorField` cleans `#3B82F6`, `3b82f6` and `#38f` to lowercase `#rrggbb`, and
reads a stored color in capitals as unchanged. `alpha=True` adds an opacity bar
to the panel and takes a color that is not opaque as `#rrggbbaa`; an opaque one
stays `#rrggbb`. Without `alpha`, eight digits are no color. Text that names no
color posts as typed, and the field reports it. A `ColorPicker` passed as
`widget=` gets the field's `alpha`.

`swatches` lists the colors the panel offers first, as hex strings or
`(hex, label)` pairs; the label names the swatch for a screen reader. The
default is a row of ten Tailwind colors, and an empty list leaves the row out.
An empty field shows a slashed swatch.

---

## Choices

### CheckboxInput

**Parent class:** `forms.CheckboxInput`

Without `text`, the field label sits beside the box. With `text`, the field
label sits above the box and `text` beside it:

```python
terms = forms.BooleanField(
    label="Terms",
    widget=widgets.CheckboxInput(text="I accept the terms of service"),
)
```

### ToggleInput

**Parent class:** `forms.CheckboxInput`

Checkbox drawn as a DaisyUI toggle switch, with the field label beside it and
no background. The label turns full strength while the switch is on.

```python
dark_mode = forms.BooleanField(widget=widgets.ToggleInput(attrs={"class": "toggle-primary"}), required=False)
```

### CheckboxSelectMultiple

**Parent class:** `forms.CheckboxSelectMultiple`

Drop-in for Django's widget. Checkbox and radio groups render as plain stacked
rows with no background box. Pass `columns=2` for a two-column grid.

### CardRadioSelect and CardCheckboxSelectMultiple

**Parent classes:** `forms.RadioSelect`, `forms.CheckboxSelectMultiple`

Choices drawn as selectable cards, as many side by side as the container fits,
so they stack in a narrow column such as a sidebar form. A `ChoiceLabel` choice
shows its icon before the label and its description under it. The checked card
gets a primary border and a light primary tint.

```python
plan = forms.ChoiceField(
    choices=[("free", "Free"), ("pro", "Pro")],
    widget=widgets.CardRadioSelect,
)
```

### Rating

**Parent class:** `forms.RadioSelect`

Star rating with DaisyUI's rating component.

| Parameter | Type | Default | Description |
|---|---|---|---|
| `attrs` | `dict \| None` | `None` | HTML attributes for the radio inputs |
| `star_class` | `str` | `"mask-star-2"` | DaisyUI mask class for the star shape |
| `allow_clear` | `bool` | `False` | Add a hidden first radio that clears the rating |

`Rating.make_choices(max_stars=5)` returns `[("1", "1 star"), ("2", "2 stars"), ...]`.
Use it instead of writing the choices yourself; `choices` is a reserved
property name on `ChoiceWidget`.

```python
rating = forms.TypedChoiceField(
    choices=widgets.Rating.make_choices(5),
    coerce=int,
    widget=widgets.Rating(star_class="mask-heart", allow_clear=True),
)
```

---

## Files

Django's own `ClearableFileInput` works without changes: `formwork.css` puts the
stored file and the clear box on one line and the file input under them.

### ClearableFileInput

**Parent class:** `forms.ClearableFileInput`

A file upload in one row, as high as a text input. The row shows the stored
file as a link, with an icon for its type, and a click anywhere on it opens the
file picker.

```python
delivery_note = forms.FileField(required=False, widget=widgets.ClearableFileInput)
```

| Parameter | Type | Default | Description |
|---|---|---|---|
| `attrs` | `dict \| None` | `None` | HTML attributes; `{"multiple": True}` picks several files and needs `MultipleFileField` |
| `max_size` | `int \| None` | `None` | Largest file in bytes, checked in the browser |

On an optional field, the × button checks Django's clear box, and the field
cleans to `False`. Until the save, the name is struck through and a second
button keeps the file. A file picked after the clear unchecks the box again, so
Django gets the new file and no "submit a file or check the clear checkbox"
error. A required field has no clear box, as in Django's widget.

The icon follows the extension. PDF files, documents, spreadsheets,
presentations, images, archives, audio, video and code each have their own
icon, and other files get a plain file icon. `FileDropzoneInput` uses the same
icons.

### FileDropzoneInput

**Parent class:** `forms.FileInput`

Dashed drop area that takes dragged files or opens the file picker. `max_size`
(bytes) rejects larger files in the browser.

```python
docs = forms.FileField(
    widget=widgets.FileDropzoneInput(attrs={"accept": ".pdf"}, max_size=10 * 1024 * 1024),
)
```

For several files, use `MultipleFileField`. Its default widget is this drop
area with `multiple`, and it cleans to a list of files. A plain `FileField`
rejects the list that a `multiple` input sends.

```python
from django_formwork import MultipleFileField

attachments = MultipleFileField(required=False)
```

`required` demands at least one file, and each file gets the `FileField` checks,
such as the one for an empty file. No model field holds several files, so save
each one yourself, for example as a row of a related model. For other widget
options, pass `widget=widgets.FileDropzoneInput(attrs={"multiple": True, ...})`.

### ImageDropzoneInput

**Parent class:** `forms.FileInput`

Drop area that previews the stored image, with a button that clears it on an
optional field.
`accept` defaults to `image/*`.

| Parameter | Type | Default | Description |
|---|---|---|---|
| `attrs` | `dict \| None` | `None` | HTML attributes, merged over `{"accept": "image/*"}` |
| `max_size` | `int \| None` | `None` | Largest file in bytes, checked in the browser |
| `hint` | `str` | `""` | A line of text in the drop area |
| `preview_url` | `str \| None` | `None` | Replaces the stored file's URL; `""` hides the preview |

On an optional field, the clear button posts `clear_<name>`, and the field
cleans to `False`, which clears the stored file, as with `ClearableFileInput`.
After the clear, the drop area comes back, and a file picked there replaces the
stored one.

!!! note "Server-side validation"
    `accept` and `max_size` only guide the browser. Validate the file type and
    size on the server as well.

---

## Display

**Parent class:** `forms.Widget`

A value the user cannot change, as text without a box. The text starts where
the label starts, and in `as_compact()` it lines up with the text in the boxes of
the other fields. It posts nothing. [`DisplayField`](forms.md#displayfield) uses it
and reads the value from the form's instance. For a field that the user cannot
change for now, set `disabled=True` instead: it keeps its box, greyed out. Each item is a string or a
`ChoiceLabel`; with `badges=True`, each item is a badge in its `color`. With
`max_lines`, from 1 to 10, the items run as text cut to that many lines, with a
`[more]` toggle for the rest.

```python
def event_kind(event):
    return [ChoiceLabel(event.get_kind_display(), color=Event.KIND_COLORS[event.kind])]


class EventForm(FormworkModelForm):
    kind = DisplayField(source=event_kind, widget=widgets.Display(badges=True))
```

---

## PatternHintMixin

Shows the class attribute `pattern_hint` under a text control while its value
misses the `pattern` attribute. CSS reads the browser's verdict, so it needs no
JavaScript. Pair it with a server-side validator.

```python
class PostcodeInput(widgets.TextInput):
    pattern_hint = _("Five digits, for example 10115")

    def __init__(self, attrs=None):
        super().__init__({"pattern": "[0-9]{5}", **(attrs or {})})
```

---

## Requirements

Every widget with a `Media` class needs Alpine.js on the page: `Select`,
`SelectMultiple`, `ComboBox`, `DatePicker`, `DateTimePicker`, `TimePicker`,
`DateRangePicker`, `DateTimeRangePicker`, `StepperNumberInput`, `PasswordInput`, `SearchInput`,
`ClearableFileInput`, `FileDropzoneInput`, `ImageDropzoneInput`, `InputMask` and
`ValidatedTextarea`.
A server search and `ValidatedTextarea` need htmx as well. The [installation guide](../getting-started/installation.md#5-htmx-and-alpinejs)
shows the script order.

`Select`, `SelectMultiple`, `DatePicker`, `DateTimePicker`, `TimePicker`,
`DateRangePicker` and `DateTimeRangePicker` start their Alpine component on first use: a press, focus, a
key, or the list opening. Until then the server's markup shows the widget as it is,
so a form with a hundred of them loads without starting a hundred components. The
root of such a widget has `data-formwork-lazy`; for a `Select` it is the element
with the id `id_<name>_wrapper`. A script that calls into the widget, or writes its
`data-*` attributes, starts it first:

```js
const root = document.getElementById("id_city_wrapper");
root.dispatchEvent(new Event("formwork:start"));
const select = Alpine.$data(root);
```

A started widget ignores the event. An overridden widget template without
`data-formwork-lazy` starts its widget on load.
