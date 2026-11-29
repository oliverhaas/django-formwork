/**
 * layout.js: the Alpine components of formwork/base.html, the theme menu and the toasts.
 */

const THEME_KEY = "formwork-theme";
const TOAST_DELAY = 6000;

document.addEventListener("alpine:init", () => {
  const Alpine = window.Alpine;

  // The theme the user picked, kept in localStorage; base.html applies it before the first paint.
  Alpine.data("formworkTheme", () => ({
    theme: "",

    init() {
      try {
        this.theme = localStorage.getItem(THEME_KEY) || "";
      } catch {
        this.theme = "";
      }
    },

    isTheme(theme) {
      return this.theme === theme;
    },

    setTheme(theme) {
      this.theme = theme;
      if (theme) document.documentElement.dataset.theme = theme;
      else delete document.documentElement.dataset.theme;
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
