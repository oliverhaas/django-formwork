# Full example — Taskwork

A small task tracker built on django-formwork. The app pages are what a team member works in: their own tasks, a board, a page per task, a project wizard and the settings. The admin at `/admin/` holds the tables, filters and bulk actions, so the two do not repeat each other.

## Setup

This example is a self-contained Django project with its own `pyproject.toml`,
pinned to the copy of django-formwork in this repo checkout. It's editable, so
framework changes show up immediately, no reinstall needed.

```bash
npm install                                          # once, from the repo root: Tailwind + DaisyUI
cd examples/full
uv sync                                              # Python deps: Django, django-formwork (editable), django-allauth, Pillow
uv run manage.py formwork install                    # icons: SVGs + static/iconx/icons.css
npx @tailwindcss/cli -i app.css -o static/dist.css   # compile CSS (resolves Tailwind/DaisyUI from the repo root)
uv run manage.py migrate
uv run manage.py seed                                # sample data for every app, plus the logins below
uv run manage.py runserver
```

Open http://localhost:8000/ for the landing page, and log in as `devon@example.com` with the password
`taskwork`. Every member of the team has a login with their email and the same
password. The admin at http://localhost:8000/admin/ takes `admin`, password `admin`.

`seed` deletes the sample rows and writes them again. `--scale 0.1` writes a
tenth of the rows, `--seed 2` gives a different but repeatable data set.

## Pages

