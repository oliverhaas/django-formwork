// Helpers shared by the formwork Alpine.data components, and the base of the
// dropdowns (formworkSelect, formworkSelectMultiple, formworkComboBox).

import { loginUrl } from "./_login.js";

// Reset that also notifies x-model and any htmx trigger bound to `input`.
export const emptyInput = (input) => {
  input.value = "";
  input.dispatchEvent(new Event("input", { bubbles: true }));
};

export const clearInput = (input) => {
  emptyInput(input);
  input.focus();
};

// The keys of an input method (Japanese, Chinese) choose its candidates.
// Safari ends the composition before the Enter that confirms it; that Enter
// still has key code 229.
export const composing = (event) => event.isComposing || event.keyCode === 229;

// Mirrors the file input's `accept` list: MIME types, `type/*` and extensions.
export const acceptsFile = (file, accept) =>
  !accept ||
  accept.split(",").some((part) => {
    const pattern = part.trim().toLowerCase();
    if (pattern.endsWith("/*")) return file.type.startsWith(pattern.slice(0, -1));
    if (pattern.startsWith(".")) return file.name.toLowerCase().endsWith(pattern);
    return file.type === pattern;
  });

// A FileList, the only type a file input's `files` accepts.
export const fileList = (files) => {
  const transfer = new DataTransfer();
  for (const file of files) transfer.items.add(file);
  return transfer.files;
};

// The page's language, so numbers and plurals match the translated text.
export const pageLang = () => document.documentElement.lang || undefined;

// The text for `count` from the plural forms in `data-count-text`, which the
// widget keys by CLDR plural category.
export const countText = (el, count) => {
  const forms = JSON.parse(el.dataset.countText || "{}");
  const form = forms[new Intl.PluralRules(pageLang()).select(count)] ?? forms.other ?? "";
  return form.replace("%(count)s", count);
};

// --- File pickers ------------------------------------------------------
// The base of formworkFileDropzone and formworkClearableFileInput: the picked
// files, the client-side accept and size checks, and their text and icon.

// A byte count in B, KB or MB, in the page's language.
export const formatSize = (bytes) => {
  if (bytes < 1024) return `${bytes} B`;
  const [value, unit] = bytes < 1048576 ? [bytes / 1024, "KB"] : [bytes / 1048576, "MB"];
  return `${value.toLocaleString(pageLang(), { maximumFractionDigits: 1, useGrouping: false })} ${unit}`;
};

// The icon class for a file name, from the extension lists in `data-file-icons`,
// which the widget keys by icon name.
const iconFor = (el, name) => {
  const dot = name.lastIndexOf(".");
  const extension = dot > 0 ? name.slice(dot + 1).toLowerCase() : "";
  const icons = Object.entries(JSON.parse(el.dataset.fileIcons || "{}"));
  const match = icons.find(([, extensions]) => extension && extensions.split(" ").includes(extension));
  return `icon-${match ? match[0] : "file"}`;
};

// A file name truncates in its middle: its last characters, with the
// extension, stay whole. ClearableFileInput splits a stored file's name the
// same way.
const NAME_TAIL = 10;

const splitName = (name) => {
  const chars = [...name];
  return [chars.slice(0, -NAME_TAIL).join(""), chars.slice(-NAME_TAIL).join("")];
};

// CSS ends the head's ellipsis on a whole character, up to a character short
// of the head's box, and the gap before the tail reads as a space in the name.
// The box shrinks to the ellipsis instead: to the longest start of the head
// that fits beside it. A hidden name has no box and gets no fit.
const fitName = (name) => {
  const head = name.firstElementChild;
  head.style.maxWidth = "";
  const text = head.firstChild;
  if (!text) return;
  const range = document.createRange();
  const widthTo = (end) => {
    range.setStart(text, 0);
    range.setEnd(text, end);
    return range.getBoundingClientRect().width;
  };
  const room = head.getBoundingClientRect().width;
  if (widthTo(text.length) <= room) return;
  const probe = document.createElement("span");
  probe.textContent = "…";
  head.append(probe);
  const ellipsis = probe.getBoundingClientRect().width;
  probe.remove();
  let low = 0;
  let high = text.length;
  while (low < high) {
    const mid = (low + high + 1) >> 1;
    if (widthTo(mid) + ellipsis <= room) low = mid;
    else high = mid - 1;
  }
  head.style.maxWidth = `${Math.ceil(widthTo(low) + ellipsis)}px`;
};

