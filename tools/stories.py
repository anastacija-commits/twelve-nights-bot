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


def link(path):
    """Сторіс під стікер-посилання: заклик угорі, стрілка, порожнє місце під стікер, банка бажань унизу."""
    A = Art(1080, 1920, 105)
    A.text(96, 300, '12 чарівних ночей', 44, 300)
    A.text(90, 450, 'посилання', 120, 220)
    A.text(90, 580, 'на бота', 120, 220)
    A.text(96, 660, 'старт 24 грудня о 19:00 · 490 грн', 38, 300)
    # стрілка вниз, до стікера
    A.line([(540, 720), (540, 830)], wd=1.6, dark=175, over=4)
    A.line([(512, 800), (540, 832), (568, 800)], wd=1.6, dark=175)
    stars(A, [(900, 300, 22), (960, 230, 11), (780, 180, 13)], dots=[(1000, 360, 3), (700, 250, 2.6)])
    # банка бажань унизу, над рядком відповіді Instagram
    jar(A, 540, 1660, 330, 500, dims=False)
    A.line([(140, 1660), (940, 1660)], wd=1.4, dark=165, over=8)
    stars(A, [(230, 1300, 24), (860, 1260, 20), (930, 1420, 11), (160, 1460, 12)],
          dots=[(300, 1200, 3), (780, 1180, 3), (960, 1540, 2.6)])
    A.save(path)


def ad(path):
    """Рекламна сторіс з усією інформацією про гру."""
    A = Art(1080, 1920, 106)
    moons(A, 860, 330, 130, .5, n=7, gap=6)
    stars(A, [(1010, 170, 20), (700, 190, 12), (1020, 520, 11)], dots=[(960, 110, 3), (660, 300, 2.6)])
    A.text(84, 400, '12', 210, 200)
    A.text(92, 520, 'чарівних', 100, 250)
    A.text(92, 625, 'ночей', 100, 250)
    ruler(A, 96, 520, 690)
    A.text(96, 748, 'гра-ритуал у Telegram · 24 грудня — 6 січня', 36, 300)
    items = ['13 бажань у банці: щовечора одне летить у стихію',
             'щоранку картина дня з музею Метрополітен',
             'щовечора нотатка собі в майбутній місяць',
             '12 листів собі протягом 2027 року',
             '13-те бажання на листівці, щоб здійснити самому']
    for k, t in enumerate(items):
        y = 860 + k * 68
        stars(A, [(104, y - 12, 12)])
        A.text(132, y, t, 34, 300)
    A.text(92, 1270, '490 грн', 104, 230)
    mountain(A, 60, 600, 330, 1470, 1660, k=.5, gap=10, gold=.3)
    mountain(A, 450, 1060, 780, 1520, 1660, col='graphite', k=.4, ang=118, gap=10)
    snow(A, 160, 960, 1460, 1620, 8, (24, 44)); goldfeather(A, 900, 1440, 100, 64)
    A.line([(40, 1660), (1040, 1660)], wd=1.5, dark=170, over=10)
    A.save(path)


def gift(path):
    """Сторіс-подарунок: дві зорі, з'єднані золотою ниткою через усе небо (близькі на відстані), унизу конверт."""
    A = Art(1080, 1920, 107)
    A.text(96, 300, '12 чарівних ночей', 40, 300)
    stars(A, [(190, 1130, 44), (890, 1010, 44)], link=True,
          dots=[(330, 1090, 3), (470, 1070, 2.8), (610, 1050, 3), (750, 1030, 2.8)])
    sky(A, 80, 1000, 380, 980, 7, rs=(8, 18))
    envelope(A, 540, 1460, 420, 270, -6, col='clay')
    stars(A, [(300, 1330, 14), (790, 1300, 12)], dots=[(860, 1400, 2.6), (240, 1520, 2.6)])
    A.line([(140, 1660), (940, 1660)], wd=1.4, dark=165, over=8)
    A.save(path)


