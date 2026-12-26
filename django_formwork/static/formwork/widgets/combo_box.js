// Alpine.data component for the formwork ComboBox and ComboBoxMultiple widgets.
// A multiple box shows its values as chips and posts them comma-separated
// from a hidden input; its text input holds only the value being typed.
// iconMap is hydrated from data-icons and grows as the user picks
// icon-bearing suggestions.

import { composing, dropdownBase, outside } from "./_helpers.js";

const splitValues = (v) => v.split(",").map((s) => s.trim()).filter(Boolean);

// --- Chip fold ---------------------------------------------------------
// A box without focus shows one line of chips. The chips that wrap to a
// second line hide behind a "+N" badge, which needs room on the first line
// too. Which chips wrap depends on the box's width and the fonts, so the fold
// is measured in the browser: on load, when a box resizes, once the fonts
// are ready, after an htmx swap and after each change. Every box is measured
// together, so a page of boxes costs a few layouts, not a few per box.

const CHIPS = ".formwork-chips";

const foldChips = (boxes) => {
  const folds = [];
  for (const box of boxes) {
    if (!box.isConnected || box.matches(":focus-within")) continue;
    const chips = [...box.querySelectorAll(":scope > [data-chip]")];
    for (const chip of chips) chip.removeAttribute("data-folded");
    box.removeAttribute("data-folded");
    if (chips.length > 1) folds.push({ box, chips, more: box.querySelector(":scope > [data-more]") });
  }
  // The first chip on the second line starts the fold.
  for (const fold of folds) {
    const top = fold.chips[0].offsetTop;
    fold.shown = fold.chips.findIndex((chip) => chip.offsetTop > top);
  }
  let pending = folds.filter((fold) => fold.shown > 0 && fold.more);
  while (pending.length) {
    for (const { box, chips, more, shown } of pending) {
      // One chip and the badge share the line: the chip gives up its width.
      box.dataset.folded = shown === 1 ? "tight" : "";
      chips.forEach((chip, i) => chip.toggleAttribute("data-folded", i >= shown));
      const text = `+${chips.length - shown}`;
      if (more.textContent !== text) more.textContent = text;
    }
    pending = pending.filter((fold) => fold.shown > 1 && fold.more.offsetTop > fold.chips[0].offsetTop);
    for (const fold of pending) fold.shown--;
  }
};

const resized = new ResizeObserver((entries) => foldChips(entries.map((entry) => entry.target)));

const observeChips = (root) => {
  const boxes = [...root.querySelectorAll(CHIPS)];
  if (root instanceof Element && root.matches(CHIPS)) boxes.push(root);
  // The first callback for a new box runs before its first paint.
  for (const box of boxes) resized.observe(box);
  return boxes;
};

observeChips(document);
document.fonts?.ready.then(() => foldChips(document.querySelectorAll(CHIPS)));
// A morph puts the server's chips back unfolded, at the same size.
document.addEventListener("htmx:after:settle", (e) => {
  const target = e.target instanceof Element && e.target.isConnected ? e.target : document;
  foldChips(observeChips(target));
});

