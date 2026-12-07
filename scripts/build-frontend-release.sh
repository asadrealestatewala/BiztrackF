#!/usr/bin/env bash
# Build the Next.js frontend into a NEW release folder, away from the folder
# the live site is served from, then smoke-test it on a spare port.
#
# Nothing the live site uses is touched here: the running frontend keeps
# serving the previous release until scripts/switch-over.sh points
# .deploy/frontend-current at the new one and reloads PM2.
#
# Usage: build-frontend-release.sh <deploy root, e.g. /opt/biztrack> [label]
set -euo pipefail

TARGET="${1:?usage: build-frontend-release.sh <deploy root> [label]}"
LABEL="${2:-manual}"

FE_SRC="${TARGET}/frontend"
DEPLOY_DIR="${TARGET}/.deploy"
BUILD_DIR="${DEPLOY_DIR}/frontend-build"
RELEASES_DIR="${DEPLOY_DIR}/frontend-releases"
CURRENT_LINK="${DEPLOY_DIR}/frontend-current"
KEEP_RELEASES=3

mkdir -p "${BUILD_DIR}" "${RELEASES_DIR}"

# 1. Copy the synced source (including the server's frontend .env files) into a
#    private build folder. node_modules is kept between deploys to save time.
#    The APK in public/downloads is linked in later instead of copied.
rsync -a --delete \
  --exclude='/node_modules/' \
  --exclude='/.next/' \
  --exclude='/public/downloads/' \
  "${FE_SRC}/" "${BUILD_DIR}/"

cd "${BUILD_DIR}"

# 2. Install dependencies only when the lockfile changed.
LOCK_HASH="$(sha256sum package-lock.json | cut -d' ' -f1)"
if [ ! -d node_modules ] || [ "$(cat .lock-hash 2>/dev/null || true)" != "${LOCK_HASH}" ]; then
  echo "Installing frontend dependencies..."
  npm ci
  echo "${LOCK_HASH}" > .lock-hash
else
  echo "Frontend dependencies unchanged; skipping npm ci"
fi

# 3. Build. `next build` wipes .next, which is why this no longer runs in the
#    folder the live server is using.
echo "Building frontend..."
npm run build
node scripts/prepare-standalone.js
for required in .next/standalone/server.js .next/standalone/.next/static .next/standalone/public; do
  if [ ! -e "${required}" ]; then
    echo "Build output is missing ${required}" >&2
    exit 1
  fi
done

# 4. Turn the build into a release folder.
RELEASE="${RELEASES_DIR}/$(date -u +%Y%m%d%H%M%S)-${LABEL}"
rm -rf "${RELEASE}"
cp -a .next/standalone "${RELEASE}"

# The APK (and anything else in public/downloads) lives outside the build.
# Hard links cost no disk space; fall back to a copy across filesystems.
if [ -d "${FE_SRC}/public/downloads" ]; then
  mkdir -p "${RELEASE}/public"
  rm -rf "${RELEASE}/public/downloads"
  cp -al "${FE_SRC}/public/downloads" "${RELEASE}/public/downloads" 2>/dev/null \
    || cp -a "${FE_SRC}/public/downloads" "${RELEASE}/public/downloads"
fi

# Keep the previous release's JS/CSS chunks available as well, so browser tabs
# that loaded the old version can still fetch their lazy-loaded chunks.
# Only chunks from the last 7 days are carried over, so this can't grow forever.
if [ -d "${CURRENT_LINK}/.next/static" ]; then
  (cd "${CURRENT_LINK}/.next/static" && find . -type f -mtime -7 -print0 \
    | rsync -a --ignore-existing --from0 --files-from=- ./ "${RELEASE}/.next/static/") || true
fi

# 5. Smoke-test the new release on a free port before it goes anywhere near
#    live traffic.
PORT="$(node -e "const s=require('net').createServer().listen(0,'127.0.0.1',()=>{console.log(s.address().port);s.close()})")"
echo "Smoke-testing new release on port ${PORT}..."
(cd "${RELEASE}" && PORT="${PORT}" HOSTNAME=127.0.0.1 NODE_ENV=production exec node server.js) \
  > "${DEPLOY_DIR}/frontend-smoke.log" 2>&1 &
SMOKE_PID=$!
ok=false
for _ in $(seq 1 30); do
  if curl -sf -o /dev/null "http://127.0.0.1:${PORT}/"; then
    ok=true
    break
  fi
  sleep 1
done
kill "${SMOKE_PID}" 2>/dev/null || true
wait "${SMOKE_PID}" 2>/dev/null || true
if [ "${ok}" != true ]; then
  echo "New frontend release failed its smoke test; the live site is untouched." >&2
  tail -n 40 "${DEPLOY_DIR}/frontend-smoke.log" >&2 || true
  rm -rf "${RELEASE}"
  exit 1
fi

echo "${RELEASE}" > "${DEPLOY_DIR}/frontend-pending"
echo "Frontend release ready: ${RELEASE}"

# 6. Prune old releases, never the live one or the one just built.
LIVE="$(readlink -f "${CURRENT_LINK}" 2>/dev/null || true)"
ls -1dt "${RELEASES_DIR}"/*/ 2>/dev/null | sed 's:/$::' | tail -n +$((KEEP_RELEASES + 1)) | while read -r old; do
  if [ "${old}" != "${LIVE}" ] && [ "${old}" != "${RELEASE}" ]; then
    rm -rf "${old}"
  fi
done
