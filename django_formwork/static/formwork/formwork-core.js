/**
 * formwork-core.js: page-global infrastructure for django-formwork.
 *
 * This file holds the non-widget logic that runs once per page,
 * regardless of which widgets are on the page:
 *
 *   1. htmx 4 morph extension (`formwork-morph`) that preserves focused
 *      input values, edits made after the answered request collected the
 *      form, <details> open state, unconfirmed dropdown picks, and
 *      Alpine-template-generated DOM nodes during full-form morphs.  Alpine
 *      bindings survive the morph through htmx's alpine-compat extension.
 *   2. Native browser validation disabling on forms with formwork error
 *      tooltips (CSP-safe replacement for an inline <script>).
 *   3. Dirty-field highlighting (opt-in via data-formwork-dirty) that
 *      toggles a .formwork-dirty class on the containing fieldset, or on
 *      an element marked data-formwork-field.
 *   4. Busy buttons: a .btn that sends a request carries aria-busy until
 *      the response is in, and formwork.css shows a spinner on it.
 *   5. Leaving the page while a save waits in an hx-sync "queue all" queue
 *      asks first.
 *
 * Load via {% formwork_core_js %} if you're using {{ form.media }} for
 * the per-widget Alpine code; the bundle {% formwork_js %} already
 * imports this file.
 *
 * Prerequisites (loaded by the user, BEFORE this script):
 *   - htmx 4.x
 *   - htmx's alpine-compat extension (`dist/ext/hx-alpine-compat.js` in
 *     the htmx release), after htmx.  Without it a morph strips what
 *     Alpine bindings (x-show, x-text, :class, :aria-selected, ...) wrote
 *     into the DOM.
 */

// --- Disable native validation on forms with formwork error tooltips ---
// Lives here rather than an inline <script> so no script-src exception is needed.
const disableNativeValidation = () => {
  for (const form of document.querySelectorAll("form")) {
    if (form.querySelector(".formwork-errors")) {
      form.noValidate = true;
    }
  }
};

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", disableNativeValidation);
} else {
  disableNativeValidation();
}
document.addEventListener("htmx:after:swap", disableNativeValidation);

// --- The value the server sent ---
// Dirty tracking and the tables compare a control with the value the server
// sent for it, not with what the page showed at some point: a browser puts
// typed values back after a reload, and a morph keeps an edit that the answer
// does not know. A control has the server's value in its attributes while the
// user changes its properties. Three kinds lose it, and note it in
// _formworkSent: a hidden input, whose value is its attribute, a
// SelectMultiple, which writes the picks into its data-selected, and a control
// whose attributes the morph below fills with the user's value.

const SELECT_MULTIPLE = "details.formwork-select-multiple";
const isCheckable = (el) => el.type === "checkbox" || el.type === "radio";

// No value and one blank value differ, and a value can contain a comma.
const joinValues = (values) => JSON.stringify(values);

// The options picked in a SelectMultiple: the hidden inputs that Alpine renders plus the checked boxes. The empty
// hidden input only marks the field as submitted.
const pickedValues = (details, isChecked) => {
  const values = new Set();
  for (const el of details.querySelectorAll("input[type=hidden][name]")) if (el.value) values.add(el.value);
  for (const el of details.querySelectorAll("input[type=checkbox]")) if (isChecked(el)) values.add(el.value);
  return joinValues([...values].sort());
};

// The server's value as the attributes of a control hold it.
const attributeValue = (el) => {
  if (el instanceof HTMLDetailsElement) {
    if (el.dataset.selected === undefined) return pickedValues(el, (box) => box.defaultChecked);
    try {
      return joinValues(JSON.parse(el.dataset.selected).map(([value]) => String(value)).sort());
    } catch {
      return joinValues([]);
    }
  }
  if (el instanceof HTMLOptionElement) return el.defaultSelected;
  return isCheckable(el) ? el.defaultChecked : el.defaultValue;
};

const sentValue = (el) => {
  if (el._formworkSent !== undefined) return el._formworkSent;
  // A hidden input that a script put into the page after it loaded.
  if (el.type === "hidden") return "";
  return attributeValue(el);
};

// Before a widget starts and writes its own value.
const noteSentValues = (root) => {
  for (const el of root.querySelectorAll(`input[type=hidden], ${SELECT_MULTIPLE}`)) el._formworkSent ??= attributeValue(el);
};

const sentOptions = (select) => {
  const options = [...select.options];
  const sent = options.filter(sentValue);
  if (select.multiple) return sent;
  // A drop-down always shows one of its options.
  if (!sent.length && select.size <= 1) return options.filter((option) => !option.disabled).slice(0, 1);
  return sent.slice(-1);
};

const differs = (el) => {
  if (el instanceof HTMLDetailsElement) return pickedValues(el, (box) => box.checked) !== sentValue(el);
  if (isCheckable(el)) return el.checked !== sentValue(el);
  if (el instanceof HTMLSelectElement) {
    const values = (options) => joinValues([...options].map((option) => option.value));
    return values(el.selectedOptions) !== values(sentOptions(el));
  }
  const sent = sentValue(el);
  if (el.value === sent) return false;
  if (el.type === "hidden" || el.type === "file") return true;
  // The browser cleans up a value it takes, such as a color's case or the line breaks of a text.
  const probe = el.cloneNode();
  probe.value = sent;
  return el.value !== probe.value;
};

