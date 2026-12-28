// Connects the shared page scripts to the Android app, which puts those scripts in the two marked places.
(() => {
  if (!window.traceleafApp || location.hostname === "home.traceleaf.invalid") return;
  const port = window.traceleafApp, waiting = {};
  let count = 0;
  const logins = new Proxy({}, {get: (_, name) => (...data) => {
    const done = typeof data[data.length - 1] === "function" ? data.pop() : null, id = ++count;
    if (done) waiting[id] = done;
    port.postMessage(JSON.stringify([id, name, ...data]));
  }});
  port.onmessage = event => { const [id, value] = JSON.parse(event.data); waiting[id]?.(value); delete waiting[id]; };
  // Files that a page makes itself never reach the phone's download manager, so hand them over here.
  const click = HTMLAnchorElement.prototype.click;
  const made = (link, otherwise) => link.hasAttribute("download") && /^(blob|data):/.test(link.href) && Boolean(
    fetch(link.href).then(reply => reply.blob()).then(data => Object.assign(new FileReader(), {onload() { logins.file(link.download, this.result); }}).readAsDataURL(data), otherwise));
  HTMLAnchorElement.prototype.click = function () { made(this, () => click.call(this)) || click.call(this); };
  addEventListener("click", event => { const link = event.target.closest?.("a[download]"); if (link && made(link, () => {})) event.preventDefault(); }, true);
  const traceleafBridge = Promise.resolve({objects: {logins}});
  /*LOGINS*/
  const ready = () => { /*VIDEOS*/ };
  if (document.readyState === "loading") addEventListener("DOMContentLoaded", ready); else ready();
})();
