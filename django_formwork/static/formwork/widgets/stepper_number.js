// Alpine.data component for the formwork StepperNumberInput widget.
// Loaded as an ES module via Media.js or imported by formwork.js.

// The values stay text, which keeps the digits that a float would round away.
const plain = (text) =>
  /e/i.test(text) ? Number(text).toLocaleString("en", { useGrouping: false, maximumFractionDigits: 20 }) : text;
const decimals = (text) => (text.split(".")[1] ?? "").length;
const scaled = (text, places) => {
  const [whole, fraction = ""] = text.split(".");
  return BigInt(whole + fraction.padEnd(places, "0"));
};

const add = (value, step, direction) => {
  const places = Math.max(decimals(value), decimals(step));
  const sum = scaled(value, places) + BigInt(direction) * scaled(step, places);
  const digits = String(sum < 0n ? -sum : sum).padStart(places + 1, "0");
  const text = places ? `${digits.slice(0, -places)}.${digits.slice(-places)}`.replace(/\.?0+$/, "") : digits;
  return sum < 0n ? `-${text}` : text;
};

document.addEventListener("alpine:init", () => {
  Alpine.data("formworkStepperNumber", () => ({
    // The input holds the value, so a morph that changes it needs no sync.
    step(direction) {
      const input = this.$refs.input;
      if (input.readOnly) return;
      const step = Number(input.step) ? plain(input.step) : "1";
      this.commit(add(plain(input.value), step, direction), this.$root.dataset.min ?? input.min);
      input.dispatchEvent(new Event("change", { bubbles: true }));
    },

    // Typing stays untouched so the field can be cleared; only a settled value is coerced.
    onChange() {
      const input = this.$refs.input;
      if (input.value !== "") this.commit(input.value, input.min);
    },

    commit(text, min) {
      const input = this.$refs.input;
      if (min !== "" && Number(text) < Number(min)) text = min;
      if (input.max !== "" && Number(text) > Number(input.max)) text = input.max;
      if (this.$root.dataset.integer === "true") text = String(scaled(plain(text).split(".")[0], 0));
      if (input.value !== text) input.value = text;
    },
  }));
});
