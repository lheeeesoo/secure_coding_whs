import os
import sys
from pathlib import Path

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

os.environ.setdefault('SECRET_KEY', 'test-only-secret-key')

import app as market_app


@pytest.fixture()
def client(tmp_path):
    market_app.DATABASE = str(tmp_path / 'test-market.db')
    market_app.UPLOAD_FOLDER = tmp_path / 'uploads'
    market_app.CHAT_RATE_LIMIT.clear()
    market_app.LOGIN_ATTEMPTS.clear()
    market_app.app.config.update(
        TESTING=True,
        WTF_CSRF_ENABLED=False,
    )
    market_app.init_db()

    with market_app.app.test_client() as test_client:
        yield test_client
