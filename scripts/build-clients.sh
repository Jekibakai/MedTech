#!/bin/sh
# Run after npm ci in both clients. Vite empties dist, so the care build must come last.
set -eu
cd "$(dirname "$0")/.."
(cd web && npm run build)
(cd mobile && CI=1 EXPO_OFFLINE=1 MYDOC_CARE_WEB=1 npm run build:web -- --max-workers 2)
cp -R mobile/dist web/dist/care
