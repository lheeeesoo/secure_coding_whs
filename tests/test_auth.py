import sqlite3

import pytest
from werkzeug.security import check_password_hash

import app as market_app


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


def test_password_change_requires_current_password(client):
    client.post(
        '/register',
        data={'username': 'change_user', 'password': 'Password123'},
    )
    client.post(
        '/login',
        data={'username': 'change_user', 'password': 'Password123'},
    )

    response = client.post(
        '/profile/password',
        data={
            'current_password': 'WrongPassword123',
            'new_password': 'NewPassword456',
        },
    )

    assert response.status_code == 302
    with sqlite3.connect(market_app.DATABASE) as db:
        stored_password = db.execute(
            'SELECT password FROM user WHERE username = ?',
            ('change_user',),
        ).fetchone()[0]
    assert check_password_hash(stored_password, 'Password123')


def test_password_change_invalidates_session_and_uses_new_password(client):
    client.post(
        '/register',
        data={'username': 'change_user', 'password': 'Password123'},
    )
    client.post(
        '/login',
        data={'username': 'change_user', 'password': 'Password123'},
    )

    response = client.post(
        '/profile/password',
        data={
            'current_password': 'Password123',
            'new_password': 'NewPassword456',
        },
    )

    assert response.status_code == 302
    with client.session_transaction() as user_session:
        assert 'user_id' not in user_session

    old_login = client.post(
        '/login',
        data={'username': 'change_user', 'password': 'Password123'},
    )
    with client.session_transaction() as user_session:
        assert 'user_id' not in user_session

    new_login = client.post(
        '/login',
        data={'username': 'change_user', 'password': 'NewPassword456'},
    )
    assert old_login.status_code == 302
    assert new_login.status_code == 302
    with client.session_transaction() as user_session:
        assert user_session.get('user_id')


def test_suspended_user_cannot_login(client):
    client.post(
        '/register',
        data={'username': 'suspended_user', 'password': 'Password123'},
    )
    with sqlite3.connect(market_app.DATABASE) as db:
        db.execute(
            "UPDATE user SET status = 'suspended' WHERE username = ?",
            ('suspended_user',),
        )
        db.commit()

    response = client.post(
        '/login',
        data={'username': 'suspended_user', 'password': 'Password123'},
    )

    assert response.status_code == 302
    with client.session_transaction() as user_session:
        assert 'user_id' not in user_session


def test_user_search_and_profile_view(client):
    client.post(
        '/register',
        data={'username': 'profile_target', 'password': 'Password123'},
    )
    with sqlite3.connect(market_app.DATABASE) as db:
        target_id = db.execute(
            'SELECT id FROM user WHERE username = ?',
            ('profile_target',),
        ).fetchone()[0]
    client.post(
        '/register',
        data={'username': 'searcher_user', 'password': 'Password123'},
    )
    client.post(
        '/login',
        data={'username': 'searcher_user', 'password': 'Password123'},
    )

    search_response = client.get('/users?q=profile')
    profile_response = client.get(f'/user/{target_id}')

    assert 'profile_target'.encode() in search_response.data
    assert 'profile_target'.encode() in profile_response.data


def test_repeated_login_failures_are_rate_limited(client):
    client.post(
        '/register',
        data={'username': 'limited_user', 'password': 'Password123'},
    )

    for _ in range(5):
        client.post(
            '/login',
            data={'username': 'limited_user', 'password': 'WrongPassword123'},
        )
    response = client.post(
        '/login',
        data={'username': 'limited_user', 'password': 'Password123'},
        follow_redirects=True,
    )

    assert '로그인 시도가 너무 많습니다.'.encode() in response.data
    with client.session_transaction() as user_session:
        assert 'user_id' not in user_session


def test_security_headers_are_set(client):
    response = client.get('/')

    assert response.headers['X-Content-Type-Options'] == 'nosniff'
    assert response.headers['X-Frame-Options'] == 'DENY'
    assert 'default-src' in response.headers['Content-Security-Policy']


def test_post_without_csrf_token_is_rejected_when_enabled(client):
    market_app.app.config['WTF_CSRF_ENABLED'] = True
    try:
        response = client.post(
            '/register',
            data={'username': 'csrf_user', 'password': 'Password123'},
        )
    finally:
        market_app.app.config['WTF_CSRF_ENABLED'] = False

    assert response.status_code == 400


def test_session_cookie_has_security_attributes(client):
    client.post(
        '/register',
        data={'username': 'cookie_user', 'password': 'Password123'},
    )

    response = client.post(
        '/login',
        data={'username': 'cookie_user', 'password': 'Password123'},
    )
    cookie_header = response.headers.get('Set-Cookie', '')

    assert 'HttpOnly' in cookie_header
    assert 'SameSite=Lax' in cookie_header


def test_logout_rejects_get_request(client):
    response = client.get('/logout')

    assert response.status_code == 405


def test_not_found_page_does_not_expose_internal_details(client):
    response = client.get('/path-that-does-not-exist')

    assert response.status_code == 404
    assert '페이지를 찾을 수 없음'.encode() in response.data
    assert b'Traceback' not in response.data
