from flask import Flask, request, jsonify, redirect, url_for, flash, send_from_directory, session, send_file, abort, make_response
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.engine import URL
from flask_login import (
    LoginManager, UserMixin, login_user, login_required, logout_user, current_user
)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.exceptions import HTTPException
from urllib.parse import urlsplit
from io import BytesIO
import re
import json
from PIL import Image, ImageOps, UnidentifiedImageError
from datetime import datetime
import os
import random
import string
import secrets
import hashlib
import hmac
import time
import openai

app = Flask(__name__, static_folder='static', static_url_path='/static')
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', secrets.token_urlsafe(32))
database_url = os.environ.get("DATABASE_URL")
if database_url:
    # Supabase uses PostgreSQL; keep the explicit driver, TLS and pooler provided in the URI.
    if database_url.startswith("postgres://"):
        database_url = "postgresql+psycopg://" + database_url[len("postgres://"):]
    elif database_url.startswith("postgresql://"):
        database_url = "postgresql+psycopg://" + database_url[len("postgresql://"):]
else:
    # Retain the legacy connection for recovery/local development, not as a silent fallback on errors.
    database_url = URL.create(
        drivername="mysql+pymysql",
        username=os.environ["MYSQL_USER"],
        password=os.environ["MYSQL_PASSWORD"],
        host=os.environ["MYSQL_HOST"],
        port=int(os.environ.get("MYSQL_PORT", "3306")),
        database=os.environ["MYSQL_DATABASE"],
    )
app.config["SQLALCHEMY_DATABASE_URI"] = database_url
if isinstance(database_url, str) and database_url.startswith("postgresql+"):
    from sqlalchemy.pool import NullPool
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
        "poolclass": NullPool,
        "connect_args": {"connect_timeout": 10, "prepare_threshold": None},
        "execution_options": {"schema_translate_map": {None: "starbucks"}},
    }
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['REMEMBER_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['SESSION_COOKIE_SECURE'] = bool(os.environ.get('VERCEL'))
app.config['REMEMBER_COOKIE_SECURE'] = bool(os.environ.get('VERCEL'))
app.config['REMEMBER_COOKIE_SAMESITE'] = 'Lax'
app.config['MAX_CONTENT_LENGTH'] = 4 * 1024 * 1024

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = '/login'  # type: ignore

@login_manager.unauthorized_handler
def unauthorized():
    if request.path.startswith('/api/'):
        return jsonify(success=False, error='ابتدا وارد حساب کاربری شوید.'), 401
    return redirect('/login')

@app.before_request
def validate_api_request():
    if not request.path.startswith('/api/') or request.method not in ('POST', 'PUT', 'PATCH', 'DELETE'):
        return None
    origin = request.headers.get('Origin')
    if request.headers.get('Sec-Fetch-Site') == 'cross-site' or (origin and urlsplit(origin).netloc.lower() != request.host.lower()):
        return jsonify(success=False, error='درخواست نامعتبر است.'), 403
    if request.is_json and request.get_data(cache=True) and not isinstance(request.get_json(silent=True), dict):
        return jsonify(success=False, error='داده‌های درخواست نامعتبر است.'), 400

@app.errorhandler(HTTPException)
def handle_http_error(error):
    if request.path.startswith('/api/'):
        messages = {400:'درخواست نامعتبر است.', 404:'مورد موردنظر پیدا نشد.', 405:'روش درخواست نامعتبر است.', 413:'حجم فایل بیش از حد مجاز است.'}
        return jsonify(success=False, error=messages.get(error.code, 'خطایی رخ داد.')), error.code
    return error

@app.errorhandler(SQLAlchemyError)
def handle_database_error(error):
    db.session.rollback()
    app.logger.error('Database operation failed: %s', type(error).__name__)
    return jsonify(success=False,error='خطای موقت پایگاه داده. دوباره تلاش کنید.'), 503

def json_body():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}

def field_text(data, key, default='', strip=True):
    value = data.get(key, default)
    return (value.strip() if strip else value) if isinstance(value, str) else ''

