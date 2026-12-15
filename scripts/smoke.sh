#!/usr/bin/env bash
set -euo pipefail

base_url="${1:-http://127.0.0.1:8080}"
curl --fail --silent --show-error "$base_url/" | awk '/<h1[^>]*>Klynt<\/h1>/ { found=1 } END { exit !found }'
curl --fail --silent --show-error "$base_url/api/health"
printf '\n'
curl --fail --silent --show-error "$base_url/api/ready"
printf '\n'
