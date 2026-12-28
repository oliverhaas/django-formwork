# Changelog

## Unreleased

### Breaking changes

- The Tailwind sources moved out of `static/`, so that `collectstatic` leaves
  them alone: `formwork.css` is now `django_formwork/tailwind/formwork.css`,
  and the admin's `admin.css` is now `django_formwork/admin/tailwind/admin.css`.
  Change the `@import` lines in your Tailwind input to the new paths, or the
  build stops with a file it cannot find. The static path of your built CSS
  stays the same.
- `{% formwork_css %}` is removed. Link the CSS that your Tailwind step builds.
- Django's messages show inside the page instead of as toasts, which covered
  buttons such as the admin list's Save. The admin shows them under the page's
  heading, and those of a save in the list in the toolbar above the table. The
  page layout shows them above the title. Every message now stays until the
  user closes it, saves again or opens another page. The macro
  `toasts(messages)` of `formwork/components.html` is now
  `message_list(messages)`, and the Alpine component `formworkToast` is
  removed. A page of your own needs no change: messages that it doesn't show go
  above its content. Rebuild your CSS. See [Messages](layout.md#messages).
- A changed row of an editable table, of the admin's list or of a tabular
  inline now validates the cells that the user did not change, too. A stored
  value that no longer passes the field's own checks, such as a foreign key
  whose object left the queryset, blocks the row, and the cell names the value:
  "The stored value “Ada” is no longer valid. Select a valid choice. ..." A
  select shows that value as an extra option of the row until the user picks
  another one or clears it. Set `Meta.unchanged_cells = "trust"` on the form, or
  the new setting `FORMWORK_UNCHANGED_CELLS = "trust"` for the project, to keep
  such values.
  A custom form field in such a row must accept the stored Python value in
  `clean()`, as Django asks of a disabled field. See
  [Unchanged cells](formsets.md#unchanged-cells).
- Only the rows of a formwork formset read which cells a post names as
  unchanged. A view that saves rows of `as_rows()` through a form of its own or
  through Django's formset blanks the cells the page left out. Bind the formwork
  formset, or render the rows with a `save_url`.
- Starting a background export now deletes the jobs that finished more than
  seven days ago, with their files. The `delete()` of a queryset of jobs
  deletes their files too. Before you upgrade, copy the files you want to keep.
- The history panel, the history list and its export showed values of fields
  and inline rows that the reader cannot see. They now check the reader's
  fieldsets and inline permissions. A history backend of your own must supply
  `FieldChange.name`, and `Change.inline`, the lower-case label of the model,
  for the changes of an inline.
- An import saved an unknown boolean word as true and dropped the cells of a
  CSV row past the header. Such a file now fails the check. Use `true` and
  `false`, `1` and `0`, or `yes` and `no`, in English or in the active
  language. A CSV row may still leave out empty cells at its end.
- The view behind `save_url` must be a `FormworkRowSaveMixin`. A row that saves
  by itself now leaves out its unchanged cells and names them, so a view that
  binds the form itself sees them as empty. A row from a template of your own
  with `{{ form.row_hidden_inputs }}` still posts in full.
- Sync `is_valid()` on a form with an async `clean_<field>()`, `clean()`,
  `validate_unique()` or `validate_constraints()` skipped the check and stored
  the coroutine as the value. It raises a `RuntimeError` that names the method
  now. Use `ais_valid()`.
- `django_formwork.FormworkChoiceLabel`, the name from 0.1.0a2, is gone. Use
  `ChoiceLabel`.
- A row template of your own that overrides the `row_attrs` block of
  `formwork/tables/row.html` needs `data-formwork-pk="{{ record }}"` next to
  `data-formset-row`, or typed text can move to another record when the rows
  are sorted while a request runs. The same goes for a copy of the admin's
  `edit_inline/stacked.html`, which takes `{{ admin_form.original.pk }}`.
- The slider of `Range` has no `name` any more. A hidden input next to it posts
  the value, and takes the widget's `data-*` and `hx-*` attrs. The widget now
  needs its script, from `{% formwork_js %}` or `{{ form.media }}`. A selector
  such as `input[type=range][name=volume]` finds nothing; use the id.
- The search endpoint no longer reads `exclude`, and a param of a
  `search_queryset` cannot be named `page_only`, which the endpoint reads
  itself.
- The key in the URL of a widget's search now depends on the code of its
  `search_queryset`, not on the line it stands on. A deploy that moved the line
  used to stop the search in every open page. This upgrade changes every search
  URL once. Two forms of the same name whose `search_queryset` functions have
  the same code but use different outer variables now raise
  `ImproperlyConfigured`.
- A date picker leaves a date typed without separators, such as `28112026`, as
  it is, and the field reports it.
- The rows of an admin list no longer use `ModelAdmin.form`: an `__init__()` or
  a `clean()` that reads a field outside `list_editable` broke the list with a
  `KeyError`. As in Django's admin, the rows get a plain model form. Return a
  form of your own from `get_changelist_form()`, for example for its
  `Meta.unchanged_cells` or `Meta.help_texts`.
- The `__init__()` of an admin form no longer finds the read-only fields in
  `self.fields`. They are added after it, as Django's forms never have them.
  Code that reads one by name uses `self.fields.get()`.
- The application namespace of an admin site's URLs is `admin`, as in Django,
  instead of `formwork_admin`. URL names such as `admin:helpdesk_ticket_change`
  stay the same.
- `manage.py check` now reports what Django's admin checks report, such as an
  unknown name in `readonly_fields`, `ordering` or an inline's `fk_name`. A
  many-to-many field in `list_display` is an error (`formwork_admin.E109`),
  also in `list_editable`. A typo in `raw_id_fields` is `formwork_admin.E002`
  instead of `E037`.

### Added

- An import in the admin runs once per preview. A double click, or a browser that
  sends the form again after a lost connection, used to add the new rows twice.
  The preview also warns when the same file was imported before. Run `migrate`.
  An `import_template` of your own needs the `token` input, see
  [Import](admin.md#import).
- `AdminSite.export_max_runtime`, one hour by default, ends a background export
  whose worker was killed. Such a job stayed on "Running" forever. Set `None`
  for no limit, or a longer time if your exports take more than an hour. Run
  `migrate`.
- `FORMWORK_ALPINE_CSP = True` loads Alpine's CSP build. The widgets, the starter
  layout and the admin then work under a Content Security Policy without
  `'unsafe-eval'` and `'unsafe-inline'`. Copy an overridden
  `formwork/base.html`, `formwork_admin/base.html`,
  `formwork_admin/nav_sidebar.html` or `formwork_admin/import.html` again to
  use the setting: the old ones have inline scripts. The same goes for a copy of
  the template of `Select`, `SelectMultiple`, `ComboBox` or `DateRangePicker`. See
  [Content Security Policy](../getting-started/installation.md#content-security-policy).
- `STORAGES["formwork_exports"]` names the storage of the background exports,
  for one that is not public. Run `migrate`. The paths of existing files don't
  change, so move or delete the old files before you set it.
- `data-formwork-post-all` on a submit button makes an editable table post
  every row in full, for a view that saves the rows as new objects.
- Letters, Home and End move to an option in a `Select` or `SelectMultiple`
  without a search box, as in a native select, and letters open the list.
- `django_formwork.admin` exports `AllValuesFieldListFilter`, as
  `django.contrib.admin` does.
- `manage.py check` warns about a stylesheet of the admin site that no static
  files finder finds (`formwork_admin.W505`).
- The script tags for htmx and Alpine.js on the CDNs have an `integrity` hash,
  in `{% formwork_head %}` and in the admin, so a browser refuses a file that
  someone changed there. An overridden `formwork_admin/base.html` works without
  the hashes; copy the script tags again to get them.

### Changed

- The path of a background export could be guessed. A new one holds a random
  directory. On a public storage, anyone with the URL can still read the file.
  The worker also checks the user's access to the site, the export permission
  and the formats again.
- When the server refuses a save, a search, a filter or a page of the admin, or
  does not answer, the page says so next to the form's buttons and keeps the
  changes. Before, nothing happened. A second Enter or Ctrl+S while a form
  saves no longer sends it again.

### Fixed

- Staff who can only view users could export every user's password hash, those
  of superusers included. The default export of a user model now leaves out the
  `password` field, in `UserAdmin` and in a plain `ModelAdmin`. A project that
  needs the hashes names `password` in `export_fields`. Exports that ran in the
  background keep their files, so delete the old ones of a user model. The
  `delete()` of an `ExportJob`, or of a queryset of them, removes the files
  too.
- Staff who can view a custom user model in a plain `ModelAdmin`, or the history
  list of a user model that django-pghistory tracks, could work out a password
  hash with lookups such as `?password__startswith=pbkdf2`. Both lists now refuse
  such a lookup with a 400 response, as the list of `UserAdmin` does. So do a list
  whose `list_filter` reaches the hash through a relation, and the list of a
  user's pghistory event model, whose default export leaves the hash out as well.
  A `SimpleListFilter` on a user model with `parameter_name = "password"` needs
  another name, because the list refuses that one too.
- A user model's `password` in `list_display`, and the old value in the preview of
  an import that changes it, showed the whole hash. Both now show the masked
  summary that Django's admin shows.
- In an editable table, an option picked in a `SelectMultiple` also went to the
  first row when all rows of the column share their options: the first row could
  save the picks of the other rows, and its own picks twice. Each row now posts
  its own picks, once.
- An edit in one cell of an editable table or of the admin's list skipped the
  form's rules for the other cells. A `clean_end()` that rejects an end before
  the start let the row through when only the start changed, an end that
  `clean()` derives from the start kept its old value, and
  `cleaned_data["owner"]` was a key instead of the object, so a rule that reads
  `owner.active` ended in a 500. The other cells now go through the same rules
  as posted ones, and a value that `clean_<field>()` or `clean()` changes in
  `cleaned_data` is saved. A cell that they do not change still keeps the value
  stored when the form saves, also where the form field itself would strip or
  reformat it.
- A `FormworkModelForm` outside a table accepted `_formwork_unchanged` in its
  post, so a user could keep a field's stored value although the form's
  `clean()` resets it. Such a form now ignores the name.
- A changed `Select` or `SelectMultiple` with an error had the accent border of
  a changed field, not the red one. Rebuild your CSS to get the fix.
- A change in a native `<select multiple>` that kept its first selected option
  did not count as a change: the field got no mark, and an editable table did
  not save it.
- In a formwork formset, a model whose `clean()` copies the object and calls
  `full_clean()` on the copy got the check of the original object.
- `collectstatic` with `ManifestStaticFilesStorage` stopped on
  `formwork/formwork.css` with "The file 'icons/lucide/info.svg' could not be
  found" (#136). The `btn-icon` and `alert-icon` glyphs did not load when the
  built CSS was not one directory below the static root, such as
  `static/dist.css`. The CSS now carries these glyphs inline.
- A project with `django_formwork.admin` and without `django.contrib.admin` did
  not start after it installed an app whose admin module registers on Django's
  site, such as django-allauth: `LookupError: No installed app with label
  'admin'`. The project now starts, and such an app gets no admin pages, as
  Django's own apps get none (#142).
- In an admin list with `list_editable`, a user could change a row for which
  `has_change_permission(request, obj)` is `False`: the row had fields, and a
  save stored them. Such a row now shows its values as text, and a save skips
  it, saves the other rows and warns how many it did not save. The same warning
  shows when the user lost the change permission for the model while the list
  was open; the save dropped the edits without a message.
- A save of an admin list with `list_editable` created a second record when the
  row had left the admin's `get_queryset()` while the list was open, for example
  because someone else archived it, or failed with a server error when the model
  has other required fields. A forged post could also add records without the
  add permission. A save now skips a row that is no longer in the list, saves
  the others and warns how many it did not save. A post that adds rows gets a
  400.
- After a failed save of an admin list, "Please correct the error below." stayed
  above the rows when the next save worked. It now goes with that save.
- A failed save of an admin list lost a valid edit without a message when its
  row no longer matched the filters or had moved to another page, for example
  because someone else had changed it. The row now stays in the list with the
  edit until the save works.
- A read-only row of an admin list, such as a row in the related-object dialog,
  had fields when the admin's `get_changelist_formset()` set `fields`. It shows
  its values as text and no longer uses the project's form or formset.
- In Chrome, a label longer than its native `<select>` ran under the arrow. It
  now fades out before the arrow. The options of a `<select multiple>`, which
  Chrome showed side by side on top of each other, are a list again.
- In a right-to-left page, the label of a `Select` or `SelectMultiple` stood at
  the left, next to the arrow. It now starts at the right, as in every other
  field.
- The preview of an import showed stored values to a user who may only add. A
  row that is refused now hides them and the link to the record. A key that
  matches several records, and a field that the admin excludes for that record,
  now block the import.
- Excel read text that starts with `=` in an export as a formula. It now stays
  text. A CSV file holds the data as it is, so a spreadsheet may still run it.
- An Excel export failed with a server error on a control character that Excel
  does not support, and cut text after 32,767 characters. It now stops and
  names the row and the column.
- An import of an Excel file whose sheet states a wrong size left out rows. The
  admin reads the whole sheet now, and shows an error for a broken one.
- One damaged byte in a UTF-8 file changed every accented name of a CSV import,
  because the admin read the file as Windows-1252. It now refuses the file.
- An unchanged time in the hour that repeats at the end of daylight saving time
  blocked an import. The row now keeps the stored time.
- The history list named a record that the user cannot see as deleted. It hides
  its name and its changes now. The export of the history follows the model's
  export permission and formats.
- The history stored the values of API keys and tokens. New entries leave out
  the value of a field whose name contains `api_key`, `token`, `secret` or
  `password`. Look through the entries that exist, also those of
  django-pghistory.
- In the history, two long texts that start alike looked the same. It now shows
  them from their first difference on.
- A `clean()` of a formset that adds up a column over all rows, as the docs
  show, saw only the rows that changed, because a table posts only those:
  `cleaned_data` of the others was empty. It now holds the stored values of
  such a row, also when the form of the formset is a plain `ModelForm`. See
  [Unchanged rows](formsets.md#unchanged-rows).
- A failed save of a paged inline showed only the rows that the post held. It
  shows the whole page again.
- An inline whose `formset` has a `clean()` of its own checked only the rows of
  the page on screen. It now shows all its rows, unless the inline sets
  `per_page`.
- A formwork formset skipped a `validate_unique()` or `validate_constraints()`
  that the form or the model overrides, and the `validate()` of a constraint
  class of the project, so the rows saved without those rules. Such a check now
  runs for each row, as in Django.
- A formset failed with a server error on a `CheckConstraint` that no row can
  meet, such as `Q(status__in=[])`, and on a unique `JSONField`.
- A form with `validate_dirty_only` raised an `IntegrityError` when a change
  broke a `CheckConstraint`, a conditional or an expression `UniqueConstraint`
  or the `unique_together` of a parent model together with a field that the
  user left alone. It now shows the constraint's error.
- A form with `validate_dirty_only` that creates an object skipped the fields
  the user left empty: a required field of the form alone passed, and an empty
  text or many-to-many field failed with a server error. Such a form now
  validates every field.
- A value from `initial=` was not saved when the user posted it unchanged in a
  form with `validate_dirty_only`.
- A row that saves by itself wrote back all its cells, so it undid what someone
  else had saved in another cell of the row meanwhile. The row now names its
  unchanged cells, and `FormworkRowSaveMixin` keeps their stored values.
- With `FORMWORK_FORCE_ASYNC`, rendering an unbound form raised `RuntimeError`,
  and so did each save of a `FormworkRowSaveMixin`. Only a bound form raises
  now, and the mixin is exempt, as its view is sync.
- `ais_valid()` and `asave()` ignored a `validate_unique()`,
  `validate_constraints()` or `save()` that the form overrides. They now run
  it.
- `max_span` of a `DateRangeField` or `DateTimeRangeField` failed with a server
  error on a range that starts near the end of the year 9999.
- A `DisplayField` that shows an annotation failed on a form that creates an
  object. It is empty there.
- A formset row whose template lacks `{{ form.id }}` reported success and saved
  nothing. It gets Django's error on the missing key again.
- When someone deletes a row while another user edits it, the table showed no
  reason why the save failed. The row now says so, and it also shows the errors
  of its other hidden fields.
- A posted row key too large for its column failed with a server error on
  SQLite, in a formset, an inline and a list save. It now names no row, as in
  Django's formsets.
- A formset with `max_num=0` still offered "Add another", and saved the new
  row.
- Removing a new row changed typed text in the rows below it when the text read
  like a row's prefix, such as "platform-3" in a formset with the prefix
  `platform`. Text now stays as it is.
- A file picked in a row that saves by itself was not saved, and no message
  said so. The row now posts as multipart.
- A group from `as_control()`, such as radio buttons, did not name its help
  text and its error for a screen reader. It has an `aria-describedby` now.
- The filter form of `formwork/pages/list.html` hid the errors that belong to
  no field. They show above the filters, and a hidden field no longer takes up
  a column.
- Cancel on `formwork/pages/form.html` was a broken link when the view's
  `success_url` has a placeholder, such as `/projects/{id}/`. It is filled from
  the object now. A `CreateView`, which has no object yet, shows Cancel only
  with a `cancel_url`.
- A disabled foreign key column of a formset ran two queries per row on a post
  and one per row to show the table. Each is one query for all rows now.
- A table with a disabled many-to-many field failed with a server error on its
  empty row.
- An edit made in an editable table while a save ran lost its mark when the
  answer came, and the next save left it out. The same happened to a value that
  the browser puts back after a reload or the Back button. The page now
  compares each field with the value the server sent.
- Text typed in an admin list while another sort or page loaded went to the
  record that took over the row. It is dropped now, and so is a picked file.
- In an editable table, a hidden field that a script changed, such as a
  position set by drag and drop, was not saved when no visible cell of the row
  changed.
- "Save as new" copied a tabular inline with only the changed cells filled in.
  It copies the rows in full again.
- A click on Save on a changed form of the admin moved the save bar out of view,
  so a slow save showed nothing.
- A page of the admin that the user kept after Back, by answering "Cancel" to
  the question about unsaved changes, sent its save to the address of the other
  page.
- After "Cancel" to that question, the search box and the filters of the list
  kept the values that were not applied. They go back to those of the rows
  shown.
- Rows whose checkboxes the browser ticks again after Back count as selected.
- The Add button of an empty lookup dialog forgot the relation that opened the
  dialog, so the new object was not chosen.
- In a form or a row that saves by itself, a picked file was uploaded and
  stored again with every later save. The widget lets go of the file once the
  answer names a new stored file. That needs an answer rendered from the saved
  object, as `FormworkRowSaveMixin` does it.
- A row added to an editable table while an htmx save ran disappeared with its
  text when the answer came. It stays below the rows of the answer.
- A sort or another page of an admin list while a save ran could replace or
  remove the wrong rows when the answer came. An answer now changes only the
  rows of the records it saved.
- In a table inside the details of another table's row, unchanged cells of the
  inner row were taken for cells of the outer one.
- A value that the user puts back after a refused save is no longer posted.
- `InputMask` rewrote a stored value that does not fit its mask when the page
  loaded, so a save of another field stored `(493) 012-3456` for
  `+49 30 1234567 ext 5`. Such a value now shows and posts as it is, until the
  user has edited it into the mask's format.
- A value stored in an `InputMask` of 25 or more `*` slots could run a script
  when the page loaded. The widget now shows it as text.
- Text pasted into an `InputMask` with a digit in its literals, such as
  `+1 (555) 123-4567` for `+1 (###) ###-####`, shifted by that digit. The paste
  now skips the literals of the mask.
- `InputMask` repeated characters while an input method composed them.
- An `icon` or `label_html` of a `ChoiceLabel` that is not marked safe ran as
  HTML once the user picked the option, although the list showed it as text. It
  is now escaped everywhere.
- Clicking into a `DateTimePicker`, `TimePicker` or range picker and leaving it
  could change its value, because the widget read its own text back. A
  `DateTimePicker(format="d.m.Y")` lost its time, Hindi lost p.m., Armenian and
  Azerbaijani moved a date to another month of the same name, and a year with
  two digits moved a century. The value now stays until the user edits it.
- `DateTimeRangePicker` dropped the seconds of a range that nobody changed, so
  an end of 23:59:59 was saved as 23:59:00. It now posts them back.
- A `DateTimeRangeField(localize=True)` moved an unchanged range by the UTC
  offset with each save.
- `28.11` typed into a date picker was read as 2 August 2011 in 24 languages,
  German among them, and Finnish, Lithuanian and Latvian misread `28.11.2026`
  in a `DateTimePicker`. A date without its year is now left as typed, and the
  field reports it.
- A `Range` posted a number nobody chose: an empty field posted the middle, and
  a value outside the bounds or between two steps posted the nearest one the
  slider can show. The stored value now posts until the user moves the slider.
- Enter right after typing in a searched `Select` or `SelectMultiple` picked
  the first row of the previous list, because the answer to the typed text was
  not there yet. Enter now waits for the answer.
- After a search and a pick, a searched `Select` opened with the old results
  under an empty search box. It now lists every option again.
- Enter in a `ComboBox` or `ComboBoxMultiple` replaced the typed text with the
  first suggestion that contains it, so "ham" became "Shampoo". The typed text
  now stays, unless the arrow keys highlight a suggestion.
- The Enter that ends a Japanese or Chinese composition already picked an
  option or added a value in `Select`, `SelectMultiple`, `ComboBox` and
  `ComboBoxMultiple`. It now only ends the composition.
- "Load more" in a searched list could repeat rows and leave others out on
  PostgreSQL, when the order of `search_queryset` has ties or is missing. The
  rows now have the pk as their last order key.
- A search field over a to-many relation, such as `groups__name`, listed a row
  once for each related row that matches. Each row now shows once.
- A searched `SelectMultiple` put every selected value past the first page into
  the URL of its requests, so a few hundred selections made a URL that a server
  refuses. The values are not in the URL any more, and the script drops the
  rows that the list holds already.
- `SelectMultiple` dropped the `data-*`, `hx-*`, `title` and `tabindex` of its
  `attrs`. As on `Select`, `data-*` and `hx-*` now go on the hidden input and
  the others on the trigger. An htmx request of the widget sends every selected
  value.
- After the session had ended, the login page showed up inside the dropdown, in
  the highlights of a `ValidatedTextarea` or in place of the table row. A
  search, a press on a stub and a row save now take the browser to the login
  page and from there back to the page. The check of a textarea and a hover
  over a stub change nothing.
- A `DateField` whose `input_formats` lack ISO rejected every date from a
  `DatePicker`. The widget now hands the field a date.
- The buttons of `StepperNumberInput` rounded to the decimals of `step`, so
  1.25 + 0.5 gave 1.8, and changed the last digits of long numbers. They now
  calculate exactly. The `min` parameter bounds the buttons only and no longer
  changes typed text.
- `ImageDropzoneInput` offered to remove the stored image of a required field,
  and the save then failed. The button now shows on optional fields only.
- A code with a space or a dash, such as `123 456`, lost its last digit when
  pasted into an `OTPInput`. The widget now takes the digits. This needs its
  script, from `{% formwork_js %}` or `{{ form.media }}`.
- A posted pk past 64 bits raised `OverflowError` in a `Select` on SQLite. It
  is now an invalid choice.
- An option with a value such as `toString` was selected from the start in a
  `SelectMultiple`.
- A long option made a `Select`, `SelectMultiple` or `ComboBox` in a form wider
  than a phone screen.
- An admin list showed every row for a filter value it does not offer, such as
  a retired choice, a deleted related row or a date that cannot be read, and an
  action on "Select all" then changed every row. The list now shows what
  Django's admin shows, usually no rows, and the filter stands in the row with
  an error.
- The change page of a user failed with a server error for staff who may only
  view users, and for a `UserAdmin` with `user_permissions` in
  `readonly_fields`.
- The dropdown of a relation in an admin inline was empty once the related
  model had more than 20 rows, when the inline's own model has no admin. The
  search now asks for the admin of the related model only, as Django's
  autocomplete does.
- A relation with more than 20 rows said "Search failed" to a user without the
  view permission on the related model. The add and change forms and the list
  filter now list every row, as Django's admin does. A field in
  `autocomplete_fields` still needs the permission.
- A relation with more than 20 rows ignored the `queryset` of
  `formfield_for_foreignkey()` and `formfield_for_manytomany()`: the dropdown
  found all rows of the related admin, and a save refused the ones outside the
  queryset. It now lists the rows of the queryset without a server search,
  unless `autocomplete_fields` or `raw_id_fields` names the field.
- The admin never called `get_autocomplete_fields()`. An override now decides
  which relations search on the server.
- A list filter that `get_list_filter()` builds for one user could filter the
  list of another user, when two filters had the same printed name.
- The order and the annotations that `get_search_results()` gives its rows were
  lost, so a ranked search showed its best match anywhere. The search now runs
  on the ordered rows, as in Django's admin.
- A `SimpleListFilter` with a default value said All while it hid rows. It now
  shows the option of the default, and no All, as the list cannot show all rows
  without the parameter. An option whose value is `None` takes the place of
  All.
- `list_filter` replaced a `FieldListFilter` class of the project with the
  built-in filter for the field. The filter bar now shows the options of its
  `choices()`, and its `queryset()` filters the rows. A class registered with
  `FieldListFilter.register()` applies too.
- On a large PostgreSQL table, a row estimate below the real count hid the last
  rows of an admin list, and one above it offered empty pages. The list now
  counts the rows once it gets to the end of the estimate.
- A link to an admin list with a time, such as
  `?created__gte=2026-01-01T12:00`, filtered by whole days. It now filters by
  the time, as in Django. A date filter up to 9999-12-31 no longer fails with a
  server error.
- A filter parameter that appears twice in the URL of an admin list filtered by
  its last value only. The list now shows the rows of every value, as in
  Django, and marks the filter.
- A filter with the stored text `null` as its value picked the rows without a
  value.
- `django_filters.DateFromToRangeFilter` and similar range filters in
  `list_filter` work without `django_filters` in `INSTALLED_APPS`. A `Filter`
  without a `field_name` is a check error (`formwork_admin.E116`) instead of a
  server error.
- `?per_page=²` in the URL of an admin list failed with a server error.
- Every page of the admin failed with a server error when Django's admin ran in
  the same project under another name.
- Icons were invisible in a Windows contrast theme, and with them the values of
  the admin's boolean columns.
- A screen reader heard the same name for the checkbox and the Details button
  of every row in an admin list, and nothing after a search. It now hears the
  row's name, what the list shows after a search, a filter or another page, and
  whether a menu such as Actions, or the layout's theme and user menu, is open.
- A user with the change permission but without the view permission got a 403
  for a row that `has_change_permission()` locks. As in Django, the row opens
  read-only.
- The admin's login lost all filters but the first when the session had ended
  during an htmx request, and it could lead back to a part of a page, such as
  the details of a row. It now leads back to the page with every filter.
- The admin's pages said `lang="en"` in a project without `LocaleMiddleware`,
  whatever its `LANGUAGE_CODE`.
- `manage.py formwork install` said "Formwork setup complete." when
  django-iconx found no icons and wrote no CSS. It now stops with an error.
- The `user_menu` of the page layout failed with a user model that has no
  `get_full_name()`, `get_short_name()` or `email`.
- The installation guide has the `NODE_PATH` line for a virtualenv outside the
  project, where the CSS build stopped with `Can't resolve 'tailwindcss'`, and
  says what a Content Security Policy must allow.
- The edit view of the cookbook showed the submitted form again after a save,
  so a second save counted the stored values as changes.
- A click on a link right after a dropdown closed could log a JavaScript error
  on a page with an editable table or inline rows.
- A long name without spaces made the admin's delete page scroll sideways on a
  phone. It now wraps.

## 0.2.0 (2026-12-15)

### Added

- `FORMWORK_THEMES` names the light and the dark theme of the layout's theme
  menu, such as `("caramellatte", "coffee")`. Light and Dark show them, and
  System picks one by the browser's color scheme, before the page shows and
  when the scheme changes. A page's `theme_pair` variable wins over the setting,
  for a project that serves several sites (#124).
- `as_compact()` renders a `FormworkForm` or `FormworkModelForm` as a line per
  field, with the label beside the field, for a form with many fields to read
  at a glance. A field shows its box only under the pointer or with the focus,
  and its text lines up with the text of the other lines, also for a switch, a
  checkbox, a list of radios and an error. A help text shows as an info icon
  after the label, with the text in a tooltip. In the admin, `"compact"` in a
  fieldset's `classes` lists its fields the same way, also in a
  `StackedInline`. The Edit and Add links of a relation show there as icons
  next to the label.
- `help_display` on a form's `Meta`, or as an argument, picks where help texts
  show: `"inline"` under the field, `"tooltip"` on an info icon after the
  label, or `"auto"`, the default, which is a tooltip in `as_compact()` and
  inline elsewhere. `as_table()` puts the tooltip on the row header. In the
  admin, a `form` with `Meta.help_display` shows its help texts that way in
  every fieldset, read-only values included. The tooltip opens under the
  pointer and while the field has the focus, and a screen reader still reads
  the help text with the field.
- In the admin list, a column header shows the field's help text as an info
  icon with a tooltip, as a formset table does. A formset table's header
  tooltip now also opens on the label, starts where the label starts, so it
  stays inside a narrow table, and keeps the markup of a help text built with
  `format_html()`. In both, a screen reader reads the help text as the
  description of the header, so a column of read-only values gives it too.
- `formwork/pages/list.html` has a `table` block that holds the table and the
  empty state, so a list can show an editable formset, such as
  `formset.as_rows(save_url)`, between its filters and its pages.
- `FORMWORK_LOCAL_SCRIPTS = True` makes `{% formwork_head %}` and the admin
  load htmx, its Alpine bridge and preload extension, and Alpine.js from
  formwork's static files instead of unpkg and jsdelivr, for a site whose
  Content Security Policy allows only its own scripts or that runs without
  internet access. The package ships the same pinned builds that the CDNs
  serve (#121).

### Changed

- The checked card of a `CardRadioSelect` or `CardCheckboxSelectMultiple` gets
  a primary border and a light primary tint instead of a solid primary fill, so
  a description on it stays readable. The label starts at the left, after the
  radio or checkbox, instead of in the middle of the card.
- A `DisplayField`, and another field with the `Display` widget, shows its value
  as text without the grey box, so it no longer looks like a disabled field. The
  text starts where the label starts, as a read-only field in the admin does,
  and in `as_compact()` it still lines up with the text in the boxes. A field
  with `disabled=True` keeps its grey box.
- A read-only field in the admin shows its value as the list does: a choice
  as a small badge in the color of `list_badges`, the same as its select shows,
  a file as the icon of its kind and its name, and an empty value as a dimmed
  `-`. A choice used to show as a larger badge in the color of its place in
  the choices, without `list_badges`, and a file as its full storage path.
- With a theme other than `light` and `dark`, the admin, the page layouts and
  the widgets kept parts of the look of those two: 1px lines in a theme with
  2px borders such as `cupcake`, shadows in a flat theme such as `corporate`,
  and small rounded corners in a theme with square ones such as `cyberpunk`.
  They now take the theme's `--border`, `--depth` and `--radius-*` values, and
  the cards use DaisyUI's `card-border`. `formwork.css` sets Tailwind's bare
  `border`, `divide-x`, `divide-y` and `ring` classes to `--border` and fades
  the `shadow-*`, `inset-shadow-*` and `drop-shadow-*` classes with `--depth`,
  so a project's own templates follow the theme as well. A class with its own
  width or shadow color, such as `border-2` or `shadow-black/5`, keeps it. The
  `light` and `dark` themes look the same as before. See
  [Themes and Layout](theming.md).
- The checkerboard behind an image preview takes the theme's `base-300` and
  `base-100` colors, so it is no longer bright in a dark theme.
- The lists of the admin (the apps on the index page, the history panel, the
  exports, the selected objects of an action, the search fields and indexes of
  the list info) use DaisyUI's `list` and `list-row`. Their
  lines now stop short of the box edges and take the theme's line color.
- `manage.py formwork install` downloaded the newest Lucide release, and Lucide
  publishes one almost every day, so two installs a few days apart could draw
  an icon differently. It now installs the Lucide release that formwork is
  tested with. Run it again after you upgrade formwork.
  It also no longer asks the GitHub API for the newest release, so a CI job no
  longer needs a `GITHUB_TOKEN` to avoid its rate limit.
- The check of a true value in the admin's list has the theme's success color,
  not a darker mix of it.

### Fixed

- `{% formwork_head %}` and the admin loaded Alpine.js 3.17.5, which has
  security flaws in attribute binding and in CSP expression evaluation. They
  now load 3.17.6.
- A long site name in the top bar made the page wider than a phone screen, so
  it scrolled sideways and cut off the menu button. The name now shrinks and
  ends in an ellipsis, and shows in full as a tooltip (#122).
- `CardRadioSelect` and `CardCheckboxSelectMultiple` kept all cards in one row
  from the `lg` breakpoint on, so in a narrow container, such as a sidebar form,
  the labels broke mid-word and the row overflowed. The cards now wrap into as
  many columns as the container fits (#120).
- `CardRadioSelect` and `CardCheckboxSelectMultiple` showed only the text of a
  `ChoiceLabel`. Each card now shows the choice's icon and its description too,
  as the other choice widgets do (#123).
- Some hints, counts and empty cells were fainter than the other muted text, at
  35% to 55% of the text color. They now show at 60%, the level of DaisyUI's own
  labels (#125).
- The admin's theme menu ignored the site's `themes` and always showed
  DaisyUI's `light` and `dark`. Its Light and Dark now show the two themes in
  `themes`, and System picks one of them by the browser's color scheme (#124).
- In a `Select`, `SelectMultiple` or `ComboBox` list that scrolls, the options
  and the search field grew by the width of the scrollbar when a search or the
  typed text left fewer results than fill the list. The list now reserves its
  scrollbar gutter, like the page, so nothing moves as results come and go. A
  list short enough not to scroll keeps both edges even.
- A `ComboBox` or a date, time, date-time, date-range or color picker
  sometimes placed its panel before the panel showed. Near the bottom of the
  window such a panel then opened down into too little room instead of
  flipping up, and a `ComboBox` list stayed as narrow as its field instead of
  growing for a long suggestion. The panel is now placed after it shows.
- In a date, time, date-time, date-range or color picker, Down after Escape
  opened the panel again but left the focus in the input, so a second Down was
  needed. Down now moves into the panel at once.
- A `TimePicker` that opened on a later time, such as 21:45, sometimes showed
  its lists scrolled to the top instead of the picked hour and minute.
- A `ValidatedTextarea` grew only when the server's validation reply came, so
  for half a second new lines scrolled the box and the text under them was
  hidden. The box now grows on the keystroke, and the error marks stay until
  the reply.
- In a `Select`, `SelectMultiple` or `ComboBox` list with a search field, the
  arrow keys could move the highlight to a row hidden under the search field,
  as when Down wraps from the last row to the first. The highlighted row now
  scrolls clear of the search field, and the first row of a group brings its
  heading along.
- A long file name widened a `ClearableFileInput` or `FileDropzoneInput` past
  its column. Both now truncate the name in its middle, so its last
  characters and the extension stay in view, and show it whole on hover. The
  drop zone used to clip the name at both ends, and the names of several files
  ran past the bottom of the zone; they now keep to one line.
- A `ComboBox` that shows the icon of its value wrapped a long value over
  several lines inside the input. The value now stays on one line, ends in an
  ellipsis and shows whole on hover.
- A `DisplayField` showed a date, a time or a number as Python prints it, such
  as `2025-08-19 17:10:00+00:00`. It now shows it in the active time zone and
  locale format, as a `DisplayField` with `max_lines` already did.
- With `CsrfViewMiddleware` on, each change in a row of
  `formset.as_rows(save_url)` was refused with a 403, because the row posts
  no CSRF token. A page that extends `formwork/base.html` now sends the token
  in a header with each htmx request; see
  [Saving a row](formsets.md#saving-a-row) for other pages.
- In the admin, a `list_filter` entry naming a plain field (such as a `CharField`
  without `choices` or an `IntegerField`) rendered an unstyled text input with its
  label above it and matched only an exact typed value. It now renders a floating
  select of the field's distinct values, with an entry for empty values (`NULL` or
  `""`) under the admin's `empty_value_display` and facet counts, keeping the
  `?field=value` query parameter.
- `django_formwork.admin.paginator` emitted a deprecation warning on Django 6.2
  because it imported `cached_property` from `django.utils.functional`. It now
  uses `functools.cached_property`.

## 0.1.1 (2026-12-06)

### Fixed

- In a project with Django's `LoginRequiredMiddleware`, the admin's login page
  sent a signed-out visitor to `LOGIN_URL`, so nobody could log in to the
  admin, and a `LOGIN_URL` that named the admin's login redirected in a loop.
  The login page now opens without a login, as in Django's admin.

## 0.1.0 (2026-12-03)

### Breaking changes

- `ComboBoxMultiple` shows its values as chips instead of comma-separated text
  in the input. The box keeps the height of one input and hides the chips that
  do not fit behind a `+N` badge; with the focus, it lies over the fields below
  it and shows every chip. Enter, a comma, a paste and leaving the widget turn
  the typed text into chips. The field posts the same comma-separated value as
  before, so forms and views need no change. The value now comes from a hidden
  input with the field's name, and the input that the user types into keeps
  the `id` but has no name: a script or browser test that typed into
  `input[name=...]` must use the `id`. A narrow column keeps room for a chip of
  the longest suggestion. See [ComboBoxMultiple](widgets.md#comboboxmultiple).
- `page_links` and `PageLink` moved from `django_formwork.admin.paginator` to
  `django_formwork.pagination`, as the page layout's pager uses them too.

### Added

- A page layout for the pages of an app, in Jinja2: `formwork/base.html` has a
  top bar with the site's name, its links, a theme menu and the user's menu,
  and shows Django's messages as toasts. On a narrow screen the links go into a
  menu. A project adds a Jinja2 backend with the new
  `django_formwork.jinja.environment` to `TEMPLATES` and puts its name and
  links in its own `formwork/base_site.html` with the `brand()` and
  `nav_link()` macros. Page shells for a list, a form, a detail page and a
  dashboard extend it; the list shell shows a filter form and the pages of the
  list. See [Page Layout](layout.md).
- `ColorField` and its `ColorPicker`: a hex color typed into the input, or
  picked from a row of swatches, an area of saturation and brightness, a hue
  bar, or the screen through the browser's eyedropper where it has one. The
  field cleans the color to lowercase `#rrggbb`. `alpha=True` adds an opacity
  bar and takes `#rrggbbaa`. `swatches` sets the row. See
  [ColorPicker and ColorField](widgets.md#colorpicker-and-colorfield).
- `TimePicker` for a `TimeField`: a text input with lists of hours and minutes
  under it, plus a list of a.m. and p.m. for a 12-hour format. It shows the
  time in `TIME_FORMAT` or its own `format`, reads typed text, and posts
  `HH:MM`. `minute_step` sets the minutes the list offers. See
  [TimePicker](widgets.md#timepicker).
- `{% formwork_head "dist.css" %}` links the stylesheets and loads htmx, its
  alpine-compat extension, formwork's scripts and Alpine.js in the order they
  must run, in the versions formwork's tests run. It replaces the five tags of
  [installation step 5](../getting-started/installation.md#5-htmx-and-alpinejs),
  which still work for a project that serves htmx and Alpine itself.

### Changed

- A save of an admin list with `list_editable` loaded and rendered every row of
  the page again, and the browser then morphed all of them. Through htmx, the
  save now answers with the saved rows alone, and each takes its place in the
  list; the page's other rows don't load. A saved row that no longer matches
  the filters or the sort stays in its place until the list loads again. A
  failed save and a save without htmx work as before. A project that overrides
  `formwork_admin/change_list_results.html` keeps the `_wrap` and
  `_expandable` inputs of `#changelist-form`: the saved rows read the page's
  layout from them.
- An admin list measured its columns twice on load when its font loaded while
  the table was parsed, about 30 ms each for 100 rows. It now measures them
  once, after the table is parsed.

### Fixed

- A `ComboBox` that got the focus with text in it opened a list as short as
  the rows that text matched, and kept that height when the text was cleared,
  so the other rows scrolled in a box one row high. The list now grows back.
  A date picker that moved to a month with one more week grew the same way.
- A `ComboBox` in a table row sat a few pixels higher than the fields beside
  it and made the row taller. It now lines up with them. A `ComboBox` as narrow
  as its suggestions, as in a table column, cut off the end of the longest one,
  and more of it at the larger sizes. It now shows it in full.
- In a form with `data-formwork-dirty`, a changed `ComboBox` kept its grey
  border while the other changed fields took the accent color. It now takes
  the accent color too.
- A `Display` with `badges` showed a neutral item, a plain string or a
  `ChoiceLabel` without a `color`, as a soft neutral badge, whose text was
  nearly invisible in a dark theme. It now shows it as a ghost badge, as
  `Select` and the admin list do.
- A save of an admin list with `list_editable`, or of a table from
  `formset.as_rows()` in a form with `data-formwork-dirty`, wrote every row
  whose stored values differed from the page, so it reverted the changes that
  someone else saved after the page loaded and logged them as this user's
  changes. A row with an invalid stored value blocked the save even when the
  user did not touch it. The save now posts only the changed rows, and a
  changed row posts only its changed cells and names the others as unchanged:
  they keep their stored values, and a row with no changed cell is neither
  validated nor saved. A field that is not a model field, and every field of a
  new row, still posts and validates its value.
- Enter in a form of [Several forms on one page](forms.md#several-forms-on-one-page)
  saved the form twice: the browser fires `change` before the submit, and
  `hx-trigger="change, submit"` sent a save for each. The pattern now uses
  `hx-trigger="change"` and `hx-on:submit="event.preventDefault()"`. Change the
  attributes of forms that copied it.

## 0.1.0a5 (2026-11-28)

### Added

- `as_p()`, `as_ul()` and `as_table()` render formwork field groups instead of
  Django's plain markup, also for a plain `forms.Form` that `FormworkRenderer`
  renders. `as_p()` renders what `as_div()` does, and `as_table()` puts each
  label in a `<th>`. See [Layouts](forms.md#layouts).
- `field.as_control()` renders a field's widget and its error tooltip without
  the label, help text and fieldset, for a layout that shows the label
  somewhere else. The widget keeps the field's name as its `aria-label`.
- Every widget takes the DaisyUI size class of its component, `xs` to `xl`:
  `TextInput(attrs={"class": "input-sm"})`, `Select(attrs={"class": "select-lg"})`,
  `OTPInput(attrs={"class": "otp-sm"})`. Icons, suffixes, buttons and dropdown
  panels follow the size of the box. A theme's `--size-field` makes every
  widget denser or roomier, as it does DaisyUI's own fields. See
  [Sizes](widgets.md#sizes) and [Density](theming.md#density).

### Fixed

- `{{ formset }}` rendered its forms with Django's plain markup, without
  formwork's field groups. It now renders them as `{{ form }}` does.
- A DaisyUI tab made from a radio input, `<input type="radio" class="tab">`,
  lost its padding when checked and showed as a radio button. A `btn` made from a
  radio or checkbox input was wider than a `<button>` with the same label.
  Formwork's styles for plain radio buttons and checkboxes now skip inputs with
  the `tab` or `btn` class.
- `InputMask` dropped the `class` of its `attrs`. The class now goes on the box
  the user types in.
- `OTPInput` put the `class` of its `attrs` on its input, where `otp-sm` and the
  color classes had no effect. The class now goes on the `.otp` label, and an
  `otp-*` size replaces the default `otp-md sm:otp-lg`.
- `ClearableFileInput` ignored a class such as `file-input-sm` in its `attrs`.
  The class now goes on the visible row.
- `DatePicker` and `DateTimePicker` ignored a size class such as `input-sm`.
- The search and clear icons of `SearchInput` were 12px in a field group and
  16px outside one. They are 16px in both.

## 0.1.0a4 (2026-11-27)

### Breaking changes

- formwork needs Django 6.1. Projects on Django 6.0 can keep `django-formwork==0.1.0a3`
  until they upgrade Django.
- `DateRangeInput` and its `formwork/widgets/date_range.html` template are removed, so a
  form that uses `widgets.DateRangeInput` fails at import. `DateRangeField` takes
  Django's own `MultiWidget`, and two `DateInput`s in one show the same native inputs
  side by side:

  ```python
  period = DateRangeField(
      widget=forms.MultiWidget(
          [
              widgets.DateInput(attrs={"aria-label": _("From")}),
              widgets.DateInput(attrs={"aria-label": _("To")}),
          ]
      ),
  )
  ```

- A `Select`, `SelectMultiple`, `DatePicker`, `DateTimePicker`, `DateRangePicker` or
  `DateTimeRangePicker` starts its Alpine component on first use: a press, focus, a
  key, or its list opening. A script that calls `Alpine.$data()` on such a widget
  before then gets no component, and a write to its `data-value` or `data-selected`
  does not show until the widget starts. Dispatch `formwork:start` on the widget's
  root first, as the [widget reference](widgets.md#requirements) shows. If you
  override one of the widget templates, copy it again for the `data-formwork-lazy`
  attribute. Without it, the widget starts on load as before.

- `formset.as_rows()` renders the formset's management form. Remove a
  `{{ formset.management_form }}` that a template adds next to the table: the form
  counts would post twice, and Add another changes only the table's own.
- An overridden `formwork/tables/table.html` or `formwork/tables/row.html` gets a new
  context: `headers` and `rows` in place of `header_fields` for the table, and for a
  row its `cells` are the bound fields and `hidden` holds the hidden inputs.
  `form.row_cells()` is removed, and `form.get_row_context()` takes keyword arguments.
  Copy the templates again from the package, or extend `row.html` and override its
  blocks. `form.row_id` and `form.row_hidden_inputs` stay for hand-authored rows.
- `form.as_row()` without an argument renders a row that does not save. It no longer
  reads a `save_url` that an earlier `as_rows(save_url)` set on the form, so pass the URL:
  `form.as_row(save_url)`.
- A project template under `templates/formwork/` or `templates/django/forms/` no longer
  overrides formwork's or Django's form templates. Formwork's form, field, widget and
  table templates, and the admin's `formwork_admin/widgets/` templates, are Jinja2
  templates now, and `FormworkRenderer` renders them and Django's built-in widget
  templates with a Jinja2 engine of its own. To keep an override of a formwork template,
  convert a fresh copy of the package's template to Jinja2 and put it at the same path in
  the `jinja2/` directory of an app listed before `django_formwork`. Django's built-in
  widget templates cannot be overridden this way. The fresh copy has new context names,
  such as `widget.max_size_text` and `table.empty_text`, because `makemessages` finds no
  text in a Jinja2 `{% trans %}` block. `TEMPLATES` needs no `DjangoTemplates` entry for
  formwork, and `jinja2` moves from the `admin` extra to the package's dependencies.
- Code that rendered the option rows of a select with
  `formwork/widgets/select.html#option_list` fails with `TemplateDoesNotExist`. The rows
  are templates of their own, `formwork/widgets/partials/select_options.html`,
  `select_multiple_options.html` and `combo_box_options.html`, which each widget names in
  `option_list_template_name`.
- In a table, the selects of a column with the same choices in every row open empty if
  your project overrides `formwork/tables/table.html`, the admin's
  `formwork_admin/change_list_results.html`, `formwork/widgets/select.html` or
  `select_multiple.html`. Copy them again from the package: the table templates render
  `{{ option_lists }}` and `{{ cl.option_lists }}`, and the select templates leave out
  their option rows when `widget.options_template_id` is set.
- A button gave no sign that its request was on the way unless it had the `btn-loading`
  class. Now every `.btn` that sends a request shows a spinner until the response is in,
  and `btn-loading` is gone: remove it from your templates. The spinner takes the place
  of the button's icon; a button without one keeps its size and shows the spinner over
  its label. This covers htmx requests and form submits, htmx or native, and a menu item
  in a `.dropdown` spins the dropdown's trigger. The button carries `aria-busy="true"`
  meanwhile. A native submit that answers with a download leaves the page in place, so
  the spinner would never stop: give that button `btn-loading-none`, which keeps any
  button still. `btn-loading-dots`, `-ring`, `-ball`, `-bars` and `-infinity` still
  pick the animation.
- Field groups no longer get a top margin when they follow another field group. In a
  grid, that margin pushed every field after the first 8px down, so fields side by side
  did not line up, and in a flex or grid container with a gap it doubled the space. The
  element around the fields now spaces them. Stacked fields without one sit closer
  together, as in the admin. Add `grid gap-2` to keep the previous spacing:
  `<div class="grid gap-2">{{ form }}</div>`, or the classes on the `<form>` itself. A
  grid that removed the margin with `*:mt-0` can drop it.
- A page with section forms fails with `ImportError` or `TemplateSyntaxError`:
  `section_forms()`, the `{% formwork_sections_js %}` and `{% formwork_section %}` tags,
  `sections.js` and its `formwork-sections` htmx extension are removed, and with them
  `data-section-forms`, `data-send-changed` and `data-section-indicator`. Several forms
  on one page need no formwork API. Give each form a hidden input with its name in
  place of `{% formwork_section %}`, read that name in the view, and give the form
  `hx-trigger="change, submit"` and `hx-sync="body:queue all"`.
  [Several forms on one page](forms.md#several-forms-on-one-page) shows the view and
  the template. A tab that replaces the forms no longer waits for their saves on its
  own: give it the same `hx-sync` as the forms.

### Added

- A click on a table row can open details under it: HTML that the row's object gives,
  such as the latest replies to a ticket. A formset method `row_details(form)` gives the
  rows of `formset.as_rows()` their details, and an admin method `row_details(request,
  obj)` those of the list. With `@admin.slot(lazy=True)`, the details load when the
  pointer rests on the row or the row is clicked, and the row opens after they are in.
  The row gets a chevron in a last column, and a click on its inputs, links or buttons
  does not open it. The details never change the widths of the columns. See
  [Formsets](formsets.md) and [Row details](admin.md#row-details).
- `max_lines` on `DisplayField`, the `Display` widget and `@admin.display` cuts a long
  value to that many lines, from 1 to 10, with a `[more]` toggle for the rest, as help
  texts have. It applies in the field's box, in a cell of `formset.as_rows()`, in an
  admin list column and in a read-only field of the change form. The toggle shows only
  when the value overflows. The admin's history list cuts its Changes column to three
  lines.
- `MultipleFileField` for several uploads in one field. A plain `FileField` with a
  `multiple` `FileDropzoneInput` failed validation with "No file was submitted" as soon
  as a file was picked. `MultipleFileField` uses that drop area by default and cleans to
  a list of files.
- `DateRangePicker`: a start and an end date in one control, typed or picked in a
  calendar with two months side by side. The days between the two picks fill in, and the
  footer counts them. A typed date can be in the format the input shows, in a
  `DATE_INPUT_FORMATS` format or ISO, and month names can be short or lowercase.
  `presets=True` adds Today, Past 7 days, This month and This year buttons, and a
  function of today gives other ranges. `choices` adds options that are not a range,
  such as No date, posted as a third value. `DateTimeRangePicker` adds a start and an
  end time under the calendar.
- `DateTimeRangeField`, which cleans to a `DateTimeRange(start, end)` of two datetimes
  and uses `DateTimeRangePicker`.
- `DateTimePicker`: a day and a time in one text input for a `DateTimeField`, picked in a
  calendar with a time input under it, with Now, Clear and Done buttons. The input shows
  `SHORT_DATETIME_FORMAT` or the `format` you pass and reads typed text in that format
  and in `DATETIME_INPUT_FORMATS`. A hidden input posts `YYYY-MM-DDTHH:MM` in the
  current time zone, which `DateTimeField` reads as it is.
- `ClearableFileInput`: a file upload in one row, as high as a text input. It shows the
  stored file as a link with an icon for its type, a Browse or Replace button, and a ×
  button that clears the stored file, with a second button to keep it before the save.
  It posts the same fields as Django's widget, so `widget=widgets.ClearableFileInput`
  is the only change a form needs.
- `Select` and `SelectMultiple` take `badges=True`, which shows each option as a badge in
  the `color` of its `ChoiceLabel`, in the list and in the closed trigger. The admin
  sets it for a field with `choices`, so a form's select and a list filter show a
  value as the list's column does, in the colors of `list_badges`.
- `Select` and `SelectMultiple` take `search_label`, a `callable(obj, **params)` that
  labels the rows of a server search, so a search that several fields reuse can label
  its rows by the params of each field.
- `Select` and `SelectMultiple` take `counts`, a mapping of option values to numbers.
  Each option shows its number in a badge at the end of the row, as a faceted filter
  does, and an option with 0 is dimmed.
- `data-formwork-dirty` marks a changed field outside a fieldset, such as a widget in a
  table cell: put `data-formwork-field` on the element around it. A field that the
  server renders with `data-formwork-changed` stays marked, so the page can start from
  posted values after a failed save. The form sends a `formwork:dirty` event with the
  number of changed fields. See [Forms](forms.md#changed-field-highlight).
- After a failed save, a form with `data-formwork-dirty` keeps the marks on the fields
  the user changed, also on a field with an error, so the count includes them and
  leaving the page still asks first. The error color covers the accent. Formwork's
  field template sets `data-formwork-changed` on each changed field, except a file
  field. If you override `formwork/forms/field.html`, copy it again.
- `--formwork-dirty-color` and `--formwork-dirty-content` set the color of the
  changed-field marks, accent by default. See
  [Forms](forms.md#changed-field-highlight).
- `django_formwork.admin` (experimental): a Django admin on formwork forms,
  django-filter, htmx and Jinja2, styled with DaisyUI. It keeps the options, hooks, URL
  names and permissions of `django.contrib.admin`, so an `admin.py` ports by importing
  `from django_formwork import admin`. Install it with `django-formwork[admin]` and see
  [Admin](admin.md) for the setup. A list exports to CSV, Excel or JSON, and a long list
  exports in a background task, so run `migrate` after you add the app. With
  `import_formats` set, a list also imports CSV, Excel or JSON files: a preview shows
  the new, changed and invalid rows before anything is saved. Columns that do not fit
  the width of a list hide behind a button that shows them all. A long list scrolls with
  the page, and its toolbar and header stick under the top bar. In a list with `list_editable`, a field
  shows its box only in the row under the pointer or with the focus, so the list reads
  as a table, and a changed cell shows in the accent color. The toolbar above the table
  counts the changes and saves or discards them. A cell's error shows in a tooltip, here
  and in a `TabularInline`, so a failed save keeps the height of the rows. With
  `django.contrib.auth` installed, the admin has pages for users and groups, with the
  password page of Django's user admin. A list's first three filters follow its search
  box in one row, and a More menu holds the others and Clear all filters. The Export
  menu and the add button end that row, next to the list. A Show counts switch
  in that menu shows the number of rows for each filter option, as `show_facets` does in
  Django. Dates are
  typed in the language's first `DATE_INPUT_FORMATS`, in a calendar dropdown, and a
  datetime field picks its day and time in one calendar, typed in the first
  `DATETIME_INPUT_FORMATS` without the seconds. The buttons next to a relation add a row
  or change the chosen one in a dialog, where Django's admin opens a popup window. A
  `form` must subclass `FormworkModelForm`, and a system check names one that does not.
  Django's admin widgets on a `form` render as formwork's. An inline shows its saved
  rows in pages of `per_page`, 10 in a table and 5 in a stack by default, with a pager
  next to Add another. The rows of a list or an inline load the choices of a relation
  once for all rows. A form or formset that can change them per row needs
  `share_choices`, which system check `formwork_admin.E504` reports. The rows of a page
  load a relation that they read with one query for all rows, through Django's
  `FETCH_PEERS` fetch mode, which `fetch_mode` on an admin or an inline changes.
  `list_select_related` is not needed and not read. `annotate` on `@admin.display`
  computes a column's count or sum for the rows of the page only, where an annotation
  in `get_queryset()` computes it for every row that the filters keep. Generic inlines
  come from `django_formwork.admin.contenttypes`.
  A `class Media` on an admin or an inline loads its files, without Django's jQuery. `@admin.action` takes Django 6.1's `location` and
  `description_plural`, and the change form shows its actions in an
  Actions menu. The other ways to save sit in a menu next to Save, and the way an add or
  change form of a model was last saved becomes its main button. The delete pages group
  the related objects per model and list the first few of each, and they build the name
  and link of the listed objects only. A list that the search
  or the filters leave empty offers to clear them. The change form shows the history of
  the object next to its fields, with the values before and after each change. The admin
  keeps that history in its own table, so it does not need `django.contrib.admin`, and
  with `history = PghistoryHistory()` on the site it reads the events of
  django-pghistory. Each model also gets a history list of all changes of its rows,
  with filters and the export, which `history_admin` sets up with a `HistoryAdmin`
  subclass. The recent actions on the dashboard list each object once, with what
  its saves changed. The toolbar above a list's table holds the selected count, the
  actions and the save, and stays in view while the list scrolls. `list_top` and `list_bottom` methods
  show HTML of their own above and under a list, such as counts or a chart, and
  `change_top` and `change_bottom` do the same on a change page.
  `@admin.slot(lazy=True)` loads a slot after its page, with a skeleton until then.
  A button next to a list's title hides its top slot and shows it again. The session
  keeps the choice for each list, and a hidden slot does not run.
  With `choice_description` on a model's admin, the dropdown of every relation to that
  model shows those values under each row's name, such as a job title and a department
  under an employee.
- A widget can put links at the end of its field's label row, for example a Generate link
  next to a slug, with a `label_links(name, value, renderer=None)` method that returns
  HTML. The field template renders them after the label, not inside it, so they stay out
  of the field's accessible name. The admin puts a relation's Edit and Add links there.
- `formset.as_rows()` edits a whole formset in one table, as the admin's tabular inline
  does. Add another appends a row from the formset's `empty_form`, a new row has Remove,
  and with `can_delete` a saved row has a Delete toggle that fades the row and strikes it
  through. A required column has a red asterisk, and the help text shows in a tooltip on
  the column's header. A cell keeps its errors in a tooltip under the widget, so an
  invalid row keeps its height, and a changed cell shows the marks of
  `data-formwork-dirty`. `can_add = False` on the formset class removes Add another, and
  `as_rows(flush=True)` lays the table out to the edges of a card. The rows need
  `tables.js`, which `{% formwork_js %}` and `{{ formset.media }}` load. With a
  `save_url`, each row still saves by itself, without Add another, Remove or Delete.
  A formset method `row_url(form)` links each row to its own page.
  See [Templates](formsets.md#templates).
- `DisplayField` shows a value that a form never posts: a field, a method, a property or
  an annotation of the form's instance, or a function of the instance. It renders with
  the `Display` widget, and as text in a cell of `formset.as_rows()`. The field reads its
  value when the page renders it, so an annotation that the view adds after the post
  shows. A post that names the field changes nothing, because formwork's forms leave it
  out of `cleaned_data`. See [DisplayField](forms.md#displayfield).
- An admin list renders the `Select`, `SelectMultiple`, `ComboBox`, `ComboBoxMultiple`,
  `DatePicker`, `DateTimePicker`, `DateRangePicker` and `DateTimeRangePicker` of each
  saved row of its editable columns as a stub: the closed widget with its value. When the
  pointer rests on a stub, or the stub takes the focus or a press, the full widget loads
  from the new `cells/<field>/` view (URL name `<app_label>_<model_name>_cell`) and takes
  over the focus, the typed text and the press. The view builds the row with the list's formset, so the row keeps
  the choices that a hook gives it. After a failed save, only the fields with an error
  render in full. `list_editable_stubs = False` on the `ModelAdmin` renders the full
  widgets. The saved rows of a `TabularInline` render the same stubs on a change form,
  also for a relation field next to its add and change buttons. They load from the new
  `<object_id>/cells/<field>/` view (URL name
  `<app_label>_<model_name>_change_cell`); `stubs = False` on the inline renders the
  full widgets. Outside the admin, `formset.as_rows(cell_url=...)` renders the same
  stubs, with the new `FormworkCellMixin` as the view behind `cell_url`. Tests that read
  the options of a select in a list or an inline from the rendered page request the cell
  instead, or turn the stubs off. See
  [Widgets that load on use](admin.md#widgets-that-load-on-use) and, for `as_rows()`,
  [Widgets that load on use](formsets.md#widgets-that-load-on-use).
- `makemessages` reads a template in a `jinja2` directory with Jinja's parser, so it
  collects the text of the admin's pages and of your own Jinja2 templates. Django's
  command reads every template with the Django template lexer, which finds no text in a
  Jinja2 `{% trans %}` block or in a `_()` call with arguments. See
  [Translations](../getting-started/installation.md#translations).
- The browser asks before it leaves a page while a save waits in an htmx
  `hx-sync="... queue all"` queue, which would otherwise never send it. A save that is
  on its way finishes on the server and leaves without asking. `formwork-core.js` does
  this on every page that loads it.

### Changed

- Saving a model formset ran one query per row to find the row of its posted primary
  key, one per row and many-to-many field for the values the form starts from, and two
  per row and foreign key to find and check the posted row. A Formwork formset now runs
  each of them once for all rows: an admin list of 100 rows with two relation columns
  saves with 8 queries instead of 404. See [Formsets](formsets.md#loading-the-rows).
- A select whose option labels read a relation, such as
  `f"{city.name} in {city.region}"` in `label_from_instance`, ran one query per option.
  `Select`, `SelectMultiple` and the server search of every dropdown now load the rows
  with Django's `FETCH_PEERS` in place of the default `FETCH_ONE`, so the relation loads
  for all rows with one query. A queryset that sets another fetch mode, such as
  `FETCH_RAISE`, keeps it.
- Style recalculations in Chrome were slower than needed: formwork.css copied DaisyUI's
  input rules seven times, and Chrome tries some of them on every element of the page.
  The `DatePicker`, `DateTimePicker`, `DateRangePicker`, `InputMask`, `ComboBox` and
  `ClearableFileInput` now share one copy through a `formwork-input` class in their
  templates, and a full restyle of a large admin list takes about a fifth less time. If
  you override one of these templates, copy it again.
- `DateRangeField` shows one control with a range calendar instead of two native date
  inputs. It posts the same `<name>_0` and `<name>_1` ISO dates, so views and tests that
  post the form need no change. Browser tests that fill the two inputs do. To keep the
  native inputs, pass the `MultiWidget` from Breaking changes.
- The `DatePicker` calendar is larger and has a month and a year view, Today and Clear
  buttons and arrow-key navigation. The week starts on `FIRST_DAY_OF_WEEK` instead of
  Sunday. The picked day is filled in the primary color, and today's number is in
  primary text. The panel opens in the top layer, so a container with hidden overflow
  no longer clips it. If you override `formwork/widgets/date_picker.html`, copy it
  again.
- `ImageDropzoneInput` looks like `FileDropzoneInput` again: the same dashed area,
  height, "Drag and drop an image here or browse" prompt and round × remove button. The
  "Upload Image" button is gone, since a click anywhere on the area opens the file
  picker, and a click on the preview picks another image. The preview has a thin border,
  so a white image shows its edge, and the checkerboard behind transparent images is
  lighter. If you override `formwork/widgets/image_dropzone.html`, copy it again.
- Django's own `ClearableFileInput` took four lines: the stored file name, the clear box,
  "Change:", and the file input. It takes two now: the file name and a
  smaller clear box, and the file input under the name. If you override
  `formwork/forms/field.html`, copy it again.
- `FileDropzoneInput` shows an icon for the type of the picked file, such as a PDF,
  a spreadsheet or an image, where it showed the same file icon for every file. If you
  override `formwork/widgets/file_dropzone.html`, copy it again.
- A focused input, select or textarea draws its border and focus ring in the primary
  color, like its floating label. DaisyUI draws them in the text color, so focus showed
  as a black or white ring. This covers the built-in widgets and `.input`, `.select` and
  `.textarea` written in your own markup. A color modifier such as `input-error` or the
  accent of a changed field still wins.
- A link in a field's help text or error message is underlined. Tailwind's preflight
  showed it as plain text.
- With `data-formwork-dirty`, a changed group of checkboxes or radio buttons marks only
  the options whose checked state changed. Every option of the group took the accent
  color. A radio change marks the old and the new option. After a failed save, the
  field template sends the first checked options in `data-formwork-initial`, so checking
  them again drops the marks. If you override `formwork/forms/field.html`, copy it again.
- A `Select` or `SelectMultiple` with a server search loads its first page when its list
  opens, and shows a spinner until the rows arrive. The page held those rows from the
  start, so a form with many such selects was large and slow to start: on an admin list
  with 100 editable rows the HTML went from 3.9 MB to 2.9 MB. A list that fits one page
  keeps its rows in the page and filters them in the browser, and a selected option past
  the first page still comes with the page. The search endpoint takes `page_only=1` for
  this request, which leaves out the "more results" hint. The spinner row is
  `formwork/widgets/partials/pending_rows.html`. Tests that read the rows of a long list
  from the rendered page open the list first, or request the endpoint.
- The row that clears a `Select` or `SelectMultiple` with `allow_clear` shows the
  widget's placeholder in muted text, the way the empty control shows it. It showed
  Django's blank label, which Django 6.1 changed from "---------" to "- Select an
  option -" and which also widened the control. A field's own `empty_label`, such as
  "Unassigned", still shows as is. The admin's optional choice fields and relations get
  the placeholder. If you override `formwork/widgets/select.html` or
  `formwork/widgets/select_multiple.html`, copy it again for the muted row.
- An empty floating `Select` with `allow_clear` shows the label of its clearing row when
  the field sets one, such as an `empty_label` of "Unassigned". It showed "Select…",
  which it still shows for Django's blank label.
- The end of a long `Select`, `SelectMultiple` or `ComboBox` list shows a "Load more"
  row in the style of the option rows. The info alert with "Showing the first 20
  matches. Keep typing to narrow them down." and its button made a narrow dropdown
  wrap over three lines and widened it. The `shown` count is gone from the context of
  `formwork/widgets/partials/more_results_hint.html`; if you override that template,
  copy it again.
- A form with a `Select` or `SelectMultiple` that searches on the server renders faster
  when the list is longer than one page. The widget labels only its selected rows,
  because the browser loads the first page when the list opens. A
  `label_from_instance()` that counts its calls sees fewer of them.
- An admin list with editable columns was slow to render: the example Event list, 100
  rows with six editable columns, took about 390 ms on the server and sent 3.0 MB of
  HTML. The Jinja2 templates bring it to 240 ms. With the stubs from Added it takes
  110 ms and sends 0.65 MB, with the same seven queries.
- `formset.as_rows()` ran one query per row for each `Select`
  or `SelectMultiple` of a relation that lists all its choices: 100 rows with three such
  columns ran 203 queries. The rows now list the choices once, with 7 queries, and render
  in 207 ms instead of 282 ms. Rows whose form or formset defines a hook that can give a
  row choices of its own, such as `__init__` or `get_form_kwargs`, or whose field has a
  callable `limit_choices_to`, keep their query per row. In the admin, `share_choices`
  decides as before.
- A `DatePicker`, `DateTimePicker` or range picker translates its month and weekday names
  once per language, not once per widget, which saves about 12 ms on 100 rows.
- The selects of `formset.as_rows()`, of a tabular admin inline and of an editable admin
  list repeated every option in every row. A column whose rows list the same choices now
  renders them once, in a `<template>`, and each row's list copies them when it first
  opens. 100 rows with three such columns render in 122 ms instead of 205 ms and send
  2.0 MB of HTML instead of 5.3 MB. A column of a relation qualifies when its rows share
  their choices, as in the entry above. A column of fixed choices qualifies unless the
  form or formset has a hook that can change them. A list longer than one page, which
  loads from the server search, a stub and the row of Add another keep their own options.
- The hidden copy of the option labels that sizes a `Select`, `SelectMultiple` or
  `ComboBox` is one line of text per label, where it was one element per label. The
  widths stay the same, and the example Event list has 12% fewer elements for the
  browser to lay out. A badge select keeps one element per label. Overrides of
  `formwork/widgets/select.html`, `select_multiple.html` and `combo_box.html` keep
  working.
- An admin list renders about 36% faster and `formset.as_rows()` about 35% faster, with
  the same HTML. The example Event list takes 70 ms instead of 109 ms, and 100 rows with
  three select columns take 80 ms instead of 123 ms. The admin list's rows write out their
  cells, where extending `formwork/tables/row.html` copied the template's context for each
  cell's blocks. A column of checkboxes, of number inputs, or of selects whose rows share
  their choices renders the cell of each value once and puts in each row's name and stub
  URL, so a `get_context()` override of the widget runs once per value, not once per row. The forms of one form class share the
  `ChoiceLabel`s of their choices instead of each copying them.
  Formwork's Jinja2 environments read a key of a dict without trying an attribute of that
  name first, and copy their globals once per template instead of twice per render. The
  select stubs of a column label a selected row once for all rows that hold it, so a
  `label_from_instance()` that counts its calls sees fewer of them.
- The admin list's save button says Save, as on the change form, where a wide list said
  Save changes.
- The admin list's toolbar lost its rounded corners while it stuck under the top bar, and
  sat flush against it. It now keeps its corners and a small gap under the top bar, and
  the rows pass out of sight in that gap.
- The admin list's values are 14px, the size of the text in its editable fields. They
  were 12px, so a row with fields and a row of plain values used two sizes. The column
  headers stay 12px, and the rows keep their height.
- In Chromium, a morph swap of a formwork table restyled a whole row for each value it
  wrote into that row. Two rules found a row with details through `tr:has()`, which made
  every row an anchor for the browser's `:has()` checks. The row templates mark such a row
  with `data-has-details` now. If your project overrides `formwork/tables/row.html`, copy
  it again or add the attribute to the `<tr>` of a row with details; without it, that row
  shows a line above its details and the default cursor.
- The admin list keeps its box, `#changelist-results`, across a sort, a filter and a page
  change. The box had a new id for each query, so the morph moved the toolbar, the form
  and the footer into a new box, and Chromium restyled every row. A hidden marker in the
  box, `#changelist-state-…`, is new for each query instead and starts the new selection.
  If your project overrides `formwork_admin/change_list_results.html`, copy it again.
  With the row marker above and the open htmx fix (#4233) and DaisyUI fix (#4897), a sort
  of the example project's event list spends 140 ms on style where it spent 200 ms. With
  htmx 4.0.2 and DaisyUI 5.8.1, each swap still restyles the whole page, so the time
  stays the same there.
- After a sort, a filter or a page change, the admin list restyled every cell two more
  times while it measured its columns. The measure rewrote the rules that pin the first
  columns, and Chromium restyles every cell for a change to them. It now leaves those rules
  alone and measures with rules that reach only the table and its toggle. The rule that
  sets badges and checkboxes on a row's line no longer names the row's `data-pk`, which
  a sort rewrites in each row. A sort of the example project's event list spends 112 ms on
  style where it spent 144 ms, or 294 ms where it spent 320 ms with htmx 4.0.2 and
  DaisyUI 5.8.1. If your project overrides `formwork_admin/change_list_results.html`, copy
  it again or add `id="changelist-col-toggle"` to the toggle's header cell; without it,
  the last column that shows can reach under the toggle.
- Each select stub of an editable list or a tabular inline held a hidden copy of the
  labels of all options, which makes a select as wide as its longest option. When the
  rows share their choices, the first stub of the column holds the labels and the column
  is as wide for the other rows. An option with an icon widens its own row alone, so with
  such an option each stub keeps the labels. The example project's event list is 58 KB
  smaller and spends 12 ms less on style when it loads, or 20 ms less with htmx 4.0.2
  and DaisyUI 5.8.1. If your project overrides `formwork/widgets/select_stub.html` or
  `formwork/widgets/select_multiple_stub.html`, copy them again.

### Fixed

- In a table from `formset.as_rows(save_url)`, a change made while the row's save ran
  and another change of the row waited for it was never saved, although the row kept
  showing it: htmx keeps one waiting request and dropped the later one. A row now
  queues every save and sends each change at once instead of 400 ms later. If you
  override `formwork/tables/row.html` or write the rows yourself, give the `<tbody>`
  `hx-trigger="change"` and `hx-sync="this:queue all"`.
- A `DatePicker` or `DateTimePicker` in a table widened its column while the user typed,
  and a native `<select>` resized its column when its value changed: both took the
  width of their value. A date input is now as wide as the widest date its format
  writes, or its placeholder, and a native select is as wide as its widest option. If
  you override `formwork/widgets/date_picker.html`, `date_time_picker.html` or their
  `_stub.html` templates, copy them again.
- The list of a `Select`, `SelectMultiple` or `ComboBox` changed its width while it was
  open: a search that hid the widest option narrowed it, and the options that a server
  search or Load more brought in could widen it. An open list now keeps the width it
  opened with, and long options wrap, also in an admin list cell. A list that the server
  searches is 20rem wide, or as wide as its trigger. If you override
  `formwork/widgets/select.html`, `select_multiple.html` or `combo_box.html`, copy them
  again.
- The rows of `formset.as_rows()` had no line between them, because a table with
  separate borders paints no border of a `<tbody>`. The first cells of each row now
  draw it. If you override `formwork/tables/row.html`, copy its `row_attrs` again.
- An admin list without a toolbar, such as the history list, drew its header row's color
  in square corners over the card's rounded ones. The rows' box now clips to its rounded
  corners.
- An input inside a DaisyUI `<label class="input">` wrapper, such as a search field with
  an icon, drew a second border and padding inside the wrapper. Formwork's input styles
  now skip inputs inside the wrapper, and the wrapper takes the error border when its
  input is invalid.
- After a click on an option of a `SelectMultiple`, the focus left the widget for the
  page. Escape no longer closed the list, and the arrow keys no longer moved through
  it. The focus now stays in the widget. If you override
  `formwork/widgets/select_multiple.html`, copy it again.
- A click on the calendar button of a `DatePicker` left other dropdowns open, such as a
  `Select` or the calendar of a second `DatePicker`, so two panels could overlap. If you
  override `formwork/widgets/date_picker.html`, copy it again.
- A `size-*` class on an icon, such as `<i class="icon icon-x size-4">`, had no effect.
  Formwork's fallback size for icons was outside the cascade layers, so it beat every
  Tailwind utility. It is in `@layer base` now.
- The days of a `DatePicker` calendar sat at the left edge of the panel when the panel
  was wider than one month. They are centered now. If you override
  `formwork/widgets/partials/calendar.html`, copy it again.
- The × button of a `SearchInput` took clicks while the field was empty. It is dimmed
  and disabled until the field has text, also after an htmx swap changes the value.
- The × button in the search field of a `Select` or `SelectMultiple` dropdown cleared
  the search only on a mouse click. Enter and Space on it did nothing. If you override
  `formwork/widgets/partials/dropdown_search.html`, copy it again.
- The buttons inside a field showed no focus ring when reached with Tab: the × button
  of `SearchInput`, the reveal button of `PasswordInput`, the arrows of
  `StepperNumberInput` and the calendar button of `DatePicker`. Each draws a ring around
  its icon now. If you override `formwork/widgets/search_input.html` or
  `formwork/widgets/password_input.html`, copy it again.
- `DatePicker(format="%d.%m.%Y")` keeps its format after a pick in the calendar. The
  input showed `13.07.2026`, and a click on a day changed it to `2026-07-13`. A date in
  the widget's format also validates where the language has no such input format: on
  an English page, an unchanged `13.07.2026` failed with "Enter a valid date." The
  widget reads its format back and hands the field an ISO date. If you override
  `formwork/widgets/date_picker.html`, copy it again for the new `data-format`.
- The error icon next to a `pattern_hint` was blank after `manage.py formwork install`
  fetched Lucide 1.68 or later, which renamed `circle-alert` to
  `circle-exclamation-point`. The hint uses the new name. Run `formwork install` again
  if your icon set is older than 1.68. If you override
  `formwork/widgets/partials/pattern_hint.html`, copy it again.
- The label of a `RadioSelect`, a `CheckboxSelectMultiple` or a `MultiWidget` sat 4px
  higher than the label of a field next to it in the same row. The two line up now.
- After an htmx morph, a checkbox, a radio button, a native `<select>` or a text field
  kept the state that a click, typing or a script had given it, even when the server
  rendered another one. A list that gained a choice could show the wrong choice as
  checked and post it, and a field the server answered empty kept the typed text. The
  morph now applies the server's state to every control except the focused one, also
  where the server's HTML for the field is the same as before. A control that the user
  changed after the request collected the form keeps its value too, an `InputMask`
  included, so an autosave answer does not undo an edit that the next save carries.
- An htmx morph of the form, such as an autosave, disturbed the dropdown of a `Select`,
  `SelectMultiple` or `ComboBox`. It replaced the results of a search through
  `search_url` with the options of the form's own render, dropped the option that the
  arrow keys had highlighted, and rebuilt the option rows and the hidden inputs of a
  `SelectMultiple`. When the server sends back the same choice, the dropdown now stays
  as the user left it. If you override `formwork/widgets/select.html`,
  `formwork/widgets/select_multiple.html` or `formwork/widgets/combo_box.html`, copy it
  again.
- A `RadioSelect` or `CheckboxSelectMultiple` inside a wrapper widget, one that holds it
  in its `widget` attribute like Django admin's `RelatedFieldWidgetWrapper`, rendered
  without the stacked choice list. `BoundField.widget_type` names the wrapped widget
  now.
- With `data-formwork-dirty`, a field kept its changed mark after an htmx morph of an
  element around the form, such as the page content, even when the server sent the
  saved value back. The marks compared against the values from before the morph. They
  now start again from the values the server sent.
- With `data-formwork-dirty`, a changed `ToggleInput` showed no mark, most visibly
  when it was turned off: DaisyUI's `toggle` class in its markup won over the changed
  color. The switch now takes the changed color, on or off.
- In a dark theme, the dropdown of a `Select`, `SelectMultiple` or `ComboBox` showed no
  hover on an option and no mark on the option the arrow keys reached. The option took
  `base-200`, which DaisyUI's dark theme draws almost like the panel. It now mixes 10%
  of `base-content` into the panel, as DaisyUI's menu does.
- In Chromium-based browsers, inside a focusable element such as a
  `<main tabindex="-1">` for a skip link, a press on the scrollbar of a `Select` or
  `SelectMultiple` closed the list, so the list could not be scrolled with the mouse. A
  press on an empty part of a `DatePicker` calendar closed the calendar too. The
  browser moved the focus to the element around the widget, and the widget took that
  for a move to another control. The panels stay open now, and a list keeps the focus
  in its search field. If you override `formwork/widgets/select.html` or
  `formwork/widgets/select_multiple.html`, copy it again.
- A form with many selects or date pickers, such as a formset with a hundred rows, froze
  the page for seconds while it loaded. Each option row of a `Select`, `SelectMultiple`
  or `ComboBox` had four Alpine bindings, and each date picker built its calendar on
  load. Each binding cost more the more controls the form held, because the browser
  drops its index of the form's controls after every change to the form. The rows
  of a list now share one effect, and a date picker builds its calendar when it first
  opens. With the lazy first page under Changed and the start on first use under
  Breaking changes, an admin list with 100 editable rows went from 7.9 s of script on
  load to 0.06 s. If you override
  `formwork/widgets/select.html`, `formwork/widgets/select_multiple.html`,
  `formwork/widgets/combo_box.html` or `formwork/widgets/partials/calendar.html`, copy
  it again: the row helpers `matches()`, `isHighlighted()`, `optionClass()` and
  `optionId()` are gone.
- A `Select` or `SelectMultiple` with `badges=True` showed its badge 1.4px below the
  middle of the line, so in an admin list it sat lower than the values beside it. The
  badge now sits on the line's middle.

## 0.1.0a3 (2026-11-06)

### Breaking changes

- **Widget, search and setup rework.** Every project needs code changes for this
  upgrade. Rename the widgets, move server-side search onto the widget, add
  `"django.forms"` to `INSTALLED_APPS`, and load htmx's alpine-compat extension. If you
  override formwork templates, copy them again from the new paths.
    - Rename the widgets: `SearchSelect` → `Select`, `MultiSelect` → `SelectMultiple`,
      `ComboBox(multiple=True)` → `ComboBoxMultiple`, `Toggle` → `ToggleInput`,
      `PasswordReveal` → `PasswordInput` (the show button is on by default,
      `reveal=False` drops it), `InputNumber` → `StepperNumberInput`, `FileDropZone` →
      `FileDropzoneInput`, `ImageDropZone` → `ImageDropzoneInput`. `ComboBox` takes
      `ChoiceLabel` suggestions in place of its `icons=` and `descriptions=` dicts.
    - Rename the Alpine components: `formworkSearchSelect` → `formworkSelect` and
      `formworkMultiSelect` → `formworkSelectMultiple`. `OTPInput` renders one input with
      `length` slots and needs no JavaScript.
    - Rename the templates: `django/forms/formwork.html` → `formwork/forms/div.html` and
      `django/forms/formwork_field.html` → `formwork/forms/field.html`. Each widget
      template is named after its widget module: `search_select.html` → `select.html`,
      `multi_select.html` → `select_multiple.html`, `input_number.html` →
      `stepper_number.html`, `password_reveal.html` → `password_input.html`,
      `drop_zone.html` → `file_dropzone.html` and `image_upload.html` →
      `image_dropzone.html`. The dropdown root classes are `formwork-select` (was
      `search-select`), `formwork-select-multiple` (was `multiselect`) and
      `formwork-combobox` (was `combobox`), so update CSS that targets the old classes.
    - `FormworkRenderer` is a `TemplatesSetting` renderer, so a template in your
      project overrides the formwork one. It needs `"django.forms"` in
      `INSTALLED_APPS` and a `DjangoTemplates` backend that finds app templates. See
      [Installation](../getting-started/installation.md).
    - A `Select`, `SelectMultiple`, `ComboBox` or `ComboBoxMultiple` searches on the
      server when it gets `search_queryset`, a callable that takes the request and returns
      the rows. `search_fields` names the columns to match, and `search_decorator` (an
      auth decorator, or `None` for a public search) is required. A `FormworkForm` or
      `FormworkModelForm` class registers the search when Python creates it, and the app
      imports the `forms` module of every installed app at startup. The endpoint returns
      20 rows, the dropdown adds a "Load more" button, and no `COUNT` query runs.
      `search_ranked=True` orders matches by quality on PostgreSQL (pg_trgm) and raises
      `ImproperlyConfigured` on other databases. `search_key` with `search_params` reuses
      one registered search for fields built in `__init__`. `FormworkSearchView` is
      final, and an anonymous request for an unknown key redirects to `LOGIN_URL`. See
      [Server-side search](views.md#server-side-search).
    - Load htmx, then `dist/ext/hx-alpine-compat.min.js`, then `{% formwork_js %}`,
      then Alpine with `defer`. Without alpine-compat a morph strips the state that
      Alpine bindings wrote into the page. An `htmx.config.extensions` whitelist must
      list `alpine-compat` and `formwork-morph`, plus `formwork-sections` on a page with
      section forms. A morph cannot open or close a `<details>` or `<dialog>`, because
      `open` is in `htmx.config.morphIgnore`.
    - The Jinja2 support is removed (`FormworkJinja2Renderer`, `FormworkJinja2Form`,
      `FormworkJinja2ModelForm`, `formwork_jinja2_environment` and the `jinja2/`
      templates). So are the `search_choices_<field>` form methods,
      `FormworkAutoSearchView` and the `widget_type` tokens, and
      `FormworkModelChoiceField`, `FormworkModelMultipleChoiceField` and
      `FormworkModelChoiceIterator` with the `icon_from_instance` and
      `description_from_instance` arguments of the fields. Return a
      `ChoiceLabel` from a plain `ModelChoiceField.label_from_instance()` instead.
      `ChoiceLabel` lives in `django_formwork.widgets.select`, and you can import it from
      `django_formwork` and `django_formwork.widgets`.
    - The new widgets are `SuffixNumberInput`, `DateInput`, `DateRangeInput` with
      `DateRangeField` and `DateRange` (in `django_formwork.fields`, and importable from
      `django_formwork`), `Display` for read-only values, `CardRadioSelect`,
      `CardCheckboxSelectMultiple`,
      `CheckboxInput(text=...)`, `CheckboxSelectMultiple(columns=...)`,
      `ComboBoxMultiple` and `PatternHintMixin`. `TextInput` takes `input_type=`,
      `Textarea` takes `floating=`, and `SearchInput` takes `show_spinner`, `show_clear`
      and `filter_items`. `Select` and `SelectMultiple` take `allow_clear` and
      `floating`. See [Widgets](widgets.md).
    - `section_forms()` and the `{% formwork_section %}` tag let several forms on one
      page autosave their own fields of one row. Load `{% formwork_sections_js %}` after
      htmx on those pages, and give each form
      `hx-sync="closest [data-section-forms]:queue all"`. See
      [Section forms](forms.md#section-forms).
    - `Meta.mandatory` marks a field that a save accepts empty but a later step needs.
      Its label gets the red `*` and its widget gets `aria-required`, as on a required
      field. A string in place of a list, or a name that is not a field of the form,
      raises `ImproperlyConfigured` when Python creates the form class.
    - Every string formwork shows goes through Django's translation functions, plurals
      included. Formwork ships no catalog, so run `makemessages` in your project. The
      JavaScript reads its texts from `data-*` attributes and needs no JavaScript
      catalog. The CSS takes the `[more]`/`[less]` label of the help-text toggle from the
      `data-more` and `data-less` attributes of its `<summary>`, so an override of
      `formwork/forms/field.html` must keep them.
    - Some widgets look different. `error_display = "auto"` is the default, so a field
      with help text shows its error inline and a field without help text shows it in a
      tooltip. To keep one style, set `"inline"` or `"tooltip"` in `Meta` or pass
      `error_display=`. `ToggleInput` puts its label beside the switch, dimmed while off.
      Checkbox and radio groups render as a plain stacked list, each label as wide as its
      text. A disabled dropdown trigger is greyed out. The open panel is at most 288px
      high and shrinks to stay inside the viewport, and the caret points up while it is
      open. The dropdown search box has a magnifier and a clear button, and shows past 10
      options instead of from 20. The password button shows the current state: an open eye
      while the password is visible. `ImageDropzoneInput` shows the field label and an
      "Upload Image" button. `OTPInput` is one `<input>` drawn as digit slots, in place
      of one input per digit.
    - Required fields keep the red `*` and optional fields get no marker. The dropdowns
      keep their caret, compact rows and "Select…" placeholder, and the closed
      `SelectMultiple` keeps the option icons.

- **`django_formwork.widgets.combobox` renamed to `django_formwork.widgets.combo_box`.**
  Importing `ComboBox` from `django_formwork.widgets` is unaffected. The rework removes
  the widget-type tokens (`"search_select"`, `"multiselect"`, `"combobox"`),
  `SearchRegistration.widget_type`, `FormworkSearchView.widget_type` and the
  `SEARCH_SELECT_TEMPLATE`, `MULTISELECT_TEMPLATE` and `COMBOBOX_TEMPLATE` attributes,
  and it changes the dropdown root classes.
- **The 0.1.0a2 search registry is gone.** `django_formwork.registry`, `make_key`,
  `make_choices_key`, `register`, `get_registration`, `get_registry` and
  `SearchRegistration` are removed. The public surface is the `search_queryset` argument
  of the widgets, the `django_formwork.search` module and `include("django_formwork.urls")`
  (see the rework above).
- **Help text is escaped.** A plain `help_text` string with HTML tags shows the tags as
  text. Formwork 0.1.0a2 rendered it as HTML, and Django's own templates still do. Build
  help text that needs markup with `format_html()` or `mark_safe()`. A help text built
  from user data cannot inject markup. See [Forms](forms.md#help-text).

### Added

- **Editable tables.** `as_row()` renders a `FormworkForm`/`FormworkModelForm` as a
  table `<tbody>`, and `as_rows()` renders a formset as one editable `<table>`. Pair
  them with the new `FormworkRowSaveMixin` view mixin for per-row htmx autosave: each
  row posts only its own changes (keyed on the posted pk) and re-renders in place. The
  view needs `queryset` or `get_queryset(request)` with the rows the user can change, and
  a pk outside it gets a 404. The form gets `request.FILES`, and the view takes URL
  kwargs. Override the markup at `formwork/tables/row.html` and
  `formwork/tables/table.html`.
- **Model formsets that check uniqueness in one query per check.**
  `formwork_modelformset_factory` and `formwork_inlineformset_factory` build formsets
  whose `unique`, `unique_together` and `unique_for_date` checks against the database run
  once for all rows, not once per row. The errors, their messages and their placement
  match Django's. The forms they build are exempt from `FORMWORK_FORCE_ASYNC`: in an
  async view, wrap `formset.is_valid()` and `save()` in `sync_to_async`. See
  [Formsets](formsets.md).
- **System checks for the setup.** `manage.py check` reports `django_formwork.E001` when
  a form declares a server-side search but the URLconf does not include
  `django_formwork.urls`, and `django_formwork.E002` when `"django.forms"` is missing
  from `INSTALLED_APPS`. Both mistakes used to show up only on the first search or
  render.
- **Django 6.1 support.** CI runs the suite on Django 6.0 and 6.1.
- **Native `<select multiple>` keeps Django's rendering.** A plain
  `forms.SelectMultiple` rendered through the formwork renderer stays a native
  `<select multiple>`. Use `widgets.SelectMultiple` for the dropdown.
- **`error_display` Meta option for field error rendering.** `FormworkForm` and
  `FormworkModelForm` accept `error_display = "auto"` (default), `"inline"` or
  `"tooltip"`. `"inline"` renders the error below the widget in the error color, with
  the icon and the toggle of the help text. `"tooltip"` uses the DaisyUI tooltip, and
  `"auto"` picks inline when the field has help text and the tooltip otherwise. The
  collapsed line shows only the truncated error, and the `[more]` toggle expands the
  full error and the help text. Another value raises `ImproperlyConfigured` when Python
  creates the form class. See [Forms](forms.md#error_display).
- **`ImageDropzoneInput` shows the stored image.** The widget previews the field's
  stored file, or `preview_url` when set. On an optional field its remove button posts
  `clear_<name>`, so the field cleans to `False` and a model form empties it, as with
  `ClearableFileInput`. After a remove the drop area comes back, and a file picked there
  replaces the stored one. See [Widgets](widgets.md#imagedropzoneinput).
- **Uniform top-level import surface.** The form and formset base classes and factories,
  `section_forms`, `DateRangeField` and `DateRange`, `ChoiceLabel`, `FormworkBoundField`,
  `FormworkRenderer`, `FormworkSearchView`, `FormworkValidateView`,
  `FormworkRowSaveMixin`, `FormworkModel` and the async mixins import from
  `django_formwork`. The widgets stay in `django_formwork.widgets`. A module-level
  `__getattr__` imports each name on first access, so `import django_formwork` works
  without configured settings or a ready app registry. Submodule imports keep working,
  and the docs show the top-level imports.
- **`validate_dirty_only` skips validation of unchanged fields.** Set it in `Meta` or pass
  it to the form. A field the user did not change skips its validators, its
  `clean_<field>()` method and the model checks, and keeps its stored value. On a
  `FormworkModelForm` the model needs `get_dirty_fields()`: inherit the new abstract
  `FormworkModel`, or mix in `filthyfields.DirtyFieldsMixin`. The package adds a
  dependency on `django-filthyfields`. A model form whose model lacks
  `get_dirty_fields()` raises `ImproperlyConfigured` when Python creates the form class.
  See [Forms](forms.md#validate_dirty_only).

### Security

- **No template value reaches an Alpine expression.** Alpine evaluates the attribute after
  the browser decodes its HTML entities, so Django's autoescaping does not protect a value
  inside `x-data` or another expression. In 0.1.0a2 a field value could run as script in
  `date_picker.html` (when a form with a validation error rendered again), `otp_input.html`
  and `input_number.html`, and a user-editable label or `to_field_name` value could do the
  same in the `SEARCH_SELECT_TEMPLATE` and `COMBOBOX_TEMPLATE` search responses. The
  templates pass values through autoescaped `data-*` attributes, and the search rows
  render through the `option_list` partial of each widget template.
- **Each form field gets its own search registration.** In 0.1.0a2 two forms that searched
  the same model with the same `search_fields` got one registry key, and the form that
  registered last won. A public form could drop the `search_decorator` of another form or
  replace its scoped queryset with an unfiltered one. The key comes from the module,
  the class and the field name of the form, and from where `search_queryset` and
  `search_decorator` are defined, so forms that a factory builds over one model keep
  their own search. `search_queryset` must be a callable that filters through the
  request it gets. A second form of the same name whose `search_queryset` closes over
  other values raises `ImproperlyConfigured`, and so does a `search_queryset` that is not
  callable (the message names the field).
- **The search endpoint renders only formwork's own row templates.** The `widget` query
  parameter must be `select`, `select_multiple` or `combo_box`, and the endpoint returns
  404 for any other value. The `type` parameter and the
  `FormworkSearchView.VALID_WIDGET_TYPES` attribute are removed.
- **`FormworkValidateView` takes a `validate_decorator` and caps the text length.**
  `validate_decorator` wraps the view, as `search_decorator` does for the search view.
  `MAX_TEXT_LENGTH` (default `50_000` characters) truncates the posted text before
  validation, as `MAX_QUERY_LENGTH` does for a search query.

### Changed

- **Targets the stable htmx 4.0.1 release.** The installation guide, the full example, and
  the e2e harness load `htmx.org@4.0.1` (was `4.0.0-beta3`). If you load htmx yourself,
  bump your pin; formwork's templates and `formwork-core.js` need no changes. npm still
  tags htmx 2 as `latest`, so pin `@4.0.1` explicitly instead of loading an unversioned
  `htmx.org` URL.
- **`{% formwork_css %}` is deprecated and goes away in 0.2.0.** The tag links
  `formwork.css` as it ships, but the file is Tailwind input, so the browser applies none
  of its styles. Import `formwork.css` from your Tailwind input and link the built CSS.
  The tag raises a `DeprecationWarning`.
- **`django_formwork.FormworkChoiceLabel` from 0.1.0a2 still imports.** It resolves to
  `ChoiceLabel` with a `DeprecationWarning` and goes away in 0.2.0. Use `ChoiceLabel`.
- **`DatePicker` and `InputMask` bind to shipped Alpine.data components.** If you override
  their widget templates, copy them again: `x-data` holds only the component name. The
  components are `formworkDatePicker` and `formworkInputMask` in
  `formwork/widgets/date_picker.js` and `input_mask.js`. They read their configuration from
  autoescaped `data-*` attributes: `data-value` (`DatePicker`) and `data-mask`
  (`InputMask`). Each widget class declares the module in its `Media`, so
  `{% formwork_core_js %}` with `{{ form.media }}` loads it. The templates drop their
  `escapejs` filters, because no value passes through a JavaScript expression any more.
  `OTPInput` needs no JavaScript.
- **`StepperNumberInput`, `PasswordInput` and `ValidatedTextarea` bind to shipped
  Alpine.data components.** If you override their widget templates, copy them again:
  `x-data` holds only the component name. The components are `formworkStepperNumber`,
  `formworkPasswordInput` and `formworkValidatedTextarea` in
  `formwork/widgets/stepper_number.js`, `password_input.js` and `validated_textarea.js`.
  `StepperNumberInput` reads `data-min` and `data-integer` and takes `max` and `step` from
  its `<input>`. `ValidatedTextarea` reads `data-has-errors`, and `PasswordInput` takes no
  configuration. Each widget class declares its module in `Media`.
- **`FileDropzoneInput` and `ImageDropzoneInput` bind to shipped Alpine.data components.**
  If you override `file_dropzone.html` or `image_dropzone.html`, copy them again: `x-data`
  holds only the component name. The components are `formworkFileDropzone` and
  `formworkImageDropzone` in `formwork/widgets/file_dropzone.js` and `image_dropzone.js`.
  They read the size limit from `data-max-size`, and the template leaves the attribute out
  when the widget has no limit. Each widget class declares its module in `Media`. The
  server does not repeat the type and size checks of the browser, so validate the upload
  in the form. No widget template has an `x-data` object literal, and `formwork.js`
  imports every widget module, so `{% formwork_js %}` and a bundler import of
  `django_formwork/static/formwork/formwork.js` load the new files.
- **`manage.py formwork install` writes the generated icon CSS into your project's static
  directory.** In 0.1.0a2 it wrote into the installed `django_formwork` package, which
  fails on a read-only install (containers, system-wide pip, Nix). The file lands at
  `<first STATICFILES_DIRS entry>/iconx/icons.css`, or at `BASE_DIR/static/iconx/icons.css`
  when `STATICFILES_DIRS` is not set. The new `--output DIR` option sets the directory.
  `formwork.css` does not import `../iconx/icons.css` any more, so add
  `@import "./static/iconx/icons.css" layer(components);` (with your static directory)
  next to the formwork import in your Tailwind input. The layer lets the `size-*`
  utilities override the 1em icon size. The installation guide and the `full` example
  show the recipe.
- **The installation guide lists every required step.** These are `django_iconx` in
  `INSTALLED_APPS`, `manage.py formwork install` with its `--output` option, and a
  Tailwind input that imports `formwork.css` and the generated icon CSS, without a second
  import of Tailwind or DaisyUI. `formwork.css` registers the package templates, widgets
  and scripts with `@source`, so your Tailwind input lists only your own sources.
- **A type checker accepts only a callable or `None` for `search_decorator`** on `Select`,
  `SelectMultiple`, `ComboBox` and `ComboBoxMultiple` (was `Callable | object`). Runtime
  behavior is unchanged: a form with a `search_queryset` widget and no `search_decorator`
  raises `ImproperlyConfigured` when Python creates the form class.
- **Help text renders as one truncated line with a leading info icon.** When the text
  overflows, a `[more]`/`[less]` toggle at the end of the line expands or collapses it.
  If you override `formwork/forms/field.html`, copy it again: the help text sits in a
  `<details class="formwork-disclosure">`, and its `<summary>` carries the `data-more` and
  `data-less` labels.

### Fixed

- **`ValidatedTextarea` posts only its text to the validate endpoint.** htmx 4 has no
  `hx-params`, so each check while typing posted every field of the enclosing form,
  with any files picked in it. It posts `text`, `field_name` and `errors_id` only.
- **Screen readers name the `FileDropzoneInput` by its field label.** The keyboard
  focus went to a drop area named only "Choose files", while the field label, help text
  and error state sat on a hidden file input. The file input takes the focus, and the
  drop area shows the focus ring.
- **Dropdowns close on any click outside.** `Select` and `SelectMultiple` close when a
  click lands anywhere outside the open panel, including the trigger of another dropdown,
  so opening a second dropdown closes the first.
- **The dropdown placeholder stays muted on focus.** The "Select…" placeholder of
  `Select` and `SelectMultiple` keeps its muted color when the trigger has focus.
- **Dropdown option rows invert on press, and the closed trigger keeps its border.**
  A pressed option shows its active state, and the trigger keeps its border while the
  panel is open.
- **Dropdown widgets keep Django's `aria-describedby`.** `Select` and `SelectMultiple`
  render it on the `<summary>` trigger and `ComboBox` on the combobox input, so a screen
  reader reads the help text and the error message that Django 6 links to the field, in
  addition to `aria-invalid`.
- **Screen readers announce a rejected drop.** The client-side error `<p>` in
  `FileDropzoneInput` and `ImageDropzoneInput` has `role="alert"`, so a screen reader
  reads the "too large" and "wrong type" messages.
- **`StepperNumberInput` renders empty for an unbound or `None` value** in place of `0`.
  The buttons round to the decimals of the step, so stepping `0.2` by `0.1` gives `0.3`,
  not `0.30000000000000004`.
- **`FormworkValidateView` emits no empty `<mark>`** when an error span lies entirely
  outside the submitted text. The view drops a span that clamps to nothing.
- **`FormworkValidateView` works behind a URL with kwargs.** A validate view routed as
  `validate/<field>/` raised a `TypeError` on every post. The URL kwargs reach the view
  as `self.kwargs`.
- **`ais_valid()` runs a sync `clean_<field>()` or `clean()` that queries the
  database.** Such a method raised `SynchronousOnlyOperation`, because `ais_valid()`
  called it inside the event loop. Sync methods run in a worker thread, and async ones
  are still awaited.
- **Your own `<details class="dropdown">` keeps its behavior.** `formwork.css` laid a
  full-page click overlay over every open DaisyUI `details.dropdown` and removed the
  focus ring of every input inside a `.dropdown-content`. Both rules apply only to the
  formwork `Select` and `SelectMultiple` now. A project dropdown that relied on the
  overlay to close on an outside click needs its own handler, for example
  `@click.outside="$el.open = false"` with Alpine.
- **`InputMask` keeps its text through a morph.** A morph emptied the visible text of
  every `InputMask` without focus. Backspace after a literal removes the character
  before it, typing in the middle shifts the rest, and a `+1` mask no longer reads its
  own `1` as a typed digit.
- **Typing fast sends the last keystrokes.** Text typed into the search box of a
  `Select`, into a `ComboBox` or into a `ValidatedTextarea` while a request was pending
  never reached the server, so the list showed the results of an older query. The newest
  request now waits in a queue and runs after the pending one.
- **A `Select` or `SelectMultiple` takes the server's answer to a pick.** After a pick
  the widget turned away every morph whose value differed from the pick, so a server
  that changed or reset the value was ignored. Only the answer to a request sent before
  the latest pick is turned away now.
- **Escape closes only the dropdown.** Escape in an open `Select`, `SelectMultiple`,
  `ComboBox` or `DatePicker` panel inside a `<dialog>` closed the dialog too. It closes
  the panel and puts the focus back on the trigger. Moving the focus to another control
  closes the panel.
- **Screen readers announce the picked and the highlighted option.** `aria-selected` sits
  on the option row, and the search box of a `Select` and the `ComboBox` input point at
  the highlighted row with `aria-activedescendant`. A `Select` with its own `id` in
  `attrs` is named by its label and its value; it pointed `aria-labelledby` at an id no
  element had.
- **Labels name the `DatePicker` and the floating `PasswordInput` alone.** Screen readers
  read "Due date Toggle calendar" and "Password Show password", because the toggle
  button sat inside the label.
- **A `Select` keeps the attrs you pass.** `data-*`, `hx-*`, `autofocus`, `title` and
  other attrs were dropped. `data-*` and `hx-*` go on the hidden input that holds the
  value and fires `change`; the rest go on the trigger.
- **A `SelectMultiple` with one malformed past-page key keeps its other selections.**
  The bad key hid every selection past the first page. A `Select` no longer posts a value that no option holds behind the placeholder, so an
  optional field can be saved again.
- **A `Select` on a `ModelChoiceField` without a blank choice runs one query.** Django's
  required-attribute check ran the queryset a second time.
- **`TextInput(attrs={"type": "email"})` renders `type="email"`.** The widget and
  subclasses that set `input_type` rendered `type="text"`.
- **`ValidatedTextarea` keeps a leading blank line.** The value lost it on every render,
  and autosave posted the shorter text.
- **`DatePicker(format="%d/%m/%Y")` opens the calendar on the stored date.** It opened on
  the current month with no day picked.
- **The `StepperNumberInput` buttons leave a readonly value alone**, and a decimal `min`
  works under a locale with a decimal comma.
- **`Rating` can go back to unrated.** The clear radio never rendered checked and stayed
  enabled on a disabled field. The stars get `required`, `aria-invalid`, `aria-required`
  and a caller class.
- **`SuffixNumberInput` keeps a caller `style`.** The prefix padding replaced it.
- **`ComboBox` sends the typed text as `q` only.** The request also carried it under the
  field name, so a field named like a search param broke the search. A `(value, label)`
  pair in the suggestions raises `ImproperlyConfigured`; it rendered as a group with one
  suggestion per letter.

### Removed

- **`PhoneInput` widget.** Bundling a country dial-code table (with flag emoji) and a bespoke
  prefix picker put application data in the framework, and it emitted a non-normalized
  `"+1 5551234"` string with no validation. Real phone handling belongs to a dedicated library
  such as `django-phonenumber-field`. The `full` example has a local `PhoneInput` that
  shows how a project builds one. The country and dial-code dataset
  (`django_formwork/data.py`) is removed with it.
- **`CountryInput` widget and `country_choices()`.** The country selector was a thin wrapper
  over `SearchSelect` with an ISO 3166-1 list, and it never validated: the choices sat on
  the widget, not the field, so the form rejected every submitted value. Country lists are
  application data. Build a `forms.ChoiceField(choices=..., widget=widgets.Select())` from
  your own list or from a package such as `django-countries`. The `full` example shows the
  pattern.
- **The dead `AsyncModelFormMixin._apost_clean` override.** The dirty-only model form
  mixin shadowed it in the MRO of `FormworkModelForm`, so nothing called it. If you
  combine `AsyncModelFormMixin` directly with a plain `ModelForm` (unsupported), supply
  your own `_apost_clean`.

## 0.1.0a2 (2026-05-18)

### Added

- Documentation for six widgets that already shipped in 0.1.0a1 but were missing from the reference: `CountryInput`, `DatePicker`, `InputMask`, `InputNumber`, `OTPInput`, `PhoneInput`.

### Changed

- Tightened support window to Python 3.14 and Django 6.0 (was Python 3.12+ / Django 5.2+ in 0.1.0a1). Pin `django-formwork==0.1.0a1` if you need the wider range.
- **`formwork.js` is now an ES module** — `{% formwork_js %}` emits `<script type="module" src="...">` so the file's internal imports of `formwork-core.js` and `widgets/*.js` resolve. Users who reference `formwork.js` directly (without using the template tag) must add `type="module"` to their `<script>` tag.
- **Page-global core split into `formwork-core.js`** — the htmx morph extension, dirty-tracking, and native-validation disabling now live in their own file, loaded via the new `{% formwork_core_js %}` template tag. `{% formwork_js %}` still works exactly as before (it imports `formwork-core.js` plus the three widget modules); the split lets users on `{{ form.media }}` load only the core they need.
- **Per-widget `Media.js`** — `SearchSelect`, `MultiSelect`, and `ComboBox` now declare `class Media: js = ...` so their Alpine.data component code is included automatically via `{{ form.media }}`. Three loading paths now coexist: `{% formwork_js %}` (one-tag bundle), `{% formwork_core_js %}` + `{{ form.media }}` (per-form), or `import "django-formwork/formwork.js"` from a JS bundler (django-vite, webpack, esbuild). ES module URL dedup makes the paths safely composable.
- **Migrated to htmx 4** — The package now targets htmx 4 (currently beta). The standalone `idiomorph-ext.min.js` dependency is gone (htmx 4 has morph in core). User-facing changes:
    - Form templates now use `hx-swap="outerMorph"` (was `hx-swap="morph:outerHTML"` + `hx-ext="morph"`)
    - Bundled examples and the e2e harness load `htmx.org@4.0.0-beta3` (was `@2`)
    - `formwork.js` registers a `formwork-morph` htmx extension instead of monkey-patching `Idiomorph.morph()`
    - All `hx-on::` attribute event names switch from dash to colon (`config-request` → `config:request`, etc.); `hx-on::send-error` consolidates into `hx-on::error`
    - `htmx:afterSwap` / `htmx:afterSettle` event listeners renamed to `htmx:after:swap` / `htmx:after:settle`
- Users on htmx 2 should pin the previous django-formwork version.

### Fixed

- **Failed server-side searches no longer flash response body / stale prerender into the listbox.** Two related fixes:
    - htmx 4 (beta) changed its `noSwap` default to `[204, 304]`, so 4xx/5xx responses started getting swapped into the swap target — for our dropdowns that meant the Django debug HTML (or any error body) briefly painted in the listbox before our `hasError` handler hid it. Each dropdown's htmx-enabled input now cancels the swap on `before:swap` when `event.detail.ctx.response.status >= 400`.
    - The `hasError = false` reset on `before:request` made the listbox visible again between request and a failed response, briefly re-showing the prerendered "No results" alert. That reset moved into `before:swap` (for status < 400 only), so `hasError` now stays `true` across consecutive failures and only clears when a successful swap actually happens.

## 0.1.0a1 (2026-03-15)

First alpha release.

### Added

- **FormworkRenderer** — Custom form renderer that applies DaisyUI-styled templates to all forms via `FORM_RENDERER` setting
- **FormworkForm / FormworkModelForm** — Convenience base classes for per-form styling
- **Form template** (`formwork.html`) — Renders each field inside `<fieldset class="fieldset">` with labels, help text, and error tooltips
- **Field template** (`formwork_field.html`) — Single source of truth for field rendering with DaisyUI tooltip errors
- **CSS architecture** — All DaisyUI classes applied via `@apply` in `formwork.css` (inside `@layer components`), not in Python or templates
- **Template tags** — `{% formwork_css %}` and `{% formwork_js %}` for including static assets
- **Custom widgets:**
    - `Toggle` — Checkbox as DaisyUI toggle switch
    - `Range` — HTML5 range slider
    - `Rating` — Star rating with radio inputs (with optional clear button)
    - `PasswordReveal` — Password input with show/hide toggle (Alpine.js)
    - `SearchSelect` — Single-select dropdown with text search (static or htmx)
    - `MultiSelect` — Multi-select dropdown with checkboxes (static or htmx)
    - `ComboBox` — Text input with autocomplete suggestions (static or htmx, single or multiple)
    - `DataList` — Text input with native `<datalist>` suggestions
    - `FileDropZone` — Drag-and-drop file upload with size/type validation
    - `ImageDropZone` — Drag-and-drop image upload with preview
    - `ValidatedTextarea` — Textarea with server-side validation and word highlighting
- **Server-side views:**
    - `FormworkSearchView` — Base view for dropdown search endpoints
    - `FormworkValidateView` — Base view for textarea validation with `<mark>` highlighting
- **htmx morph integration** (`formwork.js`) — Registers a `formwork-morph` extension that preserves Alpine.js state, `<details>` open state, `x-text`/`x-html` content, focused-input values, and `x-for`/`x-if` generated nodes during htmx morph swaps
- Django 5.2, 6.0 support; Python 3.12, 3.13, 3.14