def valid_email(value):
    return len(value) <= 120 and bool(re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', value))

def final_product_price(product):
    return max(0, product.price - (product.price * max(0, min(100, product.discount or 0)) // 100))



# ======================== Agent هوش مصنوعی (GapGPT) ========================

import openai
import os

@app.route('/api/chat', methods=['POST'])
@login_required
def api_chat():
    data = json_body()
    user_message = field_text(data, 'message', '')
    
    if len(user_message)>4000:
        return jsonify(success=False,error='پیام بیش از حد طولانی است.'),400
    if not user_message:
        return jsonify(success=False, error='پیام را وارد کنید.'), 400
    
    try:
        api_key = os.environ.get("GAPGPT_API_KEY")
        if not api_key:
            return jsonify(success=False, error="سرویس هوش مصنوعی هنوز تنظیم نشده است."), 503
        client = openai.OpenAI(
            base_url="https://gapgpt.app/api/v1",  # آدرس API GapGPT
            api_key=api_key, timeout=12, max_retries=0
        )
        
        # اطلاعات محصولات
        products = Product.query.limit(20).all()
        product_list = "\n".join([f"- {p.name}: {p.price:,} تومان" for p in products])
        
        system_prompt = f"""تو یک دستیار هوش مصنوعی برای فروشگاه استارباکس هستی.

محصولات موجود:
{product_list}

قوانین:
1. فقط به سوالات درباره محصولات، قیمت‌ها، سفارش و پشتیبانی پاسخ بده.
2. اگر سوال خارج از این موضوع بود، بگو: "من فقط در مورد محصولات و سفارشات فروشگاه می‌توانم کمک کنم."
3. پاسخ‌ها را به فارسی و با ادب بده.
4. پاسخ‌ها را مختصر و مفید بده (حداکثر ۳ پاراگراف)."""

        response = client.chat.completions.create(
            model="gpt-4o",  # یا هر مدلی که GapGPT پشتیبانی میکنه
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message}
            ],
            max_tokens=500,
            temperature=0.7
        )
        
        reply = response.choices[0].message.content
        return jsonify(success=True, reply=reply)
        
    except Exception as e:
        app.logger.error('Chat service failed: %s',type(e).__name__)
        return jsonify(success=False,error='پشتیبانی هوشمند موقتاً در دسترس نیست.'),503


class User(UserMixin, db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    is_admin = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Ticket(db.Model):
    __tablename__ = 'tickets'
    id = db.Column(db.Integer, primary_key=True)
    ticket_id = db.Column(db.String(20), unique=True, nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'))
    subject = db.Column(db.String(200), nullable=False)
    message = db.Column(db.Text, nullable=False)
    priority = db.Column(db.String(20), default='normal')
    status = db.Column(db.String(20), default='open')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    replies = db.relationship('TicketReply', backref='ticket', lazy=True,
                              cascade='all, delete-orphan', order_by='TicketReply.created_at')

class TicketReply(db.Model):
    __tablename__ = 'ticket_replies'
    id = db.Column(db.Integer, primary_key=True)
    ticket_id = db.Column(db.Integer, db.ForeignKey('tickets.id', ondelete='CASCADE'))
    author = db.Column(db.String(20))
    text = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Product(db.Model):
    __tablename__ = 'products'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    category = db.Column(db.String(50), nullable=False)
    price = db.Column(db.Integer, nullable=False)
    description = db.Column(db.Text, default='')
    short_description = db.Column(db.String(200), default='')
    specs = db.Column(db.Text, default='')
    image = db.Column(db.String(200), default='')
    is_special = db.Column(db.Boolean, default=False)
    discount = db.Column(db.Integer, default=0)

class ProductImage(db.Model):
    __tablename__ = 'product_images'
    name = db.Column(db.String(200), primary_key=True)
    content = db.Column(db.LargeBinary, nullable=False)

class Order(db.Model):
    __tablename__ = 'orders'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'))
    product_name = db.Column(db.String(100), nullable=False)
    price = db.Column(db.String(50), nullable=False)
    status = db.Column(db.String(50), default='در حال پردازش')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Review(db.Model):
    __tablename__ = 'reviews'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'))
    product_id = db.Column(db.Integer, nullable=False)
    content = db.Column(db.Text, nullable=False)
    rating = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class ContactMessage(db.Model):
    __tablename__ = 'contact_messages'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), nullable=False)
    subject = db.Column(db.String(200))
    message = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

@login_manager.user_loader
def load_user(user_id):
    try: return db.session.get(User,int(user_id))
    except (ValueError,TypeError): return None

@app.route('/css/<path:filename>')
def serve_css(filename):
    return send_from_directory(os.path.join(app.static_folder, 'css'), filename) # type: ignore

@app.route('/js/<path:filename>')
def serve_js(filename):
    return send_from_directory(os.path.join(app.static_folder, 'JS'), filename) # type: ignore

@app.route('/images/<path:filename>')
@app.route('/static/images/<path:filename>')
def serve_images(filename):
    if re.fullmatch(r'upload_[0-9a-f]{32}\.webp', filename):
        media = db.session.get(ProductImage, filename)
        if media is None:
            abort(404)
        return send_file(BytesIO(media.content), mimetype='image/webp', download_name=filename, max_age=31536000)
    optimized = {'item3.png':'item3.webp','item4.png':'item4.webp','item7.png':'item7.webp','item8.png':'item8.webp'}
    return send_from_directory(os.path.join(app.static_folder, 'images'), optimized.get(filename,filename))  # type: ignore

@app.route('/fonts/<path:filename>')
def serve_fonts(filename):
    return send_from_directory(os.path.join(app.static_folder, 'fonts'), filename) # type: ignore

HTML_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'templates')

@app.route('/')
def index():
    return redirect('/home', code=302)

@app.route('/home')
def home():
    return send_from_directory(HTML_DIR, 'home.html')

@app.route('/about')
def about():
    return send_from_directory(HTML_DIR, 'about.html')

@app.route('/contact')
def contact_page():
    return send_from_directory(HTML_DIR, 'contact.html')

@app.route('/account')
@login_required
def account_page():
    return send_from_directory(HTML_DIR, 'account.html')

@app.route('/admin')
def admin_page():
    return send_from_directory(HTML_DIR, 'admin.html')

