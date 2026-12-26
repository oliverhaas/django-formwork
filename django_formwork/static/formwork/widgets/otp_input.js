// Pasting into the formwork OTPInput widget.
// Loaded as an ES module via Media.js or imported by formwork.js.

// maxlength cuts a pasted "123 456" after its sixth character, so the digits go in alone.
document.addEventListener("paste", (event) => {
  const text = event.clipboardData?.getData("text") ?? "";
  const digits = text.replace(/\D/g, "");
  if (event.defaultPrevented || !digits || digits === text || !event.target.matches?.(".otp > input")) return;
  event.preventDefault();
  // Unlike a new value, it can be undone.
  document.execCommand("insertText", false, digits);
});
