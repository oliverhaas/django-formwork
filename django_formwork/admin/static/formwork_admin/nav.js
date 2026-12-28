/**
 * nav.js: keeps the sidebar's list of models where this tab left it, with the current model in view.
 *
 * A link in the sidebar morphs the page and leaves the list where it is. A page load, a reload or
 * the back button renders the list again. Load this as a classic script in <head>, like columns.js:
 * it scrolls the list as soon as it is parsed, so the first frame shows it in place.
 */
(() => {
  const KEY = "formwork-admin-nav-scroll";

  let placed;

  const place = (list) => {
    if (list === placed) return;
    placed = list;
    try {
      list.scrollTop = Number(sessionStorage.getItem(KEY)) || 0;
    } catch {
      // Private windows can refuse storage.
    }
    const active = list.querySelector("[aria-current=page]");
    if (active) {
      const item = active.getBoundingClientRect();
      const box = list.getBoundingClientRect();
      if (item.top < box.top || item.bottom > box.bottom) {
        list.scrollTop += item.top - box.top - (box.height - item.height) / 2;
      }
    }
    list.addEventListener(
      "scroll",
      () => {
        try {
          sessionStorage.setItem(KEY, String(list.scrollTop));
        } catch {
          // As above.
        }
      },
      { passive: true },
    );
  };

  const parsing = new MutationObserver(() => {
    const list = document.querySelector("[data-nav-list]");
    // The parser is past the list once something follows it.
    if (!list?.nextSibling) return;
    parsing.disconnect();
    place(list);
  });
  parsing.observe(document.documentElement, { childList: true, subtree: true });
  document.addEventListener("DOMContentLoaded", () => parsing.disconnect());
  // The back button puts a new list into the page. Settling starts before the browser draws it.
  document.addEventListener("htmx:before:settle", () => {
    const list = document.querySelector("[data-nav-list]");
    if (list) place(list);
  });
})();