def solstice(path, title=True):
    """Зимове сонцестояння: найдовша ніч, а на обрії вже народжується золоте сонце. Текст світлий, у небі."""
    C['light'] = (238, 232, 218)
    A = Art(1080, 1920, 108); cx, hz = 540, 1530
    m = 1 - smooth(-1, 1, A.yy - hz + A.wob(2)); glow = np.exp(-(np.hypot(A.xx - cx, A.yy - hz) / 430) ** 2)
    A.wash(m, 'indigo', 1.45, var=.45, rim=0, flow=520, grad=1 - .72 * glow); A.wash(m * glow, 'clay', .75, var=.4, rim=0)
    A.hatch(m * (1 - glow), 58, 15, wd=1.1, dark=80); A.flush()
    # темна вода під обрієм, на весь низ екрана
    g = 1 - m; A.wash(g, 'indigo', 1.75, var=.4, rim=0, flow=420, grad=1 - .45 * glow); A.wash(g, 'graphite', .28, var=.4, rim=0)
    A.wash(g * glow, 'clay', .6, var=.4, rim=0)
    # шлях сонця над обрієм: низька зимова дуга і дві вищі, до яких воно ще підніметься
    for r, v in ((330, 150), (430, 110), (530, 80)): A.arc(cx, hz, r, 180, 360, wd=1.3, dark=v)
    for k in range(13):
        a = math.radians(180 + 15 * k); L = 285 if k % 2 == 0 else 258
        A.line([(cx + 215 * math.cos(a), hz + 215 * math.sin(a)), (cx + L * math.cos(a), hz + L * math.sin(a))], wd=2.2, dark=215)
    A.flush('light')
    A.leaf(A.circle(cx, hz, 180) * m, flake=.2)
    mountain(A, -120, 420, 130, 1420, hz, k=.7, gap=10); mountain(A, 690, 1210, 960, 1390, hz, col='graphite', k=.6, ang=118, gap=10)
    A.line([(20, hz), (1060, hz)], wd=1.5, dark=170, over=8); A.flush()
    # золота доріжка на воді
    ref = np.zeros((A.h, A.w))
    for k in range(13):
        y = hz + 22 + k * 23 + A.r.uniform(-4, 4); w = 165 * (1 - k / 15) * A.r.uniform(.6, 1); x = cx + A.r.uniform(-22, 22)
        ref = np.maximum(ref, A.strokemask([(x - w, y), (x - w * .3, y + 1.5), (x + w * .4, y - 1), (x + w, y)], 7 - k * .3))
    A.leaf(ref, flake=.12, k=.85)
    sky(A, 70, 1010, 120, 300, 6, rs=(12, 28)); sky(A, 60, 1020, 860, 960, 5, rs=(10, 22))
    if title:
        A.text(92, 420, 'зимове', 104, 260, col='light'); A.text(92, 530, 'сонцестояння', 104, 260, col='light')
    A.save(path)


def solstice_clean(path):
    solstice(path, title=False)