document.addEventListener("alpine:init", () => {
  Alpine.data("formworkComboBox", () =>
    dropdownBase({
      // No <details> here: the list is a popover anchored on the wrapper.
      open: false,
      focused: false,
      multiple: false,
      iconMap: {},

      init() {
        const el = this.$el;
        this.multiple = el.dataset.multiple === "true";
        this.anchorPanel();
        this.keepSearchedList();
        // Open after x-show has run: a hidden panel has no height to measure
        // the drop against.
        this.$watch("open", (open) => (open ? this.$nextTick(() => this.showPanel()) : this.hidePanel()));
        try {
          // Without a prototype, a text such as "toString" is not in it.
          this.iconMap = Object.setPrototypeOf(JSON.parse(el.dataset.icons || "{}"), null);
        } catch {
          this.iconMap = {};
        }
        if (this.multiple) {
          el._formworkAcceptMorph = (newNode) => this.acceptMorph(newNode);
          observeChips(this.$refs.box);
        }
      },

      // The list opens under the chips, however many lines they take.
      get anchor() {
        return this.$refs.box ?? this.$root;
      },

      get isOpen() {
        return this.open;
      },

      get query() {
        this._v;
        return (this.$refs.input?.value || "").trim();
      },

      get displayParts() {
        this._v;
        const v = (this.$refs.input?.value || "").trim();
        const ic = this.iconMap[v] || "";
        return ic ? [{ text: v, icon: ic }] : [];
      },
      // The icon overlay covers the input text while the input has no focus.
      get showDisplay() {
        return !this.focused && this.displayParts.length > 0;
      },
      get inputClass() {
        return this.showDisplay ? "text-transparent" : "";
      },
      get dropdownClass() {
        return this.open ? "dropdown-open" : "";
      },

      focusInput() {
        this.$refs.input.focus();
      },
      onFocus() {
        this.open = true;
        this.focused = true;
      },
      onInput() {
        this.open = true;
        this._v++;
        this.clearHighlight();
        // A comma ends a value, typed or pasted.
        const inp = this.$refs.input;
        const comma = this.multiple ? inp.value.lastIndexOf(",") : -1;
        if (comma < 0) return;
        const typed = splitValues(inp.value.slice(0, comma));
        inp.value = inp.value.slice(comma + 1).trimStart();
        this.addValues(typed);
      },
      onBlur(event) {
        if (this.$root.contains(event.relatedTarget)) return;
        this.focused = false;
        // Tabbing to another control closes the list; a click is @click.outside's.
        if (outside(this.$root, event.relatedTarget)) this.close();
      },
      close() {
        this.open = false;
        this.hidePanel();
        this.clearHighlight();
      },

      isSelected(el) {
        if (!this.multiple) return false;
        const label = (el.dataset.label || "").toLowerCase();
        return this.values.some((v) => v.toLowerCase() === label);
      },
      onOptionClick(event) {
        const btn = event.target.closest("button[data-value]");
        if (btn) this.pick(btn);
      },
      onEnter(event) {
        if (composing(event) || event.target.closest("button")) return;
        // A closed box lets Enter submit the form, with the typed value in it.
        if (!this.isOpen) {
          if (this.multiple) this.commitTyped();
          return;
        }
        event.preventDefault();
        // Typed text is a value of its own, also when a suggestion contains it.
        const target = this.highlightedOption() ?? (this.multiple ? undefined : this.typedOption());
        if (target) this.pick(target);
        else if (this.multiple) this.commitTyped();
        else this.keepTyped();
      },
      // The suggestion that the typed text spells out, in any letter case.
      typedOption() {
        const typed = this.query.toLowerCase();
        const options = this.$refs.options.querySelectorAll("button[data-value]");
        return [...options].find((el) => el.dataset.label.toLowerCase() === typed);
      },
      keepTyped() {
        this.close();
        const inp = this.$refs.input;
        if (inp.value !== inp.defaultValue) inp.dispatchEvent(new Event("change", { bubbles: true }));
      },
      pick(el) {
        const text = el.dataset.label;
        if (el.dataset.icon) this.iconMap[text] = el.dataset.icon;
        const inp = this.$refs.input;
        if (this.multiple) {
          // A pick toggles its value, and replaces the typed text.
          const values = this.values;
          const idx = values.findIndex((v) => v.toLowerCase() === text.toLowerCase());
          if (idx >= 0) values.splice(idx, 1);
          else values.push(text);
          inp.value = "";
          this.setValues(values);
          this.clearHighlight();
          inp.focus();
          inp.dispatchEvent(new Event("input", { bubbles: true }));
        } else {
          inp.value = text;
          this._v++;
          this.close();
          // change, not input: the @input handler reopens the dropdown and the
          // search fires on input.
          inp.dispatchEvent(new Event("change", { bubbles: true }));
        }
      },

      // --- Chips (multiple) ---

      get values() {
        this._v;
        return splitValues(this.$refs.value?.value || "");
      },
      get chipNodes() {
        return [...this.$refs.box.querySelectorAll(":scope > [data-chip]")];
      },

      // The hidden input posts the values; its events reach the dirty
      // tracking and any htmx trigger on the form.
      setValues(values) {
        const hidden = this.$refs.value;
        const value = values.join(", ");
        if (hidden.value === value) return;
        hidden.value = value;
        this.renderChips(values);
        this._v++;
        this.notePick();
        hidden.dispatchEvent(new Event("input", { bubbles: true }));
        hidden.dispatchEvent(new Event("change", { bubbles: true }));
      },
      // A value that the box holds already, in any case, is not added again.
      addValues(texts) {
        const values = this.values;
        const held = new Set(values.map((v) => v.toLowerCase()));
        for (const text of texts) {
          if (held.has(text.toLowerCase())) continue;
          held.add(text.toLowerCase());
          values.push(text);
        }
        this.setValues(values);
      },
      commitTyped() {
        const inp = this.$refs.input;
        const typed = splitValues(inp.value);
        if (!inp.value) return;
        inp.value = "";
        this._v++;
        this.addValues(typed);
      },
      removeAt(index) {
        const chips = this.chipNodes;
        // Focus on the chip moves to its neighbour before the chip goes.
        if (chips[index]?.contains(document.activeElement)) {
          const next = chips[index + 1] ?? chips[index - 1];
          (next?.querySelector("[data-remove]") ?? this.$refs.input).focus();
        }
        const values = this.values;
        values.splice(index, 1);
        this.setValues(values);
      },
      // Backspace in an empty input takes the last value back for editing.
      editLast() {
        const values = this.values;
        const last = values.pop();
        this.setValues(values);
        const inp = this.$refs.input;
        inp.value = last;
        inp.setSelectionRange(last.length, last.length);
        inp.dispatchEvent(new Event("input", { bubbles: true }));
      },
      focusChip(index) {
        this.chipNodes[index]?.querySelector("[data-remove]")?.focus();
      },

      // Chips that stay keep their node, so a focused chip keeps the focus.
      // Values only ever leave the list or join at its end.
      renderChips(values) {
        const box = this.$refs.box;
        const wanted = new Set(values);
        for (const chip of this.chipNodes) if (!wanted.has(chip.dataset.chip)) chip.remove();
        let kept = this.chipNodes;
        if (kept.some((chip, i) => chip.dataset.chip !== values[i])) {
          for (const chip of kept) chip.remove();
          kept = [];
        }
        const more = box.querySelector(":scope > [data-more]");
        for (const text of values.slice(kept.length)) box.insertBefore(this.chipNode(text), more);
        foldChips([box]);
      },
      chipNode(text) {
        const chip = this.$refs.chip.content.firstElementChild.cloneNode(true);
        chip.dataset.chip = text;
        chip.querySelector("[data-text]").textContent = text;
        const icon = chip.querySelector("[data-icon]");
        if (this.iconMap[text]) icon.innerHTML = this.iconMap[text];
        else icon.remove();
        const label = this.$root.dataset.removeLabel || "";
        chip.querySelector("[data-remove]").setAttribute("aria-label", label.replace("%(value)s", text));
        return chip;
      },

      // A press anywhere in the box but the input keeps the focus where it
      // is; a click there focuses the input, or removes a chip.
      onChipsPress(event) {
        if (event.target !== this.$refs.input) event.preventDefault();
      },
      onChipsClick(event) {
        const remove = event.target.closest("[data-remove]");
        if (remove) {
          if (!this.$refs.input.disabled && !this.$refs.input.readOnly) {
            this.removeAt(this.chipNodes.indexOf(remove.closest("[data-chip]")));
          }
          return;
        }
        if (event.target !== this.$refs.input) this.focusInput();
      },
      // The arrows walk from the input into the chips and back; Backspace and
      // Delete remove the chip with the focus.
      onChipsKeydown(event) {
        const inp = this.$refs.input;
        const chips = this.chipNodes;
        if (!chips.length || inp.readOnly) return;
        if (event.target === inp) {
          if (inp.selectionStart !== 0 || inp.selectionEnd !== 0) return;
          if (event.key === "Backspace") {
            event.preventDefault();
            this.editLast();
          } else if (event.key === "ArrowLeft") {
            event.preventDefault();
            this.focusChip(chips.length - 1);
          }
          return;
        }
        const index = chips.indexOf(event.target.closest("[data-chip]"));
        if (index < 0) return;
        if (event.key === "ArrowLeft") {
          event.preventDefault();
          this.focusChip(Math.max(index - 1, 0));
        } else if (event.key === "ArrowRight") {
          event.preventDefault();
          if (index + 1 < chips.length) this.focusChip(index + 1);
          else inp.focus();
        } else if (event.key === "Backspace" || event.key === "Delete") {
          event.preventDefault();
          this.removeAt(index);
        }
      },
      // Leaving the widget, from the box or from the list, commits the typed
      // text and folds the chips again.
      onChipsFocusOut(event) {
        if (this.$root.contains(event.relatedTarget)) return;
        this.focused = false;
        this.commitTyped();
        if (outside(this.$root, event.relatedTarget)) this.close();
        requestAnimationFrame(() => foldChips([this.$refs.box]));
      },
    }),
  );
});
