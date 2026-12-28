// The behavior of the test pages themselves, in a file so that it runs under a Content Security Policy.

document.addEventListener("DOMContentLoaded", () => {
  const theme = document.documentElement.dataset.theme;
  const radio = document.querySelector(`input.theme-controller[value="${theme}"]`);
  if (radio) radio.checked = true;
});

document.addEventListener("change", (event) => {
  if (!event.target.matches("input.theme-controller")) return;
  document.documentElement.dataset.theme = event.target.value;
  localStorage.setItem("formwork-theme", event.target.value);
});

// htmx 4 keeps a delay timer per trigger. A timer from earlier typing would fire after the POST of a submit,
// reset or delete and replace its result.
const cancelTimers = (form) => {
  for (const spec of form?._htmx?.triggerSpecs ?? []) {
    clearTimeout(spec.timeout);
    spec.timeout = null;
  }
};

document.addEventListener(
  "submit",
  (event) => {
    if (event.target.matches("[data-no-submit]")) event.preventDefault();
    if (event.target.matches("[data-cancel-timers]")) cancelTimers(event.target);
  },
  true,
);

document.addEventListener(
  "click",
  (event) => cancelTimers(event.target.closest("button[data-cancel-timers]")?.form),
  true,
);