def solstice_jar(path):
    """Пара до сонцестояння: та сама ніч і вода, а замість сонця світиться відкрита банка бажань; записки летять до зірок."""
    C['light'] = (238, 232, 218)
    A = Art(1080, 1920, 109); cx, hz, jw, jh = 540, 1530, 270, 400
    m = 1 - smooth(-1, 1, A.yy - hz + A.wob(2)); glow = np.exp(-(np.hypot(A.xx - cx, A.yy - hz + 150) / 430) ** 2)
    A.wash(m, 'indigo', 1.45, var=.45, rim=0, flow=520, grad=1 - .72 * glow); A.wash(m * glow, 'clay', .75, var=.4, rim=0)
    A.hatch(m * (1 - glow), 58, 15, wd=1.1, dark=80); A.flush()
    g = 1 - m; A.wash(g, 'indigo', 1.75, var=.4, rim=0, flow=420, grad=1 - .45 * glow); A.wash(g, 'graphite', .28, var=.4, rim=0)
    A.wash(g * glow, 'clay', .6, var=.4, rim=0)
    for r, v in ((330, 150), (430, 110), (530, 80)): A.arc(cx, hz, r, 180, 360, wd=1.3, dark=v)
    A.flush('light')
    mountain(A, -120, 420, 130, 1420, hz, k=.7, gap=10); mountain(A, 690, 1210, 960, 1390, hz, col='graphite', k=.6, ang=118, gap=10)
    A.line([(20, hz), (1060, hz)], wd=1.5, dark=170, over=8); A.flush()
    def paper(mask, k=1.):   # світла основа, щоб акварель на темному тлі лишалася прозорою
        w = (mask * k)[..., None]; A.img = A.img * (1 - w) + A.paper * np.array([1., .965, .88]) * w
    nk, sh, top, e = jw * .36, hz - jh * .74, hz - jh * .97, jw * .07
    paper(A.poly([(cx - jw/2, hz - e), (cx - jw/2, sh), (cx - nk, hz - jh * .9), (cx - nk, top), (cx + nk, top), (cx + nk, hz - jh * .9),
                  (cx + jw/2, sh), (cx + jw/2, hz - e), (cx + jw/2 - e, hz), (cx - jw/2 + e, hz)]), .92)
    jar(A, cx, hz, jw, jh, notes=10, lid=False, dims=False); A.flush()
    fly = [(556, 1075, 64, 18, 'clay', 0), (470, 985, 58, -24, 'ice', 0), (610, 900, 54, 30, 'clay', 1), (505, 800, 46, -14, 'ice', 0), (640, 715, 40, 22, 'clay', 0), (560, 625, 32, -28, 'ice', 1)]
    for x, y, w, d, c, au in fly:
        paper(A.poly(rot([(-w/2, -w*.34), (w/2, -w*.34), (w/2, w*.34), (-w/2, w*.34)], x, y, d)), .95); note(A, x, y, w, w * .68, d, c, .6, gold=bool(au))
    ref = np.zeros((A.h, A.w))
    for k in range(13):
        y = hz + 22 + k * 23 + A.r.uniform(-4, 4); w = 135 * (1 - k / 15) * A.r.uniform(.6, 1); x = cx + A.r.uniform(-22, 22)
        ref = np.maximum(ref, A.strokemask([(x - w, y), (x - w * .3, y + 1.5), (x + w * .4, y - 1), (x + w, y)], 7 - k * .3))
    A.leaf(ref, flake=.12, k=.85)
    stars(A, [(700, 545, 26), (480, 470, 18), (820, 420, 14)], dots=[(610, 520, 3), (740, 640, 3), (420, 720, 3), (690, 830, 3), (420, 900, 3)])
    sky(A, 70, 1010, 120, 330, 6, rs=(12, 28)); sky(A, 60, 330, 860, 1150, 3, rs=(10, 22)); sky(A, 780, 1020, 860, 1100, 3, rs=(10, 22))
    A.save(path)


def letters(path):
    """Листи від себе цілий рік: дванадцять конвертів летять здалеку, печатка кожного — місяць своєї ночі. Верх вільний."""
    import art
    A = Art(1080, 1920, 110)
    P = np.array([(905, 905), (770, 880), (610, 900), (440, 925), (280, 975), (190, 1075), (300, 1175), (480, 1210),
                  (690, 1245), (880, 1330), (720, 1490), (330, 1540)], float)
    W = [62, 72, 82, 94, 108, 122, 136, 152, 172, 196, 226, 330]
    D = [14, -10, 9, -13, 12, -16, 10, -8, 13, -12, 9, -9]
    # пунктир польоту крізь усі конверти
    t = np.arange(12); q = np.linspace(0, 11, 160)
    from scipy.interpolate import CubicSpline
    c = CubicSpline(t, P); A.line(c(q), wd=1.2, dark=120, dash=(15, 11)); A.flush()
    base = art.moons
    for k in range(12):
        (x, y), w, h = P[k], W[k], W[k] * .66
        m = A.poly(rot([(-w/2, -h/2), (w/2, -h/2), (w/2, h/2), (-w/2, h/2)], x, y, D[k]))[..., None]
        A.img = A.img * (1 - m) + A.paper * m       # папір під конвертом, щоб пунктир не просвічував
        art.moons = lambda B, cx, cy, r, lit, _k=k, **kw: base(B, cx, cy, r, PH[11 - _k], **kw)
        envelope(A, x, y, w, h, D[k], col='clay' if k % 3 else 'ice'); A.flush()
    art.moons = base
    stars(A, [(130, 880, 22), (1000, 1080, 20), (560, 1050, 14), (90, 1330, 18), (560, 1370, 13), (980, 1580, 20), (980, 230, 24), (900, 150, 12)],
          dots=[(700, 1060, 3), (420, 1070, 2.8), (180, 1250, 3), (1010, 1210, 3), (620, 1640, 3), (840, 230, 3)])
    goldfeather(A, 900, 1600, 90, 64)
    A.save(path)


