// ColorPicker: a color as hex text, typed into the input or picked in the
// panel under it: a swatch, the area of saturation and brightness, the hue
// bar, the opacity bar, or the browser's eyedropper. The input posts the
// color as #rrggbb, or as #rrggbbaa when it is not opaque.

import { dropdownBase, outside, pageLang } from "./_helpers.js";

const clamp = (value, min, max) => Math.min(Math.max(value, min), max);
const hex2 = (value) => Math.round(value).toString(16).padStart(2, "0");

// The red, green, blue and opacity that hex text names, each 0 to 255, read
// as the server reads it: three, four, six or eight digits, with or without
// "#", four and eight only with opacity. Null for text that names no color.
const parseHex = (text, alpha) => {
  const match = /^#?([\da-f]{3,4}|[\da-f]{6}|[\da-f]{8})$/i.exec(text.trim());
  if (!match) return null;
  let digits = match[1];
  if (digits.length <= 4) digits = [...digits].map((digit) => digit + digit).join("");
  if (digits.length === 8 && !alpha) return null;
  return [0, 2, 4, 6].map((at) => (at < digits.length ? Number.parseInt(digits.slice(at, at + 2), 16) : 255));
};

// The hex the server writes: lowercase, and without the opacity of an opaque color.
const hexOf = ([red, green, blue, opacity]) =>
  `#${hex2(red)}${hex2(green)}${hex2(blue)}${opacity < 255 ? hex2(opacity) : ""}`;

// Hue in degrees, saturation and brightness from 0 to 1, to channels of 0 to 255.
const toRgb = (hue, saturation, brightness) => {
  const channel = (n) => {
    const k = (n + hue / 60) % 6;
    return 255 * brightness * (1 - saturation * Math.max(0, Math.min(k, 4 - k, 1)));
  };
  return [channel(5), channel(3), channel(1)];
};

const toHsv = (red, green, blue) => {
  const [r, g, b] = [red / 255, green / 255, blue / 255];
  const max = Math.max(r, g, b);
  const range = max - Math.min(r, g, b);
  let hue = 0;
  if (range && max === r) hue = ((g - b) / range + 6) % 6;
  else if (range && max === g) hue = (b - r) / range + 2;
  else if (range) hue = (r - g) / range + 4;
  return [hue * 60, max ? range / max : 0, max];
};

const AREA_KEYS = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] };

