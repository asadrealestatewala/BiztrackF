#!/usr/bin/env bash
# Switch live traffic to the new code without taking the site down.
#
# Backend:  roll-backend-workers.py starts new-code workers next to the old
#           ones, waits until they accept connections, then retires the old
#           ones. The port never closes and there's always a ready worker.
# Frontend: .deploy/frontend-current is pointed at the release that
#           build-frontend-release.sh built and smoke-tested, then PM2 reloads
#           the cluster instances one by one (each new one must be listening
#           before the old one is stopped). Rolls back if the check fails.
#
# The first run after this script was introduced finds the frontend still in
# PM2 fork mode and restarts it once to switch it to cluster mode (about a
# second). Every run after that is a rolling reload. If the backend isn't
# running at all, it is simply started.
#
# Usage: switch-over.sh <deploy root> <backend changed: true|false> <frontend changed: true|false>
set -euo pipefail

TARGET="${1:?usage: switch-over.sh <deploy root> <backend true|false> <frontend true|false>}"
DO_BACKEND="${2:-false}"
DO_FRONTEND="${3:-false}"

export PATH="${HOME}/.local/bin:${PATH}"
cd "${TARGET}"

DEPLOY_DIR="${TARGET}/.deploy"
CURRENT_LINK="${DEPLOY_DIR}/frontend-current"
BACKEND_APP=biztrack-backend
FRONTEND_APP=biztrack-frontend
BACKEND_HEALTH=http://127.0.0.1:8000/health/simple
FRONTEND_HEALTH=http://127.0.0.1:3000/

wait_for_url() {
  local url="$1" tries="${2:-30}"
  for _ in $(seq 1 "${tries}"); do
    if curl -sf -m 10 -o /dev/null "${url}"; then
      return 0
    fi
    sleep 2
  done
  return 1
}

# "<exec_mode> <cwd>" of a PM2 app, empty when PM2 doesn't know it.
pm2_info() {
  pm2 jlist 2>/dev/null | grep '^\[' | tail -n 1 | node -e '
    let d = "";
    process.stdin.on("data", (c) => (d += c)).on("end", () => {
      try {
        const p = JSON.parse(d).find((a) => a.name === process.argv[1]);
        if (p) console.log(`${p.pm2_env.exec_mode} ${p.pm2_env.pm_cwd}`);
      } catch (e) {}
    });' "$1"
}

pm2_pids() {
  pm2 pid "$1" 2>/dev/null | grep -E '^[1-9][0-9]*$' || true
}

hard_restart() {
  echo "Restarting $1 (not running yet, or still on the old PM2 setup)..."
  pm2 delete "$1" 2>/dev/null || true
  pm2 start ecosystem.config.js --only "$1"
}

# PID of the uvicorn supervisor: PM2's process itself, or its child when
# start.sh runs it through `uv run`.
backend_supervisor() {
  local pid candidate
  pid="$(pm2_pids "${BACKEND_APP}" | head -n 1)"
  [ -n "${pid}" ] || return 0
  for candidate in "${pid}" $(pgrep -P "${pid}" 2>/dev/null || true); do
    if tr '\0' ' ' < "/proc/${candidate}/cmdline" 2>/dev/null | grep -q 'fastapi run' \
      && pgrep -P "${candidate}" -f 'multiprocessing.spawn' >/dev/null 2>&1; then
      echo "${candidate}"
      return 0
    fi
  done
}

switch_backend() {
  local pid
  pid="$(backend_supervisor)"
  if [ -n "${pid}" ]; then
    echo "Rolling backend workers onto the new code..."
    if ! "${TARGET}/backend/.venv/bin/python" -I "${TARGET}/scripts/roll-backend-workers.py" "${pid}" 8000 120; then
      echo "Backend roll failed (see above). Workers that were serving keep serving." >&2
      return 1
    fi
    if ! wait_for_url "${BACKEND_HEALTH}" 15; then
      echo "Backend failed its health check after the roll" >&2
      return 1
    fi
    return 0
  fi

  hard_restart "${BACKEND_APP}"
  if ! wait_for_url "${BACKEND_HEALTH}" 30; then
    echo "Backend failed its health check after restart" >&2
    return 1
  fi
}

point_frontend_at() {
  ln -sfn "$1" "${CURRENT_LINK}.tmp"
  mv -Tf "${CURRENT_LINK}.tmp" "${CURRENT_LINK}"
}

frontend_serves() {
  local release="$1" pids pid
  wait_for_url "${FRONTEND_HEALTH}" 15 || return 1
  pids="$(pm2_pids "${FRONTEND_APP}")"
  [ -n "${pids}" ] || return 1
  for pid in ${pids}; do
    if [ "$(readlink -f "/proc/${pid}/cwd")" != "${release}" ]; then
      echo "Frontend process ${pid} is not running ${release}" >&2
      return 1
    fi
  done
}

reload_frontend() {
  local info
  info="$(pm2_info "${FRONTEND_APP}" | head -n 1)"
  if [ "${info}" = "cluster_mode ${CURRENT_LINK}" ]; then
    echo "Reloading frontend instances one at a time..."
    pm2 reload ecosystem.config.js --only "${FRONTEND_APP}"
  else
    hard_restart "${FRONTEND_APP}"
  fi
}

switch_frontend() {
  local release previous
  release="$(cat "${DEPLOY_DIR}/frontend-pending" 2>/dev/null || true)"
  if [ -z "${release}" ] || [ ! -f "${release}/server.js" ]; then
    echo "No built frontend release to switch to" >&2
    return 1
  fi
  release="$(readlink -f "${release}")"
  previous="$(readlink -f "${CURRENT_LINK}" 2>/dev/null || true)"

  echo "Switching frontend to ${release}"
  point_frontend_at "${release}"
  reload_frontend

  if frontend_serves "${release}"; then
    rm -f "${DEPLOY_DIR}/frontend-pending"
    echo "Frontend is serving the new release"
    return 0
  fi

  echo "New frontend failed its checks" >&2
  if [ -n "${previous}" ] && [ -f "${previous}/server.js" ] && [ "${previous}" != "${release}" ]; then
    echo "Rolling back to ${previous}" >&2
    point_frontend_at "${previous}"
    reload_frontend || true
  fi
  return 1
}

if [ "${DO_BACKEND}" = "true" ]; then
  switch_backend
fi
if [ "${DO_FRONTEND}" = "true" ]; then
  switch_frontend
fi
pm2 save
echo "Switch-over complete"
