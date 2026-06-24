"""Re-ingest the bundled sample documents (Layer 7)."""
from app.data.db import SessionLocal
from app.data.seed import seed_documents

if __name__ == "__main__":
    s = SessionLocal()
    try:
        seed_documents(s)
        print("ingested sample documents")
    finally:
        s.close()
