import sqlite3
from io import BytesIO

import app as market_app
from PIL import Image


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


def test_public_user_can_search_products(client):
    register_and_login(client, 'owner_user')
    create_product(client, title='보안 키보드')
    client.post('/logout')

    response = client.get('/?q=키보드')

    assert response.status_code == 200
    assert '보안 키보드'.encode() in response.data


def test_search_treats_wildcard_as_literal(client):
    register_and_login(client, 'owner_user')
    create_product(client, title='100% 충전기')
    create_product(client, title='일반 충전기')
    client.post('/logout')

    response = client.get('/?q=%')

    assert '100% 충전기'.encode() in response.data
    assert '일반 충전기'.encode() not in response.data


def test_valid_product_image_is_saved_with_random_name(client):
    register_and_login(client, 'owner_user')
    image_bytes = BytesIO()
    Image.new('RGB', (10, 10), color='blue').save(image_bytes, format='PNG')
    image_bytes.seek(0)

    response = client.post(
        '/product/new',
        data={
            'title': '사진 상품',
            'description': '안전한 이미지 업로드 테스트',
            'price': '30000',
            'image': (image_bytes, 'original-name.png'),
        },
        content_type='multipart/form-data',
    )

    assert response.status_code == 302
    with sqlite3.connect(market_app.DATABASE) as db:
        image_filename = db.execute(
            'SELECT image_filename FROM product WHERE title = ?',
            ('사진 상품',),
        ).fetchone()[0]
    assert image_filename != 'original-name.png'
    assert (market_app.UPLOAD_FOLDER / image_filename).is_file()


def test_fake_image_is_rejected(client):
    register_and_login(client, 'owner_user')

    response = client.post(
        '/product/new',
        data={
            'title': '가짜 사진 상품',
            'description': '확장자만 이미지인 파일',
            'price': '30000',
            'image': (BytesIO(b'not a real image'), 'malware.png'),
        },
        content_type='multipart/form-data',
    )

    assert response.status_code == 302
    with sqlite3.connect(market_app.DATABASE) as db:
        product_count = db.execute('SELECT COUNT(*) FROM product').fetchone()[0]
    assert product_count == 0