@app.route('/customer')
@login_required
def customer_page():
    return send_from_directory(HTML_DIR, 'customer.html')

@app.route('/product/<int:product_id>')
def product_detail(product_id):
    if db.session.get(Product, product_id) is None:
        return send_from_directory(HTML_DIR, 'not-found.html'), 404
    return send_from_directory(HTML_DIR, 'product.html')

@app.route('/products')
def products_page():
    return send_from_directory(HTML_DIR, 'products.html')

@app.route('/coffee')
def coffee_page():
    return send_from_directory(HTML_DIR, 'coffee.html')

@app.route('/cake')
def cake_page():
    return send_from_directory(HTML_DIR, 'cake.html')

@app.route('/signup')
def signup_page():
    return send_from_directory(HTML_DIR, 'signup.html')

@app.route('/login')
def login_page():
    if current_user.is_authenticated:
        return redirect('/account')
    return send_from_directory(HTML_DIR, 'login.html')


@app.route('/api/signup', methods=['POST'])
def api_signup():
    data = json_body()
    name = field_text(data, 'name', '')
    email = field_text(data, 'email', '').lower()
    password = field_text(data, 'password', strip=False)
    confirm = field_text(data, 'confirm_password', strip=False)
    if not name or not email or not password:
        return jsonify(success=False, error='لطفاً تمام فیلدها را پر کنید.'), 400
    if len(name) > 100 or not valid_email(email):
        return jsonify(success=False, error='نام یا ایمیل نامعتبر است.'), 400
    if len(password) > 256:
        return jsonify(success=False, error='رمز عبور بیش از حد طولانی است.'), 400
    if password != confirm:
        return jsonify(success=False, error='رمز عبور و تکرار آن مطابقت ندارند.'), 400
    if len(password) < 8:
        return jsonify(success=False, error='رمز عبور باید حداقل ۸ کاراکتر باشد.'), 400
    if User.query.filter(db.func.lower(User.email)==email).first():
        return jsonify(success=False, error='این ایمیل قبلاً ثبت شده است.'), 400
    user = User(name=name, email=email, password_hash=generate_password_hash(password))# type: ignore
    db.session.add(user)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify(success=False, error='این ایمیل قبلاً ثبت شده است.'), 409
    return jsonify(success=True, message='ثبت‌نام با موفقیت انجام شد.')

@app.route('/api/login', methods=['POST'])
def api_login():
    data = json_body()
    email = field_text(data, 'email', '').lower()
    password = field_text(data, 'password', strip=False)
    remember = data.get('remember') is True
    if not valid_email(email) or not password or len(password) > 256:
        return jsonify(success=False, error='ایمیل یا رمز عبور اشتباه است.'), 401
    user = User.query.filter(db.func.lower(User.email)==email).first()
    if user and check_password_hash(user.password_hash, password):
        login_user(user, remember=remember)
        return jsonify(success=True, user={'id': user.id, 'name': user.name, 'email': user.email, 'is_admin': user.is_admin})
    return jsonify(success=False, error='ایمیل یا رمز عبور اشتباه است.'), 401

@app.route('/api/logout', methods=['POST'])
@login_required
def api_logout():
    logout_user()
    session.clear()
    resp = jsonify(success=True)
    resp.delete_cookie('session')
    resp.delete_cookie('remember_token')
    return resp

@app.route('/api/session')
def api_session():
    if not current_user.is_authenticated:
        return jsonify(authenticated=False)
    return jsonify(authenticated=True,id=current_user.id,name=current_user.name)

@app.route('/api/user')
@login_required
def api_user():
    return jsonify({
        'id': current_user.id,
        'name': current_user.name,
        'email': current_user.email,
        'is_admin': current_user.is_admin
    })

@app.route('/api/change_password', methods=['POST'])
@login_required
def api_change_password():
    data = json_body()
    current_password = field_text(data, 'current_password', strip=False)
    new_password = field_text(data, 'new_password', strip=False)
    confirm_password = field_text(data, 'confirm_password', strip=False)
    if not current_password or not new_password:
        return jsonify(success=False, error='همه فیلدها را پر کنید.'), 400
    if new_password != confirm_password:
        return jsonify(success=False, error='رمز عبور جدید و تکرار آن مطابقت ندارند.'), 400
    if len(new_password) > 256 or len(current_password) > 256:
        return jsonify(success=False,error='رمز عبور نامعتبر است.'), 400
    if len(new_password) < 8:
        return jsonify(success=False, error='رمز عبور جدید باید حداقل ۸ کاراکتر باشد.'), 400
    if not check_password_hash(current_user.password_hash, current_password):
        return jsonify(success=False, error='رمز عبور فعلی اشتباه است.'), 400
    current_user.password_hash = generate_password_hash(new_password)
    db.session.commit()
    return jsonify(success=True, message='رمز عبور با موفقیت تغییر کرد.')
@app.route('/api/products')
def api_products():
    products = Product.query.order_by(Product.id).all()
    return jsonify([{
        'id': p.id,
        'name': p.name,
        'category': p.category,
        'price': p.price,
        'description': p.description,
        'short_description': p.short_description,
        'specs': p.specs,
        'image': p.image,
        'is_special': p.is_special,
        'discount': p.discount
    } for p in products])

