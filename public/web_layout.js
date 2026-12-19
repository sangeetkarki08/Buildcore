/* BuildCore web edition: screen sizes (with web_layout.css).
 *
 *  - html.bcw-phone   on a phone (narrow window, or a phone turned sideways)
 *  - html.bcw-simple  phone in the simplified view (the default there): bottom bar with Home, Site, + New, Approvals
 *                     and Menu; desktop-only tools hidden. "Full view" in the menu switches it off, per browser.
 *  - the side menu becomes a drawer with the top bar's extra buttons in it (company, dates, dark screen, refresh, help,
 *    sign out), so the top bar fits in one row
 *  - a table wider than the screen scrolls sideways inside its own box instead of the whole page
 * Same screens, same rights: every button here only opens a screen or presses a button the desktop layout already has.
 */
(function () {
  "use strict";
  if (window.__bcwLayout) return;
  window.__bcwLayout = true;
  const root = document.documentElement;
  const LSg = (k) => { try { return localStorage.getItem(k); } catch (e) { return null; } };
  const LSs = (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* private window */ } };
  const phoneMq = window.matchMedia("(max-width: 760px), (pointer: coarse) and (max-height: 500px)");
  const isPhone = () => phoneMq.matches;
  const isSimple = () => isPhone() && LSg("bco_view") !== "full";

  function apply() {
    root.classList.toggle("bcw-phone", isPhone());
    root.classList.toggle("bcw-simple", isSimple());
    if (isSimple()) { try { sessionStorage.setItem("bco_ph_hint", "1"); } catch (e) { /* ignore */ } }
    syncDrawer();
    markTab();
  }
  try { phoneMq.addEventListener("change", apply); } catch (e) { phoneMq.addListener(apply); }

  /* this stylesheet stays last, so it is not undone by the styles the screens add as they open */
  function keepLast() {
    const link = document.getElementById("bcw-layout-css");
    if (link && link.parentNode === document.head && document.head.lastElementChild !== link) document.head.appendChild(link);
  }

  const ICON = {
    home: '<path d="M3 11.5 12 4l9 7.5"/><path d="M5 10v10h5v-6h4v6h5V10"/>',
    site: '<path d="M2 20h20"/><path d="M5 20V10l7-5 7 5v10"/><path d="M9 20v-5h6v5"/>',
    plus: '<path d="M12 6v12M6 12h12"/>',
    check: '<path d="M4 12.5 9 17.5 20 6.5"/>',
    menu: '<path d="M4 7h16M4 12h16M4 17h16"/>',
  };
  const svg = (k) => '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + ICON[k] + "</svg>";
  const mk = (tag, attrs, html) => { const e = document.createElement(tag); Object.keys(attrs || {}).forEach((k) => e.setAttribute(k, attrs[k])); if (html != null) e.innerHTML = html; return e; };
  const pages = () => (typeof PAGES === "object" && PAGES) || {};
  const topBtn = (test) => [...document.querySelectorAll(".top button, .top .wsbadge")].find((b) => test(b));

  /* ── bottom bar ── */
  let bar = null;
  function buildBar() {
    if (bar || !document.querySelector(".shell")) return;
    bar = mk("nav", { class: "bcw-tabbar", "aria-label": "Main" });
    const link = (href, icon, label, key) => { const a = mk("a", { href, "data-k": key }, svg(icon) + "<span>" + label + "</span>"); bar.append(a); return a; };
    link("#/", "home", "Home", "home");
    if (pages().phone) link("#/phone", "site", "Site", "site");
    const nb = mk("button", { type: "button", class: "bcw-new", "data-k": "new" }, svg("plus") + "<span>New</span>");
    nb.addEventListener("click", (e) => { e.stopPropagation(); openNewSheet(); });
    bar.append(nb);
    if (pages().approvals) link("#/approvals", "check", "Approvals", "approvals");
    const mb = mk("button", { type: "button", "data-k": "menu" }, svg("menu") + "<span>Menu</span>");
    mb.addEventListener("click", (e) => { e.stopPropagation(); const s = document.querySelector(".side"); if (s) s.classList.toggle("open"); });
    bar.append(mb);
    document.body.append(bar);
    markTab();
  }
  function markTab() {
    if (!bar) return;
    const h = location.hash.replace(/^#\/?/, "").split("?")[0];
    const k = !h ? "home" : h === "phone" ? "site" : h === "approvals" ? "approvals" : "";
    bar.querySelectorAll("[data-k]").forEach((a) => a.classList.toggle("on", a.dataset.k === k));
  }

  /* "+ New": the same list as the top bar's "+ New" button, as a sheet */
  function openNewSheet() {
    const links = [...document.querySelectorAll(".top .qamenu a")];
    const sheet = mk("div", { class: "bcw-sheet", role: "dialog", "aria-label": "New" });
    const box = mk("div");
    box.append(mk("h3", {}, "New"));
    const grid = mk("div", { class: "bcw-grid" });
    if (!links.length) grid.append(mk("p", { class: "muted" }, "Nothing you can add from here."));
    links.forEach((a) => { const b = mk("a", { href: a.getAttribute("href") }); b.textContent = a.textContent; grid.append(b); });
    box.append(grid);
    sheet.append(box);
    const close = () => sheet.remove();
    sheet.addEventListener("click", (e) => { if (e.target === sheet || e.target.closest("a")) close(); });
    window.addEventListener("hashchange", close, { once: true });
    document.body.append(sheet);
  }

  /* ── drawer: the top bar's extra buttons ── */
  const topSig = () => [".top .wsbadge", ".top select.date-mode", ".top .bco-themebtn", ".top .helpbtn", ".top button"]
    .map((q) => document.querySelectorAll(q).length).join(",") + (isSimple() ? "s" : "") + (isPhone() ? "p" : "");
  function syncDrawer() {
    const side = document.querySelector(".side");
    if (!side) return;
    let box = side.querySelector(".bcw-drawer-tools");
    if (!box) { box = mk("div", { class: "bcw-drawer-tools" }); side.append(box); }
    box.dataset.sig = topSig();
    box.innerHTML = "";
    box.append(mk("h4", {}, "You"));
    try { if (typeof S !== "undefined" && S && S.user) { const w = mk("p", { class: "bcw-who" }); w.textContent = S.user.name + " · " + String(S.user.role || "").replace(/_/g, " "); box.append(w); } } catch (e) { /* not signed in */ }
    const btn = (label, fn) => { const b = mk("button", { type: "button" }); b.textContent = label; b.addEventListener("click", (e) => { e.stopPropagation(); side.classList.remove("open"); fn(); }); box.append(b); };
    const ws = document.querySelector(".top .wsbadge");
    if (ws) btn(ws.textContent.replace(/⇄/g, "").trim() + " ⇄", () => ws.click());
    const dates = document.querySelector(".top select.date-mode");
    if (dates) {
      const sel = dates.cloneNode(true);
      sel.value = dates.value;
      sel.addEventListener("click", (e) => e.stopPropagation());
      sel.addEventListener("change", () => { dates.value = sel.value; dates.dispatchEvent(new Event("change", { bubbles: true })); });
      box.append(sel);
    }
    const theme = document.querySelector(".top .bco-themebtn");
    if (theme) btn("Dark / light screen", () => theme.click());
    const refresh = topBtn((b) => b.textContent.trim() === "⟳" || /^Refresh$/.test(b.textContent.trim()));
    if (refresh) { refresh.classList.add("bcw-refresh"); btn("Refresh", () => refresh.click()); }
    const help = document.querySelector(".top .helpbtn");
    if (help) btn("Help", () => help.click());
    if (isPhone()) btn(isSimple() ? "Full view (all buttons)" : "Simple view (phone)", () => { LSs("bco_view", isSimple() ? "full" : "simple"); apply(); });
    const out = topBtn((b) => b.textContent.trim() === "Sign out");
    if (out) btn("Sign out", () => out.click());
  }

  /* close the drawer when the page behind it is tapped */
  document.addEventListener("click", (e) => {
    if (!isPhone()) return;
    const side = document.querySelector(".side.open");
    if (!side || side.contains(e.target)) return;
    side.classList.remove("open");
    if (!(bar && bar.contains(e.target))) { e.preventDefault(); e.stopPropagation(); }   /* the tap only closes the menu */
  }, true);

  /* ── tables wider than the screen scroll inside their own box ── */
  function wrapWide(scope) {
    scope.querySelectorAll("table").forEach((t) => {
      if (t.closest(".tablewrap, .bcw-xscroll, .modal .lines")) return;
      const p = t.parentElement;
      if (!p || t.scrollWidth <= p.clientWidth + 2) return;
      const w = document.createElement("div");
      w.className = "bcw-xscroll";
      p.insertBefore(w, t);
      w.appendChild(t);
    });
  }

  /* simplified view: buttons that only make sense at a desk */
  function markDesk(scope) {
    scope.querySelectorAll(".page button.btn, .page .bar button").forEach((b) => {
      if (/^(Import\b|Export\b|Copy$|Columns$|Pick values|Print\b)/.test(b.textContent.trim())) b.classList.add("bcw-desk-only");
    });
  }

  /* a figure in a summary tile that is still wider than its tile gets a smaller font (never below 12px) */
  let fitW = 0;
  function fitTiles(scope) {
    if (fitW !== window.innerWidth) { fitW = window.innerWidth; scope.querySelectorAll(".tile b").forEach((b) => b.style.removeProperty("font-size")); }
    scope.querySelectorAll(".tile b").forEach((b) => {
      if (b.scrollWidth <= b.clientWidth + 1 || !b.clientWidth) return;
      let fs = parseFloat(getComputedStyle(b).fontSize);
      while (fs > 12 && b.scrollWidth > b.clientWidth + 1) { fs -= 1; b.style.setProperty("font-size", fs + "px", "important"); }
    });
  }

  let pending = false;
  function tick() {
    pending = false;
    keepLast();
    buildBar();
    if (bar) bar.hidden = !document.querySelector(".shell");
    const side = document.querySelector(".side");
    const tools = side && side.querySelector(".bcw-drawer-tools");
    if (side && (!tools || tools.dataset.sig !== topSig())) syncDrawer();
    const page = document.getElementById("page");
    if (page) fitTiles(page);
    if (page && isPhone()) { wrapWide(page); markDesk(page); }
    document.querySelectorAll(".overlay .modal").forEach((m) => { if (isPhone()) wrapWide(m); });
  }
  const later = () => { if (!pending) { pending = true; requestAnimationFrame(tick); } };

  function start() {
    apply();
    new MutationObserver(later).observe(document.body, { childList: true, subtree: true });
    new MutationObserver(keepLast).observe(document.head, { childList: true });
    window.addEventListener("hashchange", markTab);
    window.addEventListener("resize", later);
    tick();
  }
  root.classList.toggle("bcw-phone", isPhone());
  root.classList.toggle("bcw-simple", isSimple());
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