noteSentValues(document);
if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", () => noteSentValues(document));
// The new row of a formset.
document.addEventListener("formset:added", (e) => noteSentValues(e.target));

// --- Dirty-field highlighting (opt-in via data-formwork-dirty) ---
// Toggles a .formwork-dirty class on the fieldset around a control while
// the control differs from the value the server sent.  A field
// outside a fieldset, such as a widget in a table cell, sits in an element
// marked data-formwork-field.  The server marks a field data-formwork-changed
// when the posted value already differs from the initial one: after a failed
// save, the page starts from the posted values.  After each check the form
// sends formwork:dirty with the number of changed fields.
//
// A checkbox, radio or switch also carries .formwork-dirty-option while its
// own checked state differs from the start, so a group marks the options
// that changed, not every option.  For a field the server marked changed,
// data-formwork-initial lists the option values checked at first.

const DIRTY_CLS = "formwork-dirty";
const OPTION_CLS = "formwork-dirty-option";
const FIELD = "fieldset.fieldset, [data-formwork-field]";
// The marker input of a saved table row ends in this name, after the row's prefix (forms.UNCHANGED_INPUT_NAME).
const UNCHANGED_INPUT = "_formwork_unchanged";
// On the submit button of a form whose view saves every row as a new object.
const POST_ALL = "data-formwork-post-all";

const getInitialOptions = (field) => {
  const json = field?.dataset.formworkInitial;
  if (json === undefined) return null;
  try {
    return JSON.parse(json).map(String);
  } catch {
    return null;
  }
};

// Whether the user can check a field's first options again: the form may no longer offer one of them.
const offersInitial = (field) => {
  // The first cell of a table row also holds the row's hidden inputs.
  const options = field.querySelectorAll("input[type=checkbox][name], input[type=radio][name]");
  const values = new Set([...options].map((el) => el.value));
  return getInitialOptions(field)?.every((value) => !value || values.has(value)) ?? false;
};

const isChanged = (el, field) => {
  const initial = isCheckable(el) ? getInitialOptions(field) : null;
  return initial ? el.checked !== initial.includes(el.value) : differs(el);
};

// A field with several inputs (a date range) is dirty while any of them
// differs, whichever one the event came from.
const isDirty = (field, form) => {
  if (field.hasAttribute("data-formwork-changed") && !offersInitial(field)) return true;
  // Its search box and its options are no controls of their own.
  const selectMultiple = field.querySelector(SELECT_MULTIPLE);
  if (selectMultiple) return differs(selectMultiple);
  const controls = [...field.querySelectorAll("input[name], select[name], textarea[name]")];
  return controls.some((control) => control.form === form && isChanged(control, field));
};

const initDirtyTracking = (form) => {
  const report = () => {
    const count = form.querySelectorAll(`.${DIRTY_CLS}`).length;
    form.dispatchEvent(new CustomEvent("formwork:dirty", { bubbles: true, detail: { count } }));
  };

  const mark = (field) => {
    field.classList.toggle(DIRTY_CLS, isDirty(field, form));
    for (const el of field.querySelectorAll("input[type=checkbox][name], input[type=radio][name]")) {
      if (el.form !== form || el.closest(SELECT_MULTIPLE)) continue;
      el.classList.toggle(OPTION_CLS, isChanged(el, field));
    }
  };

  const check = (el) => {
    const field = (el.closest?.(SELECT_MULTIPLE) || el).closest?.(FIELD);
    if (!field || !form.contains(field)) return;
    mark(field);
    report();
  };

  const refresh = () => {
    for (const field of form.querySelectorAll(FIELD)) mark(field);
    report();
  };

  noteSentValues(form);
  refresh();
  form.addEventListener("input", (e) => check(e.target));
  form.addEventListener("change", (e) => check(e.target));

  // The formdata event does not name the button. The form collects its data in the task of the submit event.
  let submitter = null;
  form.addEventListener("submit", (e) => {
    submitter = e.submitter;
    setTimeout(() => (submitter = null));
  }, true);
  form.addEventListener("formdata", (e) => {
    if (submitter?.hasAttribute(POST_ALL)) return;
    for (const marker of form.elements) {
      if (marker.dataset?.formworkUnchanged !== undefined) leaveOutUnchanged(marker, e.formData);
    }
  });

  form._formworkCheckDirty = refresh;
};

// --- Table rows post what changed ---
// A saved row of a tracked form without a change posts nothing, and the server
// leaves it as it is.  A changed row leaves out its unchanged cells and names
// them in its marker, whose wrapper holds the row's own inputs.  A row that
// saves itself does the same.  A row with an order posts in full: Django reads
// the order of every row.

const rowOf = (marker) => marker.closest("tbody") ?? marker.closest("tr");
const rowPrefix = (marker) => marker.name.slice(0, -UNCHANGED_INPUT.length);
// The details of a row can hold a table of their own, whose cells have their own marker.
const rowCells = (row) =>
  [...row.querySelectorAll("td[data-field][data-formwork-field]")].filter((cell) => rowOf(cell) === row);

// A request that already carries a cell's new value may still run, or may have saved it without an answer. If the user
// puts the old value back meanwhile, the cell equals what the server sent, but not what it will have saved.
const mustPost = (field, form) => field._formworkPosted !== undefined || isDirty(field, form);

