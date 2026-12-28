// Carries out one approved step; the marker is replaced by the step. Used by both apps.
(() => { const step = %s, e = (window.__traceleaf || [])[step.i];
  if (step.action === "scroll") { scrollBy(0, innerHeight * 0.8); return "ok"; }
  if (!e || !e.isConnected) return "That element is no longer on the page.";
  e.scrollIntoView({block: "center"});
  if (step.action === "click") { e.click(); return "ok"; }
  e.focus();
  if (e.isContentEditable) e.textContent = step.text;
  else if (e.tagName === "SELECT") {
    const option = [...e.options].find(o => o.text.trim() === step.text || o.value === step.text);
    if (!option) return "That option does not exist."; e.value = option.value;
  } else Object.getOwnPropertyDescriptor(e.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype, "value").set.call(e, step.text);
  e.dispatchEvent(new Event("input", {bubbles: true})); e.dispatchEvent(new Event("change", {bubbles: true}));
  return "ok"; })()