const filePickerData = () => ({
  files: [],
  error: "",

  // One file shows its name, split for the truncation; several their count.
  get nameParts() {
    if (this.files.length === 1) return splitName(this.files[0].name);
    return [countText(this.$root, this.files.length), ""];
  },

  get names() {
    return this.files.map((file) => file.name).join(", ");
  },

  get fileIcon() {
    if (this.files.length > 1) return "icon-files";
    return this.files.length ? iconFor(this.$root, this.files[0].name) : "";
  },

  browse() {
    this.$refs.input.click();
  },

  // Fits each name in the widget when it shows or changes, when a morph strips
  // the fit, when the widget's width changes, and when a web font that loads
  // changes the width of its tail. The fit itself changes neither width.
  watchNames() {
    const sizes = new ResizeObserver(() => fit());
    const changes = new MutationObserver(() => fit());
    const tails = new WeakSet();
    const fit = () => {
      for (const name of this.$root.querySelectorAll(".formwork-file-name")) {
        const tail = name.lastElementChild;
        if (!tails.has(tail)) {
          tails.add(tail);
          sizes.observe(tail);
        }
        fitName(name);
      }
      // The fit's own writes are no change to fit again for.
      changes.takeRecords();
    };
    sizes.observe(this.$root);
    changes.observe(this.$root, { subtree: true, childList: true, characterData: true, attributeFilter: ["style"] });
  },

  // The server has stored the picked files, or the row shows another record (formwork-core.js).
  forgetPick() {
    this.files = [];
    this.error = "";
    this.cleared = false;
    this.$refs.input.value = "";
  },

  // Keeps the accepted files in the input and reports the rest. Client-side hints only.
  onChange() {
    const input = this.$refs.input;
    const { maxSize, typeError, sizeError } = this.$root.dataset;
    const picked = [...input.files];
    const accepted = picked.filter((file) => acceptsFile(file, input.accept));
    const kept = maxSize ? accepted.filter((file) => file.size <= Number(maxSize)) : accepted;
    this.error = accepted.length < picked.length ? typeError : kept.length < accepted.length ? sizeError : "";
    if (kept.length < picked.length) input.files = fileList(kept);
    this.files = kept;
  },
});

// Same descriptor merge as dropdownBase below.
export const filePickerBase = (component) =>
  Object.defineProperties(
    {},
    {
      ...Object.getOwnPropertyDescriptors(filePickerData()),
      ...Object.getOwnPropertyDescriptors(component),
    },
  );

let highlightIds = 0;

const visibleOptions = (component) =>
  [...component.$refs.options.querySelectorAll("[data-value]")].filter((el) => el.offsetParent !== null);

const labelMatches = (el, query) => (el.dataset.label || "").toLowerCase().includes(query);

// Reads the row's own label, so no option value is interpolated into JS. A
// group heading shows while any row of its group does.
const matchesQuery = (el, query) => {
  if (!query) return true;
  const q = query.toLowerCase();
  if (!("group" in el.dataset)) return labelMatches(el, q);
  for (let row = el.nextElementSibling; row && !("group" in row.dataset); row = row.nextElementSibling) {
    if (labelMatches(row, q)) return true;
  }
  return false;
};

// What syncRows() writes on a row, and what a morph sets back to the server's.
const ROW_ATTRIBUTES = ["aria-selected", "class", "id", "style"];

const setAttribute = (el, name, value) => {
  if (el.getAttribute(name) !== value) el.setAttribute(name, value);
};

// As x-show does it.
const setShown = (el, shown) => {
  if (shown === (el.style.display !== "none")) return;
  if (!shown) {
    el.style.display = "none";
    return;
  }
  el.style.removeProperty("display");
  if (!el.style.length) el.removeAttribute("style");
};

// --- Top-layer dropdown panels -----------------------------------------
// popover="manual" (not "auto"): the details open attribute (the combobox's
// `open`) stays the source of truth, so light dismiss must not close the
// popover behind its back. CSS anchor positioning places the panel where
// supported, setDropDirection() otherwise; with no Popover API the panel
// stays absolutely positioned.

const supportsPopover = typeof HTMLElement !== "undefined" && "showPopover" in HTMLElement.prototype;
const supportsAnchor = typeof CSS !== "undefined" && CSS.supports("anchor-name: --a");

// The first mirrors the panel's max-h-72 in the templates.
const PANEL_MAX_HEIGHT = 288;
// Matches the anchor-positioned margin (0.25rem).
const PANEL_OFFSET = 4;
const VIEWPORT_MARGIN = 8;
// Below this a list is too cramped to pick from, so flipping up is worth it.
const PANEL_USABLE_HEIGHT = 192;

const borderHeight = (el) => {
  const style = getComputedStyle(el);
  return parseFloat(style.borderTopWidth) + parseFloat(style.borderBottomWidth);
};

// The panel's height with no row filtered out. The rows that syncRows() hid
// show for the measurement and hide again before the next paint.
const unfilteredHeight = (panel, list) => {
  const hidden = [...list.children].filter(
    (row) => ("label" in row.dataset || "group" in row.dataset) && row.style.display === "none",
  );
  for (const row of hidden) row.style.removeProperty("display");
  const height = panel.scrollHeight + borderHeight(panel);
  for (const row of hidden) row.style.display = "none";
  list._formworkRows?.takeRecords();
  return height;
};

let anchorSeq = 0;

// Letters typed within this time (ms) of each other form one text.
const TYPE_AHEAD_PAUSE = 700;

const FOCUSABLE = "input, button, select, textarea, a[href], summary, [tabindex]";

