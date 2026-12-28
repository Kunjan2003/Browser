// The browser calls traceleaf(data) once this page is ready, and again when something changes.
const $ = id => document.getElementById(id);
const make = (tag, props = {}, ...inside) => { const e = Object.assign(document.createElement(tag), props); e.append(...inside); return e; };
const act = (name, value) => "?" + name + "=" + encodeURIComponent(value);
const safe = url => /^https?:\/\//.test(url) ? url : "#";
const host = url => { try { return new URL(url).hostname.replace(/^www\./, ""); } catch { return url; } };
const COLOURS = ["#c2473f", "#2f6fb5", "#2b8a5b", "#8455b0", "#b5691c", "#22808c", "#b03d74", "#55606e"];
function face(name, icon) {
  if (icon) return make("div", {className: "face pic"}, make("img", {src: icon, alt: ""}));
  const e = make("div", {className: "face"}, (name.trim()[0] || "?").toUpperCase());
  e.style.background = COLOURS[[...name].reduce((sum, c) => sum + c.codePointAt(0), 0) % COLOURS.length];
  return e;
}
const card = (first, title, text, href) => make("a", {className: "card", href}, first, make("div", {}, make("b", {textContent: title}), make("small", {textContent: text})));
function ago(when) {
  const minutes = Math.round((Date.now() / 1000 - when) / 60);
  return !when || minutes < 0 ? "" : minutes < 60 ? ` · ${Math.max(1, minutes)} min ago` : minutes < 1440 ? ` · ${Math.round(minutes / 60)} h ago` : ` · ${Math.round(minutes / 1440)} d ago`;
}
function tick() {
  const now = new Date(), hour = now.getHours();
  const part = hour < 5 ? "night" : hour < 11 ? "morning" : hour < 17 ? "afternoon" : hour < 20 ? "evening" : "night";
  if (!document.body.classList.contains("private")) {
    document.body.className = part;
    $("hello").textContent = part === "night" ? "Good evening" : "Good " + part;
  }
  $("clock").textContent = now.toLocaleTimeString([], {hour: "numeric", minute: "2-digit"});
  $("day").textContent = now.toLocaleDateString([], {weekday: "long", day: "numeric", month: "long"});
}
function story(item) {
  const e = make("a", {className: "story", href: safe(item.link)});
  if (item.image) { const img = make("img", {src: item.image, alt: "", loading: "lazy"}); img.onerror = () => img.remove(); e.append(img); }
  e.append(make("div", {}, make("b", {textContent: item.title}), make("p", {textContent: item.about}), make("small", {textContent: item.source + ago(item.when)})));
  return e;
}
window.traceleaf = data => {
  $("q").placeholder = `Search ${data.engine} or enter an address`;
  if (data.private) {
    document.body.className = "private";
    $("hello").textContent = "Private window";
    $("weather").hidden = true;
    return;
  }
  const w = data.weather;
  if (w) $("weather").replaceChildren(make("b", {textContent: `${w.icon} ${w.now}°`}), make("small", {textContent: w.city}), make("small", {textContent: `${w.text} · ${w.high}° / ${w.low}°`}));
  $("shortcuts").replaceChildren(...data.shortcuts.map(([name, url, icon]) => make("div", {},
    make("a", {className: "tile", href: safe(url), title: name}, face(name, icon), make("span", {textContent: name})),
    make("a", {className: "x", href: act("remove", url), title: "Remove " + name, ariaLabel: "Remove " + name, textContent: "×"}))),
    make("div", {className: "add"}, make("a", {className: "tile", href: act("do", "shortcut")}, make("div", {className: "face", textContent: "+"}), make("span", {textContent: "Add shortcut"}))));
  const fill = (id, cards) => { $(id).hidden = !cards.length; $(id).querySelector(".row").replaceChildren(...cards); };
  fill("recent", data.recent.map(([title, url, icon]) => card(face(host(url), icon), title, host(url), safe(url))));
  fill("explore", data.explore.map(([icon, title, text, url]) => card(make("div", {className: "big", textContent: icon}), title, text, safe(url))));
  fill("tips", data.tips.map(([icon, title, text, name]) => card(make("div", {className: "big", textContent: icon}), title, text, act("do", name))));
  $("news").hidden = false;
  $("toggle").textContent = data.news ? "Hide news" : "Show news";
  $("topics").replaceChildren(...(data.news ? data.topics.map(name => { const e = make("a", {href: act("topic", name), textContent: name}); if (name === data.topic) e.setAttribute("aria-current", "true"); return e; }) : []));
  $("note").textContent = data.news ? data.note : "";
  $("stories").replaceChildren(...(data.news || []).map(story));
};
// A local page may not open websites itself, so the browser does it.
const follow = event => {
  const link = event.target.closest("a");
  if (!link || !/^https?:/.test(link.href) || event.button > 1) return;
  event.preventDefault();
  location.search = act(event.button === 1 || event.ctrlKey || event.metaKey ? "tab" : "open", link.href);
};
addEventListener("click", follow);
addEventListener("auxclick", follow);
tick();
setInterval(tick, 10000);
