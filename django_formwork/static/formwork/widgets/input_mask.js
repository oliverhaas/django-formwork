// Alpine.data component for the formwork InputMask widget.
// Loaded as an ES module via Media.js or imported by formwork.js.

// The characters each mask slot accepts. Every other mask character is a literal.
const SLOTS = { "#": /\d/, A: /[a-zA-Z]/, "*": /./ };

document.addEventListener("alpine:init", () => {
  Alpine.data("formworkInputMask", () => ({
    mask: "",
    dot: "·",
    raw: "",
    // The display holds text that does not fit the mask, shown and posted as it is.
    plain: false,

    init() {
      this.mask = this.$el.dataset.mask || "";
      this.load(this.$refs.hidden.value);
      this.$el._formworkAcceptMorph = (newNode) => this.acceptMorph(newNode);
    },

    // Show a value of the server's. The hidden input keeps it until the user's
    // first edit, also where the mask would write it differently.
    load(value) {
      const { raw, whole } = this.read(value);
      this.raw = raw;
      this.plain = !whole;
      const text = whole ? this.buildFull() : value;
      this.$refs.display.value = text;
      // The attribute as well: a morph resets a control to it when the server's copy is otherwise equal.
      this.$refs.display.setAttribute("value", text);
      this.fillOverlay(this.$refs.overlay);
    },

    // The display and the overlay exist only on the client, so the server's
    // copy of them is empty. Fill it in before the morph copies it over.
    acceptMorph(newNode) {
      const hidden = newNode.querySelector("input[type=hidden]");
      const display = newNode.querySelector(".input-mask-display");
      const overlay = newNode.querySelector(".input-mask-overlay");
      if (!hidden || !display || !overlay) return true;
      // The user's typing stays while the display has focus, and when it came
      // after the request this answers, as in every input. Each edit sends
      // input from the hidden input, where formwork-core stamps it.
      const keeps =
        this.$refs.display === document.activeElement ||
        this.$refs.hidden._formworkEditedAfter >= newNode._formworkRequest;
      if (keeps) hidden.setAttribute("value", this.$refs.hidden.value);
      else this.load(hidden.getAttribute("value") ?? "");
      display.setAttribute("value", this.$refs.display.value);
      this.fillOverlay(overlay);
      return true;
    },

    // The slot characters of a value written against the mask, and whether
    // they and the literals are the whole value. A literal is skipped where
    // the mask has it, so a `+1` mask does not read its own 1.
    parse(value) {
      const input = value.replaceAll(this.dot, "");
      let raw = "";
      let whole = input === value;
      let ri = 0;
      for (let i = 0; i < this.mask.length && ri < input.length; ) {
        const slot = SLOTS[this.mask[i]];
        if (slot) {
          if (slot.test(input[ri])) {
            raw += input[ri];
            i++;
          } else {
            whole = false;
          }
          ri++;
        } else {
          if (input[ri] === this.mask[i]) ri++;
          i++;
        }
      }
      return { raw, whole: whole && ri === input.length };
    },
    // The same for a value that may lack the literals: `1234567890` fills the
    // slots of a `+1` mask.
    read(value) {
      const parsed = this.parse(value);
      if (this.buildClean(parsed.raw) === value) return parsed;
      return this.fit(value) === value ? { raw: value, whole: true } : parsed;
    },
    // Keep the characters that fit the slots in order, dropping the rest.
    fit(chars) {
      let result = "";
      let si = 0;
      const slots = [...this.mask].filter((m) => SLOTS[m]);
      for (const c of chars) {
        if (si >= slots.length) break;
        if (SLOTS[slots[si]].test(c)) {
          result += c;
          si++;
        }
      }
      return result;
    },
    // How many raw characters sit before display position `pos`.
    rawIndexAt(pos) {
      let count = 0;
      for (let i = 0; i < Math.min(pos, this.mask.length); i++) {
        if (SLOTS[this.mask[i]]) count++;
      }
      return Math.min(count, this.raw.length);
    },
    // The display position of slot `k`, or the end of the mask.
    slotPos(k) {
      let count = 0;
      for (let i = 0; i < this.mask.length; i++) {
        if (SLOTS[this.mask[i]]) {
          if (count === k) return i;
          count++;
        }
      }
      return this.mask.length;
    },

    buildFull() {
      let result = "";
      let ri = 0;
      for (const m of this.mask) {
        if (SLOTS[m]) {
          result += ri < this.raw.length ? this.raw[ri++] : this.dot;
        } else {
          result += m;
        }
      }
      return result;
    },
    buildClean(raw = this.raw) {
      let result = "";
      let ri = 0;
      for (const m of this.mask) {
        if (ri >= raw.length) break;
        result += SLOTS[m] ? raw[ri++] : m;
      }
      return result;
    },
    // An empty overlay lets the display's own text show.
    fillOverlay(overlay) {
      overlay.replaceChildren();
      if (this.plain) return;
      const addGray = (text) => {
        const span = document.createElement("span");
        span.className = "input-mask-dot";
        span.textContent = text;
        overlay.append(span);
      };
      let ri = 0;
      for (const m of this.mask) {
        if (ri >= this.raw.length) addGray(SLOTS[m] ? this.dot : m);
        else overlay.append(SLOTS[m] ? this.raw[ri++] : m);
      }
    },
    // The slot characters with `text` put between `before` and `after`, and
    // the display position after it. Pasted text can have the mask's literals,
    // a typed character fills a slot.
    insert(before, text, after) {
      const filled = text.length > 1 ? this.read(this.buildClean(before) + text).raw : this.fit(before + text);
      return {
        raw: this.fit(before + filled.slice(before.length) + after),
        end: this.slotPos(filled.length),
      };
    },
    cursorPos() {
      return this.slotPos(this.raw.length);
    },
    post(value) {
      this.$refs.hidden.value = value;
      this.$refs.hidden.dispatchEvent(new Event("input", { bubbles: true }));
    },
    commit(el, cursor) {
      el.value = this.buildFull();
      this.fillOverlay(this.$refs.overlay);
      el.setSelectionRange(cursor, cursor);
      this.post(this.buildClean());
    },

    // Typing and deleting edit the raw characters, so the caret steps over
    // literals: Backspace after ") " removes the digit before the ")".
    handleBeforeInput(e) {
      // An IME composition can't be cancelled; handleInput reads its result.
      if (this.plain || e.isComposing || e.inputType === "insertCompositionText") return;
      const el = e.target;
      const start = this.rawIndexAt(el.selectionStart);
      const end = this.rawIndexAt(el.selectionEnd);
      const before = this.raw.slice(0, start);
      const after = this.raw.slice(end);
      if (e.inputType === "deleteContentBackward" || e.inputType === "deleteContentForward") {
        e.preventDefault();
        if (start !== end) {
          this.raw = before + after;
          this.commit(el, this.slotPos(start));
        } else if (e.inputType === "deleteContentBackward" && start > 0) {
          this.raw = before.slice(0, -1) + after;
          this.commit(el, this.slotPos(start - 1));
        } else if (e.inputType === "deleteContentForward") {
          this.raw = before + after.slice(1);
          this.commit(el, this.slotPos(start));
        }
        return;
      }
      const text = e.data ?? e.dataTransfer?.getData("text/plain");
      if (e.inputType.startsWith("insert") && text != null) {
        e.preventDefault();
        const { raw, end: cursor } = this.insert(before, text, after);
        this.raw = raw;
        this.commit(el, cursor);
      }
    },
    // Edits that skip beforeinput: a composition, autofill, and typing in text
    // that does not fit the mask.
    handleInput(e) {
      const el = e.target;
      if (this.plain) {
        const { raw, whole } = this.read(el.value);
        if (!whole || e.isComposing) return this.post(el.value);
        const cursor = this.slotPos(this.read(el.value.slice(0, el.selectionStart)).raw.length);
        this.plain = false;
        this.raw = raw;
        return this.commit(el, cursor);
      }
      const { raw, end } = this.readEdit(el.value);
      if (e.isComposing) {
        // Writing the display would break the composition, so its text shows until it ends.
        this.$refs.overlay.replaceChildren();
        return this.post(this.buildClean(raw));
      }
      this.raw = raw;
      this.commit(el, end);
    },
    // What the browser changed in the masked text.
    readEdit(text) {
      const old = this.buildFull();
      const most = Math.min(old.length, text.length);
      let head = 0;
      while (head < most && old[head] === text[head]) head++;
      let tail = 0;
      while (tail < most - head && old[old.length - 1 - tail] === text[text.length - 1 - tail]) tail++;
      return this.insert(
        this.raw.slice(0, this.rawIndexAt(head)),
        text.slice(head, text.length - tail),
        this.raw.slice(this.rawIndexAt(old.length - tail)),
      );
    },
    handleClick(e) {
      if (this.plain) return;
      const cp = this.cursorPos();
      if (e.target.selectionStart > cp) {
        e.target.setSelectionRange(cp, cp);
      }
    },
  }));
});
