# django-formwork: Road to 1.0

The backlog of changes, fixes and improvements for 1.0, last brought up to date on
2026-12-26. Git history and the changelog record what landed.

## Where it stands

0.2.0 is on PyPI, with editable tables and an admin of its own. Every widget template binds a
shipped `Alpine.data` module and passes its configuration through autoescaped `data-*`
attributes, so no template value reaches a JavaScript expression. The open items are the
server-side upload enforcement decision, screenshot coverage, a settings page and the
config surface.

---

## Should have for 1.0

- [ ] **Make widget `max_size`/`accept` enforceable server-side (or loudly document them
  as cosmetic).** Drop zones enforce size and type only in client JS (file *count* is
  not enforced even there: a single-file zone accepts a multi-file drop); any direct
  POST uploads arbitrary size/type, a DoS + content-type bypass. It matches plain-Django
  semantics, but the API *implies* enforcement. The widget docs say that `accept` and
  `max_size` only guide the browser; nothing mentions the file count. Ship a validator
  auto-attached from the widget config (or `FormworkFileField`/`ImageField`), or extend
  the docs warning to the count. (`django_formwork/widgets/file_dropzone.py`, medium)
- [ ] **Finish covering the async ModelForm save path.** The ValidationError branch of
  `avalidate_unique` has no test with a duplicate value. (`django_formwork/async_forms.py`, small)
- [ ] **Add screenshot coverage and deeper e2e for** `date_picker`, `input_mask`,
  `stepper_number`, `otp_input`. Each has a browser smoke test since the 2026-07-12
  extraction. They lack screenshot baselines (none exist for these four) and the
  interaction cases the test files list as planned (keyboard navigation, morph
  preservation). (`tests/widgets/`, medium)
- [ ] **Add a consolidated settings page.** Formsets and editable tables have their
  reference page now. No single page lists `FORM_RENDERER` and the `FORMWORK_*` settings.
  (`mkdocs.yml`, small)
- [ ] **Settle the config surface.** `search_threshold` is class-only, the search page
  size (`SEARCH_PAGE_SIZE`) isn't settable at all, and each `FORMWORK_*` setting is read
  with a bare `getattr` where it is needed. Introduce one documented `FORMWORK` settings dict +
  constructor kwargs. (`widgets/select.py`, medium)
- [ ] **Scope the global htmx morph config to formwork subtrees.** `formwork-core.js`
  pushes `'open'` into `htmx.config.morphIgnore` and appends x-for/x-if selectors to
  `morphSkipChildren` *globally*, which changes the morph of every non-formwork
  `<details>` and Alpine list on the host page. Gate on a formwork marker in the
  per-node hook. (`static/formwork/formwork-core.js:321`, medium)
- [ ] **Collapse the type-checking debt.** Two checkers with divergent suppression force
  every ignore to be written twice; `async_forms.py` types `self: Any` on all 13 methods,
  disabling checking on the entire async validation/ORM path. Give the cooperative mixins
  a TYPE_CHECKING protocol base, drop `self: Any`, and either flip
  `respect-type-ignore-comments=true` or drop one checker for a single source of truth.
  (`django_formwork/async_forms.py`, medium)
- [ ] **Conditional (show/hide) fields driven by other field values.** A near-universal
  real-form need with zero support today (users must abandon `{{ form }}`). Per VISION:
  easy to build fragile, so only with a design that holds up; needs a server-side guard
  so hidden fields skip validation.
  (`templates/formwork/forms/field.html`, medium)
- [ ] **Reduce e2e flakiness.** 173 `wait_for_timeout` sleeps (recounted 2026-12-26)
  violate the project's own Playwright guidance and will intermittently fail as the
  suite grows. Convert to `expect()` state-based waits.
  (`tests/widgets/test_select.py`, medium)

---

## Post-1.0 (additive; define the ceiling, don't block the freeze)

- [ ] **Reorder formset rows.** `as_rows()` adds, removes and deletes rows (`tables.js`,
  shared with the admin's inlines). A formset with `can_order` still shows its `ORDER`
  field as a number cell; drag handles that renumber it are left. (medium)
- [ ] **Declarative form layout system** (fieldset grouping, multi-column, column span).
  `{{ form }}` can only produce one-column stacks; every non-trivial CRUD screen loses to
  crispy/manual templates. Design the API deliberately rather than rushing into the
  freeze. (large)
- [ ] **Slug and JSON widgets.** Projects often build these by hand. (small)
- [ ] **`FormworkWizardView` + an htmx form-submit mixin/helper.** The docs advertise a
  wizard that only exists hand-coded in `examples/full`; every view repeats the same
  `HX-Request` partial-vs-page + `HX-Redirect` branching, exactly the boilerplate the
  framework claims to eliminate. (medium/large)
- [ ] **Per-field template/escape hatch** (widget-tweaks/crispy equivalent) + remaining
  a11y polish (date-picker grid semantics). Lets non-DaisyUI stacks adopt without
  abandoning `{{ form }}`. (medium)
- [ ] **Repo hygiene.** Publish an npm package, or keep the bundler import on the
  site-packages path that the installation guide gives (the header comment of
  `formwork.js` still names an npm-style `django-formwork/formwork.js`). Fix the dead
  `publish.yml` version verification on the automated release path. (small)

---

## Open questions (your calls; decide before the relevant work)

1. **Which strategic feature is the 1.0 differentiator?** You can realistically land one
   large feature for 1.0: conditional fields (medium, highest value-per-effort) or the
   layout system (large, decides non-trivial CRUD adoption). The formset table already
   adds, removes and deletes rows; only reordering is left. Pick deliberately.
2. **Type-checking direction:** keep both mypy and ty (pay the double-suppression tax,
   flip `respect-type-ignore-comments=true`), or drop one checker for the library source?
3. **Should `max_size`/`accept` be enforced server-side** (auto-attach validators,
   changing behavior) or remain presentational-only with loud docs? An API-semantics call
   that freezes user expectations at 1.0.
