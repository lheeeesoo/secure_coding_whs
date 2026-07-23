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


def test_unauthenticated_socket_connection_is_rejected(client):
    socket_client = market_app.socketio.test_client(
        market_app.app,
        flask_test_client=client,
    )

    assert not socket_client.is_connected()


def test_global_chat_uses_server_side_username(client):
    register(client, 'real_user')
    login(client, 'real_user')
    socket_client = market_app.socketio.test_client(
        market_app.app,
        flask_test_client=client,
    )

    socket_client.emit(
        'send_message',
        {'username': 'fake_admin', 'message': '안전한 채팅 메시지'},
    )
    received = socket_client.get_received()
    chat_payloads = [
        event['args']
        for event in received
        if event['name'] == 'message' and 'username' in event['args']
    ]

    assert chat_payloads[-1]['username'] == 'real_user'
    with sqlite3.connect(market_app.DATABASE) as db:
        stored_message = db.execute(
            'SELECT content FROM message WHERE recipient_id IS NULL',
        ).fetchone()[0]
    assert stored_message == '안전한 채팅 메시지'
    socket_client.disconnect()


def test_global_chat_rate_limit(client):
    register(client, 'fast_user')
    login(client, 'fast_user')
    socket_client = market_app.socketio.test_client(
        market_app.app,
        flask_test_client=client,
    )

    for index in range(6):
        socket_client.emit('send_message', {'message': f'메시지 {index}'})
    received = socket_client.get_received()

    assert any(
        event['name'] == 'message'
        and event['args'].get('error') == '메시지를 너무 빠르게 보내고 있습니다.'
        for event in received
    )
    with sqlite3.connect(market_app.DATABASE) as db:
        message_count = db.execute(
            'SELECT COUNT(*) FROM message WHERE recipient_id IS NULL',
        ).fetchone()[0]
    assert message_count == 5
    socket_client.disconnect()


def test_direct_messages_are_visible_only_to_participants(client):
    first_id = register(client, 'first_user')
    second_id = register(client, 'second_user')
    third_id = register(client, 'third_user')

    login(client, 'first_user')
    send_response = client.post(
        f'/messages/{second_id}',
        data={'content': '<script>비밀 메시지</script>'},
    )
    assert send_response.status_code == 302
    client.post('/logout')

    login(client, 'second_user')
    participant_page = client.get(f'/messages/{first_id}')
    assert b'&lt;script&gt;' in participant_page.data
    client.post('/logout')

    login(client, 'third_user')
    outsider_page = client.get(f'/messages/{first_id}')
    assert '비밀 메시지'.encode() not in outsider_page.data
    assert third_id
