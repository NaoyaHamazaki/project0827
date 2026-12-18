from datetime import timedelta

from django.conf import settings
from django.db.models import Count, Max, Q
from django.utils import timezone
from rest_framework import generics, serializers, status
from rest_framework.permissions import AllowAny, BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView

from . import gate
from .models import Account, GateAccessLog, GatePassword
from .serializers import (
    AccountSerializer, AccountTokenObtainPairSerializer, UpdateLanguageSerializer,
    UpdateSelfAccountSerializer,
)


class AccountTokenObtainPairView(TokenObtainPairView):
    serializer_class = AccountTokenObtainPairSerializer


class MeView(APIView):
    permission_classes = (IsAuthenticated,)

    def get(self, request):
        return Response(AccountSerializer(request.user).data)

    def patch(self, request):
        serializer = UpdateLanguageSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        request.user.language = serializer.validated_data['language']
        request.user.save(update_fields=['language'])
        return Response(AccountSerializer(request.user).data)


class UpdateSelfAccountView(APIView):
    """設定＞ユーザー画面から、ログイン中の本人が氏名・メールアドレス・パスワードを編集する"""

    permission_classes = (IsAuthenticated,)

    def patch(self, request):
        serializer = UpdateSelfAccountSerializer(instance=request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(AccountSerializer(request.user).data)


class DemoGateStatusView(APIView):
    """デモ入口のゲートが有効か、この利用者がもう通っているかを返す"""

    permission_classes = (AllowAny,)
    authentication_classes = ()

    def get(self, request):
        enabled = gate.is_gate_enabled()
        return Response({'enabled': enabled, 'passed': (not enabled) or gate.has_valid_pass(request)})


class DemoGateVerifyView(APIView):
    """デモ入口のパスワードを確かめ、正しければゲート通過の Cookie を渡す。成功・失敗とも記録する"""

    permission_classes = (AllowAny,)
    authentication_classes = ()
    LOCK_WINDOW = timedelta(minutes=15)
    LOCK_FAILURES = 10
    LOG_RETENTION = timedelta(days=90)

    def post(self, request):
        now = timezone.now()
        entered = str(request.data.get('password', ''))[:64]
        ip = gate.client_ip(request)
        log = GateAccessLog(
            entered=entered, ip_address=ip,
            user_agent=request.META.get('HTTP_USER_AGENT', '')[:300],
            referer=request.META.get('HTTP_REFERER', '')[:300],
        )
        GateAccessLog.objects.filter(created_at__lt=now - self.LOG_RETENTION).delete()

        failures = GateAccessLog.objects.filter(
            ip_address=ip, created_at__gte=now - self.LOCK_WINDOW,
        ).exclude(result=GateAccessLog.Result.SUCCESS).count()
        if ip and failures >= self.LOCK_FAILURES:
            log.result = GateAccessLog.Result.LOCKED
            log.save()
            return Response({'success': False, 'reason': 'locked'}, status=status.HTTP_429_TOO_MANY_REQUESTS)

        password = GatePassword.objects.filter(keyword=entered).first() if entered else None
        if password is not None:
            log.password = password
            if not password.is_usable(now):
                log.result = GateAccessLog.Result.EXPIRED
                log.save()
                return Response({'success': False, 'reason': 'expired'}, status=status.HTTP_403_FORBIDDEN)
        elif not (settings.DEMO_GATE_PASSWORD and entered == settings.DEMO_GATE_PASSWORD):
            log.result = GateAccessLog.Result.INVALID
            log.save()
            return Response({'success': False, 'reason': 'invalid'}, status=status.HTTP_403_FORBIDDEN)

        log.result = GateAccessLog.Result.SUCCESS
        log.save()
        response = Response({'success': True})
        response.set_cookie(
            gate.COOKIE_NAME, gate.make_pass_token(password), max_age=gate.pass_cookie_max_age(password, now),
            httponly=True, samesite='Lax', secure=not settings.DEBUG,
        )
        return response


class DemoGateLeaveView(APIView):
    """ゲート通過の Cookie を消す（ログイン画面の「入口に戻る」）。次に入るには入口パスワードの入力が要る"""

    permission_classes = (AllowAny,)
    authentication_classes = ()

    def post(self, request):
        response = Response({'success': True})
        response.delete_cookie(gate.COOKIE_NAME, samesite='Lax')
        return response


class IsGateAdmin(BasePermission):
    """マスターで、かつ管理用パスワード（GATE_ADMIN_PASSWORD）を確認済みの人だけ"""

    message = '管理用パスワードを入力してください'

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated and user.role == Account.Role.MASTER):
            return False
        return gate.is_valid_admin_token(request.headers.get('X-Gate-Admin'))


