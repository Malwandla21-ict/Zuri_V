"""
Test setup. Settings are read when the app is imported, so we set the
environment variables FIRST: mock provider, no fake delay, temp data folder.
"""

import os
import tempfile

os.environ["AI_PROVIDER"] = "mock"
os.environ["MOCK_DELAY_SECONDS"] = "0"
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="zuri_test_")
os.environ["CORS_ORIGINS"] = "http://localhost:5173"
os.environ["CORS_ORIGIN_REGEX"] = r"https://zuri-v(-[a-z0-9-]+)?\.vercel\.app"
os.environ["MAX_UPLOAD_MB"] = "1"
# Ignore any real keys in the repo's .env, so tests only ever offer the mock provider.
os.environ["HF_TOKEN"] = ""
os.environ["XAI_API_KEY"] = ""
os.environ["RUNPOD_API_KEY"] = ""
os.environ["PROVIDERS"] = ""

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

# Smallest valid PNG (1x1 pixel). Its content doesn't matter to the mock provider.
TINY_PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360000002000154a24f5d00000000"
    "49454e44ae426082"
)


@pytest.fixture
def client():
    # `with` runs the app's startup code (creating the DB, picking the provider).
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def png():
    return TINY_PNG
