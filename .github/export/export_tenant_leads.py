"""Read-only: export leads for tenants whose name or domain matches TENANT_MATCH.
Writes CSV to stdout, logs only counts and tenant names to stderr."""
import csv, os, sys
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

load_dotenv(os.path.join(os.getcwd(), ".env"))
match = os.environ.get("TENANT_MATCH", "hifi")
engine = create_engine(os.environ["DATABASE_URL"])
COLS = ["firstName", "lastName", "email", "phone", "workPhone", "homePhone", "company",
        "jobTitle", "leadSource", "refSource", "campaignSource", "status", "pipelineStage",
        "leadRating", "leadType", "priority", "address", "city", "description", "notes",
        "tags", "createdAt"]
with engine.connect() as conn:
    conn.execute(text("SET TRANSACTION READ ONLY"))
    tenants = conn.execute(text(
        "SELECT id, name, domain FROM tenants WHERE name ILIKE :m OR domain ILIKE :m"),
        {"m": f"%{match}%"}).all()
    print(f"Matched tenants: {[(t.name, t.domain) for t in tenants]}", file=sys.stderr)
    if not tenants:
        all_t = conn.execute(text("SELECT name FROM tenants ORDER BY name")).scalars().all()
        print(f"No match. All tenant names: {all_t}", file=sys.stderr)
        sys.exit(2)
    names = {t.id: t.name for t in tenants}
    cols_sql = ", ".join(f'l."{c}"' for c in COLS)
    rows = conn.execute(text(
        f'SELECT l.tenant_id, {cols_sql} FROM leads l WHERE l.tenant_id = ANY(:ids) '
        'ORDER BY l."createdAt" DESC'), {"ids": list(names)}).all()
    print(f"Leads exported: {len(rows)}", file=sys.stderr)
    w = csv.writer(sys.stdout)
    w.writerow(["tenant"] + COLS)
    for r in rows:
        vals = []
        for v in r[1:]:
            v = "; ".join(map(str, v)) if isinstance(v, list) else ("" if v is None else str(v))
            vals.append(v)
        w.writerow([names[r[0]]] + vals)
