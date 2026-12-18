# Афіша для поста в Telegram-каналі, 1080×1350 (4:5). Запуск вручну: python poster.py
import sys; from art import *
from make_pictures import sky

def poster(path='poster-telegram.jpg'):
    A = Art(1080, 1350, 91)
    # небо і місяць праворуч угорі
    duvet(A, 950, 430, 130, 14)
    moons(A, 760, 300, 190, .5, n=9, gap=7)
    stars(A, [(1000, 120, 24), (940, 70, 12), (560, 110, 15), (1010, 560, 14)],
          dots=[(880, 560, 3), (620, 520, 2.8), (1040, 300, 2.6), (520, 200, 2.6)])
    # гори внизу праворуч
    mountain(A, 520, 930, 730, 1060, 1240, k=.5, gap=9, gold=.3)
    mountain(A, 740, 1130, 950, 1110, 1240, col='graphite', k=.4, ang=118, gap=9)
    snow(A, 600, 1060, 1080, 1200, 7, (22, 40)); goldfeather(A, 1000, 1080, 80, 62)
    A.line([(40, 1240), (1040, 1240)], wd=1.3, dark=165, over=8)
    # заголовок
    A.text(80, 330, '12', 210, 200)
    A.text(88, 450, 'чарівних', 92, 250)
    A.text(88, 548, 'ночей', 92, 250)
    ruler(A, 92, 470, 612)
    A.text(92, 668, '24 грудня — 6 січня', 34, 300)
    # що всередині
    items = ['гра-ритуал у Telegram', '13 бажань у банці', '12 листів собі на 2027 рік', 'картина дня з музею Метрополітен']
    for i, t in enumerate(items):
        y = 790 + i * 62
        stars(A, [(100, y - 13, 13)])
        A.text(128, y, t, 36, 300)
    # ціна і підпис
    A.text(88, 1112, '490 грн', 86, 230)
    A.text(92, 1176, '@pani_lozynska', 30, 300)
    A.save(path)

if __name__ == '__main__':
    poster(*(sys.argv[1:] or ['poster-telegram.jpg']))