const leaveOutUnchanged = (marker, data, { wholeRow = true } = {}) => {
  const row = rowOf(marker);
  const prefix = rowPrefix(marker);
  if (!row || data.has(`${prefix}ORDER`)) return;
  const form = marker.form;
  const own = marker.parentElement;
  // A script may have changed a hidden input of the row, such as its position in a list.
  const ownChanged = () => [...own.querySelectorAll("input[name]")].some((el) => el !== marker && differs(el));
  if (wholeRow && ![...row.querySelectorAll(FIELD)].some((field) => mustPost(field, form)) && !ownChanged()) {
    for (const control of row.querySelectorAll("[name]")) {
      if (control.form === form && control.name.startsWith(prefix)) data.delete(control.name);
    }
    return;
  }
  const keepable = new Set(marker.dataset.formworkUnchanged.split(" "));
  const unchanged = [];
  for (const cell of rowCells(row)) {
    if (!keepable.has(cell.dataset.field) || mustPost(cell, form)) continue;
    for (const control of cell.querySelectorAll("[name]")) {
      if (control.form === form && !own.contains(control)) data.delete(control.name);
    }
    unchanged.push(cell.dataset.field);
  }
  data.set(marker.name, unchanged.join(" "));
};

const initAllDirtyForms = () => {
  for (const form of document.querySelectorAll("form[data-formwork-dirty]")) {
    if (!form._formworkCheckDirty) initDirtyTracking(form);
  }
};

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", initAllDirtyForms);
} else {
  initAllDirtyForms();
}

// The browser puts typed values back after Back or a reload, at the latest before this event.
window.addEventListener("pageshow", () => {
  for (const form of document.querySelectorAll("form[data-formwork-dirty]")) form._formworkCheckDirty?.();
});

// A swap that brought controls into a tracked form, or replaced the form, may
// have changed what the server sent and the marks. A dropdown's search brings none.
document.addEventListener("htmx:after:swap", (e) => {
  const forms = e.detail?.ctx?.formworkForms ?? [];
  initAllDirtyForms();
  requestAnimationFrame(() => {
    for (const form of forms) if (form.isConnected) form._formworkCheckDirty?.();
  });
});

// --- Inline disclosure sizing (help text + inline errors) ---
// The help/error collapsible is a native <details class="formwork-disclosure">.
// CSS cannot tell whether the summary text overflows one line, so this small
// vanilla pass marks each disclosure `data-expandable` when there is something
// to reveal: a help row (shown under an inline error once open) or summary
// text that overflows while closed.  Only then does the [more]/[less] affordance
// appear and the summary act as a toggle; otherwise the summary stays a plain,
// non-focusable one-line label.
//
// Overflow depends on text metrics, which move under the widget's feet:
// web fonts load after first paint (a row that fit the fallback font can
// overflow the real one), a container narrows without a window resize (a
// sidebar or modal opens), and a morph or Alpine rewrites the row's text.
// So this reruns on initial load, once document.fonts settles, after every
// htmx settle, and whenever a disclosure changes size or text.  <details
// open> state is preserved across morphs (open is in htmx.config.morphIgnore)
// and no Alpine :class binding fights it, so an expanded row stays open; this
// pass only re-derives expandability.

const measureDisclosures = (target) => {
  const root = target instanceof Element ? target : document;
  const list = [];
  if (target instanceof Element && target.matches("details.formwork-disclosure")) {
    list.push(target);
  }
  list.push(...root.querySelectorAll("details.formwork-disclosure"));

  for (const d of list) {
    const summary = d.querySelector(":scope > summary");
    if (!summary) continue;

    const hasBody = !!d.querySelector(":scope > summary > .formwork-disclosure-body");
    let expandable;
    if (hasBody || d.open) {
      // A help row always hides revealable content; an already-open row was
      // expandable when it was opened, and its wrapped text can't be
      // measured for overflow.
      expandable = true;
    } else {
      const text = summary.querySelector(".formwork-disclosure-text") || summary;
      // Measure against the affordance-free width.  The [more] label is itself
      // a flex item that narrows the text (~44px), so leaving a stale
      // data-expandable set would bias this measurement and make the result
      // depend on the previous state.  Strip it first for a stable baseline.
      d.removeAttribute("data-expandable");
      expandable = text.scrollWidth > text.clientWidth;
    }

    if (expandable) {
      d.setAttribute("data-expandable", "");
      summary.removeAttribute("tabindex");
    } else {
      d.removeAttribute("data-expandable");
      // Keep a non-expandable summary out of the tab order: toggling it
      // would reveal nothing.
      summary.setAttribute("tabindex", "-1");
    }
  }
};

// --- Clamped values ---
// clamp() in widgets/display.py cuts a value to line-clamp-N lines.  Whether
// the lines overflow moves with the box's width and the fonts, as a
// disclosure's text does, so the same observers re-measure it.  An overflowing
// body shows the [more] toggle; an open one shows every line and stays
// expandable.

const CLAMP = ".formwork-clamp";

