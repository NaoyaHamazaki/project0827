"""デモ用：デモデータの日付を今日に合わせ、足りないデータを補う。デモの前に毎回実行してよい。

    python manage.py refresh_demo_data
    python manage.py refresh_demo_data --clean-floor   # 名前のない図形・会議室にひも付かない配置も削除する

やること（順番に）
1. 会員を追加する（中野・新宿。新宿の一般ユーザーのログイン user2@example.com も作る）
2. 入室したままの来館（入室記録とそのカード貸出）を削除する。紛失カードの貸出はそのまま
3. 入退室・カード貸出・会議室予約・注文・チャット・お知らせ・招待の日時を「日単位」で今日側へずらす
   （最後の入退室記録が昨日になるように。時刻はそのまま）
   ※今日の入退室記録がすでにあれば 2・3 はしない（同じ日の再実行で在室者が入れ替わらないように）
4. 追加した会員に過去60日分の来館履歴を入れ、今日の分（退室済みの来館）を埋める（seed_access_logs）
5. 在室者（今朝×2・前日・2日前）とカード貸出を作り直す（seed_security_cards）
6. 今日から14日分の会議室予約を補う（seed_reservations。既存の予約と重ならない枠だけ）
7. 今日の注文、チャット、お知らせ、Webhook（停止中）、有効な招待リンクを補う
何度実行してもよい（同じ日に2回目を実行しても日付はずれず、足りないものだけを足す）
"""

import random
from datetime import datetime, time, timedelta

from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from access.models import AccessLog
from accounts.models import Account
from cards.models import CardLoan, SecurityCard
from chat.models import Conversation, Message, Participant, Reaction
from meetingrooms.models import FloorPlanItem, FloorShape, MeetingRoom, Reservation
from members.models import INVITE_TTL, Member, MemberInvite, Plan
from orders.models import MenuItem, Order, OrderLine
from orgsettings.models import Announcement, Webhook
from tenants.models import Company, Site

# (所管, 所属, 氏名, カードID, 代表か, プラン名)
EXTRA_MEMBERS = [
    ('中野', '株式会社サンプル', '中村 さくら', '0015', False, 'スタンダード'),
    ('中野', 'ExpertOffice合同会社', '加藤 大輔', '0016', False, 'フリー'),
    ('中野', '合同会社ミライデザイン', '吉田 直美', '0005', True, 'スタンダード'),
    ('中野', '合同会社ミライデザイン', '山口 拓也', '0017', False, 'ライト'),
    ('中野', '合同会社ミライデザイン', '松本 結衣', '0018', False, 'ライト'),
    ('中野', 'フリーランス', '井上 亮', '0019', False, 'フリー'),
    ('新宿', '新宿商事株式会社', '木村 彩', '0020', False, 'ライト'),
    ('新宿', '株式会社ネクストリンク', '林 誠', '0006', True, 'スタンダード'),
    ('新宿', '株式会社ネクストリンク', '清水 美穂', '0021', False, 'フリー'),
]
# 新宿の一般ユーザーのログイン（小林 優）
SHINJUKU_USER = ('user2@example.com', 'userpass123', 'user2', '0014')

