/**
 * theme.js: sets the theme the user picked before the first paint, as layout.js and admin.js apply it.
 *
 * Load it as a classic script in <head>. data-key on the script tag names the localStorage entry.
 */
(() => {
  const { key } = document.currentScript.dataset;
  const root = document.documentElement;
  const { lightTheme = "light", darkTheme = "dark" } = root.dataset;
  let choice = "";
  try {
    choice = localStorage.getItem(key) || "";
  } catch {
    // Private windows can refuse storage.
  }
  let theme = choice === "light" ? lightTheme : choice === "dark" ? darkTheme : choice;
  if (!theme && (lightTheme !== "light" || darkTheme !== "dark")) {
    theme = matchMedia("(prefers-color-scheme: dark)").matches ? darkTheme : lightTheme;
  }
  if (theme) root.dataset.theme = theme;
})();