const measureClamps = (target) => {
  const root = target instanceof Element ? target : document;
  const list = [...root.querySelectorAll(CLAMP)];
  if (target instanceof Element && target.matches(CLAMP)) list.push(target);
  for (const clamp of list) {
    const body = clamp.querySelector(":scope > .formwork-clamp-body");
    const toggle = clamp.querySelector(":scope > details");
    if (!body || !toggle || toggle.open) continue;
    clamp.toggleAttribute("data-expandable", body.scrollHeight > body.clientHeight);
  }
};

const measure = (target) => {
  measureDisclosures(target);
  measureClamps(target);
};

// The first callback for a newly observed row runs after layout and before
// the first paint, so a new row is painted with its measured state.
const disclosureSizes = new ResizeObserver((entries) => {
  for (const { target } of entries) {
    if (target.isConnected) {
      measure(target);
    } else {
      disclosureSizes.unobserve(target);
      delete target._formworkObserved;
    }
  }
});
const disclosureTexts = new MutationObserver((records) => {
  const changed = new Set();
  for (const record of records) {
    const node = record.target instanceof Element ? record.target : record.target.parentElement;
    const d = node && node.closest(`details.formwork-disclosure, ${CLAMP}`);
    if (d) changed.add(d);
  }
  for (const d of changed) measure(d);
});

const observeDisclosures = (target) => {
  const root = target instanceof Element ? target : document;
  const selector = `details.formwork-disclosure, ${CLAMP}`;
  const list = [...root.querySelectorAll(selector)];
  if (target instanceof Element && target.matches(selector)) list.push(target);
  for (const d of list) {
    if (d._formworkObserved) continue;
    d._formworkObserved = true;
    disclosureSizes.observe(d);
    disclosureTexts.observe(d, { characterData: true, childList: true, subtree: true });
  }
};

// Defer to the next frame so layout is settled before measuring.
const scheduleMeasureDisclosures = (target) =>
  requestAnimationFrame(() => measure(target));

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", () => {
    observeDisclosures(document);
    scheduleMeasureDisclosures(document);
  });
} else {
  observeDisclosures(document);
  scheduleMeasureDisclosures(document);
}
// Web fonts change glyph widths without resizing any box, so no observer fires.
if (document.fonts && document.fonts.ready) {
  document.fonts.ready.then(() => measure(document));
}
// htmx fires after:settle on the swap target.  The rows already observed
// re-measure themselves, so only the swapped subtree needs a pass.
document.addEventListener("htmx:after:settle", (e) => {
  const target = e.target instanceof Element && e.target.isConnected ? e.target : document;
  observeDisclosures(target);
  scheduleMeasureDisclosures(target);
});

// --- Dropdown menus ---
// A DaisyUI .dropdown opens in CSS while the focus is in it. Its trigger, a role=button with aria-expanded,
// tells a screen reader so. The server renders "false", so a morph of an open menu needs a second look.
const markDropdown = (el, focused) => {
  const dropdown = el instanceof Element ? el.closest(".dropdown") : null;
  const trigger = dropdown?.querySelector(":scope > [role=button][aria-expanded]");
  trigger?.setAttribute("aria-expanded", String(dropdown.contains(focused)));
};
document.addEventListener("focusin", (e) => markDropdown(e.target, e.target));
document.addEventListener("focusout", (e) => markDropdown(e.target, e.relatedTarget));
document.addEventListener("htmx:after:settle", () => markDropdown(document.activeElement, document.activeElement));

// --- Row details ---
// A table row with details opens or closes them on a click anywhere on it, except on what has a click or
// an input of its own: a link, a control, a cell's field, the [more] of a value. A click that ends a text
// selection leaves the row as it is. The toggle is the native <details> in the row's last cell, so the
// keyboard reaches it and a morph keeps its state. A click on the row clicks its summary, so a listener of
// the toggle's clicks sees each open.
const OWN_CLICK =
  "a, button, input, select, textarea, label, summary, details, [contenteditable], [tabindex], [role=button], [data-formwork-field]";
document.addEventListener("click", (e) => {
  if (e.defaultPrevented || e.button !== 0 || !(e.target instanceof Element)) return;
  const row = e.target.closest("tbody > tr:not([data-row-details])");
  const toggle = row?.querySelector(":scope > td > div > details[data-row-toggle]");
  if (!toggle || row.contains(e.target.closest(OWN_CLICK))) return;
  if (!document.getSelection()?.isCollapsed) return;
  toggle.querySelector(":scope > summary").click();
});

// --- Busy buttons ---
// A .btn that sends a request carries aria-busy="true" until the response is
// in, and formwork.css turns its icon into a spinner.  Without a visible icon
// the button also gets data-busy-overlay, and the spinner covers its label.
// The button is the source of an htmx request or one of its hx-indicator
// elements, or the submitter of a form, htmx or native.  A menu item in a
// .dropdown passes the state to the dropdown's trigger.
//
// A native submit stays busy until the next page replaces this one, or until
// the browser stops the navigation.  A form that answers with a download
// leaves the page in place, so its button opts out with .btn-loading-none.

const BUSY_OPT_OUT = "btn-loading-none";
const busyCounts = new WeakMap();
const nativeBusy = new Set();

const busyButton = (el) => {
  if (!(el instanceof Element)) return null;
  const button = el.matches(".btn")
    ? el
    : el.matches("button") && el.closest(".dropdown")?.querySelector(":scope > .btn");
  if (!button || button.classList.contains(BUSY_OPT_OUT) || el.classList.contains(BUSY_OPT_OUT)) return null;
  return button;
};

