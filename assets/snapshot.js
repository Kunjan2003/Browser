// Lists what is on the page for the AI. Used by both apps.
(() => {
  const seen = window.__traceleaf = [];
  const label = e => (e.getAttribute("aria-label") || e.placeholder || e.innerText || e.value || e.name || e.title || "").trim().replace(/\s+/g, " ").slice(0, 100);
  for (const e of document.querySelectorAll("a[href],button,input,textarea,select,[role=button],[role=link],[contenteditable=true]")) {
    const box = e.getBoundingClientRect();
    if (seen.length >= 150 || !box.width || !box.height || e.disabled || getComputedStyle(e).visibility === "hidden") continue;
    // Passwords, card numbers and files are never offered to the AI.
    if (["password", "file", "hidden"].includes(e.type) || /cc-|password|one-time/.test(e.autocomplete || "")) continue;
    seen.push(e);
  }
  return JSON.stringify({url: location.href, title: document.title, text: (document.body?.innerText || "").slice(0, 60000),
    elements: seen.map((e, i) => ({i, kind: (e.tagName + (e.type ? ":" + e.type : "")).toLowerCase(), label: label(e)}))});
})()