def letters(path):
    """Рік листів від себе: дванадцять конвертів летять стежкою здалеку, на печатках місяць росте від темного до повного."""
    A = Art(1080, 1920, 110)
    P = [(150, 905, 78, -8), (315, 868, 86, 6), (490, 878, 95, -5), (675, 905, 105, 8), (870, 965, 118, 14),
         (925, 1115, 136, -7), (740, 1165, 150, 6), (535, 1150, 164, -6), (310, 1175, 180, 7),
         (185, 1365, 208, -9), (470, 1440, 246, 5), (820, 1450, 300, -7)]
    dn = lambda y: 1085 + (y - 890) * .83      # усе летить у нижній третині, центр вільний під текст
    P = [(x, dn(y), w, d) for x, y, w, d in P]
    # стежка польоту, пунктиром між конвертами
    t = np.arange(12); tt = np.linspace(0, 11, 260)
    from scipy.interpolate import CubicSpline
    fx, fy = CubicSpline(t, [p[0] for p in P]), CubicSpline(t, [p[1] for p in P]); run = []
    for q in tt:
        x, y = float(fx(q)), float(fy(q))
        if all(np.hypot(x - a, (y - b) * 1.25) > w * .66 for a, b, w, _ in P): run.append((x, y))
        else:
            if len(run) > 2: A.line(run, wd=1.2, dark=130, dash=(10, 9))
            run = []
    cols = ['clay', 'ice', 'clay', 'clay', 'ice', 'clay']
    for n, (x, y, w, d) in enumerate(P): envelope(A, x, y, w, w * .66, d, col=cols[n % 6], lit=PH[n])
    stars(A, [(970, 1030, 20), (80, 1215, 16), (1010, 1392, 16), (632, 1425, 14), (50, 1610, 13)], dots=[(400, 1192, 3), (790, 1205, 2.8), (620, 1184, 2.6), (330, 1417, 3)])
    goldfeather(A, 590, 1672, 80, 24); A.feather(150, 1680, 70, 14, dark=180)
    moons(A, 900, 260, 74, 1., n=3, gap=5); stars(A, [(780, 200, 16), (1010, 350, 12)], dots=[(740, 300, 2.6)])
    A.save(path)


