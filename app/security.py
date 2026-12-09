import hmac
import secrets
import time
from collections import defaultdict
from functools import wraps
from threading import Lock
from flask import abort, g, redirect, request, session, url_for

_attempts = defaultdict(list)
_lock = Lock()


def can_manage(section):
    user = g.get("user")
    if not user:
        return False
    return user["role"] == "admin" or (user["role"] == "dq" and section in {"rules", "violations", "incidents", "runs"})


def require_login(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not g.get("user"):
            return redirect(url_for("web.login"))
        return fn(*args, **kwargs)
    return wrapped


def require_edit(section):
    def decorator(fn):
        @wraps(fn)
        @require_login
        def wrapped(*args, **kwargs):
            if not can_manage(section):
                abort(403)
            return fn(*args, **kwargs)
        return wrapped
    return decorator


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(32)
    return session["csrf"]


def verify_csrf():
    if request.method == "POST":
        expected = session.get("csrf", "")
        supplied = request.form.get("csrf_token", "")
        if not expected or not hmac.compare_digest(expected, supplied):
            abort(400, "Срок действия формы истёк. Обновите страницу.")


def login_limited():
    key = request.remote_addr
    now = time.monotonic()
    with _lock:
        recent = [t for t in _attempts[key] if now - t < 300]
        _attempts[key] = recent
        if len(recent) >= 10:
            return True
        recent.append(now)
    return False