@app.route('/api/product/<int:product_id>')
def api_product_detail(product_id):
    product = Product.query.get_or_404(product_id)
    reviews = Review.query.filter_by(product_id=product_id).order_by(Review.created_at.desc()).all()
    return jsonify({
        'id': product.id,
        'name': product.name,
        'category': product.category,
        'price': product.price,
        'description': product.description,
        'short_description': product.short_description,
        'specs': product.specs,
        'image': product.image,
        'is_special': product.is_special,
        'discount': product.discount,
        'reviews': [{
            'id': r.id,
            'user_id': r.user_id,
            'user_name': (db.session.get(User, r.user_id).name if r.user_id and db.session.get(User, r.user_id) else 'کاربر'),
            'content': r.content,
            'rating': r.rating,
            'date': r.created_at.strftime('%Y/%m/%d')
        } for r in reviews]
    })




# ======================== سفارشات ادمین ========================

@app.route('/api/admin/orders')
def api_admin_orders():
    if (error := admin_required()): return error
    orders = Order.query.order_by(Order.created_at.desc()).all()
    result = []
    for o in orders:
        user = User.query.get(o.user_id)
        result.append({
            'id': o.id,
            'product_name': o.product_name,
            'price': o.price,
            'status': o.status,
            'date': o.created_at.strftime('%Y/%m/%d %H:%M'),
            'user_name': user.name if user else 'حذف‌شده',
            'user_email': user.email if user else '-'
        })
    return jsonify(result)


@app.route('/api/admin/orders/<int:order_id>/status', methods=['POST'])
def api_admin_update_order_status(order_id):
    if (error := admin_required()): return error
    order = Order.query.get_or_404(order_id)
    data = json_body()
    new_status = field_text(data, 'status', '')
    allowed = ['در حال پردازش', 'در حال آماده‌سازی', 'ارسال شده', 'تحویل داده شده', 'لغو شده']
    if new_status not in allowed:
        return jsonify(success=False, error='وضعیت نامعتبر'), 400
    order.status = new_status
    db.session.commit()
    return jsonify(success=True, message='وضعیت سفارش به‌روزرسانی شد.')


@app.route('/api/admin/orders/<int:order_id>', methods=['DELETE'])
def api_admin_delete_order(order_id):
    if (error := admin_required()): return error
    order = Order.query.get_or_404(order_id)
    db.session.delete(order)
    db.session.commit()
    return jsonify(success=True, message='سفارش حذف شد.')


@app.route('/api/add_to_cart', methods=['POST'])
@login_required
def api_add_to_cart():
    data = json_body()
    try:
        product_id = int(data.get('product_id'))
    except (TypeError, ValueError):
        return jsonify(success=False, error='شناسهٔ محصول نامعتبر است.'), 400
    product = db.session.get(Product, product_id)
    if product is None:
        return jsonify(success=False, error='محصول پیدا نشد.'), 404
    order = Order(user_id=current_user.id, product_name=product.name, price=str(final_product_price(product))) # type: ignore
    db.session.add(order)
    db.session.commit()
    return jsonify(success=True, message=f'{product.name} به سبد خرید اضافه شد.')

@app.route('/api/orders')
@login_required
def api_orders():
    orders = Order.query.filter_by(user_id=current_user.id).order_by(Order.created_at.desc()).all()
    return jsonify([{
        'id': o.id,
        'product_name': o.product_name,
        'price': o.price,
        'status': o.status,
        'date': o.created_at.strftime('%Y/%m/%d')
    } for o in orders])

@app.route('/api/clear_cart', methods=['POST'])
@login_required
def api_clear_cart():
    Order.query.filter_by(user_id=current_user.id, status='در حال پردازش').delete()
    db.session.commit()
    return jsonify(success=True, message='سبد خرید خالی شد.')

@app.route('/api/add_review/<int:product_id>', methods=['POST'])
@login_required
def api_add_review(product_id):
    data = json_body()
    content = field_text(data, 'content', '')
    try:
        rating = int(data.get('rating', 5))
    except (TypeError, ValueError):
        return jsonify(success=False, error='امتیاز نامعتبر است.'), 400
    if len(content) > 4000:
        return jsonify(success=False,error='نظر بیش از حد طولانی است.'), 400
    if not content:
        return jsonify(success=False, error='لطفاً نظر خود را بنویسید.'), 400
    if not 1 <= rating <= 5:
        return jsonify(success=False, error='امتیاز باید بین ۱ تا ۵ باشد.'), 400
    if db.session.get(Product, product_id) is None:
        return jsonify(success=False, error='محصول پیدا نشد.'), 404
    review = Review(user_id=current_user.id, product_id=product_id, content=content, rating=rating) # type: ignore
    db.session.add(review)
    db.session.commit()
    return jsonify(success=True, message='نظر شما ثبت شد.')

