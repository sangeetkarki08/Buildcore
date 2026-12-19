"""BuildCore web edition: more than one job per person, and purchase requests from the store.

1. Additional jobs. Administration > Users: besides the main job, a person can be given additional jobs. Their
   rights are the main job's rights plus each additional job's rights (the menu likewise). The main job still
   decides the home screen and whether the person is head office or on chosen projects, so an additional job never
   opens more projects. Stored in users.web_jobs (a new nullable column, JSON list of job keys); empty = the main
   job only, exactly as before. "admin" cannot be an additional job.

2. Purchase requests from the store. A storekeeper (main or additional job) may create, edit, delete and submit
   purchase requests, and raise one from an approved requisition's shortfall, like a procurement officer. Only for
   purchase requests: purchase orders, quotations and invoices still need the procurement edit right, and approving
   a request still needs procurement approve.

How: every engine check goes through core.can / core.require (imported by name in many modules); install() puts one
can() in their place that adds the two rules above and otherwise answers exactly as before.
"""
import contextvars
import json
import sys

import core

FLAG = "_bcoweb_jobs"
PR_JOBS = ("storekeeper",)                      # jobs that may raise purchase requests
_PR = contextvars.ContextVar("bcoweb_pr", default=False)
_orig_can = core.can


def jobs_of(user):
    """Additional job keys of a user (a dict or sqlite row), never 'admin' or the main job."""
    try:
        raw = user["web_jobs"] if "web_jobs" in user.keys() else None
    except (AttributeError, TypeError):
        raw = user.get("web_jobs") if isinstance(user, dict) else None
    if not raw:
        return []
    try:
        v = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        v = [x.strip() for x in str(raw).split(",")]
    main = user["role"]
    return [k for k in v if isinstance(k, str) and k and k != "admin" and k != main]


def all_jobs(user):
    return [user["role"]] + jobs_of(user)


def may_raise_pr(user):
    return bool(user) and any(j in PR_JOBS for j in all_jobs(user))


def can(user, module, action):
    if not user:
        return False
    if _orig_can(user, module, action):
        return True
    for k in jobs_of(user):
        if action in core.ROLES.get(k, {}).get(module, set()):
            return True
    return module == "procurement" and action == "edit" and _PR.get() and may_raise_pr(user)


def require(user, module, action):
    if not can(user, module, action):
        raise core.ApiError("Your role (%s) cannot %s in %s." % (user["role"] if user else "-", action, module))


def perms(user):
    """The rights list the screens get (auth.me): main job plus additional jobs."""
    out = {}
    for k in all_jobs(user):
        for m, acts in core.ROLES.get(k, {}).items():
            out.setdefault(m, set()).update(acts)
    return {m: sorted(a) for m, a in out.items()}


# ── storage ──────────────────────────────────────────────────────────────────────────────────────────────────────────
_HAVE = set()


def ensure_column(c):
    """users.web_jobs (nullable TEXT). Nothing else in the table is changed."""
    try:
        key = c.execute("PRAGMA database_list").fetchone()[2] or id(c)
    except Exception:
        key = id(c)
    if key in _HAVE:
        return
    have = {r[1] for r in c.execute("PRAGMA table_info(users)")}
    if "web_jobs" not in have:
        c.execute("ALTER TABLE users ADD COLUMN web_jobs TEXT")
    _HAVE.add(key)


def clean_jobs(c, keys, main):
    import api_workspace as W
    known = set(W.roles(c).keys()) | set(core.ROLES.keys())
    out = []
    for k in keys or []:
        k = str(k).strip()
        if k and k != "admin" and k != main and k in known and k not in out:
            out.append(k)
    return out


# ── on the engine ────────────────────────────────────────────────────────────────────────────────────────────────────
def _sweep():
    """Put can/require in place everywhere the engine imported them by name."""
    orig_req = core.require
    for mod in list(sys.modules.values()):
        if mod is None or mod is sys.modules[__name__]:
            continue
        try:
            if getattr(mod, "can", None) is _orig_can:
                mod.can = can
            if getattr(mod, "require", None) is orig_req:
                mod.require = require
        except Exception:
            pass
    core.can, core.require = can, require


