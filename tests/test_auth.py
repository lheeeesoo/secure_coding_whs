import os
import sqlite3

import pytest
from werkzeug.security import check_password_hash

os.environ.setdefault('SECRET_KEY', 'test-only-secret-key')

import app as market_app


@pytest.fixture()
def client(tmp_path):
    market_app.DATABASE = str(tmp_path / 'test-market.db')
    market_app.app.config.update(
        TESTING=True,
        WTF_CSRF_ENABLED=False,
    )
    market_app.init_db()

    with market_app.app.test_client() as test_client:
        yield test_client


def test_registration_stores_password_hash(client):
    response = client.post(
        '/register',
        data={'username': 'secure_user', 'password': 'Password123'},
    )

    assert response.status_code == 302
    with sqlite3.connect(market_app.DATABASE) as db:
        stored_password = db.execute(
            'SELECT password FROM user WHERE username = ?',
            ('secure_user',),
        ).fetchone()[0]

    assert stored_password != 'Password123'
    assert check_password_hash(stored_password, 'Password123')


@pytest.mark.parametrize(
    ('username', 'password'),
    [
        ('ab', 'Password123'),
        ('invalid name', 'Password123'),
        ('valid_user', 'short1'),
        ('valid_user', 'onlyletters'),
        ('valid_user', '12345678'),
    ],
)
def test_registration_rejects_invalid_credentials(client, username, password):
    response = client.post(
        '/register',
        data={'username': username, 'password': password},
    )

    assert response.status_code == 302
    with sqlite3.connect(market_app.DATABASE) as db:
        user_count = db.execute('SELECT COUNT(*) FROM user').fetchone()[0]
    assert user_count == 0


def test_login_accepts_correct_password_and_creates_session(client):
    client.post(
        '/register',
        data={'username': 'login_user', 'password': 'Password123'},
    )

    response = client.post(
        '/login',
        data={'username': 'login_user', 'password': 'Password123'},
    )

    assert response.status_code == 302
    with client.session_transaction() as user_session:
        assert user_session.get('user_id')
        assert user_session.permanent


def test_login_rejects_wrong_password(client):
    client.post(
        '/register',
        data={'username': 'login_user', 'password': 'Password123'},
    )

    response = client.post(
        '/login',
        data={'username': 'login_user', 'password': 'WrongPassword123'},
    )

    assert response.status_code == 302
    with client.session_transaction() as user_session:
        assert 'user_id' not in user_session
