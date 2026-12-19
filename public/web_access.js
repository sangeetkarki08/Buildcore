/* BuildCore web edition: more than one job per person, and purchase requests from the store (engine/web/webjobs.py).
 *
 *  - Administration > Users > a person: "Additional jobs" under the main job. Saved with the person.
 *  - Storekeepers get "New" on Purchase requests, can edit and submit their drafts, and get "Raise purchase request
 *    for shortfall" on an approved requisition. The server checks the same rule.
 */
(function () {
  "use strict";
  if (window.__bcwAccess) return;
  window.__bcwAccess = true;
  const realFetch = window.fetch.bind(window);
  let people = null;                                     // last Administration > Users reply

  const me = () => (typeof S !== "undefined" && S && S.user) || null;      // S is lib.js's app state (not on window)
  const lacksProc = () => !((me() || {}).perms && (me().perms.procurement || []).includes("edit"));
  const storePr = () => !!(me() && me().can_pr) && lacksProc();

  /* the additional jobs go with "Save" on the person window; the Users list reply is kept to fill the window */
  window.fetch = async function (url, init) {
    let req = null;
    if (url === "/api" && init && typeof init.body === "string" && /"fn":"(admin\.user_save|acc\.people)"/.test(init.body)) {
      try { req = JSON.parse(init.body); } catch (e) { req = null; }
      const box = document.querySelector(".overlay .bcw-jobs");
      if (req && req.fn === "admin.user_save" && box && req.args && req.args.row) {
        req.args.row.extra_jobs = [...box.querySelectorAll("input:checked:not(:disabled)")].map((i) => i.value);
        init = Object.assign({}, init, { body: JSON.stringify(req) });
      }
    }
    const res = await realFetch(url, init);
    if (req && req.fn === "acc.people") {
      try { const j = await res.clone().json(); if (j && j.ok) people = j.data; } catch (e) { /* not JSON */ }
    }
    return res;
  };

  /* person window: Additional jobs */
  function addJobs(modal) {
    if (!people || modal.querySelector(".bcw-jobs")) return;
    const sel = modal.querySelector("select[name=role]");
    const about = modal.querySelector(".acc-about");
    if (!sel || !about) return;
    const uname = ((modal.querySelector("input[name=username]") || {}).value || "").trim().toLowerCase();
    const p = uname ? (people.people || []).find((x) => String(x.username || "").toLowerCase() === uname) : null;
    const have = new Set((p && p.extra_jobs) || []);
    const box = document.createElement("div");
    box.className = "bcw-jobs";
    const head = document.createElement("div");
    head.className = "f";
    head.style.marginTop = "10px";
    head.innerHTML = "<span>Additional jobs <span class=\"hint\">(optional — their rights are added to the main job's)</span></span>";
    const list = document.createElement("div");
    list.className = "bcw-jobs-list";
    (people.jobs || []).filter((j) => j.key !== "admin").forEach((j) => {
      const l = document.createElement("label");
      const i = document.createElement("input");
      i.type = "checkbox"; i.value = j.key; i.checked = have.has(j.key);
      l.append(i, " " + j.name);
      list.append(l);
    });
    const note = document.createElement("div");
    note.className = "hint";
    note.textContent = "The main job decides the home screen and which projects the person works on.";
    box.append(head, list, note);
    about.after(box);
    const sync = () => {
      const adm = sel.value === "admin";
      box.hidden = adm;
      list.querySelectorAll("input").forEach((i) => { const main = i.value === sel.value; i.disabled = main || adm; if (main) i.checked = false; i.parentElement.style.opacity = main ? ".45" : ""; });
    };
    sel.addEventListener("change", sync);
    sync();
  }

  /* purchase requests and requisitions for the store */
  function patchDocs() {
    try {
      if (typeof PR !== "undefined" && PR && !PR.__bcw) {
        PR.__bcw = true;
        const own = PR.module;
        Object.defineProperty(PR, "module", { configurable: true, enumerable: true, get: () => (storePr() ? "inventory" : own) });
        const acts = PR.actions;
        PR.actions = (ctx) => {
          const b = acts(ctx);
          if (storePr() && ctx.doc.status === "draft" && !b.some((x) => /Submit for approval/.test(x.label || "")))
            b.unshift(ctx.act("Submit for approval", (c) => run("pr.submit", { id: c.doc.id }, "Submitted"), { cls: "primary" }));
          return b;
        };
      }
      if (typeof MRQ !== "undefined" && MRQ && !MRQ.__bcw && typeof MRQ.actions === "function") {
        MRQ.__bcw = true;
        const acts = MRQ.actions;
        MRQ.actions = (ctx) => {
          const b = acts(ctx);
          const d = ctx.doc;
          if (storePr() && ["approved", "partially_issued"].includes(d.status) && !b.some((x) => /purchase request/i.test(x.label || "")))
            b.push(ctx.act("Raise purchase request for shortfall", () => run("mrq.to_pr", { id: d.id }, (r) => "Created " + r.no)));
          return b;
        };
      }
    } catch (e) { /* screens not loaded */ }
  }

  const css = document.createElement("style");
  css.textContent = ".bcw-jobs-list{display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:4px 12px;margin:4px 0 4px}" +
    ".bcw-jobs-list label{display:flex;align-items:center;gap:6px;font-size:13.5px;cursor:pointer}.bcw-jobs-list input{width:auto}";

  function start() {
    document.head.append(css);
    patchDocs();
    new MutationObserver(() => {
      patchDocs();
      document.querySelectorAll(".overlay .modal").forEach(addJobs);
    }).observe(document.body, { childList: true, subtree: true });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