@app.route('/api/delete_review/<int:review_id>', methods=['POST'])
@login_required
def api_delete_own_review(review_id):
    review = Review.query.get_or_404(review_id)
    if review.user_id != current_user.id:
        return jsonify(success=False, error='شما فقط می‌توانید نظرات خود را حذف کنید.'), 403
    db.session.delete(review)
    db.session.commit()
    return jsonify(success=True, message='نظر شما حذف شد.')

@app.route('/api/ticket', methods=['POST'])
@login_required
def api_create_ticket():
    data = json_body()
    subject = field_text(data, 'subject', '')
    message = field_text(data, 'message', '')
    priority = field_text(data, 'priority', 'normal')
    if priority not in ('low', 'normal', 'high') or len(subject) > 200 or len(message) > 10000:
        return jsonify(success=False,error='موضوع، اولویت یا متن تیکت نامعتبر است.'), 400
    if not subject or not message:
        return jsonify(success=False, error='موضوع و شرح تیکت الزامی است.'), 400
    ticket = Ticket(
        ticket_id='TKT-' + secrets.token_hex(8).upper(), # type: ignore
        user_id=current_user.id, # type: ignore
        subject=subject, # type: ignore 
        message=message, # type: ignore
        priority=priority # type: ignore
    )
    db.session.add(ticket)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify(success=False, error='لطفاً دوباره تلاش کنید.'), 409
    return jsonify(success=True, ticket_id=ticket.ticket_id, message='تیکت شما ثبت شد.')

@app.route('/api/tickets')
@login_required
def api_tickets():
    search = request.args.get('search', '').strip()
    if '@' in search:
        tickets = Ticket.query.filter_by(user_id=current_user.id).order_by(Ticket.created_at.desc()).all()
    elif search:
        ticket = Ticket.query.filter_by(ticket_id=search.upper()).first()
        tickets = [ticket] if ticket and ticket.user_id == current_user.id else []
    else:
        tickets = Ticket.query.filter_by(user_id=current_user.id).order_by(Ticket.created_at.desc()).all()
    return jsonify([{
        'id': t.id,
        'ticket_id': t.ticket_id,
        'subject': t.subject,
        'message': t.message,
        'priority': t.priority,
        'status': t.status,
        'date': t.created_at.strftime('%Y/%m/%d %H:%M'),
        'replies': [{
            'author': r.author,
            'text': r.text,
            'date': r.created_at.strftime('%Y/%m/%d %H:%M')
        } for r in t.replies]
    } for t in tickets])

@app.route('/api/ticket/reply/<ticket_id>', methods=['POST'])
@login_required
def api_add_reply(ticket_id):
    ticket = Ticket.query.filter_by(ticket_id=ticket_id).first_or_404()
    if ticket.user_id != current_user.id:
        return jsonify(success=False, error='دسترسی غیرمجاز.'), 403
    data = json_body()
    reply_text = field_text(data, 'reply_text', '')
    if len(reply_text) > 10000:
        return jsonify(success=False,error='پاسخ بیش از حد طولانی است.'), 400
    if reply_text:
        reply = TicketReply(ticket_id=ticket.id, author='customer', text=reply_text) # type: ignore
        db.session.add(reply)
        db.session.commit()
        return jsonify(success=True)
    return jsonify(success=False, error='پاسخ نمی‌تواند خالی باشد.'), 400

@app.route('/api/contact', methods=['POST'])
def api_contact():
    data = json_body()
    name = field_text(data, 'name', '')
    email = field_text(data, 'email', '').lower()
    subject = field_text(data, 'subject', '')
    message = field_text(data, 'message', '')
    if len(name)>100 or not valid_email(email) or len(subject)>200 or len(message)>10000:
        return jsonify(success=False,error='اطلاعات تماس نامعتبر یا بیش از حد طولانی است.'), 400
    if not name or not email or not message:
        return jsonify(success=False, error='فیلدهای ضروری را پر کنید.'), 400
    msg = ContactMessage(name=name, email=email, subject=subject or 'بدون موضوع', message=message) # type: ignore
    db.session.add(msg)
    db.session.commit()
    return jsonify(success=True, message='پیام شما با موفقیت ارسال شد.')

def process_image(file):
    if not file or not file.filename:
        return None
    raw = file.stream.read(3 * 1024 * 1024 + 1)
    if len(raw) > 3 * 1024 * 1024:
        raise ValueError('حجم تصویر باید کمتر از ۳ مگابایت باشد.')
    try:
        with Image.open(BytesIO(raw)) as im:
            if im.format not in ('PNG','JPEG','GIF','WEBP') or im.width * im.height > 24000000:
                raise ValueError('نوع یا ابعاد تصویر پشتیبانی نمی‌شود.')
            img = ImageOps.exif_transpose(im).convert('RGBA' if 'A' in im.getbands() else 'RGB')
            img.thumbnail((1200,1200))
            buf = BytesIO(); img.save(buf, format='WEBP', quality=82, method=5)
            if buf.tell() > 2 * 1024 * 1024:
                raise ValueError('حجم تصویر پردازش شده بیش از حد است.')
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise ValueError('فایل تصویر معتبر نیست.')
    name = 'upload_' + secrets.token_hex(16) + '.webp'
    return ProductImage(name=name,content=buf.getvalue())

