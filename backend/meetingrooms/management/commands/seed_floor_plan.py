"""デモ用：それらしいフロアの間取り（会議室・受付・入口など）を投入する。

    python manage.py seed_floor_plan            # 配置がまだないときだけ入れる
    python manage.py seed_floor_plan --replace  # 今ある配置と描画履歴を消してから入れ直す

- 1マス＝1m（キャンバスは 40m × 28m）。約36m × 24m のフロアを想定。区画の間は20cmあける
- 会議室（第1・第2・大会議室・応接室A/B）は会議室データにひも付ける。それ以外は名前だけの区画
- 壁の高さ：個室 250cm、ブース 220cm、受付カウンター 110cm、オープンスペースの間仕切り 120cm、
  入口は床の区画として 20cm
- 12マス以内の長方形の区画は「描画履歴」にも登録する（間取り図作成画面で再利用できるように）
"""

from django.core.management.base import BaseCommand
from django.db import transaction

from accounts.models import Account
from meetingrooms.models import FloorPlanItem, FloorShape, MeetingRoom

DRAW_GRID = 12  # 間取り図作成画面のマス目（12×12）
GAP = 0.2  # 隣り合う区画の間にあける隙間（m）。平面図で区画の境目が見えるように


def rect(width, height):
    return [[0, 0], [width, 0], [width, height], [0, height]]


# (名前, x, y, 幅, 奥行き, 壁の高さcm, 頂点 or None（長方形）, ひも付ける会議室名 or None)
LAYOUT = [
    # 北側：会議室の並び
    ('大会議室', 1, 1, 9, 6, 250, None, '大会議室'),
    ('第1会議室', 10, 1, 5, 6, 250, None, '第1会議室'),
    ('第2会議室', 15, 1, 5, 6, 250, None, '第2会議室'),
    ('電話1', 20, 1, 2, 3, 220, None, None),
    ('電話2', 20, 4, 2, 3, 220, None, None),
    ('応接室A', 22, 1, 4, 5, 250, None, '応接室A'),
    ('応接室B', 26, 1, 4, 5, 250, None, '応接室B'),
    ('複合機・給湯', 30, 1, 4, 4, 250, None, None),
    ('ロッカー', 34, 1, 3, 6, 220, None, None),
    # 南側：オープンスペース（L字）とラウンジ
    ('オープンスペース', 1, 9, 21, 16, 120,
     [[0, 0], [21, 0], [21, 10], [14, 10], [14, 16], [0, 16]], None),
    ('ラウンジ', 15, 19, 7, 6, 120, None, None),
    ('集中ブース', 24, 9, 6, 4, 220, None, None),
    # 南東：受付と入口
    ('受付', 25, 18, 6, 3, 110,
     [[0, 0], [6, 0], [6, 3], [5, 3], [5, 1], [0, 1]], None),
    ('入口', 32, 20, 5, 5, 20, None, None),
]


class Command(BaseCommand):
    help = 'デモ用のフロアの間取り（会議室・受付・入口など）を投入する'

    def add_arguments(self, parser):
        parser.add_argument('--replace', action='store_true', help='今ある配置と描画履歴を消してから入れ直す')

    def handle(self, *args, replace, **options):
        if FloorPlanItem.objects.exists() and not replace:
            self.stdout.write('配置がすでにあるため、何もしませんでした（入れ直すときは --replace）')
            return
        rooms = {room.name: room for room in MeetingRoom.objects.all()}
        author = (Account.objects.filter(role=Account.Role.ADMIN).order_by('date_joined').first()
                  or Account.objects.filter(role=Account.Role.MASTER).first())
        with transaction.atomic():
            if replace:
                items, _ = FloorPlanItem.objects.all().delete()
                shapes, _ = FloorShape.objects.all().delete()
                self.stdout.write(f'今ある配置 {items} 件と描画履歴 {shapes} 件を削除しました')
            linked = 0
            for name, x, y, width, height, wall, points, room_name in LAYOUT:
                is_rect = points is None
                points = points or rect(width, height)
                # 右端・下端を GAP だけ内側に縮める（拡大縮小と同じく各頂点を比率で縮める）
                points = [[round(px * (width - GAP) / width, 2), round(py * (height - GAP) / height, 2)]
                          for px, py in points]
                shape = None
                if is_rect and width <= DRAW_GRID and height <= DRAW_GRID:
                    cells = [[row < height and col < width for col in range(DRAW_GRID)] for row in range(DRAW_GRID)]
                    shape = FloorShape.objects.create(
                        name=name, points=points, cells=cells, width=width, height=height, created_by=author,
                    )
                room = rooms.get(room_name) if room_name else None
                linked += room is not None
                FloorPlanItem.objects.create(
                    shape=shape, name=name, points=points, width=width, height=height,
                    x=x, y=y, wall_height=wall, room=room,
                )
        self.stdout.write(self.style.SUCCESS(
            f'フロアの配置を {len(LAYOUT)} 件投入しました（会議室にひも付け {linked} 件）'
        ))