// Whether focus that leaves root moved to another control. A move to an
// element around root is none: a press on a part of root that takes no focus,
// such as a scrollbar, focuses the nearest focusable ancestor.
export const outside = (root, to) => Boolean(to) && !root.contains(to) && !to.contains(root);

// Close any open formwork <details> dropdown when a real click lands outside
// it, so a click anywhere else on the page (including another dropdown's
// trigger) dismisses it. Native <details> has no such behaviour, and light
// dismiss is off. Other <details> on the page keep their own behaviour. One
// shared listener rather than a per-widget @click.outside: this module loads
// once (ES-module dedup), and setting `open = false` lets each widget's open
// observer hide its panel. A genuine click only, never a morph, so it cannot
// close a panel behind the widget's back.
if (typeof document !== "undefined") {
  document.addEventListener("click", (e) => {
    for (const details of document.querySelectorAll('details[open][x-data^="formwork"]')) {
      if (!details.contains(e.target)) details.open = false;
    }
  });
}

// --- HTML in a trigger --------------------------------------------------
// The icons and rich labels that the server rendered. As x-html, which
// Alpine's CSP build refuses. A directive of its own rather than x-effect,
// because a morph skips effects on the server's copy of a node.
if (typeof document !== "undefined") {
  document.addEventListener("alpine:init", () => {
    Alpine.directive("formwork-html", (el, { expression }, { effect, evaluateLater }) => {
      const read = evaluateLater(expression);
      effect(() =>
        read((html) => {
          el.innerHTML = html;
        }),
      );
    });
  });
}

// --- Widgets that start on first use -----------------------------------
// A page with many widgets, such as a formset or an editable list, spent most
// of its load starting them, while the server's markup already shows each one
// as it is. Alpine skips a root with data-formwork-lazy and its content, as
// x-ignore does, until the first event that reaches it: a press, focus, a key,
// its opening, or a formwork:start from a script that is about to call into it.
// The started mark is a property, so a morph keeps it on a started root, and a
// root that a swap brings in waits again.
const START_EVENTS = ["pointerdown", "focus", "keydown", "click", "toggle", "input", "change", "formwork:start"];

if (typeof document !== "undefined") {
  document.addEventListener("alpine:init", () => {
    Alpine.interceptInit((el) => {
      if (el.hasAttribute("data-formwork-lazy") && !el._formworkStarted) el._x_ignore = true;
    });
    // htmx's alpine-compat extension evaluates the server's copy of each node
    // that a morph keeps, in the scope of the kept node. A node in a widget
    // that has not started has no scope, so its copy is left alone too.
    Alpine.interceptClone((from, to) => {
      if (Alpine.findClosest(from, (el) => el._x_ignore)) to._x_ignore = true;
    });
  });
  // On the way down to the widget, so the listeners it adds run for this event.
  const start = (event) => {
    const root = event.target.closest?.("[data-formwork-lazy]");
    if (!root || root._formworkStarted) return;
    root._formworkStarted = true;
    // Before Alpine walks the page, the mark alone lets the root through.
    if (!root._x_ignore) return;
    delete root._x_ignore;
    Alpine.initTree(root);
  };
  for (const type of START_EVENTS) document.addEventListener(type, start, true);
}

// --- Widgets that the server sent as a stub ----------------------------
// An editable list renders its selects, combo boxes and date pickers as stubs:
// the closed widget, and the value in an input that posts as the full widget's
// would. A hover that rests on a stub, a focus or a press loads the full widget
// from the stub's URL and puts it in the stub's place, started, so that the
// focus, the typed text and the press move over to it.
const STUB_HOVER_DELAY = 80;

