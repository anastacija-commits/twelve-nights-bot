# Фони для сторіс про традицію, 1080×1920. Місце для тексту згори й посередині (y≈300–1000).
# Запуск вручну: python stories.py [mothers|darkest|twelve]
import sys; from art import *
from make_pictures import sky

def mothers(path):
    """Ніч матерів: жінки роду одна за одною, над ними сузір'я, золота нитка між ними."""
    A = Art(1080, 1920, 101)
    lineage(A, 190, 1640, 620, 6, 140)
    A.line([(40, 1640), (1040, 1640)], wd=1.5, dark=165, over=10)
    stars(A, [(170, 960, 26), (330, 900, 14), (520, 940, 22), (720, 880, 14), (910, 930, 26)], link=True,
          dots=[(430, 840, 3.2), (630, 830, 3), (840, 820, 3), (980, 1020, 2.8)])
    moons(A, 900, 300, 80, .08, n=4, gap=5)
    A.save(path)

def darkest(path):
    """Найтемніша ніч року: глибоке індиго, тонкий серп народжуваного місяця і безліч зірок."""
    A = Art(1080, 1920, 102)
    m = np.ones((A.h, A.w)); A.wash(m, 'indigo', 1.3, var=.5, rim=0, flow=520); A.hatch(m, 58, 15, wd=1.1, dark=95)
    cx, cy, r = 540, 1380, 250
    d = A.circle(cx, cy, r); base = A.paper.copy(); A.img = A.img * (1 - d[..., None]) + base * d[..., None]
    moons(A, cx, cy, r, .05, n=14, gap=8)
    sky(A, 60, 1020, 140, 1000, 26, rs=(12, 30)); sky(A, 60, 1020, 1700, 1860, 5, rs=(10, 22))
    sky(A, 40, 220, 1050, 1650, 4, rs=(10, 24)); sky(A, 860, 1040, 1050, 1650, 4, rs=(10, 24))
    A.save(path)

def twelve(path):
    """Дванадцять ночей: дуга з дванадцяти місяців від темного до повного, під нею гори."""
    A = Art(1080, 1920, 103)
    cx, cy, R = 540, 1700, 430
    for i in range(12):
        a = math.radians(180 - 180 * (i + .5) / 12)
        x, y = cx + R * math.cos(a), cy - R * math.sin(a)
        moons(A, x, y, 46, PH[i], n=2, guides=False, gap=4); A.arc(x, y, 47, 0, 372, wd=1., dark=150)
    A.arc(cx, cy, R, 180, 360, wd=.7, dark=90)
    mountain(A, 140, 560, 350, 1560, 1760, k=.5, gap=10, gold=.3)
    mountain(A, 480, 940, 720, 1600, 1760, col='graphite', k=.4, ang=118, gap=10)
    snow(A, 200, 880, 1570, 1720, 7, (24, 44)); A.line([(40, 1760), (1040, 1760)], wd=1.4, dark=160)
    sky(A, 70, 1010, 140, 900, 9, rs=(10, 24))
    A.save(path)

def title(path):
    """Сторіс із назвою: заголовок і місяць угорі, гори внизу, посередині місце для стікера-посилання."""
    A = Art(1080, 1920, 104)
    moons(A, 830, 400, 165, .5, n=8, gap=7)
    stars(A, [(1010, 200, 22), (960, 150, 11), (640, 260, 14), (1030, 640, 12)],
          dots=[(700, 180, 3), (980, 560, 2.8), (620, 600, 2.6)])
    A.text(84, 420, '12', 250, 200)
    A.text(92, 560, 'чарівних', 112, 250)
    A.text(92, 680, 'ночей', 112, 250)
    ruler(A, 96, 520, 760)
    A.text(96, 822, '24 грудня — 6 січня', 40, 300)
    A.text(96, 880, 'гра-ритуал у Telegram', 40, 300)
    # гори внизу, над рядком відповіді Instagram
    mountain(A, 60, 600, 330, 1430, 1660, k=.5, gap=10, gold=.3)
    mountain(A, 450, 1060, 780, 1490, 1660, col='graphite', k=.4, ang=118, gap=10)
    snow(A, 160, 960, 1420, 1610, 9, (26, 50)); goldfeather(A, 900, 1400, 110, 64)
    A.line([(40, 1660), (1040, 1660)], wd=1.5, dark=170, over=10)
    sky(A, 80, 1000, 1000, 1330, 5, rs=(9, 20))
    A.text(96, 938, '@pani_lozynska', 40, 300)
    A.save(path)


if __name__ == '__main__':
    which = sys.argv[1:] or ['mothers', 'darkest', 'twelve', 'title']
    for w in which:
        globals()[w](f'/tmp/story-{w}.jpg')
