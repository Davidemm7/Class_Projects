import os
import tempfile

import pytest

# Isolate each test session: temp SQLite db + temp object store, offline backends.
_tmp = tempfile.mkdtemp(prefix="shh_test_")
os.environ.update({
    "SHH_DATABASE_URL": f"sqlite:///{_tmp}/test.db",
    "SHH_OBJECTSTORE_LOCAL_PATH": f"{_tmp}/obj",
    "SHH_EMBEDDINGS_BACKEND": "hashing",
    "SHH_QDRANT_URL": "",
    "SHH_OIDC_ISSUER": "",
    "SHH_USE_LANGGRAPH": "false",
})


@pytest.fixture(scope="session", autouse=True)
def _init():
    from app.data.seed import init_db_and_seed
    init_db_and_seed()
    yield


@pytest.fixture()
def session():
    from app.data.db import SessionLocal
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()
