#!/bin/bash

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

cd "$PROJECT_ROOT"

# shellcheck source=ensure-uv.sh
source "${SCRIPT_DIR}/ensure-uv.sh"

echo "Starting deployment..."

echo "Setting up backend..."
"${SCRIPT_DIR}/deploy-backend-uv.sh" "${PROJECT_ROOT}/backend"

echo "Building frontend release (the live site keeps serving)..."
"${SCRIPT_DIR}/build-frontend-release.sh" "${PROJECT_ROOT}" manual

echo "Switching over without downtime..."
"${SCRIPT_DIR}/switch-over.sh" "${PROJECT_ROOT}" true true

echo "Saving PM2 configuration..."
pm2 save

echo "Deployment completed successfully!"
echo ""
echo "PM2 Status:"
pm2 status