document.addEventListener("alpine:init", () => {
  Alpine.data("formworkColorPicker", () =>
    dropdownBase({
      open: false,
      alpha: false,
      // The color the panel shows: the hue in degrees, saturation and
      // brightness from 0 to 1, and the opacity from 0 to 255. A gray keeps
      // the hue it had, so the bar stays where the user left it.
      hue: 0,
      saturation: 0,
      brightness: 0,
      opacity: 255,
      // The color the input names, as the server writes it, or "".
      value: "",
      // What the input held when it last fired `change`.
      _committed: "",
      _writing: false,
      _quietFocus: false,
      canDrop: typeof window !== "undefined" && "EyeDropper" in window,

      // The panel keeps its own size.
      panelMaxHeight: Number.POSITIVE_INFINITY,
      panelUsableHeight: Number.POSITIVE_INFINITY,
      panelMatchesTrigger: false,
      panelKeepsWidth: false,

      init() {
        const el = this.$el;
        this.alpha = "alpha" in el.dataset;
        this.anchorPanel();
        // Open after x-show has run: a hidden panel has no height to measure.
        this.$watch("open", (open) => (open ? this.$nextTick(() => this.showPanel()) : this.hidePanel()));
        this.readInput();
        this._committed = this.$refs.input.value;
        // A morph keeps this component, so init() runs once. The value the
        // server sends re-syncs it.
        new MutationObserver(() => {
          this.readInput();
          this._committed = this.$refs.input.value;
        }).observe(el, { attributes: true, attributeFilter: ["data-value"] });
        el._formworkAcceptMorph = (newNode) => this.acceptMorph(newNode);
      },

      get isOpen() {
        return this.open;
      },

      // --- The color ---

      get rgb() {
        return toRgb(this.hue, this.saturation, this.brightness);
      },
      // The panel's colors, which its CSS reads.
      get paint() {
        const [red, green, blue] = this.rgb.map(Math.round);
        return {
          "--color-picker-hue": String(this.hue),
          "--color-picker-x": `${this.saturation * 100}%`,
          "--color-picker-y": `${(1 - this.brightness) * 100}%`,
          "--color-picker-rgb": `${red} ${green} ${blue}`,
          "--color-picker-alpha": String(this.opacity / 255),
        };
      },
      // The swatch at the start of the input, slashed while it names no color.
      get swatchFill() {
        return this.value || "none";
      },
      get hueDegrees() {
        return Math.round(this.hue);
      },
      get saturationPercent() {
        return Math.round(this.saturation * 100);
      },
      get opacityPercent() {
        return Math.round(this.opacity / 2.55);
      },
      get areaText() {
        const percent = new Intl.NumberFormat(pageLang(), { style: "percent" });
        return (this.$root.dataset.areaText || "")
          .replace("%(saturation)s", percent.format(this.saturation))
          .replace("%(brightness)s", percent.format(this.brightness));
      },
      get opacityText() {
        return new Intl.NumberFormat(pageLang(), { style: "percent" }).format(this.opacityPercent / 100);
      },
      setChannels([red, green, blue, opacity]) {
        const [hue, saturation, brightness] = toHsv(red, green, blue);
        // Black has no saturation either.
        if (saturation && brightness) this.hue = hue;
        if (brightness) this.saturation = saturation;
        this.brightness = brightness;
        this.opacity = opacity;
      },
      // Writes the panel's color into the input, which fires `input`.
      write() {
        this.value = hexOf([...this.rgb, this.alpha ? this.opacity : 255]);
        const input = this.$refs.input;
        input.value = this.value;
        this._writing = true;
        input.dispatchEvent(new Event("input", { bubbles: true }));
        this._writing = false;
      },
      // Fires `change` when the input holds another color than at the last one.
      commit() {
        const input = this.$refs.input;
        if (input.value === this._committed) return;
        this._committed = input.value;
        this.notePick();
        input.dispatchEvent(new Event("change", { bubbles: true }));
      },

      // --- The input ---

      readInput() {
        const channels = parseHex(this.$refs.input.value, this.alpha);
        this.value = channels ? hexOf(channels) : "";
        if (channels) this.setChannels(channels);
      },
      onType() {
        if (!this._writing) this.readInput();
      },
      // Text that names a color reads as the server writes it once the input is left.
      onTypeDone() {
        const input = this.$refs.input;
        if (this.value && input.value !== this.value) {
          input.value = this.value;
          this._writing = true;
          input.dispatchEvent(new Event("input", { bubbles: true }));
          this._writing = false;
        }
        this._committed = input.value;
      },
      // Enter commits and closes the panel. With the panel closed it also
      // submits the form, as in any text input.
      onEnter(event) {
        this.onTypeDone();
        this.commit();
        if (!this.open) return;
        event.preventDefault();
        this.close();
      },

      show() {
        if (this.open) return;
        this.readInput();
        this.open = true;
      },
      close() {
        this.open = false;
        this.hidePanel();
      },
      toggle() {
        if (this.open) this.close();
        else this.show();
      },
      // The box around the input is not a <label>, which would add the
      // toggle's name to the input's, so a click on its padding focuses the
      // input here.
      focusInput(event) {
        if (event.target.closest(".date-picker-toggle")) return;
        this.$refs.input.focus();
      },
      // Back in the input, without opening the panel again.
      quietFocus() {
        this._quietFocus = true;
        this.$refs.input.focus();
        this._quietFocus = false;
      },
      onInputFocus() {
        if (!this._quietFocus) this.show();
      },
      // Arrow Down moves from the input into the panel.
      onInputDown(event) {
        event.preventDefault();
        this.show();
        this.$nextTick(() => this.$refs.panel.querySelector('[tabindex="0"]')?.focus());
      },
      // A press in the panel leaves the focus in the input, so typing goes
      // on. The bars take it, so their arrow keys work.
      keepInputFocus(event) {
        if (event.target.closest("input")) return;
        if (this.$refs.input === document.activeElement) event.preventDefault();
      },
      // Leaving the widget commits the color. Moving to another control also
      // closes the panel; a click on the page closes it through @click.outside.
      onFocusOut(event) {
        const to = event.relatedTarget;
        if (to && this.$root.contains(to)) return;
        this.commit();
        if (outside(this.$root, to)) this.close();
      },
      // Escape closes an open panel and goes no further, so a <dialog> around
      // the widget stays open.
      onEscape(event) {
        if (!this.open) return;
        event.preventDefault();
        event.stopPropagation();
        const refocus = this.$refs.panel.contains(document.activeElement);
        this.close();
        if (refocus) this.quietFocus();
      },

      // --- The panel ---

      // A swatch, the eyedropper and a typed color set the opacity too.
      pick(channels) {
        if (!channels) return;
        this.setChannels(channels);
        this.write();
        this.commit();
      },
      pickSwatch(button) {
        this.pick(parseHex(button.dataset.value, true));
      },
      isPressed(button) {
        return button.dataset.value === this.value;
      },
      // The swatches are one tab stop: the pressed one, else the first.
      swatchTabindex(button) {
        const swatches = [...button.parentElement.children];
        const pressed = swatches.find((swatch) => swatch.dataset.value === this.value);
        return button === (pressed ?? swatches[0]) ? 0 : -1;
      },
      // The arrow keys move between the swatches, Up and Down by a row.
      onSwatchKey(event) {
        const swatch = event.target.closest("[data-value]");
        if (!swatch || event.altKey || event.ctrlKey || event.metaKey) return;
        const swatches = [...swatch.parentElement.children];
        const index = swatches.indexOf(swatch);
        const columns = getComputedStyle(swatch.parentElement).gridTemplateColumns.split(" ").length;
        const back = getComputedStyle(swatch).direction === "rtl" ? 1 : -1;
        const step = { ArrowLeft: back, ArrowRight: -back, ArrowUp: -columns, ArrowDown: columns }[event.key];
        let target = null;
        if (step) target = swatches[index + step];
        else if (event.key === "Home") target = swatches[0];
        else if (event.key === "End") target = swatches.at(-1);
        else return;
        event.preventDefault();
        target?.focus();
      },

      // A press on the area picks the point under it, and a drag follows the
      // pointer, also outside the area.
      dragArea(event) {
        if (event.button !== 0) return;
        const area = event.currentTarget;
        const move = (moved) => {
          const rect = area.getBoundingClientRect();
          this.saturation = clamp((moved.clientX - rect.left) / rect.width, 0, 1);
          this.brightness = clamp(1 - (moved.clientY - rect.top) / rect.height, 0, 1);
          this.write();
        };
        const end = () => {
          area.removeEventListener("pointermove", move);
          area.removeEventListener("pointerup", end);
          area.removeEventListener("pointercancel", end);
          this.commit();
        };
        area.setPointerCapture(event.pointerId);
        area.addEventListener("pointermove", move);
        area.addEventListener("pointerup", end);
        area.addEventListener("pointercancel", end);
        move(event);
      },
      // Left and Right change the saturation, Up and Down the brightness, by
      // 1%, or 10% with Shift.
      onAreaKey(event) {
        const move = AREA_KEYS[event.key];
        if (!move || event.altKey || event.ctrlKey || event.metaKey) return;
        event.preventDefault();
        // In whole percents, which a run of steps would drift from.
        const step = event.shiftKey ? 10 : 1;
        const by = (value, sign) => clamp(Math.round(value * 100 + sign * step) / 100, 0, 1);
        this.saturation = by(this.saturation, move[0]);
        this.brightness = by(this.brightness, move[1]);
        this.write();
        this.commit();
      },
      setHue(event) {
        this.hue = event.target.valueAsNumber;
        this.write();
      },
      setOpacity(event) {
        this.opacity = Math.round(event.target.valueAsNumber * 2.55);
        this.write();
      },
      // The browser's eyedropper picks a color anywhere on the screen. A
      // cancelled pick rejects, and changes nothing.
      async dropper() {
        let picked = null;
        try {
          picked = await new window.EyeDropper().open();
        } catch {
          return;
        }
        this.pick(parseHex(picked.sRGBHex, true));
      },
    }),
  );
});
