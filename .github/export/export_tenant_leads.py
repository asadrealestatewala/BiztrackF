"""Read-only: list lead-like records in all non-hifi workspaces (leads, contacts,
companies, opportunities, ngo_donor_leads) plus business-like customer names.
JSON to stdout, counts only to stderr."""
import json, os, re, sys
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

load_dotenv(os.path.join(os.getcwd(), ".env"))
engine = create_engine(os.environ["DATABASE_URL"])
KW = r"institute|college|academy|school|training|technical|surgical|medical|pharma|cosmetic|clinic|hospital|salt|marketing|agency|enterprise|traders|industr|technolog|solutions|international|pvt|ltd|limited|group|store|mart"
out = {"workspaces": {}, "records": {}}
with engine.connect() as conn:
    conn.execute(text("SET TRANSACTION READ ONLY"))
    ts = conn.execute(text('SELECT id, name, domain, "isActive", "createdAt" FROM tenants')).all()
    tn = {str(t.id): t.name for t in ts}
    out["workspaces"] = {str(t.id): {"name": t.name, "domain": t.domain, "active": t.isActive, "created": str(t.createdAt)} for t in ts}
    hifi = [t for t, n in tn.items() if "hifi" in (n or "").lower()]
    for t in ("leads", "contacts", "companies", "opportunities", "ngo_donor_leads"):
        try:
            with conn.begin_nested():
                rows = conn.execute(text(f'SELECT * FROM "{t}" WHERE NOT (tenant_id::text = ANY(:h))'), {"h": hifi}).all()
            out["records"][t] = [dict(r._mapping) for r in rows]
        except Exception as e:
            out["records"][t] = []
    try:
        with conn.begin_nested():
            cols = [r[0] for r in conn.execute(text("SELECT column_name FROM information_schema.columns WHERE table_name='customers'")).all()]
            rows = conn.execute(text('SELECT * FROM customers WHERE NOT (tenant_id::text = ANY(:h))'), {"h": hifi}).all()
        out["records"]["customers_business_like"] = [dict(r._mapping) for r in rows
            if re.search(KW, " ".join(str(v) for k, v in r._mapping.items() if re.search("name|company", k, re.I) and v), re.I)]
    except Exception:
        out["records"]["customers_business_like"] = []
print("counts:", {k: len(v) for k, v in out["records"].items()}, file=sys.stderr)
json.dump(out, sys.stdout, default=str)
