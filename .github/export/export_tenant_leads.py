"""Read-only: find records in OTHER workspaces that match the hifi tenants' leads
(phone last 10 digits, real email, or exact name), and where the hifi lead owners'
user accounts / emails appear. JSON to stdout, counts only to stderr."""
import json, os, re, sys
from collections import defaultdict
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

load_dotenv(os.path.join(os.getcwd(), ".env"))
engine = create_engine(os.environ["DATABASE_URL"])
def ph(v):
    d = re.sub(r"\D", "", v or "")
    return d[-10:] if len(d) >= 9 else None
def em(v):
    v = (v or "").strip().lower()
    return v if "@" in v and not v.endswith("@noemail.crm") else None
def nm(v):
    v = re.sub(r"\s+", " ", (v or "").strip().lower())
    return v if len(v) >= 5 else None
out = {"matches": [], "user_presence": [], "tables_scanned": []}
with engine.connect() as conn:
    conn.execute(text("SET TRANSACTION READ ONLY"))
    tenants = {str(r.id): r.name for r in conn.execute(text("SELECT id, name FROM tenants")).all()}
    hifi = [t for t, n in tenants.items() if "hifi" in (n or "").lower()]
    leads = conn.execute(text('SELECT id, "firstName", "lastName", phone, email, "assignedToId", "createdById" FROM leads WHERE tenant_id::text = ANY(:ids)'), {"ids": hifi}).all()
    idx = defaultdict(set)
    owners = set()
    for l in leads:
        name = f"{l.firstName or ''} {l.lastName or ''}"
        for p in re.split(r"[,/]", l.phone or ""):
            if ph(p): idx[("p", ph(p))].add(str(l.id))
        if em(l.email): idx[("e", em(l.email))].add(str(l.id))
        if nm(name): idx[("n", nm(name))].add(str(l.id))
        owners |= {str(l.assignedToId), str(l.createdById)}
    cols = conn.execute(text("""SELECT table_name, column_name FROM information_schema.columns
        WHERE table_schema='public'""")).all()
    tc = defaultdict(set)
    for t, c in cols: tc[t].add(c)
    for t, cs in sorted(tc.items()):
        if "tenant_id" not in cs or t.startswith(("lead_", "alembic")): continue
        pc = [c for c in cs if re.search(r"phone|mobile", c, re.I)]
        ec = [c for c in cs if re.fullmatch(r"(?i)e?mail|.*email", c)]
        ncs = [c for c in ("name", "company", "companyName", "company_name", "customerName", "customer_name", "fullName", "full_name") if c in cs]
        fl = [c for c in ("firstName", "first_name") if c in cs] + [c for c in ("lastName", "last_name") if c in cs]
        if not (pc or ec or ncs): continue
        sel = ", ".join(f'"{c}"' for c in ["id", "tenant_id"] + pc + ec + ncs + fl if c in cs)
        try:
            with conn.begin_nested():
                rows = conn.execute(text(f'SELECT {sel} FROM "{t}" WHERE tenant_id IS NOT NULL AND NOT (tenant_id::text = ANY(:ids))'), {"ids": hifi}).all()
        except Exception:
            continue
        out["tables_scanned"].append([t, len(rows)])
        for r in rows:
            m = r._mapping; hits = set(); how = []
            for c in pc:
                for p in re.split(r"[,/]", str(m[c] or "")):
                    k = ("p", ph(p))
                    if k[1] and k in idx: hits |= idx[k]; how.append("phone")
            for c in ec:
                k = ("e", em(str(m[c] or "")))
                if k[1] and k in idx: hits |= idx[k]; how.append("email")
            names = [str(m[c] or "") for c in ncs]
            if len(fl) == 2: names.append(f"{m[fl[0]] or ''} {m[fl[1]] or ''}")
            for n in names:
                k = ("n", nm(n))
                if k[1] and k in idx: hits |= idx[k]; how.append("name")
            if hits:
                out["matches"].append({"workspace": tenants.get(str(m["tenant_id"]), str(m["tenant_id"])),
                    "table": t, "how": sorted(set(how)), "hifi_lead_ids": sorted(hits)})
    us = conn.execute(text('SELECT id, email, "firstName", "lastName", tenant_id, "isActive", "lastLogin" FROM users WHERE id::text = ANY(:o)'), {"o": list(owners)}).all() if "lastLogin" in tc["users"] else conn.execute(text('SELECT id, email, "firstName", "lastName", tenant_id, "isActive" FROM users WHERE id::text = ANY(:o)'), {"o": list(owners)}).all()
    emails = [u.email.lower() for u in us if u.email]
    for u in us:
        out["user_presence"].append({"user": f"{u.firstName} {u.lastName}", "home_workspace": tenants.get(str(u.tenant_id), str(u.tenant_id)), "active": u.isActive})
    for t in ("user_tenants", "tenant_users", "user_tenant_memberships", "memberships"):
        if t in tc and "user_id" in tc[t] and "tenant_id" in tc[t]:
            for r in conn.execute(text(f'SELECT user_id, tenant_id FROM "{t}" WHERE user_id::text = ANY(:o)'), {"o": list(owners)}).all():
                out["user_presence"].append({"user_id": str(r.user_id), "member_of": tenants.get(str(r.tenant_id))})
    same = conn.execute(text('SELECT email, tenant_id FROM users WHERE lower(email) = ANY(:e)'), {"e": emails}).all()
    for s in same:
        out["user_presence"].append({"email_account_in": tenants.get(str(s.tenant_id), str(s.tenant_id))})
    out["hifi_leads"] = {str(l.id): f"{l.firstName or ''} {l.lastName or ''}".strip() for l in leads}
    out["users"] = {str(u.id): f"{u.firstName} {u.lastName}" for u in us}
print("counts:", len(out["matches"]), len(out["tables_scanned"]), file=sys.stderr)
json.dump(out, sys.stdout, default=str)
