import os
import re
import secrets
import sqlite3
import time
import uuid
from datetime import timedelta
from functools import wraps
from pathlib import Path

import click
from dotenv import load_dotenv
from flask import (
    Flask,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)
from flask_socketio import SocketIO, send
from flask_wtf.csrf import CSRFProtect
from PIL import Image, UnidentifiedImageError
from werkzeug.security import check_password_hash, generate_password_hash

load_dotenv()
app = Flask(__name__)
secret_key = os.environ.get('SECRET_KEY')
if not secret_key:
    raise RuntimeError('SECRET_KEY 환경변수를 설정해야 합니다.')

app.config.update(
    SECRET_KEY=secret_key,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE='Lax',
    SESSION_COOKIE_SECURE=os.environ.get('SESSION_COOKIE_SECURE', 'false').lower() == 'true',
    PERMANENT_SESSION_LIFETIME=timedelta(minutes=30),
    MAX_CONTENT_LENGTH=5 * 1024 * 1024,
)
DATABASE = 'market.db'
UPLOAD_FOLDER = Path(app.root_path) / 'uploads'
socketio = SocketIO(app)
csrf = CSRFProtect(app)

USERNAME_PATTERN = re.compile(r'^[A-Za-z0-9_]{3,20}$')
ALLOWED_IMAGE_FORMATS = {'JPEG': '.jpg', 'PNG': '.png', 'WEBP': '.webp'}
CHAT_RATE_LIMIT = {}
LOGIN_ATTEMPTS = {}


def validate_registration(username, password):
    if not USERNAME_PATTERN.fullmatch(username):
        return '사용자명은 3~20자의 영문, 숫자, 밑줄만 사용할 수 있습니다.'
    return validate_password(password)


def validate_password(password):
    if not 8 <= len(password) <= 72:
        return '비밀번호는 8~72자여야 합니다.'
    if not re.search(r'[A-Za-z]', password) or not re.search(r'\d', password):
        return '비밀번호에는 영문과 숫자가 각각 하나 이상 포함되어야 합니다.'
    return None


def validate_product(title, description, price_text):
    if not 2 <= len(title) <= 80:
        return None, '상품명은 2~80자여야 합니다.'
    if not 1 <= len(description) <= 1000:
        return None, '상품 설명은 1~1000자여야 합니다.'
    if not price_text.isdigit():
        return None, '가격은 1 이상의 정수로 입력해야 합니다.'

    price = int(price_text)
    if not 1 <= price <= 100_000_000:
        return None, '가격은 1원 이상 1억 원 이하여야 합니다.'
    return price, None


def get_product_or_404(product_id):
    cursor = get_db().cursor()
    cursor.execute('SELECT * FROM product WHERE id = ?', (product_id,))
    product = cursor.fetchone()
    if product is None:
        abort(404)
    return product


def require_product_owner(product):
    if session.get('user_id') != product['seller_id']:
        abort(403)


def admin_required(view):
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        if g.current_user is None or g.current_user['role'] != 'admin':
            abort(403)
        return view(*args, **kwargs)

    return wrapped_view


def escape_like(value):
    return value.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')


def find_active_products(search_query=''):
    cursor = get_db().cursor()
    if search_query:
        pattern = f'%{escape_like(search_query)}%'
        cursor.execute(
            """
            SELECT * FROM product
            WHERE status = 'active'
              AND (title LIKE ? ESCAPE '\\' OR description LIKE ? ESCAPE '\\')
            ORDER BY rowid DESC
            """,
            (pattern, pattern),
        )
    else:
        cursor.execute(
            "SELECT * FROM product WHERE status = 'active' ORDER BY rowid DESC"
        )
    return cursor.fetchall()


def save_product_image(uploaded_file):
    if uploaded_file is None or not uploaded_file.filename:
        return None

    try:
        image = Image.open(uploaded_file.stream)
        image.verify()
        uploaded_file.stream.seek(0)
        image = Image.open(uploaded_file.stream)
        image_format = image.format
        if image_format not in ALLOWED_IMAGE_FORMATS:
            raise ValueError

        image.thumbnail((1600, 1600))
        if image_format == 'JPEG':
            image = image.convert('RGB')

        UPLOAD_FOLDER.mkdir(parents=True, exist_ok=True)
        filename = f'{uuid.uuid4().hex}{ALLOWED_IMAGE_FORMATS[image_format]}'
        image.save(UPLOAD_FOLDER / filename, format=image_format)
        return filename
    except (UnidentifiedImageError, OSError, ValueError):
        return None


