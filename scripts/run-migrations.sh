#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=ensure-uv.sh
source "${SCRIPT_DIR}/ensure-uv.sh"

BACKEND_DIR="${1:-$(cd "${SCRIPT_DIR}/../backend" && pwd)}"

cd "${BACKEND_DIR}"

if [ ! -f .env ]; then
  echo "Error: backend/.env not found (DATABASE_URL required)"
  exit 1
fi

# The backend keeps serving while migrations run (zero-downtime deploys), and
# the new code only goes live after they finish. So every migration must work
# with BOTH the old and the new code: add tables/columns (nullable or with a
# default) freely; rename or drop things in two steps, over two deploys
# (stop using it first, remove it in a later deploy).
pkill -f 'alembic upgrade head' 2>/dev/null || true

echo "Running Alembic migrations..."
uv run alembic upgrade head

echo "Migrations completed successfully"
