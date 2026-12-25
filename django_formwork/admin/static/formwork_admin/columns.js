/**
 * columns.js: fits the changelist's columns to its width.
 *
 * Columns that don't fit hide from the right behind a "+N" toggle that shows them all.
 * The checkbox, the first column and the link columns always show, and the first two
 * stay in view while the table scrolls sideways. The choice to show all columns is
 * kept per model.
 *
 * The rows scroll with the page, and the header sticks under the page's top bar, whose
 * height base.html sets in --formwork-admin-top, and under the list's toolbar,
 * which sticks there first. The table's box clips its sides, so the
 * header can stick; a table with every column shown scrolls sideways in its box instead,
 * and its header then stays at the table's top.
 *
 * Load it as a classic script in <head>. It fits the table while the page parses, and
 * the changelist holds its first frame until the table is parsed (<link rel="expect">),
 * so the first frame shows the fitted table.
 */
(() => {
  const KEY = "formwork-admin-columns";
  // The shadows of the pinned columns and the stuck header fade with the theme's --depth, as Tailwind's do.
  const SHADOW = "light-dark(rgb(0 0 0 / calc(var(--depth, 1) * 0.14)), rgb(0 0 0 / calc(var(--depth, 1) * 0.55)))";
  const UNDER = "light-dark(rgb(0 0 0 / calc(var(--depth, 1) * 0.06)), rgb(0 0 0 / calc(var(--depth, 1) * 0.3)))";
  const TABLE = "#changelist-table";
  // A row's details span every column, so no column rule applies to them.
  const ROWS = `${TABLE} > :is(thead, tbody) > tr:not([data-empty], [data-row-details])`;
  const HEAD = `${TABLE} > thead > tr:not([data-empty])`;
  // A rule ends in tag names, so a change to the rules restyles the cells, not the page.
  const CELL = ":is(th, td)";
  // The room a new list's top keeps under the top bar.
  const GAP = 12;

  // Every rule lives in an adopted sheet, which a morph of the page content leaves alone. A change to a sheet
  // restyles the elements its rules can match, so the rules are split by what they match and by when they
  // change. The sheet pins the first columns and holds their shadow. The tools show the toggle and its count,
  // which only the toggle cells match. The cut hides the columns that don't fit, and the probe sets the table
  // to its narrowest. A measure changes only the cut and the probe, as only they set a width.
  const sheet = new CSSStyleSheet();
  const tools = new CSSStyleSheet();
  const cut = new CSSStyleSheet();
  const probe = new CSSStyleSheet();
  const heads = new CSSStyleSheet();
  document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet, tools, cut, probe, heads];
  // The probe names the table and the header's toggle by id, so it restyles those two alone.
  const PROBE = `${TABLE} { width: 0 } ${TABLE} #changelist-col-toggle { display: table-cell }`;

  const state = {
    scroller: null,
    widths: [],
    cells: 0,
    expanded: false,
    // An error in a column the cut hides shows every column, until the user folds them again.
    forced: null,
    hidden: [],
    pins: [],
    start: false,
    end: false,
    // The rows are scrolled under the header.
    below: false,
    rules: "",
    tools: "",
    cut: "",
    head: "",
    key: "",
  };

  // A sheet changes only when its text does, as each change restyles the cells.
  const write = (target, key, text) => {
    if (text === state[key]) return;
    target.replaceSync(text);
    state[key] = text;
  };

  const resized = new ResizeObserver(() => fit());

  const storageKey = () => `${KEY}:${state.scroller.dataset.columns}`;

  const parts = () => {
    const scroller = document.getElementById("changelist-scroll");
    const table = scroller?.querySelector(":scope > table");
    const header = table?.tHead?.rows[0];
    // The header is complete after its last cell, the toggle, is parsed.
    if (!scroller?.dataset.columns || !header?.lastElementChild?.hasAttribute("data-col-toggle")) return null;
    return { scroller, table, cells: [...header.cells] };
  };

  // Each column's min-content width: the narrowest it gets before the table scrolls.
  const measure = () => {
    const found = parts();
    if (!found || !found.scroller.clientWidth) return;
    const { scroller, table, cells } = found;
    if (scroller !== state.scroller) {
      if (state.scroller) resized.unobserve(state.scroller);
      state.scroller = scroller;
      resized.observe(scroller);
      try {
        state.expanded = localStorage.getItem(storageKey()) === "all";
      } catch {
        state.expanded = false;
      }
    }
    probe.replaceSync(PROBE);
    write(cut, "cut", "");
    state.widths = cells.map((cell) => cell.getBoundingClientRect().width);
    probe.replaceSync("");
    state.cells = table.querySelectorAll("th, td").length;
    state.forced = null;
    fit(true);
  };

  // A fit trusts the widths it has. A cell that a swap or a script widened after the measure can make the
  // table wider than its box, and the fit then measures again; a table that fits keeps its widths.
  const fit = (measured = false) => {
    const found = parts();
    if (!found || found.scroller !== state.scroller) return;
    const { scroller, table, cells } = found;
    const space = scroller.clientWidth;
    if (!space) return;
    if (cells.length !== state.widths.length) return measure();
    const widths = state.widths;
    const toggle = cells.length - 1;
    const hidden = [];
    // The pinned columns and the toggle can be wider than the box on their own.
    let fits = true;
    if (widths.reduce((sum, width) => sum + width, 0) - widths[toggle] > space) {
      let room = space - widths[toggle];
      cells.forEach((cell, i) => {
        if (cell.hasAttribute("data-pin")) room -= widths[i];
      });
      fits = room >= 0;
      let full = false;
      cells.forEach((cell, i) => {
        if (!cell.hasAttribute("data-col") || cell.hasAttribute("data-pin")) return;
        full ||= widths[i] > room;
        if (full) hidden.push(i);
        else room -= widths[i];
      });
    }
    // A fresh render with an error checks the cut once and brings the first error into view.
    let error = null;
    if (state.forced === null) {
      error = table.querySelector(":scope > tbody > tr > [data-invalid]");
      state.forced = hidden.some((i) => table.querySelector(`:scope > tbody > tr > :nth-child(${i + 1})[data-invalid]`));
    }
    state.hidden = hidden;
    // The cells up to the first column stay in view while the table scrolls.
    state.pins = [];
    let inset = 0;
    for (const [i, cell] of cells.entries()) {
      state.pins.push({ position: i + 1, inset });
      inset += widths[i];
      if (cell.hasAttribute("data-col")) break;
    }
    paint();
    if (error) reveal(error);
    edges();
    if (!measured && fits && !open() && table.getBoundingClientRect().width > space + 1) return measure();
    label(cells);
    stick();
  };

  const open = () => state.expanded || Boolean(state.forced);

  // Scrolls the table sideways until the cell clears the toggle column.
  const reveal = (cell) => {
    const el = state.scroller;
    const box = el.getBoundingClientRect();
    const rect = cell.getBoundingClientRect();
    const room = state.hidden.length ? state.widths.at(-1) : 0;
    const rtl = getComputedStyle(el).direction === "rtl";
    const past = rtl ? box.left + room - rect.left : rect.right - (box.right - room);
    if (past > 0) el.scrollLeft += rtl ? -past : past;
  };

  const paint = () => {
    const dir = getComputedStyle(state.scroller).direction === "rtl" ? -1 : 1;
    // A pinned cell sits as high as the header's other cells, so their shadow ends at the pinned
    // column instead of darkening it under the pinned header cell's own shadow.
    const rules = state.pins.map(
      ({ position, inset }) =>
        `${ROWS} > ${CELL}:nth-child(${position}) { position: sticky; inset-inline-start: ${inset}px; z-index: 2; background-color: inherit }`,
    );
    const edge = state.pins.at(-1).position;
    if (state.start) rules.push(`${ROWS} > ${CELL}:nth-child(${edge}) { box-shadow: ${8 * dir}px 0 8px -8px ${SHADOW} }`);
    const toggles = [];
    let hide = "";
    if (state.hidden.length) {
      // The toggle's button has a fixed width, so its count and its icons set no width.
      toggles.push(
        `${ROWS} > [data-col-toggle] { display: table-cell; position: sticky; inset-inline-end: 0; z-index: 2; background-color: inherit }`,
        `${TABLE} [data-col-count]::after { content: "${state.hidden.length}" }`,
        `${TABLE} ${open() ? "[data-col-more]" : "[data-col-less]"} { display: none }`,
      );
      if (state.end) toggles.push(`${ROWS} > [data-col-toggle] { box-shadow: ${-8 * dir}px 0 8px -8px ${SHADOW} }`);
      if (!open()) hide = `${ROWS} > ${CELL}:is(${state.hidden.map((i) => `:nth-child(${i + 1})`).join(", ")}) { display: none }`;
    }
    // The header's pinned cells cover the header cells and the rows that scroll under them.
    const corners = state.pins.map(({ position }) => `:nth-child(${position})`);
    if (state.hidden.length) corners.push("[data-col-toggle]");
    rules.push(`${HEAD} > ${CELL}:is(${corners.join(", ")}) { z-index: 3 }`);
    // A table wider than its box scrolls sideways in it; any other box clips, so its header can stick to the page.
    // It clips both ways, as only then does it clip to its rounded corners. The menus and error tips in the
    // cells open in the top layer, so the clip doesn't cut them.
    if (!(state.hidden.length && open())) rules.push("#changelist-scroll { overflow: clip }");
    write(sheet, "rules", rules.join("\n"));
    write(tools, "tools", toggles.join("\n"));
    write(cut, "cut", hide);
  };

  // The shadows mark an edge that has columns scrolled under it.
  const edges = () => {
    const el = state.scroller;
    const scrolled = Math.abs(el.scrollLeft);
    const start = scrolled > 0;
    const end = scrolled + el.clientWidth < el.scrollWidth - 1;
    if (start === state.start && end === state.end) return;
    state.start = start;
    state.end = end;
    paint();
  };

  // The header cells stick under the top bar, and show a shadow while rows are under them.
  const stick = () => {
    const table = document.querySelector(TABLE);
    if (!table) return;
    const head = table.tHead?.getBoundingClientRect().top ?? 0;
    state.below = head - table.getBoundingClientRect().top > 0.5;
    // The list's toolbar sticks first, and the header under it. A table that scrolls sideways in its
    // box keeps its header at the top of that box. The toolbar's height takes in the room it keeps
    // under the top bar, and it is stuck while its bar has left the card's top edge.
    const toolbar = document.getElementById("changelist-toolbar");
    const bar = toolbar?.offsetHeight ?? 0;
    if (toolbar?.firstElementChild) {
      const edge = toolbar.parentElement.getBoundingClientRect().top;
      toolbar.toggleAttribute("data-stuck", toolbar.firstElementChild.getBoundingClientRect().top - edge > 0.5);
    }
    const top = state.hidden.length && open() ? "0px" : `calc(var(--formwork-admin-top, 0px) + ${bar}px)`;
    const rules = [`${HEAD} > ${CELL} { position: sticky; top: ${top}; z-index: 2; background-color: inherit }`];
    // Each cell draws its part of the shadow, edge to edge, so the shadow has no gaps.
    if (state.below) {
      rules.push(`${HEAD} > ${CELL}::after { content: ""; position: absolute; inset-inline: 0; top: 100%; height: 8px; background: linear-gradient(${UNDER}, #0000); pointer-events: none }`);
    }
    const text = rules.join("\n");
    if (text !== state.head) {
      heads.replaceSync(text);
      state.head = text;
    }
  };
  window.addEventListener("resize", stick, { passive: true });
  // The toolbar wraps on a narrow page, its texts change with the selection, and a save adds its messages.
  // While it sticks, the page scrolls by the height it gains or loses, so the rows stay where they are.
  // Nothing scrolls if the browser's scroll anchoring has held the rows already.
  const place = { height: 0, top: 0 };
  const keep = () => {
    place.height = document.getElementById("changelist-toolbar")?.offsetHeight ?? 0;
    place.top = document.querySelector(TABLE)?.getBoundingClientRect().top ?? 0;
  };
  const bars = new ResizeObserver(() => {
    const { height, top } = place;
    stick();
    keep();
    const grown = place.height - height;
    const held = Math.abs(place.top - top - grown) > 1;
    const stuck = document.getElementById("changelist-toolbar")?.hasAttribute("data-stuck");
    if (!height || !grown || held || !stuck) return;
    window.scrollBy({ top: grown, behavior: "instant" });
    stick();
    keep();
  });

  // A new list whose top is scrolled out of view starts at its top, under the top bar, so a page
  // link under the rows shows the next page's first rows. A morph of the same list keeps its place.
  const watch = () => {
    const el = document.getElementById("changelist-scroll");
    const key = el?.closest("[data-state]")?.dataset.state ?? "";
    if (el && key !== state.key) {
      const card = el.closest(".card") ?? el;
      const bar = parseFloat(getComputedStyle(el).getPropertyValue("--formwork-admin-top")) || 0;
      const above = card.getBoundingClientRect().top - bar - GAP;
      if (state.key && above < 0) window.scrollBy(0, above);
      state.key = key;
    }
    bars.disconnect();
    const bar = document.getElementById("changelist-toolbar");
    if (bar) bars.observe(bar);
    stick();
  };

  // A morph resets the button's attributes to the server's, so each fit sets them again.
  const label = (cells) => {
    const button = cells.at(-1).querySelector("button");
    if (!button) return;
    const text = open() ? button.dataset.less : button.dataset.more;
    const names = state.hidden.map((i) => cells[i].textContent.trim()).join(", ");
    const attrs = { "aria-expanded": String(open()), "aria-label": text, title: open() || !names ? text : `${text}: ${names}` };
    for (const [name, value] of Object.entries(attrs)) {
      if (button.getAttribute(name) !== value) button.setAttribute(name, value);
    }
  };

  const toggle = () => {
    state.expanded = !open();
    state.forced = false;
    try {
      if (state.expanded) localStorage.setItem(storageKey(), "all");
      else localStorage.removeItem(storageKey());
    } catch {
      // Private windows can refuse storage; the choice then lasts for this page only.
    }
    fit();
  };

  // Fits the table that the parser has added before each frame, so no frame shows it
  // unfitted. Each fit lays out the whole table, so it runs once per frame, not once per
  // parsed chunk. The first frame waits for the footer, which ends the card, so the fit
  // runs as soon as the footer is parsed and sees every row before that frame starts.
  let frame = 0;
  let ended = false;
  // A script that changes the fitted table before the page has loaded, such as one that fills a
  // cell, gets it measured again then; a table that nothing changed keeps its fit.
  let changed = true;
  // The attributes that can change a cell's width; htmx marks links and forms with others.
  const SHAPE = ["class", "style", "hidden", "x-cloak"];
  const changes = new MutationObserver(() => {
    changed = true;
    changes.disconnect();
  });
  const parsed = () => {
    cancelAnimationFrame(frame);
    frame = 0;
    const table = document.querySelector(TABLE);
    if (table && table.querySelectorAll("th, td").length !== state.cells) {
      measure();
      if (ended) {
        changed = false;
        changes.observe(table, { subtree: true, childList: true, characterData: true, attributeFilter: SHAPE });
      }
    }
    if (ended) stick();
  };
  const parsing = new MutationObserver(() => {
    if (!ended && document.getElementById("changelist-footer")) {
      ended = true;
      parsed();
    } else {
      frame ||= requestAnimationFrame(parsed);
    }
  });
  parsing.observe(document.documentElement, { childList: true, subtree: true });
  document.addEventListener("DOMContentLoaded", () => {
    parsing.disconnect();
    if (changes.takeRecords().length) changed = true;
    changes.disconnect();
    cancelAnimationFrame(frame);
    frame = 0;
    const table = document.querySelector(TABLE);
    if (changed || table?.querySelectorAll("th, td").length !== state.cells) measure();
    else fit();
    watch();
  });

  // A swap that brings in new results fits them afresh; one that fills a dialog leaves the table as it is.
  // It fits as the swap puts the results in, so a page's crossfade (a view transition) shows the fitted table.
  // A swap inside the rows, such as the rows that a save sends back, gets the table fitted again after the
  // swaps of its response, in the same task, so no frame shows a column that a new value widened.
  let refit = false;
  document.addEventListener("htmx:before:settle", (event) => {
    if (event.target.contains?.(document.getElementById("changelist-scroll"))) {
      measure();
      watch();
    } else if (!refit && event.target.closest?.(`${TABLE} > tbody`) && !event.target.closest("[data-row-details]")) {
      refit = true;
      queueMicrotask(() => {
        refit = false;
        fit();
      });
    }
  });
  // A font that loads while the parser adds rows leaves the measure to the end of the table, which no
  // frame shows before.
  document.fonts?.addEventListener("loadingdone", () => {
    if (document.readyState === "loading" && !ended) {
      state.cells = 0;
      return;
    }
    measure();
    stick();
  });
  document.addEventListener(
    "scroll",
    (event) => {
      if (event.target === document) {
        stick();
        keep();
      } else if (event.target === state.scroller) edges();
    },
    { capture: true, passive: true },
  );
  document.addEventListener("click", (event) => {
    if (event.target.closest?.(`${TABLE} [data-col-toggle] button`)) toggle();
  });

  // A header's help tip opens inside the table's box, which clips it. It moves back from the box's
  // edge, and its tail keeps pointing at the icon. admin.css lifts its header over the pinned columns.
  const TIP_MARGIN = 8;
  const fitTip = (event) => {
    const tip = event.target.closest?.(`${TABLE} > thead .formwork-help-tip`);
    const box = document.getElementById("changelist-scroll")?.getBoundingClientRect();
    const content = tip?.querySelector(":scope > .tooltip-content");
    if (!box || !content) return;
    content.style.removeProperty("--tt-trans");
    const rect = content.getBoundingClientRect();
    const shift = Math.min(0, box.right - TIP_MARGIN - rect.right) || Math.max(0, box.left + TIP_MARGIN - rect.left);
    if (shift) content.style.setProperty("--tt-trans", `${shift}px`);
  };
  document.addEventListener("pointerover", fitTip, { passive: true });
  document.addEventListener("focusin", fitTip);
})();
