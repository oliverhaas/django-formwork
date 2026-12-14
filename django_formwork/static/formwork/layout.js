/**
 * layout.js: the Alpine components of formwork/base.html, the theme menu and the toasts.
 */

const THEME_KEY = "formwork-theme";
const TOAST_DELAY = 6000;
const darkScheme = window.matchMedia("(prefers-color-scheme: dark)");

function storedTheme() {
  try {
    return localStorage.getItem(THEME_KEY) || "";
  } catch {
    return "";
  }
}

// Light and Dark show the page's light and dark theme, data-light-theme and data-dark-theme on <html>. System, "",
// picks one of them by the browser's color scheme; with DaisyUI's own light and dark, CSS does that without a script.
function applyTheme(choice) {
  const root = document.documentElement;
  const { lightTheme = "light", darkTheme = "dark" } = root.dataset;
  let theme = choice === "light" ? lightTheme : choice === "dark" ? darkTheme : choice;
  if (!theme && (lightTheme !== "light" || darkTheme !== "dark")) theme = darkScheme.matches ? darkTheme : lightTheme;
  if (theme) root.dataset.theme = theme;
  else delete root.dataset.theme;
}

darkScheme.addEventListener("change", () => applyTheme(storedTheme()));

document.addEventListener("alpine:init", () => {
  const Alpine = window.Alpine;

  // The user's choice, "light", "dark" or "" for System, kept in localStorage; base.html applies it before the
  // first paint.
  Alpine.data("formworkTheme", () => ({
    theme: "",

    init() {
      this.theme = storedTheme();
    },

    isTheme(theme) {
      return this.theme === theme;
    },

    setTheme(theme) {
      this.theme = theme;
      applyTheme(theme);
      try {
        if (theme) localStorage.setItem(THEME_KEY, theme);
        else localStorage.removeItem(THEME_KEY);
      } catch {
        // Private windows can refuse storage; the theme then lasts for this page only.
      }
      document.activeElement?.blur();
    },
  }));

  // A message that goes after a few seconds, unless it is sticky or the pointer or the focus is on it.
  Alpine.data("formworkToast", () => ({
    open: true,
    timer: null,

    init() {
      this.resume();
    },

    pause() {
      clearTimeout(this.timer);
    },

    resume() {
      if (!this.$root.dataset.sticky) this.timer = setTimeout(() => this.close(), TOAST_DELAY);
    },

    close() {
      this.open = false;
    },
  }));
});
