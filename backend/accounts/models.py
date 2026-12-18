from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models import Max


class Account(AbstractUser):
    """ログイン用アカウント。マスター／管理者／代表／ユーザーの4種類すべてをここで扱う。
    代表とユーザーは会員情報（members.Member）と1対1でひも付く。
    """

    class Role(models.TextChoices):
        MASTER = 'master', 'マスター'
        ADMIN = 'admin', '管理者'
        REPRESENTATIVE = 'representative', 'ユーザー（代表）'
        USER = 'user', 'ユーザー'

    class Language(models.TextChoices):
        JA = 'ja', '日本語'
        EN = 'en', 'English'

    email = models.EmailField('メールアドレス', unique=True)
    role = models.CharField(
        '権限', max_length=20, choices=Role.choices, default=Role.USER
    )
    language = models.CharField(
        '表示言語', max_length=5, choices=Language.choices, default=Language.JA
    )
    site = models.ForeignKey(
        'tenants.Site', on_delete=models.PROTECT, null=True, blank=True,
        related_name='accounts', verbose_name='所管',
    )
    admin_number = models.PositiveSmallIntegerField(
        '管理番号', null=True, blank=True, help_text='管理者の所管内での連番（自動採番）',
    )
    member = models.OneToOneField(
        'members.Member', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='account', verbose_name='会員情報',
        help_text='代表・ユーザーのアカウントがひも付く会員情報',
    )

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['username']

    class Meta:
        verbose_name = 'アカウント'
        verbose_name_plural = 'アカウント'
        constraints = [
            models.UniqueConstraint(
                fields=('site', 'admin_number'), name='uniq_admin_number_per_site',
            ),
        ]

    def __str__(self):
        return f'{self.get_full_name() or self.username} ({self.get_role_display()})'

    def save(self, *args, **kwargs):
        if self.role == self.Role.ADMIN and self.site_id and self.admin_number is None:
            current = Account.objects.filter(site_id=self.site_id).aggregate(m=Max('admin_number'))['m']
            self.admin_number = (current or 0) + 1
        if self.role == self.Role.ADMIN and self.site_id and not (self.first_name or self.last_name):
            # 例: 中野_管理者01（所管名＋管理番号で、どの支店の何人目かが分かる表示名）
            self.first_name = f'{self.site.name}_管理者{self.admin_number:02d}'
        super().save(*args, **kwargs)

    @property
    def is_admin(self):
        return self.role == self.Role.ADMIN

    @property
    def is_master(self):
        return self.role == self.Role.MASTER


class GatePassword(models.Model):
    """デモ入口（ログイン画面より手前）のパスワード。マスターが発行し、相手ごとに渡す"""

    class Duration(models.TextChoices):
        DAYS = 'days', '日数指定'
        FOREVER = 'forever', '永続'

    MAX_DAYS = 365

    keyword = models.CharField('パスワード', max_length=64, unique=True)
    duration = models.CharField('期間', max_length=10, choices=Duration.choices)
    days = models.PositiveSmallIntegerField('日数', null=True, blank=True)
    expires_at = models.DateTimeField('有効期限', null=True, blank=True)
    is_active = models.BooleanField('有効', default=True)
    note = models.CharField('メモ（渡した相手など）', max_length=200, blank=True)
    created_by = models.ForeignKey(
        'accounts.Account', on_delete=models.SET_NULL, null=True, blank=True, related_name='issued_gate_passwords',
    )
    created_at = models.DateTimeField('発行日時', auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.keyword

    def is_usable(self, now):
        return self.is_active and (self.expires_at is None or self.expires_at > now)


class GateAccessLog(models.Model):
    """デモ入口でのパスワード入力の記録（成功・失敗とも）"""

    class Result(models.TextChoices):
        SUCCESS = 'success', '成功'
        INVALID = 'invalid', '誤り'
        EXPIRED = 'expired', '期限切れ・停止'
        LOCKED = 'locked', '試行回数超過'

    created_at = models.DateTimeField('日時', auto_now_add=True, db_index=True)
    password = models.ForeignKey(GatePassword, on_delete=models.SET_NULL, null=True, blank=True, related_name='logs')
    entered = models.CharField('入力された文字列', max_length=64, blank=True)
    result = models.CharField('結果', max_length=10, choices=Result.choices)
    ip_address = models.GenericIPAddressField('IPアドレス', null=True, blank=True)
    user_agent = models.CharField('ブラウザ情報', max_length=300, blank=True)
    referer = models.CharField('参照元', max_length=300, blank=True)

    class Meta:
        ordering = ['-created_at']
