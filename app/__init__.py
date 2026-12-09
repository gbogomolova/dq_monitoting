import logging
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path
from datetime import timedelta
import tomllib
from flask import Flask, g, render_template, session, request
from werkzeug.exceptions import HTTPException
from . import db
from .constants import LABELS, NAV, ROLES
from .security import can_manage, csrf_token, verify_csrf

ROOT = Path(__file__).resolve().parent.parent


def create_app(settings=None):
    app = Flask(__name__)
    if settings is None:
        path = ROOT / 'config.toml'
        if not path.exists():
            raise RuntimeError('Не найден config.toml. Выполните PY setup.py.')
        settings = tomllib.loads(path.read_text(encoding='utf-8'))
    secret = settings['web']['secret_key']
    if not secret or len(secret) < 32:
        raise RuntimeError('Ключ сессии отсутствует. Выполните PY setup.py.')
    app.config.update(SETTINGS=settings, SECRET_KEY=secret, SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE='Lax', SESSION_COOKIE_SECURE=False,
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8), MAX_CONTENT_LENGTH=128*1024)
    log_dir = ROOT / 'logs'
    log_dir.mkdir(exist_ok=True)
    handler = RotatingFileHandler(log_dir / 'application.log', maxBytes=2_000_000, backupCount=3, encoding='utf-8')
    formatter = logging.Formatter('%(asctime)s UTC %(levelname)s %(message)s')
    formatter.converter = time.gmtime
    handler.setFormatter(formatter)
    app.logger.addHandler(handler)
    app.logger.setLevel(logging.INFO)
    app.teardown_appcontext(db.close_db)

    @app.before_request
    def load_user():
        if request.endpoint == 'static':
            return
        g.user = None
        if session.get('user_id'):
            g.user = db.query('SELECT id,username,full_name,role,active FROM users WHERE id=%s AND active=1', (session['user_id'],), one=True)
            if not g.user:
                session.clear()
        verify_csrf()

    @app.after_request
    def headers(response):
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Referrer-Policy'] = 'same-origin'
        response.headers['Content-Security-Policy'] = "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
        if request.endpoint != 'static':
            response.headers['Cache-Control'] = 'no-store'
        return response

    @app.context_processor
    def globals_for_templates():
        visible_nav = [n for n in NAV if not (g.get('user') and g.user['role'] in ('dq','analyst') and n[0] in ('users','logs'))]
        return dict(nav=visible_nav, can_manage=can_manage, csrf_token=csrf_token, roles=ROLES)

    @app.template_filter('label')
    def label(value):
        return LABELS.get(str(value), value) if value is not None else '–'

    @app.template_filter('display')
    def display(value):
        if value is None:
            return '–'
        if hasattr(value, 'strftime'):
            return value.strftime('%d.%m.%Y %H:%M')
        return value

    @app.errorhandler(Exception)
    def handle_error(exc):
        if isinstance(exc, HTTPException):
            code = exc.code
            message = {400:'Некорректный запрос. Обновите страницу и проверьте введённые данные.',403:'Недостаточно прав для этого действия.',404:'Запись или страница не найдена.',405:'Этот способ обращения не поддерживается.'}.get(code, exc.description)
        else:
            code, message = 500, 'Операция не выполнена. Проверьте подключение к MySQL и журнал приложения.'
            app.logger.error('Unhandled exception: %s', type(exc).__name__)
            try:
                db.rollback()
                db.audit('SYSTEM_ERROR', 'Системное исключение: '+type(exc).__name__, 'ERROR')
                db.commit()
            except Exception:
                pass
        return render_template('error.html', title='Операция недоступна', message=message, code=code), code

    from .routes import web
    app.register_blueprint(web)
    return app
