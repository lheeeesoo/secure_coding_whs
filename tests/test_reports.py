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


def create_target_product(client):
    owner_id = register(client, 'target_owner')
    login(client, 'target_owner')
    client.post(
        '/product/new',
        data={
            'title': '신고 대상 상품',
            'description': '신고 자동 차단 테스트 상품',
            'price': '10000',
        },
    )
    with sqlite3.connect(market_app.DATABASE) as db:
        product_id = db.execute(
            'SELECT id FROM product WHERE seller_id = ?',
            (owner_id,),
        ).fetchone()[0]
    client.post('/logout')
    return product_id


def submit_report(client, reporter_name, target_type, target_id):
    register(client, reporter_name)
    login(client, reporter_name)
    response = client.post(
        '/report',
        data={
            'target_type': target_type,
            'target_id': target_id,
            'reason': '부적절한 활동을 확인하여 신고합니다.',
        },
    )
    client.post('/logout')
    return response


def test_duplicate_report_is_rejected(client):
    product_id = create_target_product(client)
    register(client, 'reporter_one')
    login(client, 'reporter_one')

    report_data = {
        'target_type': 'product',
        'target_id': product_id,
        'reason': '부적절한 상품을 반복적으로 판매합니다.',
    }
    client.post('/report', data=report_data)
    client.post('/report', data=report_data)

    with sqlite3.connect(market_app.DATABASE) as db:
        report_count = db.execute(
            'SELECT COUNT(*) FROM report WHERE target_id = ?',
            (product_id,),
        ).fetchone()[0]
    assert report_count == 1


def test_three_distinct_reports_block_product(client):
    product_id = create_target_product(client)

    for index in range(3):
        response = submit_report(
            client,
            f'reporter_{index}',
            'product',
            product_id,
        )
        assert response.status_code == 302

    with sqlite3.connect(market_app.DATABASE) as db:
        status = db.execute(
            'SELECT status FROM product WHERE id = ?',
            (product_id,),
        ).fetchone()[0]
    assert status == 'blocked'

    public_page = client.get('/')
    assert '신고 대상 상품'.encode() not in public_page.data


def test_three_distinct_reports_suspend_user(client):
    target_id = register(client, 'reported_user')

    for index in range(3):
        submit_report(
            client,
            f'user_reporter_{index}',
            'user',
            target_id,
        )

    with sqlite3.connect(market_app.DATABASE) as db:
        status = db.execute(
            'SELECT status FROM user WHERE id = ?',
            (target_id,),
        ).fetchone()[0]
    assert status == 'suspended'

    login_response = client.post(
        '/login',
        data={'username': 'reported_user', 'password': PASSWORD},
    )
    assert login_response.status_code == 302
    with client.session_transaction() as user_session:
        assert 'user_id' not in user_session


def test_user_cannot_report_self(client):
    user_id = register(client, 'self_reporter')
    login(client, 'self_reporter')

    client.post(
        '/report',
        data={
            'target_type': 'user',
            'target_id': user_id,
            'reason': '자기 자신을 신고하려는 잘못된 요청입니다.',
        },
    )

    with sqlite3.connect(market_app.DATABASE) as db:
        report_count = db.execute('SELECT COUNT(*) FROM report').fetchone()[0]
    assert report_count == 0


def test_reports_do_not_automatically_suspend_admin(client):
    admin_id = register(client, 'reported_admin')
    with sqlite3.connect(market_app.DATABASE) as db:
        db.execute(
            "UPDATE user SET role = 'admin' WHERE id = ?",
            (admin_id,),
        )
        db.commit()

    for index in range(3):
        submit_report(
            client,
            f'admin_reporter_{index}',
            'user',
            admin_id,
        )

    with sqlite3.connect(market_app.DATABASE) as db:
        status = db.execute(
            'SELECT status FROM user WHERE id = ?',
            (admin_id,),
        ).fetchone()[0]
        report_count = db.execute(
            'SELECT COUNT(*) FROM report WHERE target_id = ?',
            (admin_id,),
        ).fetchone()[0]
    assert status == 'active'
    assert report_count == 3