def remove_uploaded_image(name):
    if name and re.fullmatch(r'upload_[0-9a-f]{32}\.webp',name):
        media=db.session.get(ProductImage,name)
        if media is not None and not Product.query.filter_by(image=name).first():
            db.session.delete(media)

def parse_product_form(product=None):
    defaults = product_to_dict(product) if product else {}
    def val(k, fallback=''):
        return request.form.get(k,str(defaults.get(k, fallback) if defaults.get(k, fallback) is not None else fallback)).strip()
    name, category = val('name'),val('category')
    if not name or len(name)>100 or category not in ('coffee','cake'):
        raise ValueError('نام یا دسته‌بندی محصول نامعتبر است.')
    try:
        price=int(val('price'));discount=int(val('discount','0'))
    except ValueError:
        raise ValueError('قیمت و تخفیف باید عدد باشند.')
    if not 0<=price<=2147483647 or not 0<=discount<=100:
        raise ValueError('قیمت یا تخفیف نامعتبر است.')
    short=val('short_description'); description=val('description'); specs=val('specs')
    if len(short)>200 or len(description)>30000 or len(specs)>20000:
        raise ValueError('توضیحات یا مشخصات بیش از حد طولانی است.')
    if specs:
        try:
            if not isinstance(json.loads(specs),dict):raise ValueError()
        except (ValueError,TypeError):raise ValueError('مشخصات باید JSON معتبر باشد.')
    return dict(name=name,category=category,price=price,discount=discount,description=description,short_description=short,specs=specs,is_special=val('is_special', 'false').lower()=='true')

def product_to_dict(p):
    return {
        'id': p.id,
        'name': p.name,
        'category': p.category,
        'price': p.price,
        'description': p.description,
        'short_description': p.short_description,
        'specs': p.specs,
        'image': p.image,
        'is_special': p.is_special,
        'discount': p.discount
    }

def admin_session_tag():
    password = os.environ.get('STARBUCKS_ADMIN_PASSWORD','')
    if not password:
        return ''
    return hmac.new(str(app.secret_key).encode(),password.encode(),hashlib.sha256).hexdigest()

def admin_required():
    token = admin_session_tag()
    if not token or not hmac.compare_digest(str(session.get('admin_authenticated','')),token) or not isinstance(session.get('admin_expiry'), (int,float)) or session['admin_expiry'] < time.time():
        session.pop('admin_authenticated',None); session.pop('admin_expiry',None)
        return jsonify(success=False,error='نشست مدیریت منقضی شده یا دسترسی غیرمجاز است.'),403
    return None

@app.route('/api/admin/login', methods=['POST'])
def api_admin_login():
    data = json_body()
    password = field_text(data, 'password', strip=False)
    admin_password = os.environ.get("STARBUCKS_ADMIN_PASSWORD")
    if admin_password and isinstance(password, str) and secrets.compare_digest(password, admin_password):
        session['admin_authenticated'] = admin_session_tag()
        session['admin_expiry'] = time.time() + 8*60*60
        return jsonify(success=True, token='session')
    return jsonify(success=False), 401

@app.route('/api/admin/logout', methods=['POST'])
def api_admin_logout():
    session.pop('admin_authenticated', None); session.pop('admin_expiry', None)
    return jsonify(success=True)

@app.route('/api/admin/tickets')
def api_admin_tickets():
    if (error := admin_required()): return error
    tickets = Ticket.query.order_by(Ticket.created_at.desc()).all()
    return jsonify([{
        'id': t.id,
        'ticket_id': t.ticket_id,
        'user_name': (db.session.get(User, t.user_id).name if t.user_id and db.session.get(User, t.user_id) else 'کاربر'),
        'user_email': (db.session.get(User, t.user_id).email if t.user_id and db.session.get(User, t.user_id) else '-'),
        'subject': t.subject,
        'message': t.message,
        'priority': t.priority,
        'status': t.status,
        'date': t.created_at.strftime('%Y/%m/%d %H:%M'),
        'replies': [{
            'author': r.author,
            'text': r.text,
            'date': r.created_at.strftime('%Y/%m/%d %H:%M')
        } for r in t.replies]
    } for t in tickets])

@app.route('/api/admin/update_status/<int:ticket_id>', methods=['POST'])
def api_admin_update_status(ticket_id):
    if (error := admin_required()): return error
    ticket = Ticket.query.get_or_404(ticket_id)
    new_status = json_body().get('status', 'open')
    if new_status in ('open', 'in-progress', 'closed'):
        ticket.status = new_status
        db.session.commit()
        return jsonify(success=True)
    return jsonify(success=False, error='وضعیت نامعتبر'), 400

@app.route('/api/admin/reply/<int:ticket_id>', methods=['POST'])
def api_admin_reply(ticket_id):
    if (error := admin_required()): return error
    ticket = Ticket.query.get_or_404(ticket_id)
    data = json_body()
    reply_text = field_text(data, 'reply_text', '')
    if len(reply_text) > 10000:
        return jsonify(success=False,error='پاسخ بیش از حد طولانی است.'), 400
    if reply_text:
        reply = TicketReply(ticket_id=ticket.id, author='admin', text=reply_text) # type: ignore
        db.session.add(reply)
        db.session.commit()
        return jsonify(success=True)
    return jsonify(success=False, error='پاسخ خالی است'), 400