const hasVisibleIcon = (button) =>
  button.matches(".btn-icon, .btn-icon-end") ||
  [...button.children].some((child) => child.classList.contains("icon") && child.getClientRects().length > 0);

// Counted, as the requests of one button can overlap: a request that
// hx-sync replaces ends after the one that replaced it has started.
const setBusy = (button, busy) => {
  const count = (busyCounts.get(button) ?? 0) + (busy ? 1 : -1);
  if (count > 0) {
    busyCounts.set(button, count);
    if (count === 1) {
      button.toggleAttribute("data-busy-overlay", !hasVisibleIcon(button));
      button.setAttribute("aria-busy", "true");
    }
    return;
  }
  busyCounts.delete(button);
  button.removeAttribute("aria-busy");
  button.removeAttribute("data-busy-overlay");
};

document.addEventListener("htmx:before:request", (e) => {
  const ctx = e.detail.ctx;
  const sources = [...(ctx.indicators ?? []), ctx.sourceEvent?.submitter];
  ctx.formworkBusy = [...new Set(sources.map(busyButton).filter(Boolean))];
  for (const button of ctx.formworkBusy) setBusy(button, true);
});

// htmx keeps its indicators while a response header sends the page elsewhere.
document.addEventListener("htmx:finally:request", (e) => {
  const ctx = e.detail.ctx;
  if (ctx.keepIndicators) return;
  for (const button of ctx.formworkBusy ?? []) setBusy(button, false);
});

// htmx cancels the submits it sends on the form itself, before this listener.
document.addEventListener("submit", (e) => {
  if (e.defaultPrevented) return;
  const form = e.target;
  const submitter = e.submitter;
  if ((submitter?.formMethod || form.method) === "dialog") return;
  const target = submitter?.formTarget || form.target;
  if (target && target !== "_self") return;
  const button = busyButton(submitter);
  if (!button || nativeBusy.has(button)) return;
  nativeBusy.add(button);
  setBusy(button, true);
});

const clearNativeBusy = () => {
  for (const button of nativeBusy) setBusy(button, false);
  nativeBusy.clear();
};
// Back and Forward can bring the page back from the cache as it was left.
window.addEventListener("pageshow", (e) => {
  if (e.persisted) clearNativeBusy();
});
// The Navigation API reports the Stop button.  It says nothing of a download.
window.navigation?.addEventListener("navigateerror", clearNativeBusy);

// --- Request numbers ---
// Each htmx request gets a number when it has collected its values. A swap
// stamps the controls and formwork roots it brings in with the number of the
// request they answer. An edit stamps its control with the latest number, so
// the morph can tell the answer to a request sent before the edit from the
// answer to one that carried it. The count lives on the document, where the
// widget scripts read it. They can't import this module: under hashed static
// URLs, their relative import would load a second copy of it.
document._formworkRequests ??= 0;

document.addEventListener("htmx:config:request", (e) => {
  const { ctx } = e.detail;
  ctx.formworkRequest = ++document._formworkRequests;
  const source = ctx.sourceElement;
  const { body } = ctx.request;
  if (!(source instanceof Element) || !(body instanceof FormData)) return;
  const markers = [...source.querySelectorAll("[data-formwork-unchanged]")].filter((marker) => body.has(marker.name));
  for (const marker of markers) {
    // A form has left them out already.
    if (!source.matches("form")) leaveOutUnchanged(marker, body, { wholeRow: false });
    const unchanged = new Set(body.get(marker.name).split(" "));
    for (const cell of rowCells(rowOf(marker) ?? marker.parentElement)) {
      if (unchanged.has(cell.dataset.field)) continue;
      (ctx.formworkPosted ??= []).push([cell, cell._formworkPosted]);
      cell._formworkPosted = ctx.formworkRequest;
    }
  }
  // A listener after this one may cancel the request.
  queueMicrotask(() => e.defaultPrevented && takeBackPosted(ctx));
});

// The request saved nothing: its cells are as they were before it.
const takeBackPosted = (ctx) => {
  for (const [cell, before] of ctx.formworkPosted ?? []) {
    if (cell._formworkPosted === ctx.formworkRequest) cell._formworkPosted = before;
  }
};

// The server refused the request, or a listener stopped it before it was sent. After a server error or without an
// answer, the save may have gone through.
document.addEventListener("htmx:finally:request", (e) => {
  const { ctx } = e.detail;
  const status = ctx.response?.status;
  if (status ? status >= 400 && status < 500 : ctx.status === "issuing") takeBackPosted(ctx);
});

const HOLDS_VALUE = `input, textarea, option, ${SELECT_MULTIPLE}`;
const SWAPPED = `${HOLDS_VALUE}, select, [x-data^="formwork"], [data-formwork-stub]`;

// The user's edits and focus stay with their record: the row that takes the place of `row` shows another one.
const releaseRow = (row, newRow) => {
  const active = document.activeElement;
  if (row.contains(active)) {
    // Set by a script, the old value leaves no change event for the blur.
    if (active.matches("input:not([type=file]), textarea")) active.value = active.defaultValue;
    active.blur();
  }
  for (const el of row.querySelectorAll(`${SWAPPED}, ${FIELD}`)) {
    delete el._formworkEditedAfter;
    delete el._formworkPosted;
    if (el.type === "file") el.value = "";
    if (!el.matches('[x-data^="formwork"]')) continue;
    const component = window.Alpine?.$data(el);
    component?.close?.();
    component?.forgetPick?.();
  }
  for (const el of newRow.querySelectorAll(SWAPPED)) el._formworkRequest = Infinity;
};

