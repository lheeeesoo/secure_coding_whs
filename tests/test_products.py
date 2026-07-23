import sqlite3

import app as market_app


def register_and_login(client, username):
    password = 'Password123'
    client.post(
        '/register',
        data={'username': username, 'password': password},
    )
    client.post(
        '/login',
        data={'username': username, 'password': password},
    )


def create_product(client, title='테스트 상품', price='10000'):
    client.post(
        '/product/new',
        data={
            'title': title,
            'description': '안전한 중고 상품 설명',
            'price': price,
        },
    )
    with sqlite3.connect(market_app.DATABASE) as db:
        return db.execute(
            'SELECT id FROM product WHERE title = ?',
            (title,),
        ).fetchone()[0]


def test_owner_can_edit_product(client):
    register_and_login(client, 'owner_user')
    product_id = create_product(client)

    response = client.post(
        f'/product/{product_id}/edit',
        data={
            'title': '수정된 상품',
            'description': '판매자가 수정한 설명',
            'price': '20000',
        },
    )

    assert response.status_code == 302
    with sqlite3.connect(market_app.DATABASE) as db:
        product = db.execute(
            'SELECT title, description, price FROM product WHERE id = ?',
            (product_id,),
        ).fetchone()
    assert product == ('수정된 상품', '판매자가 수정한 설명', '20000')


def test_other_user_cannot_edit_product(client):
    register_and_login(client, 'owner_user')
    product_id = create_product(client)
    client.post('/logout')
    register_and_login(client, 'other_user')

    response = client.post(
        f'/product/{product_id}/edit',
        data={
            'title': '탈취된 상품',
            'description': '권한 없는 수정',
            'price': '1',
        },
    )

    assert response.status_code == 403
    with sqlite3.connect(market_app.DATABASE) as db:
        title = db.execute(
            'SELECT title FROM product WHERE id = ?',
            (product_id,),
        ).fetchone()[0]
    assert title == '테스트 상품'


def test_other_user_cannot_delete_product(client):
    register_and_login(client, 'owner_user')
    product_id = create_product(client)
    client.post('/logout')
    register_and_login(client, 'other_user')

    response = client.post(f'/product/{product_id}/delete')

    assert response.status_code == 403
    with sqlite3.connect(market_app.DATABASE) as db:
        product_count = db.execute(
            'SELECT COUNT(*) FROM product WHERE id = ?',
            (product_id,),
        ).fetchone()[0]
    assert product_count == 1


def test_owner_can_delete_product(client):
    register_and_login(client, 'owner_user')
    product_id = create_product(client)

    response = client.post(f'/product/{product_id}/delete')

    assert response.status_code == 302
    with sqlite3.connect(market_app.DATABASE) as db:
        product_count = db.execute(
            'SELECT COUNT(*) FROM product WHERE id = ?',
            (product_id,),
        ).fetchone()[0]
    assert product_count == 0


def test_invalid_price_is_rejected(client):
    register_and_login(client, 'owner_user')

    response = client.post(
        '/product/new',
        data={
            'title': '가격 오류 상품',
            'description': '가격 검증 테스트',
            'price': '-1000',
        },
    )

    assert response.status_code == 302
    with sqlite3.connect(market_app.DATABASE) as db:
        product_count = db.execute('SELECT COUNT(*) FROM product').fetchone()[0]
    assert product_count == 0