@app.route('/api/admin/delete_all', methods=['POST'])
def api_admin_delete_all():
    if (error := admin_required()): return error
    TicketReply.query.delete()
    Ticket.query.delete()
    db.session.commit()
    return jsonify(success=True, message='همه تیکت‌ها حذف شدند.')

@app.route('/api/admin/contacts')
def api_admin_contacts():
    if (error := admin_required()): return error
    messages = ContactMessage.query.order_by(ContactMessage.created_at.desc()).all()
    return jsonify([{
        'id': m.id,
        'name': m.name,
        'email': m.email,
        'subject': m.subject,
        'message': m.message,
        'date': m.created_at.strftime('%Y/%m/%d %H:%M')
    } for m in messages])

@app.route('/api/admin/delete_contact/<int:msg_id>', methods=['POST'])
def api_admin_delete_contact(msg_id):
    if (error := admin_required()): return error
    msg = ContactMessage.query.get_or_404(msg_id)
    db.session.delete(msg)
    db.session.commit()
    return jsonify(success=True, message='پیام حذف شد.')

@app.route('/api/admin/delete_all_contacts', methods=['POST'])
def api_admin_delete_all_contacts():
    if (error := admin_required()): return error
    ContactMessage.query.delete()
    db.session.commit()
    return jsonify(success=True, message='همه پیام‌ها حذف شدند.')

@app.route('/api/admin/products', methods=['POST'])
def api_admin_create_product():
    if (error := admin_required()): return error
    try:
        fields=parse_product_form()
        media=process_image(request.files.get('image'))
    except ValueError as exc:
        return jsonify(success=False,error=str(exc)),400
    product=Product(**fields,image=media.name if media else '')
    if media: db.session.add(media)
    db.session.add(product); db.session.commit()
    return jsonify(success=True,product=product_to_dict(product))

@app.route('/api/admin/products/<int:product_id>', methods=['PUT'])
def api_admin_update_product(product_id):
    if (error := admin_required()): return error
    product=Product.query.get_or_404(product_id)
    try:
        fields=parse_product_form(product)
        media=process_image(request.files.get('image'))
    except ValueError as exc:
        return jsonify(success=False,error=str(exc)),400
    old_image=product.image
    for key,value in fields.items(): setattr(product,key,value)
    if media:
        db.session.add(media);product.image=media.name
        db.session.flush();remove_uploaded_image(old_image)
    db.session.commit()
    return jsonify(success=True,product=product_to_dict(product))

@app.route('/api/admin/products/<int:product_id>', methods=['DELETE'])
def api_admin_delete_product(product_id):
    if (error := admin_required()): return error
    product=Product.query.get_or_404(product_id);old_image=product.image
    db.session.delete(product);db.session.flush();remove_uploaded_image(old_image);db.session.commit()
    return jsonify(success=True, message='محصول حذف شد.')

