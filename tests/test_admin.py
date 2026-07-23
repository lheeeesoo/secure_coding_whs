import sqlite3
import uuid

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


def make_admin(user_id):
    with sqlite3.connect(market_app.DATABASE) as db:
        db.execute(
            "UPDATE user SET role = 'admin' WHERE id = ?",
            (user_id,),
        )
        db.commit()


def test_regular_user_cannot_access_admin_page(client):
    register(client, 'regular_user')
    login(client, 'regular_user')

    response = client.get('/admin')

    assert response.status_code == 403


def test_admin_can_access_dashboard(client):
    admin_id = register(client, 'admin_user')
    make_admin(admin_id)
    login(client, 'admin_user')

    response = client.get('/admin')

    assert response.status_code == 200
    assert '관리자 페이지'.encode() in response.data


def test_admin_can_suspend_user_and_action_is_audited(client):
    target_id = register(client, 'target_user')
    admin_id = register(client, 'admin_user')
    make_admin(admin_id)
    login(client, 'admin_user')

    response = client.post(
        f'/admin/user/{target_id}/status',
        data={'status': 'suspended'},
    )

    assert response.status_code == 302
    with sqlite3.connect(market_app.DATABASE) as db:
        status = db.execute(
            'SELECT status FROM user WHERE id = ?',
            (target_id,),
        ).fetchone()[0]
        audit = db.execute(
            """
            SELECT action, target_type, target_id FROM audit_log
            WHERE admin_id = ?
            """,
            (admin_id,),
        ).fetchone()
    assert status == 'suspended'
    assert audit == ('set_status:suspended', 'user', target_id)


def test_admin_can_block_product(client):
    owner_id = register(client, 'owner_user')
    admin_id = register(client, 'admin_user')
    make_admin(admin_id)
    with sqlite3.connect(market_app.DATABASE) as db:
        product_id = str(uuid.uuid4())
        db.execute(
            """
            INSERT INTO product
                (id, title, description, price, seller_id, status)
            VALUES (?, '관리 대상 상품', '관리자 차단 테스트', '1000', ?, 'active')
            """,
            (product_id, owner_id),
        )
        db.commit()
    login(client, 'admin_user')

    response = client.post(
        f'/admin/product/{product_id}/status',
        data={'status': 'blocked'},
    )

    assert response.status_code == 302
    with sqlite3.connect(market_app.DATABASE) as db:
        status = db.execute(
            'SELECT status FROM product WHERE id = ?',
            (product_id,),
        ).fetchone()[0]
    assert status == 'blocked'


def test_invalid_admin_status_is_rejected(client):
    target_id = register(client, 'target_user')
    admin_id = register(client, 'admin_user')
    make_admin(admin_id)
    login(client, 'admin_user')

    response = client.post(
        f'/admin/user/{target_id}/status',
        data={'status': 'superuser'},
    )

    assert response.status_code == 400
    with sqlite3.connect(market_app.DATABASE) as db:
        status = db.execute(
            'SELECT status FROM user WHERE id = ?',
            (target_id,),
        ).fetchone()[0]
    assert status == 'active'