ANNOUNCEMENTS = [
    (20, 'セキュリティカードの貸出管理を追加しました',
     '入室時にセキュリティカードを選んで貸し出し、退室時に返却を記録できるようになりました。\n'
     '「セキュリティカード」画面で、貸出中・紛失・廃止のカードを一覧で確認できます。'),
    (12, '入退室の履歴を「来館ごと」に表示できるようになりました',
     '受付・ログの画面で、入室と退室を1回の来館としてまとめて表示できます。滞在時間もあわせて確認できます。'),
    (5, '年末年始の営業について',
     '12月29日〜1月3日は受付を無人対応とします。期間中もQRコード・カードでの入退室はご利用いただけます。'),
    (1, '会議室予約の画面を見やすくしました',
     '予約状況の画面で、空いている時間帯がひと目でわかるように表示を変更しました。'),
]
WEBHOOKS = [
    ('入退室通知（Slack連携・テスト）', 'https://example.com/hooks/slack-checkin', ['checkin', 'checkout']),
    ('退室時の利用記録連携（テスト）', 'https://example.com/hooks/usage', ['checkout']),
]
# (Aのメール, Bのメール, [(何分前, 送信者がAか, 本文)], Aが最後のメッセージに👍するか[, Aの未読件数（末尾のBのメッセージ）])
CHATS = [
    ('admin@example.com', 'operator@example.com', [
        (60 * 26, False, '来週の火曜日に来客が3名あります。受付で入館の手続きをお願いできますか？'),
        (60 * 25, True, '承知しました。来客のお名前と到着予定の時刻を教えてください。'),
        (60 * 24, False, '**10時ごろ**に、株式会社ABCの方が3名です。よろしくお願いします。'),
        (60 * 3, True, '当日は受付で入館証をお渡しします。大会議室も押さえておきました。'),
    ], False),
    ('admin2@example.com', 'rep2@example.com', [
        (60 * 50, False, '新しく入社したメンバーのカード登録をお願いしたいです。'),
        (60 * 49, True, '招待リンクを発行しますので、本人に登録してもらってください。'),
        (60 * 5, False, '登録できました。ありがとうございます！'),
    ], True),
    ('master@example.com', 'admin@example.com', [
        (60 * 24 * 3, True, '中野の11月の利用状況レポート、確認しました。平日午前の利用が増えていますね。'),
        (60 * 24 * 3 - 20, False, 'はい、9〜10時台の入室が特に多いです。受付の配置を少し厚くしています。'),
        (60 * 24 * 3 - 25, True, 'ありがとうございます。セキュリティカードの在庫は足りていますか？'),
        (60 * 24 * 3 - 35, False, '現在20枚中14枚が在庫です。紛失が1枚あるので、追加発注を検討中です。'),
        (60 * 24 * 2, True, '追加発注はOKです。**5枚**でお願いします。'),
        (60 * 24 * 2 - 30, False, '承知しました。今週中に手配します。'),
    ], True),
    ('master@example.com', 'admin2@example.com', [
        (60 * 30, True, '新宿の会議室の稼働状況はいかがですか？'),
        (60 * 29, False, '午後はほぼ埋まっています。応接室をもう1室、予約できるようにしたいです。'),
        (40, False, '設定画面から追加しておいてもよろしいでしょうか？'),
    ], False, 1),
    ('admin2@example.com', 'user2@example.com', [
        (60 * 6, False, 'お疲れさまです。明日、取引先の方が2名来館予定です。'),
        (60 * 6 - 10, True, '承知しました。到着時に受付でお声がけください。'),
        (35, False, 'ありがとうございます。あと、ドリンクを2つ事前に注文しておくことはできますか？'),
        (30, False, '大会議室を10時から押さえています。'),
    ], False, 2),
    ('admin@example.com', 'admin2@example.com', [
        (60 * 24 * 4, True, '年末年始の無人対応の運用、新宿ではどうしていますか？'),
        (60 * 24 * 4 - 60, False, 'カードとQRの入退室だけ開けて、会議室予約は止めています。'),
        (60 * 24 * 4 - 70, True, 'なるほど、中野も同じ運用にします。ありがとうございます！'),
    ], True),
    ('operator@example.com', 'user@example.com', [
        (60 * 20, True, '田中さん、来月から利用プランをスタンダードに変更しておきました。'),
        (60 * 19, False, 'ありがとうございます！月80時間まで使えるんですね。'),
        (60 * 19 - 5, True, 'はい。上限に近づいたら画面に表示されるので確認してください。'),
    ], False, 1),
]