def gallery(path):
    """Картина дня: музейна стіна, посередині велика порожня рама в золоті (під відгук), навколо маленькі картини, унизу глядачка."""
    A = Art(1080, 1920, 111); hz = 1665
    box = lambda x0, y0, x1, y1: A.poly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], .8)
    def edge(x0, y0, x1, y1, wd=1.4, dark=170, over=8):
        for a, b in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))): A.line([a, b], wd=wd, dark=dark, over=over)
    def small(x0, y0, x1, y1, scene, col='clay'):
        """маленька картина: рамка, паспарту, сюжет"""
        f, p = 12, 24
        cx = (x0 + x1) / 2; A.line([(x0 + 26, y0), (cx, y0 - 34), (x1 - 26, y0)], wd=1., dark=130)
        A.wash(box(x0, y0, x1, y1) - box(x0 + f, y0 + f, x1 - f, y1 - f), col, 1.1, var=.6, rim=.2)
        edge(x0, y0, x1, y1); edge(x0 + f, y0 + f, x1 - f, y1 - f, 1., 130, 0)
        scene(x0 + p, y0 + p, x1 - p, y1 - p); edge(x0 + p, y0 + p, x1 - p, y1 - p, 1., 150, 0)
    def night(a, b, c, d):
        m = box(a, b, c, d); A.wash(m, 'indigo', 1.5, var=.5, rim=.1); moon(A, a + (c - a) * .62, b + (d - b) * .38, 21, 1., seam=False, guides=False)
        A.leaf(A.circle(a + (c - a) * .62, b + (d - b) * .38, 20), flake=.2); stars(A, [(a + 22, b + 28, 9), (a + 40, d - 26, 7)])
    def hills(a, b, c, d):
        w = c - a; A.wash(box(a, b, c, d), 'clay', .4, var=.6, rim=.1)
        mountain(A, a, a + w * .68, a + w * .32, b + (d - b) * .3, d, k=.8, gap=6, gold=.3); mountain(A, a + w * .42, c, a + w * .74, b + (d - b) * .48, d, col='graphite', k=.6, ang=118, gap=6)
    def sea(a, b, c, d):
        y = b + (d - b) * .56; A.wash(box(a, b, c, y), 'clay', .55, var=.6, rim=.1); A.wash(box(a, y, c, d), 'indigo', 1.1, var=.6, rim=.1)
        A.leaf(A.circle((a + c) / 2, y, 24) * (A.yy < y), flake=.2)
        for k in range(4): A.line([(a + 14 + k * 9, y + 14 + k * 13), (c - 18 - k * 7, y + 14 + k * 13)], wd=1., dark=140, dash=(16, 9))
    def tree(a, b, c, d):
        x, w = (a + c) / 2, c - a; A.wash(box(a, b, c, d), 'ice', .5, var=.6, rim=.1)
        A.wash(A.circle(x, b + (d - b) * .42, w * .32, 6), 'indigo', .75, var=1., rim=.3); A.line([(x, d - 12), (x, b + (d - b) * .3)], wd=2.4, dark=200)
        for s_, q in ((-1, .5), (1, .42), (-1, .36)): A.line([(x, b + (d - b) * (q + .1)), (x + s_ * w * .2, b + (d - b) * (q - .08))], wd=1.3, dark=180)
        A.line([(a + 8, d - 12), (c - 8, d - 12)], wd=1.2, dark=160)
    small(84, 232, 254, 392, night); small(826, 232, 996, 392, hills, 'graphite')
    small(84, 1392, 264, 1552, sea, 'graphite'); small(816, 1392, 996, 1552, tree)
    # велика рама
    X0, Y0, X1, Y1, f = 84, 450, 996, 1330, 34
    A.line([(330, Y0), (540, 262), (750, Y0)], wd=1.5, dark=165); A.leaf(A.circle(540, 258, 11), flake=.1)
    A.leaf(box(X0, Y0, X1, Y1) - box(X0 + f, Y0 + f, X1 - f, Y1 - f), flake=.28)
    edge(X0, Y0, X1, Y1, 1.6, 190, 12); edge(X0 + f, Y0 + f, X1 - f, Y1 - f, 1.4, 180, 0); edge(X0 + 17, Y0 + 17, X1 - 17, Y1 - 17, .9, 120, 0)
    # глядачка і підлога
    A.line([(40, hz), (1040, hz)], wd=1.5, dark=170, over=10)
    woman(A, 540, hz, 285, 'indigo', 1.05, 130)
    stars(A, [(410, 1420, 13), (690, 1450, 15), (400, 300, 11), (690, 285, 12)], dots=[(360, 1500, 2.8), (730, 1540, 2.8), (650, 1395, 2.6)])
    A.save(path)


if __name__ == '__main__':
    which = sys.argv[1:] or ['mothers', 'darkest', 'twelve', 'title', 'link', 'ad', 'gift', 'solstice', 'solstice_clean', 'solstice_jar', 'letters', 'gallery']
    for w in which:
        globals()[w](f'/tmp/story-{w}.jpg')
