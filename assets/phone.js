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
  const traceleafBridge = Promise.resolve({objects: {logins}});
  /*LOGINS*/
  const ready = () => { /*VIDEOS*/ };
  if (document.readyState === "loading") addEventListener("DOMContentLoaded", ready); else ready();
})();
