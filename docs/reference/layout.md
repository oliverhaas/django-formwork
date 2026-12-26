# Page Layout

Formwork ships a layout for the pages of an app, made of Jinja2 templates. It
has:

- a top bar with the site's name, its links, a theme menu and the user's menu;
- the breadcrumbs, the page's title and its buttons;
- Django's messages, above the page's title.

Page shells for a list, a form, a detail page and a dashboard extend it.

![A list of projects in the layout, with a filter above the table](../img/layout/list.webp)

The templates are in `django_formwork/jinja2/formwork/`. `formwork.css`
registers them with `@source`, so the
[Tailwind build](../getting-started/installation.md#4-build-the-css) includes
their classes.

## Set up the site

Add a Jinja2 backend with formwork's environment to `TEMPLATES`, next to the
Django backend that the admin and other apps use:

```python
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.jinja2.Jinja2",
        "DIRS": [BASE_DIR / "jinja2"],
        "APP_DIRS": True,
        "OPTIONS": {"environment": "django_formwork.jinja.environment"},
    },
    {"BACKEND": "django.template.backends.django.DjangoTemplates", ...},
]
```

The environment turns on the `i18n` extension, so `_()` and `{% trans %}`
translate, and adds these globals:

| Global | Gives |
|---|---|
| `url(name, *args, **kwargs)` | The URL of a URL name, as `{% url %}` does. |
| `optional_url(name, *args, **kwargs)` | The same, or `""` when the project has no such URL name. |
| `static(path)` | The URL of a static file. |
| `querystring(**params)` | The request's query string with `params` set; `None` removes a key. |
| `formwork_head(*stylesheets)` | The stylesheet links and formwork's scripts. |

To add filters or globals of your own, wrap the environment:

```python
# myproject/jinja2.py
from django_formwork.jinja import environment as formwork_environment


def environment(**options):
    env = formwork_environment(**options)
    env.filters["money"] = money
    return env
```

Put the site's name and links in your own `formwork/base_site.html`, in a
directory in `DIRS`, so that Django finds it before the one in the package:

```html
{# jinja2/formwork/base_site.html #}
{% extends "formwork/base.html" %}

{% block brand %}{{ brand("Acme", icon="leaf") }}{% endblock %}

{% block nav %}
{{ nav_link("home", "Overview", exact=true) }}
{{ nav_link("project-list", "Projects") }}
{{ nav_link("/tasks/", "Tasks") }}
{% endblock %}
```

| Macro | Shows |
|---|---|
| `brand(name, icon="box", href="/")` | The site's name and icon at the start of the top bar. A long name ends in an ellipsis on a narrow screen. |
| `nav_link(target, label, icon="", exact=false)` | A link in the top bar. |
| `pagination(page_obj)` | The page links of a list. |

`href` and `target` take a URL or a URL name. Icons are
[Lucide](https://lucide.dev/icons/) names, as everywhere in formwork.

On a screen narrower than 1024px, the links go into a menu that a button in
the top bar opens.

A link is current on its own page and on the pages below its URL: `/projects/`
is current on `/projects/7/edit/`. With `exact=true`, it is current on its own
page only. The root, `/`, is current on itself only.

The layout links the stylesheet `dist.css` from your static files. To link
another file, fill the `formwork_head` block:

```html
{% block formwork_head %}{{ formwork_head("css/app.css") }}{% endblock %}
```

## A page

A page extends `formwork/base_site.html` or one of the page shells, and the
view passes its `title`. The title goes in `<title>` and in the page's heading. An optional `subtitle` goes under the heading.

```html
{% extends "formwork/base_site.html" %}

{% block breadcrumbs %}
<li><a href="{{ url("project-list") }}">Projects</a></li>
<li class="font-medium">{{ title }}</li>
{% endblock %}

{% block actions %}
<a href="{{ url("project-edit", project.pk) }}" class="btn btn-primary">Edit</a>
{% endblock %}

{% block content %}
...
{% endblock %}
```

| Block | Holds |
|---|---|
| `content` | The page. |
| `actions` | The buttons next to the heading. |
| `breadcrumbs` | The crumbs above the heading, each an `<li>`. Without the block, the page has none. |
| `head` | More tags in `<head>`. |
| `topbar` | The theme menu and the user's menu at the end of the top bar. |
| `page_header` | The heading, the subtitle and the actions. |
| `page` | The `<main>` element: the crumbs, the heading and the content in a centered column. A page with full-width sections, such as a landing page, replaces it and keeps `id="content"` for the skip link. |
| `footer` | The end of the page. |

## Page shells

### List

`formwork/pages/list.html` is the page of a `ListView`. Fill the header cells
and the cells of a row. The row has the object as `object`:

```html
{% extends "formwork/pages/list.html" %}

{% block columns %}<th>Name</th><th class="text-right">Tasks</th>{% endblock %}
{% block row %}
<td><a class="link" href="{{ object.get_absolute_url() }}">{{ object }}</a></td>
<td class="text-right tabular-nums">{{ object.task_count }}</td>
{% endblock %}
```

A `filter_form` in the context shows above the table as a GET form, so the
filters go in the URL. Errors that belong to no field show above them. Clear shows while a filter has a value. With
`paginate_by`, the count and the page links show below the table, and the
links keep the filters. A list without rows shows "Nothing here yet"; the
`empty` block changes that.

The `table` block holds the table and the empty state. A list whose cells are
edited in place puts an editable formset there, and keeps the filters and the
pages around it:

```html
{% extends "formwork/pages/list.html" %}

{% block table %}
{% if page_obj.paginator.count %}
{{ formset.as_rows(url("company_row_save"), flush=True) }}
{% else %}
{{ empty_state("No companies match these filters", icon="search") }}
{% endif %}
{% endblock %}
```

The example's company list (`examples/full/crm`) is a page of this kind; see
[Saving a row](formsets.md#saving-a-row).

### Form

`formwork/pages/form.html` is the page of a `CreateView` or an `UpdateView`. It
shows the form in a card, with Save and Cancel below it. Cancel goes to
`cancel_url` from the context, or else to the view's `success_url`. A
`success_url` with a placeholder, such as `/projects/{id}/`, is filled from the
object; a `CreateView` has no object yet, so it then needs a `cancel_url` to show
Cancel. The `form` block changes what the card holds, and `form_actions` changes
the buttons.

### Detail

`formwork/pages/detail.html` has a wide column, the `main` block, and a column
at its side, the `aside` block. On a narrow screen the side column goes below.
Without it, the main column takes the full width.

### Dashboard

`formwork/pages/dashboard.html` has a row of figures, the `stats` block, and
panels in two columns below it, the `panels` block:

```html
{% block stats %}
{{ stat("Open projects", open_count, icon="folder", href=url("project-list")) }}
{% endblock %}
```

## Pieces

The macros of `formwork/components.html` are there in every page that extends
`formwork/base.html`. A template that does not extend it, such as an htmx
fragment, imports them:
`{% from "formwork/components.html" import stat with context %}`.

| Macro | Shows |
|---|---|
| `stat(label, value, icon="", note="", href="")` | A figure on a dashboard. |
| `message_list(messages, id="formwork-messages", class="mb-6")` | Django's messages, see [Messages](#messages). |
| `empty_state(title, text="", icon="inbox", action_url="", action_label="", action_icon="plus")` | What is missing and the next step. |
| `skeleton()` | A stand-in for a section that loads after the page, such as one with `hx-trigger="load"`. |

## Messages

The layout shows Django's messages above the page's title. A message stays until
the user closes it or opens another page.

To show them somewhere else, empty the `messages` block and call the macro in
the place you want:

```jinja
{% block messages %}{% endblock %}

{% block content %}
{{ message_list(get_messages(request)) }}
{% endblock %}
```

A page that replaces the `page` block and doesn't show the messages gets them
above its content.

## Theme and user menus

The theme menu offers System, Light and Dark. The browser keeps the choice and
applies it before the page shows, so the page does not flash in the other
theme. System follows the browser's color scheme.

Light and Dark show DaisyUI's `light` and `dark` themes. To show a pair of your
own, name it in the settings:

```python
FORMWORK_THEMES = ("caramellatte", "coffee")  # the light theme, then the dark one
```

System then picks between the two, also before the page shows and when the
browser's color scheme changes. A project that serves several sites with
different themes gives each page a `theme_pair` variable instead, for example from
a context processor; it wins over the setting. The admin has a
[`themes` attribute](admin.md#the-site) of its own.

A signed-in user sees a menu with their name and email. It has a Log out
button when the project has a URL named `account_logout`, as django-allauth
does, or `logout`, as `django.contrib.auth.urls` does. To post somewhere else,
fill the `topbar` block with `{{ theme_menu() }}{{ user_menu(request.user, logout_url="/bye/") }}`.

`user_menu` takes a few more arguments, and with `{% call %}` it lists your
links above Log out:

```jinja
{% block topbar %}
{{ theme_menu() }}
{% call user_menu(request.user, name=profile.name, avatar_url=profile.avatar.url, compact=true) %}
<li><a href="{{ url('settings') }}"><i class="icon icon-settings size-4" aria-hidden="true"></i> Settings</a></li>
{% endcall %}
{% endblock %}
```

| Argument | Does |
|---|---|
| `name` | Shows this name instead of the user's. The first letters of its first and last word fill the avatar. |
| `avatar_url` | Shows this picture as the avatar. |
| `compact` | Shows only the avatar in the top bar, with the name as its tooltip. |
