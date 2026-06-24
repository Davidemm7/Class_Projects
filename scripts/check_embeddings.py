"""Measure retrieval scores for in-scope vs out-of-scope questions so you can
set SHH_CONFIDENCE_THRESHOLD sensibly for the active embeddings backend.

Run it the same way the app runs (so it picks up the same env / model):
    python scripts/check_embeddings.py
or inside the running pod:
    kubectl --context kind-hr-hub -n hr-hub exec deploy/hr-hub-api -- python scripts/check_embeddings.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient

from app.main import app
from app.services.embeddings import confidence_threshold, get_embedder
from app.services.retrieval import retrieve

IN_SCOPE = [
    "How do I request parental leave?",
    "What is the annual leave entitlement?",
    "remote work policy",
    "How many sick days do I get?",
]
OUT_OF_SCOPE = [
    "What is the capital of France?",
    "Who won the world cup?",
    "Write me a poem about cats",
    "What is the weather today?",
]

with TestClient(app):  # triggers DB seed
    emb = get_embedder()
    print(f"backend: {type(emb).__name__}  dim={emb.dim}  "
          f"effective_threshold={confidence_threshold():.3f}\n")

    def scores(label, qs):
        vals = []
        print(label)
        for q in qs:
            r = retrieve(q, locale="en")
            vals.append(r.top_score)
            print(f"  {r.top_score:.3f}  {q}")
        return vals

    ins = scores("IN-SCOPE (should be ABOVE threshold):", IN_SCOPE)
    outs = scores("\nOUT-OF-SCOPE (should be BELOW threshold):", OUT_OF_SCOPE)

    lo_in, hi_out = min(ins), max(outs)
    print(f"\nlowest in-scope = {lo_in:.3f} | highest out-of-scope = {hi_out:.3f}")
    if lo_in > hi_out:
        print(f"Suggested SHH_CONFIDENCE_THRESHOLD ~= {(lo_in + hi_out) / 2:.3f}")
    else:
        print("Scores overlap — separation is weak with this backend/model; "
              "consider a stronger embedding model.")
