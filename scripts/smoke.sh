#!/usr/bin/env bash
# Layer 4 smoke test against a running server (default http://localhost:8000)
set -euo pipefail
BASE="${1:-http://localhost:8000}"
TOKEN=$(curl -s -X POST "$BASE/auth/dev-login" -H 'Content-Type: application/json' \
  -d '{"sub":"alice","name":"Alice Nowak","role":"employee","external_id":"E1001"}' \
  | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')
echo "== policy question =="
curl -s -X POST "$BASE/ask" -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"question":"How much parental leave do I get?"}' | python3 -m json.tool
echo "== records question =="
curl -s -X POST "$BASE/ask" -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"question":"How many leave days do I have left?"}' | python3 -m json.tool
