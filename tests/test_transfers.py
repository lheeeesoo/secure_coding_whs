import sqlite3

import app as market_app


PASSWORD = 'Password123'


def register(client, username):
    client.post(
        '/register',
        data={'username': username, 'password': PASSWORD},
    )
    with sqlite3.connect(market_app.DATABASE) as db:
        return db.execute(
            'SELECT id FROM user WHERE username = ?',
            (username,),
        ).fetchone()[0]


def login(client, username):
    client.post(
        '/login',
        data={'username': username, 'password': PASSWORD},
    )


def get_transfer_token(client):
    client.get('/wallet')
    with client.session_transaction() as user_session:
        return user_session['transfer_token']


def balances():
    with sqlite3.connect(market_app.DATABASE) as db:
        return dict(db.execute('SELECT username, balance FROM user').fetchall())


def test_transfer_moves_points_atomically(client):
    register(client, 'sender_user')
    recipient_id = register(client, 'recipient_user')
    login(client, 'sender_user')

    response = client.post(
        '/wallet',
        data={
            'recipient_id': recipient_id,
            'amount': '10000',
            'request_token': get_transfer_token(client),
        },
    )

    assert response.status_code == 302
    assert balances() == {
        'sender_user': 90000,
        'recipient_user': 110000,
    }


def test_insufficient_balance_changes_nothing(client):
    register(client, 'sender_user')
    recipient_id = register(client, 'recipient_user')
    login(client, 'sender_user')

    client.post(
        '/wallet',
        data={
            'recipient_id': recipient_id,
            'amount': '200000',
            'request_token': get_transfer_token(client),
        },
    )

    assert balances() == {
        'sender_user': 100000,
        'recipient_user': 100000,
    }
    with sqlite3.connect(market_app.DATABASE) as db:
        transfer_count = db.execute('SELECT COUNT(*) FROM transfer').fetchone()[0]
    assert transfer_count == 0


def test_user_cannot_transfer_to_self(client):
    sender_id = register(client, 'sender_user')
    login(client, 'sender_user')

    client.post(
        '/wallet',
        data={
            'recipient_id': sender_id,
            'amount': '1000',
            'request_token': get_transfer_token(client),
        },
    )

    assert balances()['sender_user'] == 100000


def test_replayed_transfer_request_is_processed_once(client):
    register(client, 'sender_user')
    recipient_id = register(client, 'recipient_user')
    login(client, 'sender_user')
    token = get_transfer_token(client)
    transfer_data = {
        'recipient_id': recipient_id,
        'amount': '10000',
        'request_token': token,
    }

    client.post('/wallet', data=transfer_data)
    client.post('/wallet', data=transfer_data)

    assert balances() == {
        'sender_user': 90000,
        'recipient_user': 110000,
    }
    with sqlite3.connect(market_app.DATABASE) as db:
        transfer_count = db.execute('SELECT COUNT(*) FROM transfer').fetchone()[0]
    assert transfer_count == 1