def ensure_column(db, table_name, column_name, column_definition):
    columns = {
        row['name']
        for row in db.execute(f'PRAGMA table_info({table_name})').fetchall()
    }
    if column_name not in columns:
        db.execute(
            f'ALTER TABLE {table_name} ADD COLUMN {column_name} {column_definition}'
        )

# 데이터베이스 연결 관리: 요청마다 연결 생성 후 사용, 종료 시 close
def get_db():
    db = getattr(g, '_database', None)
    if db is None:
        db = g._database = sqlite3.connect(DATABASE)
        db.row_factory = sqlite3.Row  # 결과를 dict처럼 사용하기 위함
    return db

@app.teardown_appcontext
def close_connection(exception):
    db = g.pop('_database', None)
    if db is not None:
        db.close()

# 테이블 생성 (최초 실행 시에만)
def init_db():
    with app.app_context():
        db = get_db()
        cursor = db.cursor()
        # 사용자 테이블 생성
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS user (
                id TEXT PRIMARY KEY,
                username TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL,
                bio TEXT,
                role TEXT NOT NULL DEFAULT 'user',
                status TEXT NOT NULL DEFAULT 'active',
                balance INTEGER NOT NULL DEFAULT 100000
            )
        """)
        # 상품 테이블 생성
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS product (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                price TEXT NOT NULL,
                seller_id TEXT NOT NULL,
                image_filename TEXT,
                status TEXT NOT NULL DEFAULT 'active'
            )
        """)
        # 신고 테이블 생성
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS report (
                id TEXT PRIMARY KEY,
                reporter_id TEXT NOT NULL,
                target_id TEXT NOT NULL,
                reason TEXT NOT NULL,
                target_type TEXT,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS message (
                id TEXT PRIMARY KEY,
                sender_id TEXT NOT NULL,
                recipient_id TEXT,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS transfer (
                id TEXT PRIMARY KEY,
                sender_id TEXT NOT NULL,
                recipient_id TEXT NOT NULL,
                amount INTEGER NOT NULL,
                request_token TEXT UNIQUE NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS audit_log (
                id TEXT PRIMARY KEY,
                admin_id TEXT NOT NULL,
                action TEXT NOT NULL,
                target_type TEXT NOT NULL,
                target_id TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        ensure_column(db, 'product', 'image_filename', 'TEXT')
        ensure_column(db, 'product', 'status', "TEXT NOT NULL DEFAULT 'active'")
        ensure_column(db, 'user', 'role', "TEXT NOT NULL DEFAULT 'user'")
        ensure_column(db, 'user', 'status', "TEXT NOT NULL DEFAULT 'active'")
        ensure_column(db, 'user', 'balance', 'INTEGER NOT NULL DEFAULT 100000')
        ensure_column(db, 'report', 'target_type', 'TEXT')
        ensure_column(db, 'report', 'status', "TEXT NOT NULL DEFAULT 'pending'")
        ensure_column(db, 'report', 'created_at', 'TEXT')
        db.commit()


@app.cli.command('create-admin')
@click.option('--username', prompt=True)
@click.password_option()
def create_admin(username, password):
    """관리자 계정을 안전하게 생성하거나 갱신합니다."""
    username = username.strip()
    validation_error = validate_registration(username, password)
    if validation_error:
        raise click.ClickException(validation_error)

    init_db()
    db = get_db()
    existing_user = db.execute(
        'SELECT id FROM user WHERE username = ?',
        (username,),
    ).fetchone()
    password_hash = generate_password_hash(password, method='scrypt')
    if existing_user:
        db.execute(
            """
            UPDATE user
            SET password = ?, role = 'admin', status = 'active'
            WHERE id = ?
            """,
            (password_hash, existing_user['id']),
        )
    else:
        db.execute(
            """
            INSERT INTO user
                (id, username, password, role, status, balance)
            VALUES (?, ?, ?, 'admin', 'active', 100000)
            """,
            (str(uuid.uuid4()), username, password_hash),
        )
    db.commit()
    click.echo(f'관리자 계정 {username}을(를) 준비했습니다.')


def record_admin_action(db, action, target_type, target_id):
    db.execute(
        """
        INSERT INTO audit_log
            (id, admin_id, action, target_type, target_id, created_at)
        VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        """,
        (
            str(uuid.uuid4()),
            session['user_id'],
            action,
            target_type,
            target_id,
        ),
    )


@app.before_request
def load_logged_in_user():
    user_id = session.get('user_id')
    if user_id is None:
        g.current_user = None
        return

    g.current_user = get_db().execute(
        'SELECT * FROM user WHERE id = ?',
        (user_id,),
    ).fetchone()
    if g.current_user is None or g.current_user['status'] != 'active':
        session.clear()
        g.current_user = None

# 기본 라우트
@app.route('/')
def index():
    search_query = request.args.get('q', '').strip()[:80]
    return render_template(
        'index.html',
        products=find_active_products(search_query),
        search_query=search_query,
    )

# 회원가입
@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        validation_error = validate_registration(username, password)
        if validation_error:
            flash(validation_error)
            return redirect(url_for('register'))

        db = get_db()
        cursor = db.cursor()
        # 중복 사용자 체크
        cursor.execute("SELECT * FROM user WHERE username = ?", (username,))
        if cursor.fetchone() is not None:
            flash('이미 존재하는 사용자명입니다.')
            return redirect(url_for('register'))
        user_id = str(uuid.uuid4())
        cursor.execute("INSERT INTO user (id, username, password) VALUES (?, ?, ?)",
                       (user_id, username, generate_password_hash(password, method='scrypt')))
        db.commit()
        flash('회원가입이 완료되었습니다. 로그인 해주세요.')
        return redirect(url_for('login'))
    return render_template('register.html')

# 로그인
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        attempt_key = (request.remote_addr or 'unknown', username.lower())
        now = time.monotonic()
        recent_attempts = [
            timestamp
            for timestamp in LOGIN_ATTEMPTS.get(attempt_key, [])
            if now - timestamp < 300
        ]
        if len(recent_attempts) >= 5:
            LOGIN_ATTEMPTS[attempt_key] = recent_attempts
            flash('로그인 시도가 너무 많습니다. 잠시 후 다시 시도하세요.')
            return redirect(url_for('login'))

        db = get_db()
        cursor = db.cursor()
        cursor.execute("SELECT * FROM user WHERE username = ?", (username,))
        user = cursor.fetchone()
        if user and check_password_hash(user['password'], password):
            if user['status'] != 'active':
                flash('현재 이용할 수 없는 계정입니다.')
                return redirect(url_for('login'))
            LOGIN_ATTEMPTS.pop(attempt_key, None)
            session.clear()
            session.permanent = True
            session['user_id'] = user['id']
            flash('로그인 성공!')
            return redirect(url_for('dashboard'))
        else:
            recent_attempts.append(now)
            LOGIN_ATTEMPTS[attempt_key] = recent_attempts
            flash('아이디 또는 비밀번호가 올바르지 않습니다.')
            return redirect(url_for('login'))
    return render_template('login.html')

# 로그아웃
@app.route('/logout', methods=['POST'])
def logout():
    session.clear()
    flash('로그아웃되었습니다.')
    return redirect(url_for('index'))

# 대시보드: 사용자 정보와 전체 상품 리스트 표시
@app.route('/dashboard')
def dashboard():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    db = get_db()
    cursor = db.cursor()
    # 현재 사용자 조회
    cursor.execute("SELECT * FROM user WHERE id = ?", (session['user_id'],))
    current_user = cursor.fetchone()
    search_query = request.args.get('q', '').strip()[:80]
    recent_messages = cursor.execute(
        """
        SELECT message.content, message.created_at, user.username
        FROM message
        JOIN user ON user.id = message.sender_id
        WHERE message.recipient_id IS NULL
        ORDER BY message.rowid DESC
        LIMIT 50
        """
    ).fetchall()
    return render_template(
        'dashboard.html',
        products=find_active_products(search_query),
        user=current_user,
        search_query=search_query,
        recent_messages=reversed(recent_messages),
    )

# 프로필 페이지: bio 업데이트 가능
@app.route('/profile', methods=['GET', 'POST'])
def profile():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    db = get_db()
    cursor = db.cursor()
    if request.method == 'POST':
        bio = request.form.get('bio', '').strip()
        if len(bio) > 500:
            flash('소개글은 500자 이하여야 합니다.')
            return redirect(url_for('profile'))
        cursor.execute("UPDATE user SET bio = ? WHERE id = ?", (bio, session['user_id']))
        db.commit()
        flash('프로필이 업데이트되었습니다.')
        return redirect(url_for('profile'))
    cursor.execute("SELECT * FROM user WHERE id = ?", (session['user_id'],))
    current_user = cursor.fetchone()
    return render_template('profile.html', user=current_user)


@app.route('/profile/password', methods=['POST'])
def change_password():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    current_password = request.form.get('current_password', '')
    new_password = request.form.get('new_password', '')
    validation_error = validate_password(new_password)
    if validation_error:
        flash(validation_error)
        return redirect(url_for('profile'))

    user = get_db().execute(
        'SELECT * FROM user WHERE id = ?',
        (session['user_id'],),
    ).fetchone()
    if user is None or not check_password_hash(user['password'], current_password):
        flash('현재 비밀번호가 올바르지 않습니다.')
        return redirect(url_for('profile'))

    if check_password_hash(user['password'], new_password):
        flash('새 비밀번호는 현재 비밀번호와 달라야 합니다.')
        return redirect(url_for('profile'))

    db = get_db()
    db.execute(
        'UPDATE user SET password = ? WHERE id = ?',
        (generate_password_hash(new_password, method='scrypt'), user['id']),
    )
    db.commit()
    session.clear()
    flash('비밀번호를 변경했습니다. 새 비밀번호로 다시 로그인하세요.')
    return redirect(url_for('login'))


@app.route('/users')
def users():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    search_query = request.args.get('q', '').strip()[:20]
    if search_query:
        pattern = f'%{escape_like(search_query)}%'
        all_users = get_db().execute(
            """
            SELECT id, username, bio FROM user
            WHERE status = 'active' AND username LIKE ? ESCAPE '\\'
            ORDER BY username LIMIT 50
            """,
            (pattern,),
        ).fetchall()
    else:
        all_users = get_db().execute(
            """
            SELECT id, username, bio FROM user
            WHERE status = 'active'
            ORDER BY username LIMIT 50
            """
        ).fetchall()
    return render_template(
        'users.html',
        users=all_users,
        search_query=search_query,
    )


@app.route('/user/<user_id>')
def view_user(user_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))

    user = get_db().execute(
        """
        SELECT id, username, bio FROM user
        WHERE id = ? AND status = 'active'
        """,
        (user_id,),
    ).fetchone()
    if user is None:
        abort(404)
    return render_template('view_user.html', user=user)


@app.route('/messages/<other_user_id>', methods=['GET', 'POST'])
def direct_messages(other_user_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    if other_user_id == session['user_id']:
        abort(400)

    db = get_db()
    other_user = db.execute(
        """
        SELECT id, username FROM user
        WHERE id = ? AND status = 'active'
        """,
        (other_user_id,),
    ).fetchone()
    if other_user is None:
        abort(404)

    if request.method == 'POST':
        content = request.form.get('content', '').strip()
        if not 1 <= len(content) <= 500:
            flash('메시지는 1~500자여야 합니다.')
            return redirect(url_for('direct_messages', other_user_id=other_user_id))

        db.execute(
            """
            INSERT INTO message
                (id, sender_id, recipient_id, content, created_at)
            VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
            """,
            (str(uuid.uuid4()), session['user_id'], other_user_id, content),
        )
        db.commit()
        return redirect(url_for('direct_messages', other_user_id=other_user_id))

    messages = db.execute(
        """
        SELECT message.*, user.username AS sender_username
        FROM message
        JOIN user ON user.id = message.sender_id
        WHERE (sender_id = ? AND recipient_id = ?)
           OR (sender_id = ? AND recipient_id = ?)
        ORDER BY message.rowid ASC
        LIMIT 100
        """,
        (
            session['user_id'],
            other_user_id,
            other_user_id,
            session['user_id'],
        ),
    ).fetchall()
    return render_template(
        'direct_messages.html',
        other_user=other_user,
        messages=messages,
    )


@app.route('/wallet', methods=['GET', 'POST'])
def wallet():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    db = get_db()
    if request.method == 'POST':
        request_token = request.form.get('request_token', '')
        expected_token = session.pop('transfer_token', None)
        if not expected_token or not secrets.compare_digest(request_token, expected_token):
            flash('중복되거나 만료된 송금 요청입니다.')
            return redirect(url_for('wallet'))

        recipient_id = request.form.get('recipient_id', '')
        amount_text = request.form.get('amount', '').strip()
        if recipient_id == session['user_id']:
            flash('자기 자신에게는 송금할 수 없습니다.')
            return redirect(url_for('wallet'))
        if not amount_text.isdigit():
            flash('송금액은 1 이상의 정수여야 합니다.')
            return redirect(url_for('wallet'))

        amount = int(amount_text)
        if not 1 <= amount <= 1_000_000:
            flash('한 번에 1포인트 이상 100만 포인트 이하만 송금할 수 있습니다.')
            return redirect(url_for('wallet'))

        try:
            db.execute('BEGIN IMMEDIATE')
            recipient = db.execute(
                """
                SELECT id FROM user
                WHERE id = ? AND status = 'active'
                """,
                (recipient_id,),
            ).fetchone()
            if recipient is None:
                db.rollback()
                flash('송금할 사용자를 찾을 수 없습니다.')
                return redirect(url_for('wallet'))

            debit = db.execute(
                """
                UPDATE user
                SET balance = balance - ?
                WHERE id = ? AND status = 'active' AND balance >= ?
                """,
                (amount, session['user_id'], amount),
            )
            if debit.rowcount != 1:
                db.rollback()
                flash('잔액이 부족합니다.')
                return redirect(url_for('wallet'))

            db.execute(
                'UPDATE user SET balance = balance + ? WHERE id = ?',
                (amount, recipient_id),
            )
            db.execute(
                """
                INSERT INTO transfer
                    (id, sender_id, recipient_id, amount, request_token, created_at)
                VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                """,
                (
                    str(uuid.uuid4()),
                    session['user_id'],
                    recipient_id,
                    amount,
                    request_token,
                ),
            )
            db.commit()
        except sqlite3.IntegrityError:
            db.rollback()
            flash('이미 처리된 송금 요청입니다.')
            return redirect(url_for('wallet'))

        flash('포인트를 송금했습니다.')
        return redirect(url_for('wallet'))

    transfer_token = secrets.token_urlsafe(32)
    session['transfer_token'] = transfer_token
    current_user = db.execute(
        'SELECT id, username, balance FROM user WHERE id = ?',
        (session['user_id'],),
    ).fetchone()
    recipients = db.execute(
        """
        SELECT id, username FROM user
        WHERE status = 'active' AND id != ?
        ORDER BY username
        LIMIT 100
        """,
        (session['user_id'],),
    ).fetchall()
    transfers = db.execute(
        """
        SELECT transfer.*, sender.username AS sender_name,
               recipient.username AS recipient_name
        FROM transfer
        JOIN user AS sender ON sender.id = transfer.sender_id
        JOIN user AS recipient ON recipient.id = transfer.recipient_id
        WHERE transfer.sender_id = ? OR transfer.recipient_id = ?
        ORDER BY transfer.rowid DESC
        LIMIT 100
        """,
        (session['user_id'], session['user_id']),
    ).fetchall()
    return render_template(
        'wallet.html',
        user=current_user,
        recipients=recipients,
        transfers=transfers,
        transfer_token=transfer_token,
        selected_recipient=request.args.get('recipient_id', ''),
    )


@app.route('/admin')
@admin_required
def admin_dashboard():
    db = get_db()
    all_users = db.execute(
        """
        SELECT id, username, role, status, balance
        FROM user ORDER BY username
        """
    ).fetchall()
    all_products = db.execute(
        """
        SELECT product.id, product.title, product.status,
               user.username AS seller_name
        FROM product
        JOIN user ON user.id = product.seller_id
        ORDER BY product.rowid DESC
        """
    ).fetchall()
    all_reports = db.execute(
        """
        SELECT report.*, user.username AS reporter_name
        FROM report
        JOIN user ON user.id = report.reporter_id
        ORDER BY report.rowid DESC
        """
    ).fetchall()
    recent_transfers = db.execute(
        """
        SELECT transfer.*, sender.username AS sender_name,
               recipient.username AS recipient_name
        FROM transfer
        JOIN user AS sender ON sender.id = transfer.sender_id
        JOIN user AS recipient ON recipient.id = transfer.recipient_id
        ORDER BY transfer.rowid DESC LIMIT 100
        """
    ).fetchall()
    recent_audit_logs = db.execute(
        """
        SELECT audit_log.*, user.username AS admin_name
        FROM audit_log
        JOIN user ON user.id = audit_log.admin_id
        ORDER BY audit_log.rowid DESC LIMIT 100
        """
    ).fetchall()
    message_count = db.execute(
        'SELECT COUNT(*) AS count FROM message'
    ).fetchone()['count']
    return render_template(
        'admin.html',
        users=all_users,
        products=all_products,
        reports=all_reports,
        transfers=recent_transfers,
        audit_logs=recent_audit_logs,
        message_count=message_count,
    )


@app.route('/admin/user/<user_id>/status', methods=['POST'])
@admin_required
def admin_user_status(user_id):
    new_status = request.form.get('status', '')
    if new_status not in {'active', 'suspended'}:
        abort(400)
    if user_id == session['user_id'] and new_status == 'suspended':
        flash('현재 관리자 계정은 휴면 처리할 수 없습니다.')
        return redirect(url_for('admin_dashboard'))

    db = get_db()
    result = db.execute(
        'UPDATE user SET status = ? WHERE id = ?',
        (new_status, user_id),
    )
    if result.rowcount != 1:
        db.rollback()
        abort(404)
    record_admin_action(db, f'set_status:{new_status}', 'user', user_id)
    db.commit()
    flash('사용자 상태를 변경했습니다.')
    return redirect(url_for('admin_dashboard'))


@app.route('/admin/product/<product_id>/status', methods=['POST'])
@admin_required
def admin_product_status(product_id):
    new_status = request.form.get('status', '')
    if new_status not in {'active', 'blocked'}:
        abort(400)

    db = get_db()
    result = db.execute(
        'UPDATE product SET status = ? WHERE id = ?',
        (new_status, product_id),
    )
    if result.rowcount != 1:
        db.rollback()
        abort(404)
    record_admin_action(db, f'set_status:{new_status}', 'product', product_id)
    db.commit()
    flash('상품 상태를 변경했습니다.')
    return redirect(url_for('admin_dashboard'))


@app.route('/admin/report/<report_id>/status', methods=['POST'])
@admin_required
def admin_report_status(report_id):
    new_status = request.form.get('status', '')
    if new_status not in {'pending', 'resolved', 'dismissed'}:
        abort(400)

    db = get_db()
    result = db.execute(
        'UPDATE report SET status = ? WHERE id = ?',
        (new_status, report_id),
    )
    if result.rowcount != 1:
        db.rollback()
        abort(404)
    record_admin_action(db, f'set_status:{new_status}', 'report', report_id)
    db.commit()
    flash('신고 처리 상태를 변경했습니다.')
    return redirect(url_for('admin_dashboard'))


@app.after_request
def add_security_headers(response):
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
    response.headers['Content-Security-Policy'] = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline' https://cdnjs.cloudflare.com; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; "
        "connect-src 'self' ws: wss:;"
    )
    return response


@app.errorhandler(403)
def forbidden(error):
    return render_template(
        'error.html',
        title='접근 권한 없음',
        message='이 작업을 수행할 권한이 없습니다.',
    ), 403


@app.errorhandler(404)
def not_found(error):
    return render_template(
        'error.html',
        title='페이지를 찾을 수 없음',
        message='요청한 페이지나 데이터를 찾을 수 없습니다.',
    ), 404


@app.errorhandler(413)
def request_too_large(error):
    return render_template(
        'error.html',
        title='요청 용량 초과',
        message='업로드 파일은 5MB 이하여야 합니다.',
    ), 413


@app.errorhandler(500)
def internal_error(error):
    return render_template(
        'error.html',
        title='서버 오류',
        message='요청을 처리하지 못했습니다.',
    ), 500

# 상품 등록
@app.route('/product/new', methods=['GET', 'POST'])
def new_product():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        description = request.form.get('description', '').strip()
        price, validation_error = validate_product(
            title,
            description,
            request.form.get('price', '').strip(),
        )
        if validation_error:
            flash(validation_error)
            return redirect(url_for('new_product'))

        image_filename = save_product_image(request.files.get('image'))
        if request.files.get('image') and request.files['image'].filename and not image_filename:
            flash('이미지는 JPG, PNG 또는 WEBP 형식이어야 합니다.')
            return redirect(url_for('new_product'))

        db = get_db()
        cursor = db.cursor()
        product_id = str(uuid.uuid4())
        cursor.execute(
            """
            INSERT INTO product
                (id, title, description, price, seller_id, image_filename)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (product_id, title, description, price, session['user_id'], image_filename)
        )
        db.commit()
        flash('상품이 등록되었습니다.')
        return redirect(url_for('dashboard'))
    return render_template('new_product.html')


@app.route('/product/<product_id>/edit', methods=['GET', 'POST'])
def edit_product(product_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))

    product = get_product_or_404(product_id)
    require_product_owner(product)

    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        description = request.form.get('description', '').strip()
        price, validation_error = validate_product(
            title,
            description,
            request.form.get('price', '').strip(),
        )
        if validation_error:
            flash(validation_error)
            return redirect(url_for('edit_product', product_id=product_id))

        image_filename = product['image_filename']
        uploaded_image = request.files.get('image')
        if uploaded_image and uploaded_image.filename:
            image_filename = save_product_image(uploaded_image)
            if not image_filename:
                flash('이미지는 JPG, PNG 또는 WEBP 형식이어야 합니다.')
                return redirect(url_for('edit_product', product_id=product_id))

        db = get_db()
        db.execute(
            """
            UPDATE product
            SET title = ?, description = ?, price = ?, image_filename = ?
            WHERE id = ?
            """,
            (title, description, price, image_filename, product_id),
        )
        db.commit()
        flash('상품을 수정했습니다.')
        return redirect(url_for('view_product', product_id=product_id))

    return render_template('edit_product.html', product=product)


@app.route('/product/<product_id>/delete', methods=['POST'])
def delete_product(product_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))

    product = get_product_or_404(product_id)
    require_product_owner(product)

    db = get_db()
    db.execute('DELETE FROM product WHERE id = ?', (product_id,))
    db.commit()
    flash('상품을 삭제했습니다.')
    return redirect(url_for('dashboard'))

# 상품 상세보기
@app.route('/product/<product_id>')
def view_product(product_id):
    product = get_product_or_404(product_id)
    current_user = g.get('current_user')
    is_owner = session.get('user_id') == product['seller_id']
    is_admin = current_user is not None and current_user['role'] == 'admin'
    if product['status'] != 'active' and not is_owner and not is_admin:
        abort(404)
    cursor = get_db().cursor()
    # 판매자 정보 조회
    cursor.execute("SELECT * FROM user WHERE id = ?", (product['seller_id'],))
    seller = cursor.fetchone()
    return render_template('view_product.html', product=product, seller=seller)


@app.route('/uploads/<path:filename>')
def uploaded_file(filename):
    if not re.fullmatch(r'[0-9a-f]{32}\.(?:jpg|png|webp)', filename):
        abort(404)
    return send_from_directory(UPLOAD_FOLDER, filename)

# 신고하기
@app.route('/report', methods=['GET', 'POST'])
def report():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    if request.method == 'POST':
        target_type = request.form.get('target_type', '')
        target_id = request.form.get('target_id', '').strip()
        reason = request.form.get('reason', '').strip()
        if target_type not in {'user', 'product'}:
            flash('올바른 신고 대상 유형을 선택하세요.')
            return redirect(url_for('report'))
        if not 10 <= len(reason) <= 500:
            flash('신고 사유는 10~500자여야 합니다.')
            return redirect(url_for('report', target_type=target_type, target_id=target_id))

        db = get_db()
        cursor = db.cursor()
        if target_type == 'user':
            target = cursor.execute(
                'SELECT id, role FROM user WHERE id = ? AND status = ?',
                (target_id, 'active'),
            ).fetchone()
            if target_id == session['user_id']:
                flash('자기 자신은 신고할 수 없습니다.')
                return redirect(url_for('report'))
        else:
            target = cursor.execute(
                'SELECT id, seller_id FROM product WHERE id = ? AND status = ?',
                (target_id, 'active'),
            ).fetchone()
            if target is not None and target['seller_id'] == session['user_id']:
                flash('자신의 상품은 신고할 수 없습니다.')
                return redirect(url_for('report'))

        if target is None:
            flash('신고 대상을 찾을 수 없습니다.')
            return redirect(url_for('report'))

        duplicate = cursor.execute(
            """
            SELECT id FROM report
            WHERE reporter_id = ? AND target_type = ? AND target_id = ?
            """,
            (session['user_id'], target_type, target_id),
        ).fetchone()
        if duplicate is not None:
            flash('이미 신고한 대상입니다.')
            return redirect(url_for('dashboard'))

        report_id = str(uuid.uuid4())
        cursor.execute(
            """
            INSERT INTO report
                (id, reporter_id, target_type, target_id, reason, status, created_at)
            VALUES (?, ?, ?, ?, ?, 'pending', CURRENT_TIMESTAMP)
            """,
            (report_id, session['user_id'], target_type, target_id, reason)
        )
        report_count = cursor.execute(
            """
            SELECT COUNT(DISTINCT reporter_id) AS count
            FROM report
            WHERE target_type = ? AND target_id = ?
            """,
            (target_type, target_id),
        ).fetchone()['count']
        if report_count >= 3:
            if target_type == 'product':
                cursor.execute(
                    "UPDATE product SET status = 'blocked' WHERE id = ?",
                    (target_id,),
                )
            elif target['role'] != 'admin':
                cursor.execute(
                    "UPDATE user SET status = 'suspended' WHERE id = ?",
                    (target_id,),
                )
        db.commit()
        flash('신고가 접수되었습니다.')
        return redirect(url_for('dashboard'))
    return render_template(
        'report.html',
        selected_type=request.args.get('target_type', ''),
        selected_id=request.args.get('target_id', '')[:36],
    )

@socketio.on('connect')
def handle_socket_connect(auth=None):
    user_id = session.get('user_id')
    if user_id is None:
        return False
    user = get_db().execute(
        'SELECT status FROM user WHERE id = ?',
        (user_id,),
    ).fetchone()
    if user is None or user['status'] != 'active':
        return False


@socketio.on('send_message')
def handle_send_message_event(data):
    user_id = session.get('user_id')
    user = get_db().execute(
        'SELECT username, status FROM user WHERE id = ?',
        (user_id,),
    ).fetchone() if user_id else None
    if user is None or user['status'] != 'active':
        send({'error': '로그인이 필요합니다.'})
        return

    message = data.get('message', '').strip() if isinstance(data, dict) else ''
    if not 1 <= len(message) <= 500:
        send({'error': '메시지는 1~500자여야 합니다.'})
        return

    now = time.monotonic()
    recent_events = [
        timestamp
        for timestamp in CHAT_RATE_LIMIT.get(user_id, [])
        if now - timestamp < 10
    ]
    if len(recent_events) >= 5:
        CHAT_RATE_LIMIT[user_id] = recent_events
        send({'error': '메시지를 너무 빠르게 보내고 있습니다.'})
        return
    recent_events.append(now)
    CHAT_RATE_LIMIT[user_id] = recent_events

    message_id = str(uuid.uuid4())
    db = get_db()
    db.execute(
        """
        INSERT INTO message
            (id, sender_id, recipient_id, content, created_at)
        VALUES (?, ?, NULL, ?, CURRENT_TIMESTAMP)
        """,
        (message_id, user_id, message),
    )
    db.commit()
    send(
        {
            'message_id': message_id,
            'username': user['username'],
            'message': message,
        },
        broadcast=True,
    )

if __name__ == '__main__':
    init_db()  # 앱 컨텍스트 내에서 테이블 생성
    debug_mode = os.environ.get('FLASK_DEBUG', 'false').lower() == 'true'
    socketio.run(app, debug=debug_mode)