def _wrap(name, make, rights=None):
    from api_inventory import FUNCS
    f = FUNCS.get(name)
    if not f or getattr(f[0], FLAG, False):
        return
    run = make(f[0])
    setattr(run, FLAG, True)
    for a in ("_bco242", "_bco239", "_bco249", "_bco244"):
        if hasattr(f[0], a):
            setattr(run, a, getattr(f[0], a))
    FUNCS[name] = (run,) + (tuple(rights) if rights else tuple(f[1:3])) + tuple(f[3:])


def _pr_call(orig, module=None, action=None):
    """Run orig with the purchase-request rule on. module/action: the engine's own check for this call, made here
    (with the rule on) instead of before the call."""
    def run(c, u, a):
        tok = _PR.set(True)
        try:
            if module:
                require(u, module, action)
            return orig(c, u, a)
        finally:
            _PR.reset(tok)
    return run


def install():
    _sweep()

    # purchase requests: the store may create / edit / delete / submit them
    def doc_call(orig):
        def run(c, u, a):
            if (a or {}).get("type") != "pr":
                return orig(c, u, a)
            return _pr_call(orig)(c, u, a)
        return run
    _wrap("doc.save", doc_call)
    _wrap("doc.delete", doc_call)
    _wrap("pr.submit", lambda o: _pr_call(o, "procurement", "edit"), rights=(None, None))
    _wrap("mrq.to_pr", lambda o: _pr_call(o, "procurement", "edit"), rights=(None, None))

    # the screens' rights and menu: main job plus additional jobs
    def me(orig):
        def run(c, u, a):
            out = orig(c, u, a)
            extra = jobs_of(u)
            out["perms"] = perms(u)
            out["jobs"] = extra
            out["can_pr"] = may_raise_pr(u)
            ws = out.get("workspace")
            if extra and isinstance(ws, dict) and ws.get("menu"):
                try:
                    import api_access
                    menu = list(ws["menu"])
                    for k in extra:
                        m = api_access.job_menu(c, k)
                        if m is None:
                            menu = None
                            break
                        menu += [g for g in m if g not in menu]
                    ws["menu"] = menu
                except Exception:
                    pass
            return out
        return run
    _wrap("auth.me", me)

    # Administration > Users: additional jobs are saved with the person and shown in the list
    def user_save(orig):
        def run(c, u, a):
            row = dict((a or {}).get("row") or {})
            has = "extra_jobs" in row
            extra = row.pop("extra_jobs", None)
            res = orig(c, u, dict(a, row=row))
            if has:
                ensure_column(c)
                uid = (res or {}).get("id") if isinstance(res, dict) else None
                if not uid:
                    hit = core.q1(c, "SELECT id FROM users WHERE username=?", ((row.get("username") or "").strip().lower(),))
                    uid = hit and hit["id"]
                if uid:
                    main = core.q1(c, "SELECT role FROM users WHERE id=?", (uid,))["role"]
                    keep = clean_jobs(c, extra, main)
                    core.upd(c, "users", uid, {"web_jobs": json.dumps(keep) if keep else None})
            return res
        return run
    _wrap("admin.user_save", user_save)

    def people(orig):
        def run(c, u, a):
            out = orig(c, u, a)
            ensure_column(c)
            names = {j["key"]: j["name"] for j in out.get("jobs") or []}
            rows = {r["id"]: r for r in core.q(c, "SELECT id, role, web_jobs FROM users")}
            for p in out.get("people") or []:
                r = rows.get(p.get("id"))
                extra = jobs_of(r) if r else []
                p["extra_jobs"] = extra
                if extra:
                    p["job"] = " + ".join([p.get("job") or names.get(r["role"], r["role"])] + [names.get(k, k) for k in extra])
            return out
        return run
    _wrap("acc.people", people)