if (typeof document !== "undefined") {
  const loading = new WeakMap();
  const stubOf = (event) => event.target.closest?.("[data-formwork-stub]");
  // The part of the full widget that stands where `el` stood in the stub.
  const twin = (widget, source, el) => {
    if (el.id) return document.getElementById(el.id);
    const selector = el.classList.length ? `${el.localName}.${CSS.escape(el.classList[0])}` : el.localName;
    const index = [...source.querySelectorAll(selector)].indexOf(el);
    return widget.querySelectorAll(selector)[Math.max(index, 0)] ?? null;
  };
  const swapIn = (stub, html) => {
    const template = document.createElement("template");
    template.innerHTML = html.trim();
    const widget = template.content.firstElementChild;
    if (!widget || !stub.isConnected) return;
    const active = stub.contains(document.activeElement) ? document.activeElement : null;
    const typed = stub.querySelectorAll('input:not([type="hidden"])');
    // The value the server sent, before the widget writes its own (formwork-core.js).
    for (const input of widget.querySelectorAll('input[type="hidden"]')) {
      const twins = [...stub.querySelectorAll("[name]")].filter((el) => el.name === input.name);
      input._formworkSent = (twins.length === 1 ? twins[0]._formworkSent : undefined) ?? input.value;
    }
    if (stub._formworkSent !== undefined) widget._formworkSent = stub._formworkSent;
    // Started at once: the focus and the press below need its listeners, and
    // Alpine's own observer would only see it after them.
    widget._formworkStarted = true;
    Alpine.mutateDom(() => stub.replaceWith(widget));
    Alpine.initTree(widget);
    window.htmx?.process?.(widget);
    for (const part of typed) {
      const input = twin(widget, stub, part);
      if (input && part.value !== part.defaultValue) {
        input.value = part.value;
        input.dispatchEvent(new Event("input", { bubbles: true }));
      }
    }
    if (active) twin(widget, stub, active)?.focus();
    if (stub._formworkPress) twin(widget, stub, stub._formworkPress)?.click();
  };
  // A sort or a page can put another record into the row, and its stub into this one.
  const contentOf = (stub) =>
    JSON.stringify([stub.dataset.formworkStub, ...[...stub.querySelectorAll("[name]")].map((input) => input.defaultValue)]);
  const load = (stub) => {
    if (!loading.has(stub)) {
      // The stub's inputs, which hold the value that the full widget shows.
      const query = new URLSearchParams();
      for (const input of stub.querySelectorAll("[name]")) query.append(input.name, input.value);
      const url = `${stub.dataset.formworkStub}&${query}`;
      const content = contentOf(stub);
      const done = fetch(url, { credentials: "same-origin" })
        .then(async (response) => {
          if (!response.ok) throw new Error(response.statusText);
          const login = loginUrl(response, url);
          const html = login ? "" : await response.text();
          if (!login && contentOf(stub) === content) return swapIn(stub, html);
          // Only a press leaves the page: a hover or a Tab over the stub asks for nothing.
          if (login && stub._formworkPress) location.assign(login);
          loading.delete(stub);
          if (login) return;
          delete stub._formworkPress;
          if (stub.contains(document.activeElement)) load(stub);
        })
        // The next hover, focus or press tries again.
        .catch(() => loading.delete(stub));
      loading.set(stub, done);
    }
    return loading.get(stub);
  };

  // A pointer that only passes over a list loads nothing.
  let hover = null;
  document.addEventListener(
    "pointerover",
    (event) => {
      const stub = stubOf(event);
      if (!stub || stub === hover?.stub || loading.has(stub)) return;
      clearTimeout(hover?.timer);
      hover = { stub, timer: setTimeout(() => load(stub), STUB_HOVER_DELAY) };
    },
    true,
  );
  document.addEventListener(
    "pointerout",
    (event) => {
      if (!hover || hover.stub.contains(event.relatedTarget)) return;
      clearTimeout(hover.timer);
      hover = null;
    },
    true,
  );
  for (const type of ["focusin", "pointerdown"]) {
    document.addEventListener(
      type,
      (event) => {
        const stub = stubOf(event);
        if (stub) load(stub);
      },
      true,
    );
  }
  document.addEventListener(
    "click",
    (event) => {
      const stub = stubOf(event);
      if (!stub) return;
      // The stub's <details> must not open empty. The full widget gets the press.
      event.preventDefault();
      stub._formworkPress = event.target.closest(
        'summary, input, button, [role="group"], .combobox-display, .formwork-chips',
      );
      load(stub);
    },
    true,
  );
  // A swap that brings a stub where the page shows the full widget, or the
  // full widget where the page shows a stub (a save renders a field with an
  // error in full), puts the new one in plainly first. A morph would keep the
  // full widget's Alpine bindings on the stub, or leave the full widget unbound.
  // The focus stays: a save sent with Enter from a loaded date picker leaves
  // it on the stub, which loads the full widget again.
  document.addEventListener("htmx:before:swap", (e) => {
    for (const task of e.detail.tasks ?? []) {
      for (const root of task.fragment?.querySelectorAll("[data-formwork-stub], [data-formwork-lazy]") ?? []) {
        const old = root.id && document.getElementById(root.id);
        if (!old || old.hasAttribute("data-formwork-stub") === root.hasAttribute("data-formwork-stub")) continue;
        // The morph leaves a widget alone that the user edited after the request.
        if (root.hasAttribute("data-formwork-stub") && old._formworkEditedAfter >= e.detail.ctx?.formworkRequest) continue;
        const active = old.contains(document.activeElement) ? document.activeElement : null;
        const fresh = root.cloneNode(true);
        old.replaceWith(fresh);
        if (active) (twin(fresh, old, active) ?? fresh.querySelector('summary, input:not([type="hidden"])'))?.focus();
      }
    }
  });
}

if (typeof document !== "undefined") {
  document.addEventListener("htmx:before:swap", (e) => {
    for (const task of e.detail.tasks ?? []) {
      // A widget that replaces a started one starts with it, so a morph that
      // clones Alpine state onto the new markup finds it bound. Without an id
      // the old widget is unknown, and the new one starts as before.
      for (const root of task.fragment?.querySelectorAll("[data-formwork-lazy]") ?? []) {
        if (!root.id || document.getElementById(root.id)?._formworkStarted) root._formworkStarted = true;
      }
    }
  });
}

