"""Read-only: export full lead records (plus notes, tasks, extra contacts) for tenants
matching TENANT_MATCH. Writes JSON to stdout; logs only counts to stderr."""
import json, os, sys
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

load_dotenv(os.path.join(os.getcwd(), ".env"))
match = os.environ.get("TENANT_MATCH", "hifi")
engine = create_engine(os.environ["DATABASE_URL"])
out = {}
with engine.connect() as conn:
    conn.execute(text("SET TRANSACTION READ ONLY"))
    tenants = conn.execute(text(
        "SELECT id, name FROM tenants WHERE name ILIKE :m OR domain ILIKE :m"),
        {"m": f"%{match}%"}).all()
    ids = [t.id for t in tenants]
    out["tenants"] = {str(t.id): t.name for t in tenants}
    def q(sql):
        return [dict(r._mapping) for r in conn.execute(text(sql), {"ids": ids}).all()]
    out["leads"] = q('SELECT * FROM leads WHERE tenant_id = ANY(:ids) ORDER BY "createdAt" DESC')
    for t in ("lead_notes", "lead_tasks", "lead_additional_contacts"):
        try:
            with conn.begin_nested():
                out[t] = q(f'SELECT * FROM {t} WHERE tenant_id = ANY(:ids)')
        except Exception:
            out[t] = []
    out["users"] = q('SELECT id, "firstName", "lastName", "userName", email FROM users WHERE id IN (SELECT "assignedToId" FROM leads WHERE tenant_id = ANY(:ids) UNION SELECT "createdById" FROM leads WHERE tenant_id = ANY(:ids))')
    print("counts:", {k: len(v) for k, v in out.items()}, file=sys.stderr)
json.dump(out, sys.stdout, default=str)
