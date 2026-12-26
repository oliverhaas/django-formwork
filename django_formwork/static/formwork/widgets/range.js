// Range: a native slider, and a hidden input that posts its value. The slider
// always stands on a number, so the hidden input keeps an empty value, or one
// outside the bounds or steps, until the user moves the slider.

document.addEventListener("alpine:init", () => {
  Alpine.data("formworkRange", () => ({
    init() {
      const slider = this.$el;
      const hidden = slider.nextElementSibling;
      // One event for the field, from the input that has its name and value.
      const pass = (event) => {
        event.stopPropagation();
        hidden.value = slider.value;
        hidden.dispatchEvent(new Event(event.type, { bubbles: true }));
      };
      slider.addEventListener("input", pass);
      slider.addEventListener("change", pass);
      // A morph can bring another value while the slider holds the focus, and
      // then leaves the slider as it is.
      new MutationObserver(() => {
        if (slider.value !== hidden.value) slider.value = hidden.value;
      }).observe(hidden, { attributes: true, attributeFilter: ["value"] });
    },
  }));
});