class Command(BaseCommand):
    help = 'デモデータの日付を今日に合わせ、足りないデモデータを補う（何度実行してもよい）'

    def add_arguments(self, parser):
        parser.add_argument('--clean-floor', action='store_true',
                            help='名前のない図形と、会議室にひも付かない配置を削除する')

    def handle(self, *args, clean_floor, **options):
        self.rng = random.Random()
        self.admins = {}
        for account in Account.objects.filter(role=Account.Role.ADMIN).order_by('date_joined'):
            self.admins.setdefault(account.site_id, account)

        with transaction.atomic():
            self._members()
            latest = AccessLog.objects.order_by('-created_at').values_list('created_at', flat=True).first()
            if latest and timezone.localdate(latest) >= timezone.localdate():
                self.stdout.write('今日の記録があるため、日付のずらしと在室者の作り直しはしませんでした')
            else:
                closed = self._close_open_visits()
                days = self._shift_dates()
                self.stdout.write(f'入室したままの来館 {closed} 件を削除しました（在室者は作り直します）')
                self.stdout.write(f'日付を {days} 日ずらしました' if days else '日付はずらしませんでした')

        # 追加した会員の履歴を先に入れる（後の空き日埋めで今日の分だけが入ると、履歴なしとみなされなくなるため）
        call_command('seed_access_logs', new_members=True, stdout=self.stdout)
        call_command('seed_access_logs', stdout=self.stdout)
        call_command('seed_security_cards', stdout=self.stdout)
        if self._today_visits():
            call_command('seed_security_cards', stdout=self.stdout)  # 足した来館にもカード貸出を付ける
        call_command('seed_reservations', days=14, stdout=self.stdout)

        with transaction.atomic():
            self._orders()
            self._chats()
            self._announcements()
            self._webhooks()
            self._invites()
            if clean_floor:
                self._clean_floor()
        self.stdout.write(self.style.SUCCESS('デモデータのリフレッシュが完了しました'))

    # --- 会員 ---------------------------------------------------------------
    def _members(self):
        plans = {p.name: p for p in Plan.objects.all()}
        added = 0
        for site_name, company_name, name, card_id, representative, plan_name in EXTRA_MEMBERS:
            site = Site.objects.filter(name=site_name).first()
            if site is None or Member.objects.filter(card_identifier=card_id).exists():
                continue
            Member.objects.create(
                name=name, site=site, company=Company.resolve(site, company_name),
                is_representative=representative, plan=plans.get(plan_name), card_identifier=card_id,
            )
            added += 1
        self.stdout.write(f'会員を {added} 名追加しました')

        email, password, username, card_id = SHINJUKU_USER
        member = Member.objects.filter(card_identifier=card_id).first()
        if member and not Account.objects.filter(email=email).exists() and not hasattr(member, 'account'):
            last, first = member.name.split(' ')
            Account.objects.create_user(
                username=username, email=email, password=password, role=Account.Role.USER,
                site=member.site, first_name=last, last_name=first, member=member,
            )
            self.stdout.write(f'ログインを作成しました: {email}（{member.name}）')

    # --- 入室したままの来館を消す（在室者は後で seed_security_cards が今日基準で作り直す） ----------
    def _close_open_visits(self):
        removed = 0
        for member in Member.objects.all():
            last = member.access_logs.order_by('-created_at').first()
            if not last or last.type != AccessLog.LogType.CHECK_IN:
                continue
            for loan in CardLoan.objects.filter(access_log_in=last, returned_at__isnull=True).select_related(
                    'security_card'):
                card = loan.security_card
                loan.delete()
                if card.status == SecurityCard.Status.LOANED:
                    card.status = SecurityCard.Status.AVAILABLE
                    card.save(update_fields=['status'])
            last.delete()
            removed += 1
        return removed

    # --- 日付を今日側へずらす ------------------------------------------------------
    def _shift_dates(self):
        latest = AccessLog.objects.order_by('-created_at').values_list('created_at', flat=True).first()
        if latest is None:
            return 0
        # 最後の記録が「昨日」になるようにずらす（今日の分は seed_access_logs が終わった来館だけで埋める）
        days = (timezone.localdate() - timezone.localdate(latest)).days - 1
        if days <= 0:
            return 0
        delta = timedelta(days=days)
        AccessLog.objects.update(created_at=F('created_at') + delta)
        CardLoan.objects.update(issued_at=F('issued_at') + delta)
        CardLoan.objects.exclude(returned_at=None).update(returned_at=F('returned_at') + delta)
        Reservation.objects.update(start_at=F('start_at') + delta, end_at=F('end_at') + delta,
                                   created_at=F('created_at') + delta)
        Order.objects.update(created_at=F('created_at') + delta)
        Order.objects.exclude(requested_at=None).update(requested_at=F('requested_at') + delta)
        Message.objects.update(created_at=F('created_at') + delta)
        Conversation.objects.update(created_at=F('created_at') + delta, updated_at=F('updated_at') + delta)
        Participant.objects.exclude(last_read_at=None).update(last_read_at=F('last_read_at') + delta)
        Announcement.objects.update(created_at=F('created_at') + delta)
        MemberInvite.objects.update(created_at=F('created_at') + delta, expires_at=F('expires_at') + delta)
        MemberInvite.objects.exclude(used_at=None).update(used_at=F('used_at') + delta)
        return days

    # --- 今日の来館（退室済み） ----------------------------------------------------------
    TODAY_VISITS = 5

    def _today_visits(self):
        """今日すでに退室済みの来館が TODAY_VISITS 件になるまで、在室中でない有効な会員の短い来館を足す"""
        now = timezone.now()
        day_start = timezone.make_aware(datetime.combine(timezone.localdate(), time(8, 0)))
        done = AccessLog.objects.filter(type=AccessLog.LogType.CHECK_OUT, created_at__gte=day_start).count()
        latest_arrival = now - timedelta(minutes=45)
        if done >= self.TODAY_VISITS or latest_arrival <= day_start:
            return 0
        candidates = []
        for member in Member.objects.filter(status=Member.Status.ACTIVE):
            last = member.access_logs.order_by('-created_at').first()
            if last and (last.type == AccessLog.LogType.CHECK_IN or last.created_at >= day_start):
                continue  # 在室中、または今日すでに来館している
            candidates.append(member)
        self.rng.shuffle(candidates)
        span = (latest_arrival - day_start).total_seconds()
        added = 0
        for member in candidates[:self.TODAY_VISITS - done]:
            arrival = day_start + timedelta(seconds=self.rng.uniform(0, span))
            stay = min(timedelta(hours=self.rng.uniform(1, 4)), now - arrival - timedelta(minutes=5))
            method = self.rng.choice([AccessLog.Method.CARD, AccessLog.Method.CARD, AccessLog.Method.QR])
            staff = self.admins.get(member.site_id)
            for log_type, at in ((AccessLog.LogType.CHECK_IN, arrival), (AccessLog.LogType.CHECK_OUT, arrival + stay)):
                log = AccessLog.objects.create(member=member, type=log_type, method=method, scanned_by=staff)
                AccessLog.objects.filter(pk=log.pk).update(created_at=at)  # auto_now_add の上書き
            added += 1
        if added:
            self.stdout.write(f'今日の来館（退室済み）を {added} 件追加しました')
        return added

    # --- 今日の注文 ----------------------------------------------------------------
    def _orders(self):
        today_start = timezone.make_aware(datetime.combine(timezone.localdate(), time.min))
        if Order.objects.filter(created_at__gte=today_start).exists():
            return
        rooms = list(MeetingRoom.objects.order_by('order', 'id'))
        menu = list(MenuItem.objects.order_by('order', 'id'))
        people = list(Account.objects.filter(email__in=['operator@example.com', 'user@example.com', 'admin@example.com']))
        if not rooms or len(menu) < 5 or not people:
            return
        now = timezone.now()
        plans = [
            (rooms[0], 95, Order.Status.DONE, None, [(2, 2), (4, 2)]),
            (rooms[2], 40, Order.Status.RECEIVED, None, [(0, 3), (3, 1)]),
            (rooms[3], 15, Order.Status.RECEIVED, 90, [(1, 4)]),
        ]
        for room, minutes_ago, status, requested_in, lines in plans:
            created_at = max(now - timedelta(minutes=minutes_ago), today_start + timedelta(minutes=1))
            order = Order.objects.create(
                room=room, status=status, requested_by=self.rng.choice(people),
                requested_at=now + timedelta(minutes=requested_in) if requested_in else None,
            )
            Order.objects.filter(pk=order.pk).update(created_at=created_at)
            for index, qty in lines:
                OrderLine.objects.create(order=order, menu_item=menu[index], quantity=qty)
        self.stdout.write(f'今日の注文を {len(plans)} 件追加しました')

    # --- チャット ------------------------------------------------------------------
    def _chats(self):
        now = timezone.now()
        added = 0
        for admin_email, other_email, messages, react, *rest in CHATS:
            unread = rest[0] if rest else 0
            assert all(x[0] > y[0] for x, y in zip(messages, messages[1:])), f'{admin_email}↔{other_email}: 古い順に並べてください'
            admin = Account.objects.filter(email=admin_email).first()
            other = Account.objects.filter(email=other_email).first()
            if not admin or not other:
                continue
            conv = (Conversation.objects.filter(memberships__staff=admin)
                    .filter(memberships__staff=other).first())
            if conv is None:
                conv = Conversation.objects.create()
                Participant.objects.create(conversation=conv, staff=admin)
                Participant.objects.create(conversation=conv, staff=other)
            if conv.messages.exists():
                continue
            last = None
            for minutes_ago, from_admin, body in messages:
                at = now - timedelta(minutes=minutes_ago)
                last = Message.objects.create(conversation=conv, sender=admin if from_admin else other, body=body)
                Message.objects.filter(pk=last.pk).update(created_at=at)
                added += 1
            Conversation.objects.filter(pk=conv.pk).update(
                created_at=now - timedelta(minutes=messages[0][0] + 1), updated_at=at)
            Participant.objects.filter(conversation=conv).update(last_read_at=at)
            if unread:  # A側は、末尾の unread 件を読んでいない状態にする
                read_until = now - timedelta(minutes=messages[-unread - 1][0])
                Participant.objects.filter(conversation=conv, staff=admin).update(last_read_at=read_until)
            if react and last:
                Reaction.objects.get_or_create(message=last, staff=admin)
        # 👍 が少なければ、直近のメッセージに相手から付ける
        if Reaction.objects.count() < 3:
            for message in Message.objects.filter(reactions__isnull=True).order_by('-created_at')[:2]:
                other = message.conversation.participants.exclude(pk=message.sender_id).first()
                if other:
                    Reaction.objects.get_or_create(message=message, staff=other)
        if added:
            self.stdout.write(f'チャットのメッセージを {added} 件追加しました')

    # --- お知らせ・Webhook・招待 ---------------------------------------------------------
    def _announcements(self):
        master = Account.objects.filter(role=Account.Role.MASTER).first()
        now = timezone.now()
        for days_ago, title, body in ANNOUNCEMENTS:
            if Announcement.objects.filter(title=title).exists():
                continue
            item = Announcement.objects.create(title=title, body=body, created_by=master)
            Announcement.objects.filter(pk=item.pk).update(
                created_at=(now - timedelta(days=days_ago)).replace(hour=1, minute=0, second=0, microsecond=0))
            self.stdout.write(f'お知らせを追加しました: {title}')

    def _webhooks(self):
        for name, url, events in WEBHOOKS:
            _, created = Webhook.objects.get_or_create(
                name=name, defaults={'url': url, 'event_types': events, 'is_active': False})
            if created:
                self.stdout.write(f'Webhook（停止中）を追加しました: {name}')

    def _invites(self):
        """有効期限内の未使用の招待が、種類ごとに1件ずつあるようにする（期限は発行から24時間）"""
        now = timezone.now()
        nakano = Site.objects.filter(name='中野').first()
        shinjuku = Site.objects.filter(name='新宿').first()
        master = Account.objects.filter(role=Account.Role.MASTER).first()
        admin = Account.objects.filter(email='admin@example.com').first()
        rep = Account.objects.filter(email='operator@example.com').select_related('member').first()
        wanted = [
            (MemberInvite.TargetRole.ADMIN, shinjuku, None, master, 30),
            (MemberInvite.TargetRole.REPRESENTATIVE, nakano, None, admin, 90),
            (MemberInvite.TargetRole.USER, nakano, rep.member.company if rep and rep.member else None, rep, 180),
        ]
        added = 0
        for role, site, company, creator, minutes_ago in wanted:
            if site is None or creator is None:
                continue
            if MemberInvite.objects.filter(target_role=role, site=site, used_at=None, expires_at__gt=now).exists():
                continue
            created_at = now - timedelta(minutes=minutes_ago)
            invite = MemberInvite.objects.create(target_role=role, site=site, company=company,
                                                 created_by=creator, expires_at=created_at + INVITE_TTL)
            MemberInvite.objects.filter(pk=invite.pk).update(created_at=created_at)
            added += 1
        if added:
            self.stdout.write(f'有効な招待リンクを {added} 件追加しました（発行から24時間有効）')

    def _clean_floor(self):
        items, _ = FloorPlanItem.objects.filter(room=None).delete()
        shapes, _ = FloorShape.objects.filter(name='').delete()
        self.stdout.write(f'フロア: 会議室にひも付かない配置 {items} 件、名前のない図形 {shapes} 件を削除しました')
