// What FRIDAY uses to see and work the page in her own browser.
// Page text is only ever read as data.
(order) => {
  if (order.do === "autoscroll") {  // Glides until told to stop, or the page ends.
    let box = document.scrollingElement || document.documentElement;
    if (box.scrollHeight <= box.clientHeight + 20) {  // Some sites scroll a panel, not the page.
      const panels = [...document.querySelectorAll("*")].filter(e => e.scrollHeight > e.clientHeight + 100 && /auto|scroll/.test(getComputedStyle(e).overflowY));
      box = panels.sort((a, b) => b.clientWidth * b.clientHeight - a.clientWidth * a.clientHeight)[0] || box;
    }
    const s = window.__fridayScroll || (window.__fridayScroll = {way: 0, speed: 110, at: 0, rest: 0, frame: 0});
    const way = order.text;
    if (way === "faster" || way === "slower") s.speed = Math.max(40, Math.min(600, s.speed * (way === "faster" ? 1.6 : 0.625)));
    else if (way === "up" || way === "down") { s.way = way === "up" ? -1 : 1; s.speed = order.speed === "slow" ? 60 : order.speed === "fast" ? 280 : 110; }
    else { s.way = 0; cancelAnimationFrame(s.frame); s.frame = 0; if (way === "top" || way === "bottom") box.scrollTo({top: way === "top" ? 0 : box.scrollHeight, behavior: "smooth"}); return {ok: true}; }
    const step = now => {
      s.rest += s.way * s.speed * Math.min(64, now - (s.at || now)) / 1000; s.at = now;
      const whole = Math.trunc(s.rest); s.rest -= whole;
      if (whole) box.scrollBy({top: whole, behavior: "instant"});
      const ended = s.way < 0 ? box.scrollTop <= 0 : box.scrollTop + box.clientHeight >= box.scrollHeight - 1;
      s.frame = s.way && !ended ? requestAnimationFrame(step) : 0;
    };
    if (!s.frame) { s.at = 0; s.frame = requestAnimationFrame(step); }
    return {ok: true};
  }
  const short = (words, n) => String(words || "").replace(/\s+/g, " ").trim().slice(0, n);
  const seen = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e); return r.width > 4 && r.height > 4 && r.bottom > 0 && r.top < innerHeight && s.visibility !== "hidden" && s.display !== "none"; };
  const label = e => short(e.getAttribute("aria-label") || e.innerText || e.placeholder || e.value || e.title || e.alt || e.name || (e.querySelector("img") || {}).alt, 80);
  if (order.do === "look") {
    const found = [...document.querySelectorAll('a[href],button,input,textarea,select,[role=button],[role=link],[role=tab],[contenteditable=true]')].filter(e => e.type !== "hidden" && seen(e)).slice(0, 80);
    window.__friday = found;
    return {title: short(document.title, 120), url: location.href.slice(0, 300), text: short(document.body && document.body.innerText, 3000),
      items: found.map((e, i) => ({n: i + 1, kind: e.tagName === "INPUT" || e.tagName === "TEXTAREA" || e.isContentEditable ? "box" : "button", name: label(e),
        password: e.type === "password", search: e.type === "search" || e.name === "q" || /search/i.test((e.getAttribute("aria-label") || "") + (e.placeholder || "") + (e.getAttribute("role") || ""))}))};
  }
  if (order.do === "where" || order.do === "value") {  // For the real mouse, and to check what was typed.
    const e = (window.__friday || [])[order.n - 1];
    if (!e || !e.isConnected) return {ok: false, why: "That is no longer on the page"};
    if (e.type === "password") return {ok: false, why: "That is a password box"};
    if (order.do === "value") return {ok: true, value: String(e.isContentEditable ? e.textContent : e.value || "").slice(0, 600)};
    e.scrollIntoView({block: "center", inline: "center", behavior: "instant"});
    const r = e.getBoundingClientRect(), x = r.left + Math.min(r.width / 2, 200), y = r.top + r.height / 2;
    const top = document.elementFromPoint(x, y);  // A pop-up may lie over it: never click through one.
    return {ok: true, x, y, scale: devicePixelRatio, clear: !!top && (e === top || e.contains(top))};
  }
  if (order.do === "scroll") { scrollBy({top: (order.text === "up" ? -0.8 : 0.8) * innerHeight, behavior: "smooth"}); return {ok: true}; }
  const target = (window.__friday || [])[order.n - 1];
  if (!target || !target.isConnected) return {ok: false, why: "That is no longer on the page"};
  if (order.do === "type" && target.type === "password") return {ok: false, why: "That is a password box"};
  target.scrollIntoView({block: "center"});
  let pointer = document.getElementById("friday-pointer");
  if (!pointer) {
    pointer = document.createElement("div"); pointer.id = "friday-pointer";
    Object.assign(pointer.style, {position: "fixed", left: "50%", top: "50%", width: "18px", height: "18px", margin: "-9px 0 0 -9px", borderRadius: "50%", background: "#ffc83d", boxShadow: "0 0 16px 6px #ffc83d99", zIndex: 2147483647, pointerEvents: "none", transition: "left .5s ease, top .5s ease, transform .15s"});
    document.documentElement.appendChild(pointer);
  }
  const box = target.getBoundingClientRect();
  requestAnimationFrame(() => { pointer.style.left = box.left + Math.min(box.width / 2, 200) + "px"; pointer.style.top = box.top + box.height / 2 + "px"; });
  setTimeout(() => {
    pointer.style.transform = "scale(.6)"; setTimeout(() => pointer.style.transform = "", 200);
    if (order.do === "click") { target.click(); return; }
    target.focus();
    if (target.isContentEditable) target.textContent = order.text;
    else {
      const proto = target.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
      Object.getOwnPropertyDescriptor(proto, "value").set.call(target, order.text);
    }
    target.dispatchEvent(new Event("input", {bubbles: true})); target.dispatchEvent(new Event("change", {bubbles: true}));
    if (order.enter) {
      const go = new KeyboardEvent("keydown", {key: "Enter", code: "Enter", keyCode: 13, which: 13, bubbles: true, cancelable: true});
      if (target.dispatchEvent(go) && target.form) target.form.requestSubmit();
    }
  }, 600);
  return {ok: true};
}