def init_db():
    with app.app_context():
        db.create_all()
        if Product.query.count() == 0:
            products = [
                Product(name='آیس ماچا', category='coffee', price=300000, image='item1.png', is_special=True, # type: ignore
                        description='آیس ماچا استارباکس با استفاده از پودر ماچای مرغوب ژاپنی، شیر تازه و یخ فراوان تهیه می‌شود. این نوشیدنی نه تنها طعمی فوق‌العاده دارد، بلکه به دلیل خواص چای سبز، سرشار از آنتی‌اکسیدان است. مناسب برای کسانی که به دنبال یک نوشیدنی سالم و مقوی هستند.\n\n- نوع چای: ماچا ژاپنی درجه یک\n- شیرین‌کننده: قابل تنظیم (معمولاً شربت ساده یا عسل)\n- مواد اصلی: پودر ماچا، شیر، یخ\n- مناسب برای: تمام فصول، انرژی‌بخش', # type: ignore
                        short_description='نوشیدنی خنک و دلچسب ماچا با شیر و یخ، ترکیبی ایده‌آل برای روزهای گرم.', # type: ignore
                        specs='{"حجم": "۴۰۰ میلی‌لیتر", "دمای سرو": "بسیار خنک", "بسته‌بندی": "لیوان مخصوص با درب", "مواد تشکیل‌دهنده": "پودر ماچا، شیر، یخ، شیرین‌کننده (اختیاری)"}'), # type: ignore
                Product(name='کاپوچینو', category='coffee', price=100000, image='item2.png', is_special=True, # type: ignore
                        description='کاپوچینوی کلاسیک ایتالیایی با اسپرسوی قوی و شیر کف‌دار. ترکیبی عالی برای شروع روز.\n\n- نوع قهوه: عربیکا\n- شیر: کامل\n- دمای سرو: گرم', # type: ignore
                        short_description='اسپرسوی قوی با شیر کف‌دار برای روزهای پرانرژی.',# type: ignore
                        specs='{"حجم": "۳۰۰ میلی‌لیتر", "دمای سرو": "گرم", "بسته‌بندی": "لیوان کاغذی درب‌دار", "مواد تشکیل‌دهنده": "اسپرسو، شیر کامل"}'), # type: ignore
                Product(name='امریکانو', category='coffee', price=120000, image='item3.png', is_special=True, # type: ignore
                        description='اسپرسوی رقیق‌شده با آب جوش، طعمی صاف و تلخ برای لذت واقعی قهوه.\n\n- نوع قهوه: عربیکا\n- حجم اسپرسو: دبل\n- دمای سرو: گرم', # type: ignore
                        short_description='اسپرسوی رقیق‌شده برای طعمی صاف و تلخ.', # type: ignore
                        specs='{"حجم": "۳۵۰ میلی‌لیتر", "دمای سرو": "گرم", "بسته‌بندی": "لیوان کاغذی", "مواد تشکیل‌دهنده": "اسپرسو، آب"}'), # type: ignore
                Product(name='کارامل لته', category='coffee', price=150000, image='item4.png', is_special=True, # type: ignore
                        description='اسپرسوی نرم با شیر بخارپز و سس کارامل شیرین. یک انتخاب دلپذیر برای عصر.\n\n- نوع قهوه: عربیکا\n- سس: کارامل طبیعی\n- دمای سرو: گرم', # type: ignore
                        short_description='اسپرسو با شیر بخارپز و سس کارامل دلپذیر.', # type: ignore
                        specs='{"حجم": "۳۵۰ میلی‌لیتر", "دمای سرو": "گرم", "بسته‌بندی": "لیوان کاغذی", "مواد تشکیل‌دهنده": "اسپرسو، شیر، سس کارامل"}'), # type: ignore
                Product(name='وانیل چیزکیک', category='cake', price=350000, image='item5.png', is_special=True, # type: ignore
                        description='چیزکیک وانیلی خامه‌ای با بافتی نرم و طعمی لطیف. تهیه‌شده از پنیر خامه‌ای تازه و وانیل طبیعی.\n\n- وزن: ۲۵۰ گرم\n- نوع: وانیلی\n- مناسب برای: ۱-۲ نفر', # type: ignore
                        short_description='چیزکیک وانیلی نرم و لطیف برای لحظات شیرین.', # type: ignore
                        specs='{"وزن": "۲۵۰ گرم", "طعم": "وانیل طبیعی", "بسته‌بندی": "جعبه کاغذی", "مواد اصلی": "پنیر خامه‌ای، تخم‌مرغ، شکر، وانیل"}'), # type: ignore
                Product(name='نیویورک چیزکیک', category='cake', price=700000, image='item6.png', # type: ignore
                        description='چیزکیک کلاسیک نیویورکی با بافتی متراکم و غنی. پخته‌شده با پنیر خامه‌ای و خامه ترش.\n\n- وزن: ۵۰۰ گرم\n- نوع: پخته\n- مناسب برای: ۲-۳ نفر', # type: ignore
                        short_description='چیزکیک متراکم و غنی نیویورکی برای عاشقان طعم‌های کلاسیک.', # type: ignore
                        specs='{"وزن": "۵۰۰ گرم", "طعم": "کلاسیک", "بسته‌بندی": "جعبه مقوایی", "مواد اصلی": "پنیر خامه‌ای، خامه ترش، تخم‌مرغ"}'), # type: ignore
                Product(name='استرابری چیزکیک', category='cake', price=400000, image='item7.png', is_special=True, # type: ignore
                        description='چیزکیک یخچالی با سس توت‌فرنگی تازه و تکه‌های میوه. طعمی ترش و شیرین که همه را راضی می‌کند.\n\n- وزن: ۳۰۰ گرم\n- نوع: یخچالی\n- مناسب برای: ۱-۲ نفر', # type: ignore
                        short_description='چیزکیک یخچالی با توت‌فرنگی تازه، ترش و شیرین.', # type: ignore
                        specs='{"وزن": "۳۰۰ گرم", "طعم": "توت‌فرنگی", "بسته‌بندی": "جعبه کاغذی", "مواد اصلی": "پنیر خامه‌ای، توت‌فرنگی، شکر"}'), # type: ignore
                Product(name='چاکلت چیزکیک', category='cake', price=500000, image='item8.png', is_special=True, # type: ignore
                        description='چیزکیک شکلاتی بلژیکی با شکلات تلخ و شیرین. بافتی مخملی و طعمی فوق‌العاده برای عاشقان شکلات.\n\n- وزن: ۳۵۰ گرم\n- نوع: یخچالی\n- مناسب برای: ۱-۲ نفر', # type: ignore
                        short_description='چیزکیک شکلاتی بلژیکی با بافتی مخملی.', # type: ignore
                        specs='{"وزن": "۳۵۰ گرم", "طعم": "شکلات بلژیکی", "بسته‌بندی": "جعبه کاغذی", "مواد اصلی": "پنیر خامه‌ای، شکلات تلخ، کاکائو"}'), # type: ignore
            ]
            db.session.add_all(products)
        db.session.commit()

if os.environ.get("STARBUCKS_INIT_DB") == "1":
    init_db()

if __name__ == '__main__':
    app.run(debug=os.environ.get('FLASK_DEBUG') == '1', host='0.0.0.0', port=5000)
