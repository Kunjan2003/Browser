// Used by both apps. window.traceleafBridge gives the way to talk to the browser; see bridge code in each app.
if (window === top) traceleafBridge.then(channel => {
  // Hide ad boxes: this site's rules at once, then general rules for the class names and ids actually in use.
  const started = then => {  // this script can run before the page has its first element
    if (document.documentElement) return then();
    new MutationObserver((_, watch) => { if (document.documentElement) { watch.disconnect(); then(); } }).observe(document, {childList: true});
  };
  channel.objects.logins.adRules(location.href, answer => started(() => {
    const rules = JSON.parse(answer);
    if (!rules) return;
    const style = document.createElement("style"), seen = new Set();
    (document.head || document.documentElement).append(style);
    // One rule each, so a selector this engine does not know cannot cancel the others.
    const hide = list => { for (const selector of list) try { style.sheet.insertRule(selector + "{display:none!important}") } catch {} };
    hide(rules.hide);
    if (rules.generichide) return;
    let waiting = 0;
    const scan = () => {
      waiting = 0;
      const classes = [], ids = [];
      for (const e of document.querySelectorAll("[class],[id]")) {
        if (e.id && !seen.has("#" + e.id)) { seen.add("#" + e.id); ids.push(e.id); }
        for (const name of e.classList) if (!seen.has("." + name)) { seen.add("." + name); classes.push(name); }
      }
      if (classes.length || ids.length)
        channel.objects.logins.adBoxes(location.href, JSON.stringify([classes, ids]), found => hide(JSON.parse(found)));
    };
    new MutationObserver(() => { waiting ||= setTimeout(scan, 100); }).observe(document, {subtree: true, childList: true});
    scan();
  }));
  let last = "";
  const report = () => {
    const secrets = [...document.querySelectorAll("input[type=password]")].filter(e => e.value);
    if (!secrets.length || new Set(secrets.map(e => e.value)).size !== 1) return;
    const names = [...document.querySelectorAll("input")].filter(e => ["text", "email", "tel"].includes(e.type) && e.value
      && (e.compareDocumentPosition(secrets[0]) & Node.DOCUMENT_POSITION_FOLLOWING));
    const user = names.length ? names[names.length - 1].value : "", key = JSON.stringify([user, secrets[0].value]);
    if (key !== last) { last = key; channel.objects.logins.entered(location.origin, user, secrets[0].value); }
  };
  addEventListener("submit", report, true);
  addEventListener("click", e => e.target.closest?.("button,input[type=submit],[role=button]") && report(), true);
  addEventListener("keydown", e => e.key === "Enter" && e.target.type === "password" && report(), true);
});