// Whether an answer puts another record into a row. A new row that a save turns into a stored one stays the same.
const showsAnother = (oldPk, newPk, ctx) =>
  oldPk !== newPk && (oldPk !== "" || ctx?.request?.method?.toUpperCase() === "GET");

// Capturing, as the widgets' own listeners ask what the user edited.
document.addEventListener(
  "htmx:before:swap",
  (e) => {
    const { ctx, tasks } = e.detail;
    const request = ctx?.formworkRequest;
    const forms = new Set();
    const released = new Set();
    for (const task of tasks ?? []) {
      task.formworkRequest = request;
      const { fragment } = task;
      if (!fragment) continue;
      for (const el of fragment.querySelectorAll(SWAPPED)) {
        el._formworkRequest = request;
        if (el.matches(HOLDS_VALUE)) el._formworkSent = attributeValue(el);
      }
      for (const marker of fragment.querySelectorAll("[data-formwork-unchanged]")) {
        const old = [...document.getElementsByName(marker.name)].find((el) => el.dataset.formworkUnchanged !== undefined);
        const row = old && rowOf(old);
        const newRow = rowOf(marker);
        if (!row || !newRow) continue;
        if (old.dataset.formworkPk !== marker.dataset.formworkPk) {
          releaseRow(row, newRow);
          released.add(row);
        }
        for (const cell of rowCells(row)) if (cell._formworkPosted <= request) delete cell._formworkPosted;
      }
      // Not every row of a formset has a marker: a stacked form has none, and neither does a new row.
      for (const newRow of fragment.querySelectorAll("[data-formset-row][data-formwork-pk]")) {
        const row = newRow.id && document.getElementById(newRow.id);
        const pk = row?.dataset.formworkPk;
        // A row that the user added after the request moves below the answer's rows (tables.js).
        if (pk === undefined || released.has(row) || row._formworkAddedAfter >= request) continue;
        if (showsAnother(pk, newRow.dataset.formworkPk, ctx)) releaseRow(row, newRow);
      }
      for (const input of fragment.querySelectorAll("input[type=file][id]")) forgetStoredPick(input, request);
      const target = typeof task.target === "string" ? document.querySelector(task.target) : task.target;
      if (!(target instanceof Element)) continue;
      const around = target.closest("form[data-formwork-dirty]");
      if (around && fragment.querySelector("[name]")) forms.add(around);
      for (const form of target.querySelectorAll("form[data-formwork-dirty]")) forms.add(form);
    }
    if (ctx) ctx.formworkForms = forms;
  },
  true,
);

// Capturing, so the edit is stamped before a trigger on the form sends it.
// Checking a radio unchecks the others of its group, so they count as edited too.
// A widget that loads on use is stamped as a whole, too: an answer brings its light version back.
const noteEdit = (e) => {
  const control = e.target;
  const widget = control.closest?.("[data-formwork-lazy]");
  // Not its search box. The options of a list from the server are boxes without a name.
  if (widget && (control === widget || control.name || control.type === "checkbox")) widget._formworkEditedAfter = document._formworkRequests;
  if (!(control instanceof HTMLInputElement || control instanceof HTMLTextAreaElement || control instanceof HTMLSelectElement)) {
    return;
  }
  const group =
    control.type === "radio" && control.name
      ? (control.form ?? document).querySelectorAll(`input[type=radio][name="${CSS.escape(control.name)}"]`)
      : [control];
  for (const el of group) el._formworkEditedAfter = document._formworkRequests;
};
document.addEventListener("input", noteEdit, true);
document.addEventListener("change", noteEdit, true);

// The answer to a request that the user's last edit of the control came after.
const editedSince = (control, request) => control?._formworkEditedAfter >= request;

// --- Saves waiting in a queue ---
// A save that waits in an hx-sync "queue all" queue has not been sent yet, and
// leaving the page drops it, so the browser asks first. A save already sent
// finishes on the server even when the page goes. Other strategies drop queued
// requests themselves, so only "queue all" is tracked. htmx keeps a request's
// status at "created" until it leaves the queue. Its events can't say so: once
// a swap has removed the form, they no longer reach the document.
const waiting = new Set();
const forgetSent = () => {
  for (const ctx of waiting) if (ctx.status !== "created") waiting.delete(ctx);
};

document.addEventListener("htmx:config:request", (e) => {
  forgetSent();
  const ctx = e.detail.ctx;
  const source = ctx.sourceElement;
  const sync = source?.getAttribute?.("hx-sync") ?? source?.getAttribute?.("data-hx-sync") ?? "";
  if (ctx.request.method === "GET" || !/queue all\s*$/.test(sync)) return;
  waiting.add(ctx);
  // A listener after this one may cancel the request.
  queueMicrotask(() => e.defaultPrevented && waiting.delete(ctx));
});
document.addEventListener("htmx:finally:request", forgetSent);

