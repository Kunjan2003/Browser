// the marker is replaced by ["user", "password"].
(() => { const [user, secret] = %s, set = (e, v) => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(e, v);
    for (const name of ["input", "change"]) e.dispatchEvent(new Event(name, {bubbles: true})); };
  const box = [...document.querySelectorAll("input[type=password]")].find(e => e.offsetParent && !e.disabled);
  const names = [...document.querySelectorAll("input")].filter(e => ["text", "email", "tel"].includes(e.type) && e.offsetParent
    && !e.disabled && (!box || (e.compareDocumentPosition(box) & Node.DOCUMENT_POSITION_FOLLOWING)));
  if (user && names.length) set(names[names.length - 1], user);
  if (box) set(box, secret);
  return Boolean(box || names.length); })()