| URL | What it shows |
|---|---|
| `/` | The landing page: what Taskwork does next to a picture of the board page that tilts toward the pointer (DaisyUI's `hover-3d`), its plans with a monthly or yearly price, questions and answers, and a contact form that emails the support team (to the console here). Its sections run the full width, so it fills the layout's `page` block with its own `<main>`. |
| `/app/` | My work: your open tasks by due date (overdue, this week, later), what you finished this week, the team's latest activity and a quick add. A checkbox ticks a task off. |
| `/app/tasks/` | The board: one column per status, your tasks first in each. Drag a card to another column to move it (on a touch screen, change the status on the task page), or add a task at the foot of a column. The filters live in the URL. |
| `/app/tasks/<id>/` | The task page: description, comments and changes on the left. Status, assignee, due date, priority and tags on the right save each change by themselves. |
| `/app/tasks/new/` and `/app/tasks/<id>/edit/` | The full task form, with every field. The template places the fields in sections with `as_field_group`. |
| `/app/wizard/` | Four-step project wizard (Project → Configuration → First task → Review) with the DaisyUI `steps` component |
| `/app/companies/` | The CRM's companies, twenty a page, with their tier as a badge. |
| `/app/companies/<id>/` | A company's whole profile, almost thirty fields, in one form rendered with `as_compact()`: a line per field with the label beside it, in two columns on a wide screen. |
| `/app/settings/` | Your name, your profile and preferences, and links to the pages for your email addresses and password. The name goes on your member, the rest on your `Profile`. Shows `PhoneInput`, `Select`, `ImageDropzoneInput`, `ComboBox` and `Rating`. |
| `/accounts/…` | django-allauth's pages: log in, sign up, a sign-in code by email, password reset and change, email addresses. The Jinja2 templates in `jinja2/account/` put each one on a card under the top bar. The code page takes the six digits in `OTPInput`, and the password fields use `PasswordInput` with its show-password button. |

The pages are Jinja2 templates in `jinja2/`. They extend `formwork/base_site.html`,
which extends formwork's starter layout and fills its top bar: the name, the links,
a theme menu and your account menu. `taskmanager/jinja.py` builds the environment from
formwork's and adds the few Django filters the pages use.

## Accounts

The app pages need a login. [django-allauth](https://docs.allauth.org/) handles it,
with the email address as the login. Emails go to the console, so the sign-in code
and the password reset link show up in the `runserver` output.

- Tasks are assigned to members, and each user has one. Sign-up asks for a name and
  makes the member (`Member.claim`). When a teammate already listed a member with that
  email, the user gets it after they confirm the address.
- `taskmanager/account_forms.py` has the allauth forms the example changes, set in
  `ACCOUNT_FORMS`: the name on sign-up, labels in sentence case and formwork's widgets.
- `taskmanager/signals.py` hands over that member, and keeps a member's email the same
  as the primary address of their account.
- The seed gives every member a login. The admin is a member of the support team,
  so the helpdesk shows which ticket replies are their own.

## Admin

`/admin/` runs `django_formwork.admin` over eight apps, so the index, the
changelists and the change forms look like a real back office:

| App | Models | Shows |
|---|---|---|
| `taskmanager` | Tasks, members, tags, profiles | Status and priority badges, a reminder with its day and time in one calendar, an inline of assigned tasks, profiles without an add page |
| `people` | Departments, employees, time off, equipment | A self-referencing manager, empty-value filters, approvals as actions |
| `crm` | Companies, contacts, deals, activities, follow-ups | Autocomplete, related-only filters, stacked and tabular inlines, follow-ups as generic inlines on companies, contacts and deals, a company's profile in compact fieldsets, a website field whose widget adds an Open link to its label row (`label_links()`), the deals of each stage as a chart over the list, a deal's pipeline steps over its form |
| `billing` | Invoices, payments | Line and payment inlines, file fields, `raw_id_fields`, each month's invoices as stacked columns over the list |
| `helpdesk` | Tickets, canned responses | Over a thousand tickets, a reply inline, horizontal radios, opened and solved tickets per week over the list |
| `recruiting` | Openings, candidates, applications, interviews | A JSON field, a range filter, stage actions |
| `events` | Venues, events, registrations | Prepopulated slugs, an editable list column, about 20,000 registrations, registrations per month over the list, an event's sign-ups over time under its form |
| `content` | Topics, posts, comments | Many-to-many topics, image covers, comment moderation, a word count under a post's body from the admin's `class Media`, placeholder icons (no `icon` set) |

The figures and charts over the lists of deals, invoices, tickets and events are
`list_top` slots. They load after the page and follow the list's search and filters.
The cards over a change form are `change_top` slots. Each app computes its numbers
in `stats.py`, `taskmanager/figures.py` has the helpers they share, and
`jinja2/charts/` has the templates. The charts are [Chart.js](https://www.chartjs.org/)
with the theme's colors (`taskmanager/static/taskmanager/charts.js`).

## PostgreSQL and pghistory

On SQLite, the admin's history panel lists the admin's own entries. On PostgreSQL,
[django-pghistory](https://django-pghistory.readthedocs.io/) records each insert and
update of tasks, companies, deals, tickets and posts with a database trigger, so the
panel also shows changes made outside the admin. The `audit` app holds the event
models, and the admin site uses `PghistoryHistory` when pghistory is installed.

`TASKWORK_POSTGRES` names the database and turns this mode on. libpq's `PGHOST`,
`PGPORT`, `PGUSER` and `PGPASSWORD` say where the database runs:

```bash
docker run -d --name taskwork-postgres -p 5433:5432 \
  -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=taskwork postgres:18
export TASKWORK_POSTGRES=taskwork PGHOST=localhost PGPORT=5433 PGUSER=postgres PGPASSWORD=postgres
uv run --group postgres manage.py migrate      # also installs the triggers
uv run --group postgres manage.py seed
uv run --group postgres manage.py runserver
```

The seed writes its rows without a user, so their first event names no user.

## Widgets covered

Every widget in the package gets airtime across these pages. Quick lookup:

- **My work quick add**: a text input and `DatePicker`
- **Board filters**: `SearchInput`, `Select` with a placeholder for "any"
- **Task page side column**: `Select`, `SelectMultiple` and `DatePicker` in a form that saves on change
- **Task form**: `Select` (assignee, backed by the `Member` model with an initials badge and email per option, server search), `SelectMultiple` (tags, server search), `DatePicker`, `DateTimePicker` (reminder), `ImageDropzoneInput`, `FileDropzoneInput`, `Rating`
- **Wizard**: `ValidatedTextarea`, `ToggleInput`, `Range`, `RadioSelect`, `DatePicker`, `SelectMultiple`
- **Settings**: `PhoneInput`, `Select` (country), `ImageDropzoneInput`, `ComboBox`, `Rating`
- **Account pages**: `PasswordInput` (log in, sign-up and the password pages), `OTPInput` (the sign-in code)

## What's intentionally not here

- File processing — uploaded files are saved to `media/` and rendered, nothing else.
- Real-time anything — htmx morph swaps where it makes sense, no SSE / WebSockets.

## Tests

The example doubles as an integration test bed for the package:

```bash
uv run pytest
```

Covers accounts (sign-up, the sign-in code, the account pages, the settings page with phone validation and avatar upload), the task flows (My work, the board, the task page and its activity) and a smoke test that renders the changelist, add and change page of every model in the admin. [django-nplus1](https://github.com/oliverhaas/django-nplus1) fails a test whose page loads a relation for each row; on the dev server it logs a warning instead. With the variables from "PostgreSQL and pghistory" set, `uv run --group postgres pytest` runs them on PostgreSQL.

## Themes

The palette button in the top bar switches between DaisyUI's themes. System, the
default, follows the light or dark setting of the device. The choice stays in
`localStorage` under `formwork-theme`. Every color comes from the theme, so try
`synthwave`, `night` or `dracula` to see the same pages in other colors.