const baseData = () => ({
  _v: 0,
  _pickedAfter: 0,
  search: "",
  showSearch: false,
  placeholder: "",
  // The option value of the row the arrow keys highlight, and that row's id.
  highlighted: null,
  highlightId: "",
  _typed: "",
  _typedAt: 0,
  dropUp: false,
  hasError: false,
  // The search text that the rows of a searched list answer, and whether an
  // Enter waits for the answer to the current text.
  _answered: "",
  _confirmWaits: false,
  _rowCount: 0,
  _unfollow: null,
  _panelWidth: 0,
  _unfilteredHeight: null,

  // The panel's height cap, the height below which it flips up, whether it is
  // at least as wide as its trigger, and whether it keeps the width it opened
  // with. The calendar panels change them.
  panelMaxHeight: PANEL_MAX_HEIGHT,
  panelUsableHeight: PANEL_USABLE_HEIGHT,
  panelMatchesTrigger: true,
  panelKeepsWidth: true,

  // What the panel opens under. A combo box with chips overrides it.
  get anchor() {
    return this.$root;
  },

  // The <details> element owns the open state; the combobox is a plain <div>
  // and overrides this.
  get isOpen() {
    return this.$root.open === true;
  },

  // Set by the widget template when the list is filled by the search endpoint.
  get hasSearchUrl() {
    return this.$root.dataset.hasSearchUrl === "true";
  },

  // The text the list is filtered by and the search endpoint receives.
  get query() {
    return this.search;
  },

  close() {
    this.$root.open = false;
    this.hidePanel();
    this.clearHighlight();
  },

  // formwork-core numbers the requests and stamps the roots a swap brings in.
  notePick() {
    this._pickedAfter = document._formworkRequests ?? 0;
  },

  // Asked by the formwork morph before a morph touches this root. The answer
  // to a request older than the latest pick is a stale echo: it would revert
  // the pick, whose change event armed a newer request. The answer to a
  // request that carried the pick is the server's word, even when it holds
  // another value.
  acceptMorph(newNode) {
    return !(newNode._formworkRequest <= this._pickedAfter);
  },

  // Escape closes an open panel and goes no further, so a <dialog> around
  // the widget stays open. Cancelling the key also keeps the search box from
  // clearing itself, so the query is cleared here. Focus inside the closing
  // panel goes back to the trigger instead of to the page.
  onEscape(event) {
    if (!this.isOpen || composing(event)) return;
    event.preventDefault();
    event.stopPropagation();
    const refocus = this.$refs.panel?.contains(document.activeElement);
    if (this.search) this.clearSearch();
    this.close();
    if (refocus) this.$root.querySelector("summary")?.focus();
  },

  // Focus moving to another control closes the panel. Without a related
  // target (a click on the page, a switch to another window) it stays open:
  // the click listener above handles the click.
  onFocusOut(event) {
    if (outside(this.$root, event.relatedTarget)) this.close();
  },

  // A press on a part of the panel that takes no focus keeps focus where it
  // is, so the keys still reach the widget after a drag of the scrollbar.
  keepFocus(event) {
    if (!this.$root.contains(event.target.closest(FOCUSABLE))) event.preventDefault();
  },

  // Anchor names must be unique per instance, so they are inline styles
  // rather than a stylesheet rule.
  anchorPanel() {
    const root = this.anchor;
    const panel = this.$refs.panel;
    if (!panel || !supportsPopover) return;
    const apply = () => {
      panel.setAttribute("popover", "manual");
      if (supportsAnchor) {
        if (!root.style.anchorName) root.style.anchorName = `--formwork-anchor-${++anchorSeq}`;
        panel.style.positionAnchor = root.style.anchorName;
      }
    };
    apply();
    // A morph syncs attributes back to the server HTML, which carries none
    // of the inline styles: the anchor name and the placement get stripped.
    // Re-assert them; the observer runs before the next paint, so an open
    // panel never renders unplaced. The same holds for a panel that x-show
    // shows on the frame after the open: the placement waits for its box.
    // Until then there is nothing to place, and apply() must not run, or its
    // writes call the observer again before x-show ever gets the frame.
    const observer = new MutationObserver(() => {
      const intact =
        panel.getAttribute("popover") === "manual" &&
        (!supportsAnchor || (root.style.anchorName && panel.style.positionAnchor)) &&
        (!this.isOpen ||
          !panel.getClientRects().length ||
          (panel.matches(":popover-open") && panel.style.maxHeight));
      if (intact) return;
      apply();
      this.reposition();
    });
    observer.observe(root, { attributeFilter: ["style"] });
    observer.observe(panel, { attributeFilter: ["style", "popover"] });
    // Deliberate teardowns (the screenshot harness flattens panels into normal
    // flow) must disconnect this first or the re-assert fights them.
    panel._formworkPopoverObserver = observer;
  },

  // Whether the panel drops up from the trigger at rect, and the height it is
  // capped at there. Down is the default. Flip up only when the room below is
  // too cramped and above holds more.
  dropFor(rect) {
    const panel = this.$refs.panel;
    const reserved = PANEL_OFFSET + VIEWPORT_MARGIN;
    const below = window.innerHeight - rect.bottom - reserved;
    const above = rect.top - reserved;
    // A searched list arrives after the open.
    // scrollHeight is the padding box; max-height caps the border box.
    const measured = panel.scrollHeight + borderHeight(panel);
    const wanted = this.hasSearchUrl ? this.panelMaxHeight : Math.min(measured, this.panelMaxHeight);
    const up = below < Math.min(wanted, this.panelUsableHeight) && above > below;
    // The cap is the room, not the list's height now: a list placed while a
    // filter hides most of it grows back when the filter clears.
    return { up, cap: Math.max(Math.min(this.panelMaxHeight, up ? above : below), 0) };
  },

  // The panel is a popover: the top layer escapes any clipping ancestor, such
  // as a modal body. It drops where dropFor() says, with its height capped so
  // it stays on screen.
  setDropDirection() {
    const panel = this.$refs.panel;
    if (!panel?.isConnected || !supportsPopover) return;
    if (!panel.matches(":popover-open")) {
      try {
        panel.showPopover();
      } catch {
        return;
      }
    }
    // x-show shows the panel on the next frame, which can come after the open
    // calls this. A panel with no box has nothing to measure; anchorPanel()
    // places it when x-show's style change comes.
    if (!panel.getClientRects().length) return;
    const rect = this.anchor.getBoundingClientRect();
    // Width first: it decides how the options wrap, so the measured height.
    if (!supportsAnchor && this.panelMatchesTrigger) panel.style.minWidth = `${rect.width}px`;
    // A list that scrolls when nothing filters it reserves the scrollbar's
    // gutter, like the page, so the rows keep their width while a filter
    // shortens it. It scrolls past the height cap, which the room on screen
    // can lower. Its height is measured once an open, and the gutter first
    // set before the kept width, which the gutter is part of. A searched list
    // gets its rows after the open, and the stylesheet reserves its gutter.
    const list = this.$refs.options;
    const reserveGutter = (cap) => {
      if (this._unfilteredHeight !== null && this._unfilteredHeight > cap) panel.style.scrollbarGutter = "stable";
    };
    if (this._unfilteredHeight === null && list && !this.hasSearchUrl) {
      this._unfilteredHeight = unfilteredHeight(panel, list);
      reserveGutter(this.dropFor(rect).cap);
    }
    // An open list keeps the width it opened with, so the options that a search
    // filters out or brings in wrap instead of resizing it. A morph strips the
    // inline width, and the next placement puts it back.
    if (this.panelKeepsWidth) {
      this._panelWidth ||= Math.ceil(panel.getBoundingClientRect().width);
      panel.style.width = `${this._panelWidth}px`;
    }
    const { up, cap } = this.dropFor(rect);
    this.dropUp = up;
    panel.style.maxHeight = `${cap}px`;
    // The room can shrink while the list is open, on a scroll of the page.
    reserveGutter(cap);
    if (supportsAnchor) {
      panel.style.positionArea = `${this.dropUp ? "block-start" : "block-end"} span-inline-end`;
      return;
    }
    const width = panel.offsetWidth;
    panel.style.left = `${Math.max(VIEWPORT_MARGIN, Math.min(rect.left, window.innerWidth - width - VIEWPORT_MARGIN))}px`;
    panel.style.top = this.dropUp ? "auto" : `${rect.bottom + PANEL_OFFSET}px`;
    panel.style.bottom = this.dropUp ? `${window.innerHeight - rect.top + PANEL_OFFSET}px` : "auto";
  },

  reposition() {
    if (this.isOpen) this.setDropDirection();
  },

  // Runs fn, such as a focus or a scroll in the panel, after the next render,
  // once the open panel shows. x-show shows it on a frame after the open, which
  // can come after $nextTick, and a hidden panel takes no focus or scroll. The
  // frame callback runs after x-show's, before the panel's first paint.
  afterShow(fn) {
    const shown = () => this.isOpen && this.$refs.panel?.getClientRects().length;
    this.$nextTick(() => {
      if (shown()) fn();
      else requestAnimationFrame(() => shown() && fn());
    });
  },

  showPanel() {
    this.setDropDirection();
    if (supportsAnchor || this._unfollow) return;
    // Without anchor positioning the panel follows its trigger by hand, and
    // re-measures when a swap resizes it or the trigger grows.
    const follow = () => this.reposition();
    const resize = new ResizeObserver(follow);
    resize.observe(this.$refs.panel);
    resize.observe(this.anchor);
    window.addEventListener("scroll", follow, true);
    window.addEventListener("resize", follow);
    this._unfollow = () => {
      resize.disconnect();
      window.removeEventListener("scroll", follow, true);
      window.removeEventListener("resize", follow);
    };
  },

  hidePanel() {
    this._unfollow?.();
    this._unfollow = null;
    const panel = this.$refs.panel;
    if (panel?.matches(":popover-open")) panel.hidePopover();
    this._panelWidth = 0;
    panel?.style.removeProperty("width");
    this._unfilteredHeight = null;
    panel?.style.removeProperty("scrollbar-gutter");
    // Without a cap the next open counts as unplaced until it is placed.
    panel?.style.removeProperty("max-height");
  },

  // The toggle event runs after the browser can paint the open panel, so the
  // open attribute decides instead: a MutationObserver runs before that paint.
  // A disabled widget stays shut; a disabled <fieldset> reaches form controls
  // but not the <summary> trigger.
  watchOpen() {
    const el = this.$root;
    const sync = () => {
      if (!el.open) {
        this.hidePanel();
        return;
      }
      if (el.dataset.disabled === "true" || el.closest("fieldset:disabled")) {
        el.open = false;
        return;
      }
      this.fillOptions();
      this.showPanel();
    };
    new MutationObserver(sync).observe(el, { attributeFilter: ["open"] });
    // A widget that a script opened starts on the toggle event, after the change.
    if (el.open) sync();
  },

  // The rows of a table column list their options once, in a <template>
  // that each row's list copies when it first opens. A morph empties the
  // list again, and the next open copies the rows anew.
  fillOptions() {
    const list = this.$refs.options;
    const source = list?.dataset.options && document.getElementById(list.dataset.options);
    if (!source || list.querySelector("[role=option]")) return;
    list.replaceChildren(source.content.cloneNode(true));
    this.syncChecked?.();
    this.syncRows();
  },

  onToggle() {
    if (!this.$el.open) {
      this.clearHighlight();
      return;
    }
    if (this.showSearch) setTimeout(() => this.$refs.search?.focus(), 0);
  },

  onNav(event, dir) {
    if (!this.isOpen || composing(event)) return;
    event.preventDefault();
    this.nav(dir);
  },

  onEnter(event) {
    if (!this.isOpen || composing(event) || event.target.closest("button")) return;
    event.preventDefault();
    // The first row answers an older text until the server's answer is here.
    if (this.highlightedOption() || this.listIsCurrent()) this.confirm();
    else this._confirmWaits = true;
  },

  // A list that opens for the first time holds a row that loads its first page.
  listIsCurrent() {
    if (!this.hasSearchUrl) return true;
    return this._answered === this.query && !this.$refs.options.querySelector("[hx-trigger=revealed]");
  },

  confirmWaiting() {
    if (!this._confirmWaits || !this.listIsCurrent()) return;
    this._confirmWaits = false;
    this.syncChecked?.();
    this.confirm();
  },

  // Client-side filtering only: a swapped-in list brings its own empty row.
  // Reads the rows, not their layout, so it does not wait on their x-show.
  get noResults() {
    const query = this.query;
    if (this.hasSearchUrl || !query) return false;
    return ![...this.$refs.options.querySelectorAll("li[role=option]")].some((li) => matchesQuery(li, query));
  },

  clearSearch() {
    clearInput(this.$refs.search);
  },

  clearHighlight() {
    this.highlighted = null;
    this._confirmWaits = false;
  },

  // Shows the rows that match the search and marks the selected and the
  // highlighted one, from one effect on the list. Bindings on each row cost
  // far more: a list of rows with a few dropdowns each sets up thousands of
  // them on load. Rows that a search, "Load more" or a morph brings in are
  // marked through the list's observer.
  syncRows() {
    // Read up front, so the effect follows them while the list is empty. The
    // server filters a searched list itself, on more fields than the label.
    const query = this.hasSearchUrl ? "" : this.query;
    const highlighted = this.highlighted;
    const highlightId = this.highlightId;
    this._v;
    const list = this.$refs.options;
    if (!list) return;
    const selectable = typeof this.isSelected === "function";
    for (const row of list.children) {
      const option = "label" in row.dataset;
      if (!option && !("group" in row.dataset)) continue;
      setShown(row, matchesQuery(row, query));
      if (!option) continue;
      const lit = highlighted !== null && row.querySelector("[data-value]")?.dataset.value === highlighted;
      if (selectable) setAttribute(row, "aria-selected", String(this.isSelected(row)));
      row.classList.toggle("highlighted", lit);
      if (lit && highlightId) {
        setAttribute(row, "id", highlightId);
        row._formworkOwnId = highlightId;
      } else if (row.id) row.removeAttribute("id");
    }
    if (!list._formworkRows) {
      list._formworkRows = new MutationObserver(() => {
        this.dropRepeatedRows();
        this.syncRows();
        this.confirmWaiting();
      });
      list._formworkRows.observe(list, { childList: true, subtree: true, attributeFilter: ROW_ATTRIBUTES });
    }
    // These writes need no second pass.
    list._formworkRows.takeRecords();
  },

  // The list shows the selected rows past its first page from the start, and
  // their own page brings them again. A page that brings nothing else loads
  // the next one, so each "Load more" adds rows.
  dropRepeatedRows() {
    if (!this.hasSearchUrl) return;
    const list = this.$refs.options;
    const values = new Set();
    const repeated = [];
    for (const option of list.querySelectorAll("li[role=option] > [data-value]")) {
      if (values.has(option.dataset.value)) repeated.push(option.closest("li"));
      values.add(option.dataset.value);
    }
    const last = repeated.at(-1)?.nextElementSibling;
    for (const row of repeated) row.remove();
    const more = repeated.length && values.size === this._rowCount && last?.querySelector("button[hx-get]");
    this._rowCount = values.size;
    // htmx sets the button up after the swap.
    if (more) setTimeout(() => more.click());
  },

  // The text box keeps focus while the arrows move the highlight, so it
  // points screen readers at the highlighted row by id.
  get activeOption() {
    return this.highlighted === null ? undefined : this.highlightId;
  },

  nav(dir) {
    const visible = visibleOptions(this);
    if (!visible.length) return;
    this._confirmWaits = false;
    let idx = visible.findIndex((el) => el.dataset.value === this.highlighted);
    if (idx === -1) idx = dir > 0 ? 0 : visible.length - 1;
    else idx = (idx + dir + visible.length) % visible.length;
    this.highlight(visible[idx]);
  },

  highlight(option) {
    // A new id for each step, so a screen reader announces the move.
    this.highlightId = `formwork-option-${++highlightIds}`;
    this.highlighted = option.dataset.value;
    // The row scrolls clear of the sticky search box, and the first row of a
    // group brings its heading along. A morph strips the inline padding, and
    // the next step puts it back.
    const panel = this.$refs.panel;
    const searchBox = this.$refs.search?.closest(".sticky");
    if (panel) panel.style.scrollPaddingTop = searchBox?.offsetHeight ? `${searchBox.offsetHeight}px` : "";
    const row = option.closest("li");
    let heading = row.previousElementSibling;
    while (heading?.style.display === "none") heading = heading.previousElementSibling;
    if (heading && "group" in heading.dataset) heading.scrollIntoView({ block: "nearest" });
    row.scrollIntoView({ block: "nearest" });
  },

  // The keys of a native <select>, for a list without a search box: Home and
  // End, and letters, which also open the list.
  onKey(event) {
    const letter = event.key.length === 1 && event.key !== " " && !event.ctrlKey && !event.metaKey && !event.altKey;
    const edge = this.isOpen && ["Home", "End"].includes(event.key);
    if (this.showSearch || composing(event) || !(letter || edge)) return;
    event.preventDefault();
    if (letter) {
      const now = performance.now();
      this._typed = (now - this._typedAt < TYPE_AHEAD_PAUSE ? this._typed : "") + event.key.toLowerCase();
      this._typedAt = now;
      this.$root.open = true;
    }
    this.afterShow(() => {
      const option = letter ? this.typedAhead(this._typed) : visibleOptions(this).at(event.key === "Home" ? 0 : -1);
      if (option) this.highlight(option);
    });
  },

  // The same letter again goes to the next option that starts with it.
  typedAhead(typed) {
    const options = visibleOptions(this);
    const from = options.findIndex((el) => el.dataset.value === this.highlighted);
    const again = [...typed].every((letter) => letter === typed[0]);
    const text = again ? typed[0] : typed;
    const start = again ? from + 1 : Math.max(from, 0);
    return [...options.slice(start), ...options.slice(0, start)].find((el) =>
      el.closest("li").dataset.label.toLowerCase().startsWith(text),
    );
  },

  highlightedOption() {
    if (this.highlighted === null) return undefined;
    return visibleOptions(this).find((el) => el.dataset.value === this.highlighted);
  },

  confirmTarget() {
    return this.highlightedOption() ?? visibleOptions(this)[0];
  },

  // The rows a typed search brought in are the answer to that search; the
  // form's own render lists other rows, so a morph leaves them. It also
  // leaves an open list, whose first page the render does not hold, and the
  // copied rows of a table column, which the render leaves out.
  keepSearchedList() {
    const list = this.$refs.options;
    if (!list) return;
    const elsewhere = () => this.hasSearchUrl || "options" in list.dataset;
    list._formworkAcceptMorph = () => {
      if (elsewhere() && (this.query || this.isOpen)) return false;
      this._answered = "";
      return true;
    };
  },

  // htmx 4 builds the GET query from the request body. The search box has no
  // name, so the form never posts it. The ComboBox input has the field name,
  // which could shadow a search param, so its text goes out as q only.
  onSearchConfig(event) {
    const body = event.detail.ctx.request.body;
    if (this.$root.dataset.name) body.delete(this.$root.dataset.name);
    body.set("q", this.query);
    event.detail.ctx.formworkQuery = this.query;
  },

  // Bound on the root, so it also covers "Load more". An error response must
  // not replace the list; a real one clears a previous error.
  onSearchBeforeSwap(event) {
    const ctx = event.detail.ctx;
    const status = ctx?.response?.status;
    if (status >= 400) {
      event.preventDefault();
      return;
    }
    if (status) this.hasError = false;
    if (ctx?.formworkQuery !== undefined) this._answered = ctx.formworkQuery;
  },

  onSearchError() {
    this.hasError = true;
    this._confirmWaits = false;
  },
});

// Merges descriptors rather than values: object spread would *call* every getter
// above against a component that Alpine has not bound yet, so `this.$root` is
// still undefined and the read throws before the widget ever initializes.
export const dropdownBase = (component) =>
  Object.defineProperties(
    {},
    {
      ...Object.getOwnPropertyDescriptors(baseData()),
      ...Object.getOwnPropertyDescriptors(component),
    },
  );