// An answer brought the files of a file input as stored ones. The saves that wait collected them before, and would
// store them again.
const dropStoredFiles = (input) => {
  forgetSent();
  const stored = [...(input?.files ?? [])];
  const isStored = (value) =>
    value instanceof File &&
    stored.some((file) => file.name === value.name && file.size === value.size && file.lastModified === value.lastModified);
  for (const { request } of waiting) {
    if (!(request.body instanceof FormData)) continue;
    const values = request.body.getAll(input.name);
    if (!values.some(isStored)) continue;
    request.body.delete(input.name);
    for (const value of values) if (!isStored(value)) request.body.append(input.name, value);
  }
};
window.addEventListener("beforeunload", (e) => {
  forgetSent();
  if (waiting.size) e.preventDefault();
});

// Django's own file widget keeps its pick after a save. It names the stored file in a link before the input.
const forgetStoredPick = (newInput, request) => {
  const input = document.getElementById(newInput.id);
  if (!input?.files?.length) return;
  const storedName = (el) => el.parentElement?.querySelector(":scope > a")?.textContent;
  const name = storedName(newInput);
  if (!name || name === storedName(input) || editedSince(input, request)) return;
  dropStoredFiles(input);
  input.value = "";
};

// --- htmx 4 morph configuration ---

if (typeof htmx !== "undefined") {
  // Globally ignored attributes during morph:
  //   x-data: re-applying it makes Alpine re-init the component and lose
  //           reactive state.
  //   open:   on <details> and <dialog>, the open attribute is the user's
  //           UI state, not server state.  A morph never closes an open
  //           dropdown, and server HTML cannot open or close one either.
  htmx.config.morphIgnore = [
    ...(htmx.config.morphIgnore || []),
    "x-data",
    "open",
  ];

  // Skip morphing children of any element that contains an Alpine
  // <template x-for> or <template x-if> direct child.  Those elements own
  // sibling DOM nodes that Alpine creates from the template at runtime;
  // those nodes do not exist in server-rendered HTML and would be removed
  // by the morph diff.  Skipping the parent's children preserves them and
  // lets Alpine continue managing them reactively.
  const morphSkipChildrenSelector =
    ":has(> template[x-for]), :has(> template[x-if])";
  htmx.config.morphSkipChildren = htmx.config.morphSkipChildren
    ? `${htmx.config.morphSkipChildren}, ${morphSkipChildrenSelector}`
    : morphSkipChildrenSelector;

  // The hook below sees a node only when htmx morphs it.  htmx leaves out
  // the children of a node equal to its new version, and a control's
  // checked, selected or value property is not part of that comparison, so
  // the controls in an unchanged subtree keep what the user did there.
  // These are the nodes of the running morph that the hook saw; after the
  // morph, each control it did not see is set to its attributes, which are
  // the server's.
  let morphed = [];

  const morphedControls = (target) => {
    const seen = new Set(morphed.map((detail) => detail.oldNode));
    // Every extension hook gets the same detail; htmx marks it cancelled
    // when one of them kept the node.
    const kept = morphed.filter((detail) => detail.cancelled).map((detail) => detail.oldNode);
    const skipped = [htmx.config.morphSkip, htmx.config.morphSkipChildren].filter(Boolean).join(", ");
    return [...target.querySelectorAll(HOLDS_VALUE)].filter(
      (control) =>
        !seen.has(control) &&
        !kept.some((node) => node.contains(control)) &&
        !(skipped && control.parentElement?.closest(skipped)),
    );
  };

  // The user's value stays in the control they are in, and in one they edited
  // after the request this swap answers: a later request carries that edit.
  const keeps = (control, request) => control === document.activeElement || editedSince(control, request);

  // The value the server sent goes from the new version of a node to the node that stays.
  const takeSentValue = (oldNode, newNode) => {
    if (newNode._formworkSent !== undefined) oldNode._formworkSent = newNode._formworkSent;
  };

  // The same for the controls of a widget that the morph leaves alone.
  const takeSentValues = (oldNode, newNode) => {
    takeSentValue(oldNode, newNode);
    for (const from of newNode.querySelectorAll("[name]")) {
      for (const to of oldNode.querySelectorAll(`[name="${CSS.escape(from.name)}"]`)) takeSentValue(to, from);
    }
  };

  const syncToAttributes = (control, request) => {
    control._formworkSent = attributeValue(control);
    if (control._x_model || control instanceof HTMLDetailsElement) return;
    if (control instanceof HTMLOptionElement) {
      if (!keeps(control.closest("select"), request)) control.selected = control.hasAttribute("selected");
      return;
    }
    if (keeps(control, request)) return;
    if (control instanceof HTMLTextAreaElement) {
      control.value = control.defaultValue;
    } else if (control.type === "checkbox" || control.type === "radio") {
      control.checked = control.hasAttribute("checked");
    } else if (control.type !== "file") {
      control.value = control.getAttribute("value") ?? "";
    }
  };

  // Per-pair morph hook.  htmx 4 dispatches `htmx:before:morph:node` via
  // the extension API for every (oldNode, newNode) pair.  Returning false
  // skips morphing that node entirely; mutating `newNode` here lets us
  // pre-seed values that the subsequent attribute/child copy will then
  // pick up.
  htmx.registerExtension("formwork-morph", {
    // A dropdown gives its highlighted row an id, which the server's copy of
    // the row lacks. htmx pairs a node that has an id only with a node of the
    // same id, so it would replace the row; this pairs it with the server's
    // row of the same label.
    init: (api) => {
      const isSoftMatch = api.isSoftMatch;
      api.isSoftMatch = (oldNode, newNode) =>
        oldNode._formworkOwnId && oldNode.id === oldNode._formworkOwnId && !newNode.id
          ? oldNode.tagName === newNode.tagName && oldNode.dataset.label === newNode.dataset?.label
          : isSoftMatch(oldNode, newNode);
    },
    htmx_before_settle: (target, detail) => {
      if (!morphed.length) return;
      const request = detail.task?.formworkRequest;
      if (target.isConnected) morphedControls(target).forEach((control) => syncToAttributes(control, request));
      morphed = [];
    },
    // Alpine's x-show and :style write a style that htmx copies as an attribute. A Content Security Policy
    // without 'unsafe-inline' refuses that, but it lets a script set the same style on the element.
    htmx_before_morph_attr: (elt, { attrName, newValue }) => {
      if (attrName !== "style" || newValue === null || !elt.style) return true;
      elt.style.cssText = newValue;
      return false;
    },
    htmx_before_morph_node: (_elt, detail) => {
      const oldNode = detail.oldNode;
      const newNode = detail.newNode;

      if (!(oldNode instanceof Element) || !(newNode instanceof Element)) {
        return true;
      }
      morphed.push(detail);
      // A row that the user added after the request (tables.js).
      if (newNode._formworkLeaveAlone) return false;
      const request = newNode._formworkRequest;

      // A dropdown holding a pick the server has not confirmed yet skips a
      // stale echo whole: its hidden inputs would otherwise post the older
      // choice.
      if (oldNode._formworkAcceptMorph && !oldNode._formworkAcceptMorph(newNode)) {
        takeSentValues(oldNode, newNode);
        return false;
      }
      // The same for a loaded widget and its light version, which have no part in common to morph.
      if (newNode.hasAttribute("data-formwork-stub") && !oldNode.hasAttribute("data-formwork-stub") && editedSince(oldNode, request)) {
        takeSentValues(oldNode, newNode);
        return false;
      }
      takeSentValue(oldNode, newNode);

      // The answer names another stored file: the save took the picked one, and the next save would store it again.
      const { stored } = newNode.dataset;
      const fileInput = stored && oldNode.querySelector("input[type=file]");
      if (stored && stored !== oldNode.dataset.stored && !editedSince(fileInput, request)) {
        if (fileInput) dropStoredFiles(fileInput);
        window.Alpine?.$data(oldNode)?.forgetPick?.();
      }

      // Sync input `.value` property to match the new server-rendered
      // value, EXCEPT when the user's value stays (in-progress typing, or an
      // edit the answered request did not carry).  htmx's core morph only
      // writes .value when the `value` *attribute* differs, but `<input>` elements where
      // the user has typed have a .value PROPERTY that diverges from the
      // empty .value attribute.  Without this sync, server-driven
      // resets (e.g. clearing a form on delete) leave stale typed
      // values in the inputs.
      if (oldNode instanceof HTMLInputElement && oldNode.type !== "file") {
        if (keeps(oldNode, request)) {
          // Preserve user's in-progress typing AND cursor position.
          newNode.setAttribute("value", oldNode.value);
          newNode.value = oldNode.value;
        } else {
          const newAttrValue = newNode.getAttribute("value") ?? "";
          if (oldNode.value !== newAttrValue) {
            oldNode.value = newAttrValue;
          }
        }
      } else if (oldNode instanceof HTMLTextAreaElement) {
        if (keeps(oldNode, request)) {
          // For <textarea>, defaultValue is the inner text content;
          // making newNode's textContent match oldNode.value avoids the
          // defaultValue-comparison branch in htmx's morph that would
          // otherwise overwrite oldNode.value.
          newNode.textContent = oldNode.value;
        } else if (oldNode.value !== newNode.textContent) {
          oldNode.value = newNode.textContent;
        }
      }

      // Preserve `checked` on user-toggled checkboxes inside SelectMultiple.
      // The Alpine `selected` Map is the source of truth; the server
      // doesn't know which boxes the user has just ticked, so don't let
      // the morph reset them.
      if (
        oldNode instanceof HTMLInputElement &&
        oldNode.type === "checkbox" &&
        oldNode.closest("details.formwork-select-multiple")
      ) {
        if (oldNode.checked) {
          newNode.setAttribute("checked", "");
        } else {
          newNode.removeAttribute("checked");
        }
        newNode.checked = oldNode.checked;
      } else if (oldNode instanceof HTMLInputElement && (oldNode.type === "checkbox" || oldNode.type === "radio")) {
        // The same sync for the checked state. Once a click or a script has
        // changed it, the `checked` attribute that htmx copies no longer
        // moves it, and a list that gains a choice pairs each old input with
        // a different choice.
        if (keeps(oldNode, request)) {
          newNode.toggleAttribute("checked", oldNode.checked);
        } else {
          oldNode.checked = newNode.hasAttribute("checked");
        }
      } else if (oldNode instanceof HTMLOptionElement) {
        if (keeps(oldNode.closest("select"), request)) {
          newNode.toggleAttribute("selected", oldNode.selected);
        } else {
          oldNode.selected = newNode.hasAttribute("selected");
        }
      }

      return true;
    },
  });
}