class GateAdminUnlockView(APIView):
    """管理ページに入るときの確認。正しければ2時間有効の確認トークンを返す"""

    def post(self, request):
        if request.user.role != Account.Role.MASTER:
            return Response({'detail': 'マスターのみ利用できます'}, status=status.HTTP_403_FORBIDDEN)
        if str(request.data.get('password', '')) != settings.GATE_ADMIN_PASSWORD:
            return Response({'detail': 'パスワードが正しくありません'}, status=status.HTTP_403_FORBIDDEN)
        return Response({'token': gate.make_admin_token()})


class GatePasswordSerializer(serializers.ModelSerializer):
    created_by_name = serializers.SerializerMethodField()
    is_usable = serializers.SerializerMethodField()
    use_count = serializers.IntegerField(read_only=True)
    last_used_at = serializers.DateTimeField(read_only=True)

    class Meta:
        model = GatePassword
        fields = (
            'id', 'keyword', 'duration', 'days', 'expires_at', 'is_active', 'is_usable', 'note',
            'created_by_name', 'created_at', 'use_count', 'last_used_at',
        )
        read_only_fields = ('id', 'expires_at', 'created_at')
        # フォーム送信で is_active が省かれると False 扱いになるため、新規は有効を既定にする
        extra_kwargs = {'is_active': {'default': True}}

    def get_created_by_name(self, obj):
        return (obj.created_by.get_full_name() or obj.created_by.username) if obj.created_by else None

    def get_is_usable(self, obj):
        return obj.is_usable(timezone.now())

    def validate_keyword(self, value):
        value = value.strip()
        if len(value) < 4:
            raise serializers.ValidationError('4文字以上にしてください')
        return value

    def validate(self, attrs):
        if self.instance is not None:  # 更新では期間を変えない
            return attrs
        if attrs.get('duration') == GatePassword.Duration.DAYS:
            days = attrs.get('days')
            if not days or not 1 <= days <= GatePassword.MAX_DAYS:
                raise serializers.ValidationError({'days': [f'日数は1〜{GatePassword.MAX_DAYS}日で指定してください']})
        else:
            attrs['days'] = None
        return attrs


class GatePasswordListCreateView(generics.ListCreateAPIView):
    permission_classes = (IsGateAdmin,)
    serializer_class = GatePasswordSerializer
    pagination_class = None

    def get_queryset(self):
        success = Q(logs__result=GateAccessLog.Result.SUCCESS)
        return GatePassword.objects.select_related('created_by').annotate(
            use_count=Count('logs', filter=success), last_used_at=Max('logs__created_at', filter=success),
        )

    def perform_create(self, serializer):
        days = serializer.validated_data.get('days')
        expires_at = timezone.now() + timedelta(days=days) if days else None
        serializer.save(created_by=self.request.user, expires_at=expires_at)


class GatePasswordDetailView(generics.UpdateAPIView, generics.DestroyAPIView):
    """停止・再開（is_active）とメモの変更、削除"""

    permission_classes = (IsGateAdmin,)
    serializer_class = GatePasswordSerializer
    queryset = GatePassword.objects.all()
    http_method_names = ('patch', 'delete')

    def perform_update(self, serializer):
        instance = serializer.instance
        serializer.save(keyword=instance.keyword, duration=instance.duration, days=instance.days)


class GateAccessLogSerializer(serializers.ModelSerializer):
    password_keyword = serializers.CharField(source='password.keyword', default=None)

    class Meta:
        model = GateAccessLog
        fields = ('id', 'created_at', 'password_keyword', 'entered', 'result', 'ip_address', 'user_agent', 'referer')


class GateAccessLogListView(generics.ListAPIView):
    """?password=<id>、?result=、?date_from=&date_to=（YYYY-MM-DD）で絞り込み"""

    permission_classes = (IsGateAdmin,)
    serializer_class = GateAccessLogSerializer

    def get_queryset(self):
        logs = GateAccessLog.objects.select_related('password')
        params = self.request.query_params
        if params.get('password'):
            logs = logs.filter(password_id=params['password'])
        if params.get('result'):
            logs = logs.filter(result=params['result'])
        if params.get('date_from'):
            logs = logs.filter(created_at__date__gte=params['date_from'])
        if params.get('date_to'):
            logs = logs.filter(created_at__date__lte=params['date_to'])
        return logs
