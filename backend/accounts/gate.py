"""デモ入口（ログイン画面より手前）のパスワードゲート。

- 入口のパスワードは、マスターが発行するもの（GatePassword）と、環境変数 DEMO_GATE_PASSWORD の2種類。
- ゲートが有効になるのは、DEMO_GATE_PASSWORD が設定されているか、パスワードを1件でも発行したとき。
  発行済みのパスワードをすべて停止しても、ゲートは開かない（入れなくなる）。外すには全件を削除する。
- 正しいパスワードを入れると、署名付きの Cookie（HttpOnly）を渡す。API はこの Cookie がないと 403 を返す。
- Cookie の有効期間は最長30日。1日のパスワードは、パスワード自体の期限が来たら使えなくなる。
"""

import hashlib
from datetime import timedelta

from django.conf import settings
from django.core import signing
from django.http import JsonResponse
from django.utils import timezone

from .models import GatePassword

COOKIE_NAME = 'demo_gate'
COOKIE_SALT = 'accounts.demo-gate'
PASS_MAX_AGE = timedelta(days=30)
ADMIN_TOKEN_SALT = 'accounts.demo-gate-admin'
ADMIN_TOKEN_MAX_AGE = timedelta(hours=2)
ENV_PASSWORD_ID = 0  # 環境変数のパスワードで入った場合の印

# ゲートを通っていなくても使える API（ゲートの判定そのもの）
EXEMPT_API_PREFIXES = ('/api/auth/gate/status/', '/api/auth/gate/verify/', '/api/auth/gate/leave/')


def env_password_fingerprint():
    """環境変数のパスワードを変えたら、それで入った人の Cookie を無効にするための指紋"""
    return hashlib.sha256(settings.DEMO_GATE_PASSWORD.encode()).hexdigest()[:16]


def is_gate_enabled():
    return bool(settings.DEMO_GATE_PASSWORD) or GatePassword.objects.exists()


def make_pass_token(password):
    if password is None:
        return signing.dumps({'p': ENV_PASSWORD_ID, 'e': env_password_fingerprint()}, salt=COOKIE_SALT)
    return signing.dumps({'p': password.pk}, salt=COOKIE_SALT)


def pass_cookie_max_age(password, now):
    max_age = PASS_MAX_AGE
    if password is not None and password.expires_at is not None:
        max_age = min(max_age, password.expires_at - now)
    return max(int(max_age.total_seconds()), 0)


def has_valid_pass(request):
    token = request.COOKIES.get(COOKIE_NAME)
    if not token:
        return False
    try:
        data = signing.loads(token, salt=COOKIE_SALT, max_age=PASS_MAX_AGE)
    except signing.BadSignature:
        return False
    if data.get('p') == ENV_PASSWORD_ID:
        return bool(settings.DEMO_GATE_PASSWORD) and data.get('e') == env_password_fingerprint()
    password = GatePassword.objects.filter(pk=data.get('p')).first()
    return password is not None and password.is_usable(timezone.now())


def client_ip(request):
    """Railway はプロキシ経由のため、X-Forwarded-For の先頭（利用者のIP）を使う"""
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
    if forwarded:
        return forwarded.split(',')[0].strip() or None
    return request.META.get('REMOTE_ADDR') or None


def make_admin_token():
    return signing.dumps({'ok': True}, salt=ADMIN_TOKEN_SALT)


def is_valid_admin_token(token):
    if not token:
        return False
    try:
        signing.loads(token, salt=ADMIN_TOKEN_SALT, max_age=ADMIN_TOKEN_MAX_AGE)
    except signing.BadSignature:
        return False
    return True


class DemoGateMiddleware:
    """ゲートが有効なとき、ゲートを通っていない人の API を 403（code: gate_required）で止める。
    画面（HTML・静的ファイル）は止めない。画面側はゲートのページを表示する。
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path
        if path.startswith('/api/') and not path.startswith(EXEMPT_API_PREFIXES):
            if is_gate_enabled() and not has_valid_pass(request):
                return JsonResponse(
                    {'detail': 'デモの入口パスワードを入力してください', 'code': 'gate_required'}, status=403,
                )
        return self.get_response(request)
