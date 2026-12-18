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

if __name__ == '__main__':
    which = sys.argv[1:] or ['mothers', 'darkest', 'twelve']
    for w in which:
        globals()[w](f'/tmp/story-{w}.jpg')
