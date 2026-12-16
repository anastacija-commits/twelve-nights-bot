# Малює всі картинки бота й фони для сторіс (запускати вручну з numpy, scipy, Pillow; бот цього не робить).
import sys,os; from art import *
os.makedirs('bot',exist_ok=True); os.makedirs('ig',exist_ok=True)
def sky(A,x0,x1,y0,y1,n,avoid=(),rs=(7,18)):
    P,D=[],[]
    t=0
    while len(P)+len(D)<n and t<4000:
        t+=1; x,y=A.r.uniform(x0,x1),A.r.uniform(y0,y1); ok=all(np.hypot(x-a,y-b)>c for a,b,c in avoid) and all(np.hypot(x-q[0],y-q[1])>70 for q in P+D)
        if ok: (P if A.r.random()<.5 else D).append((x,y,A.r.uniform(*rs)) if len(P)<=len(D) else (x,y,A.r.uniform(1.8,3.4)))
    P2=[q for q in P+D if q[2]>4]; D2=[q for q in P+D if q[2]<=4]; stars(A,P2,dots=D2)
def avatar():
    A=Art(1024,1024,3); moons(A,512,512,338,.5,n=11,gap=8); stars(A,[(838,196,40),(900,300,17),(170,838,24)],dots=[(760,120,5),(110,760,4),(246,900,4.5)]); A.save('bot/avatar.jpg')
def welcome():
    A=Art(1280,720,11); mountain(A,590,1010,800,470,640,k=.5,gold=.3); mountain(A,820,1250,1090,510,640,col='graphite',k=.4,ang=118)
    duvet(A,1010,330,135,14); moons(A,820,255,158,.5,n=8,gap=6.5); snow(A,720,1200,470,600,9,(22,44)); goldfeather(A,1130,470,82,60); A.feather(690,420,64,112,dark=190); A.line([(560,640),(1262,640)],wd=1.3,dark=165,over=8)
    stars(A,[(1130,86,21),(1212,150,11),(590,150,14),(640,64,9)],dots=[(1060,52,2.8),(1180,62,2.4),(560,240,2.6),(1236,236,2.4)])
    A.text(84,300,'12',150,200); A.text(88,392,'чарівних',74,250); A.text(88,470,'ночей',74,250); ruler(A,90,440,560); A.text(90,612,'24 грудня — 6 січня',26,300); A.save('bot/welcome.jpg')
def night(n):
    A=Art(1280,720,20+n); moons(A,900,338,212,PH[n-1],n=10); A.text(84,322,f'ніч {n}',120,220); A.text(92,392,MN[n-1],42,300); ruler(A,92,520,590,mark=n)
    for i in range(3): A.feather(A.r.uniform(600,680) if i else 1160,A.r.uniform(470,600),A.r.uniform(34,62),A.r.uniform(60,125),dark=170)
    sky(A,610,1240,40,640,3+n//2,avoid=[(900,338,275)],rs=(8,17)); A.save(f'bot/night_{n}.jpg')
def jarcard():
    A=Art(1280,720,41); jar(A,880,636,330,540); sky(A,600,1240,50,420,7,avoid=[(880,360,330),(1118,300,60)]); A.text(84,330,'банка',104,220); A.text(84,430,'бажань',104,220); ruler(A,90,440,560,n=13); A.save('bot/jar.jpg')
def solstice():
    A=Art(1280,720,43); jar(A,850,660,250,380,notes=0,lid=False,dims=False); A.line([(640,660),(1060,660)],wd=1.2,dark=150,over=6)
    for i,(x,y) in enumerate([(850,470),(800,370),(905,330),(840,235),(960,205),(890,120),(1030,110)]): note(A,x,y,62-i*3,42-i*2,A.r.uniform(-35,35),['clay','ice','indigo','clay','ice','clay','ice'][i],.6,gold=i==4)
    stars(A,[(1110,180,24),(1170,90,14),(740,150,15),(1090,310,11),(690,270,10)],link=False,dots=[(1200,220,3),(650,120,3),(1010,250,2.6),(760,60,2.6)]); A.text(84,320,'найдовша',88,220); A.text(84,410,'ніч року',88,220); A.save('bot/solstice.jpg')
def prologue():
    A=Art(1280,720,47); lineage(A,668,640,440,6,98); A.line([(500,640),(1262,640)],wd=1.3,dark=160,over=8); stars(A,[(640,92,22),(760,130,12),(900,78,17),(1060,118,12),(1190,70,20)],link=True,dots=[(830,60,2.6),(1130,150,2.6),(560,150,2.6)])
    A.text(84,320,'ніч',104,220); A.text(84,420,'матерів',104,220); A.save('bot/prologue.jpg')
def letter():
    A=Art(1280,720,53); envelope(A,880,370,500,330,-7); goldfeather(A,1150,480,104,64); A.feather(640,560,66,118,dark=180); sky(A,600,1240,40,660,7,avoid=[(880,370,320),(1180,530,80)]); A.text(84,330,'лист',104,220); A.text(84,430,'від себе',104,220); A.save('bot/letter.jpg')
G=dict(guides=False)
def S(seed): return Art(1080,1920,seed)
def ig1():  # місяць унизу, текст угорі
    A=S(61); mountain(A,40,600,330,1500,1730,k=.5,gap=10,gold=.3); mountain(A,430,1050,800,1560,1730,col='graphite',k=.4,ang=118,gap=10); duvet(A,745,1235,190,13); moons(A,470,1130,245,.5,gap=8); snow(A,180,960,1450,1680,11,(30,58)); goldfeather(A,890,1425,120,66); A.line([(40,1730),(1050,1730)],wd=1.5,dark=170,over=10)
    stars(A,[(880,880,30),(960,980,15),(150,900,20),(210,820,11)],dots=[(800,840,3.6),(1000,860,3),(110,1010,3.4)]); A.save('ig/story-fon-1.jpg')
def ig2():  # 12 місяців півколом унизу
    A=S(62)
    for i in range(12):
        r,c=divmod(i,4); cx,cy=180+c*240,1130+r*225; moons(A,cx,cy,80,PH[i],n=3,guides=False,gap=6); A.arc(cx,cy,81,0,372,wd=1.1,dark=150)
    for r in range(3): A.line([(60,1130+r*225),(1020,1130+r*225)],wd=.7,dark=85,dash=(26,7,4,7))
    sky(A,70,1010,900,1010,5); A.save('ig/story-fon-2.jpg')
def ig3():
    A=S(63); jar(A,540,1700,500,800); stars(A,[(150,960,26),(250,860,14),(900,900,30),(800,820,15),(120,1240,14)],dots=[(960,1010,3.6),(340,930,3),(700,870,3)]); A.save('ig/story-fon-3.jpg')
def ig4():
    A=S(64); envelope(A,540,1290,760,500,-7); goldfeather(A,850,1560,150,66); A.feather(190,1610,110,112,dark=190); A.feather(420,1640,80,80,dark=170); stars(A,[(180,930,28),(300,850,14),(880,900,22),(950,1000,12)],dots=[(760,860,3.4),(420,920,3),(130,1040,3)]); A.save('ig/story-fon-4.jpg')
def ig5():
    A=S(65); lineage(A,222,1720,650,6,127); A.line([(40,1720),(1040,1720)],wd=1.5,dark=165,over=10); stars(A,[(150,960,28),(330,900,15),(520,970,21),(730,890,15),(930,950,28)],link=True,dots=[(430,850,3.2),(640,860,3.2),(860,840,3)]); A.save('ig/story-fon-5.jpg')
def ig6():  # майже порожній, для довгого тексту
    A=S(66); moons(A,905,300,110,.5,n=5,gap=6); mountain(A,-60,470,190,1640,1800,k=.45,gap=10,gold=.3); mountain(A,330,900,620,1690,1800,col='graphite',k=.36,ang=118,gap=10); mountain(A,740,1200,960,1655,1800,k=.4,gap=10); snow(A,60,1020,1560,1720,9,(26,48)); A.line([(0,1800),(1080,1800)],wd=1.4,dark=160)
    stars(A,[(700,230,17),(160,290,20),(250,220,10)],dots=[(760,360,3),(90,380,3)]); A.save('ig/story-fon-6.jpg')
def ig7():  # темний фон
    A=S(67); m=np.ones((A.h,A.w)); A.wash(m,'indigo',1.22,var=.5,rim=0,flow=520); A.hatch(m,58,15,wd=1.1,dark=95)
    cx,cy,r=540,1260,290; d=A.circle(cx,cy,r); base=A.paper.copy(); A.img=A.img*(1-d[...,None])+base*d[...,None]; moons(A,cx,cy,r,.5,n=9,gap=9)
    sky(A,60,1020,120,880,22,rs=(14,34)); sky(A,60,1020,1620,1860,6,rs=(12,26)); sky(A,40,210,900,1600,4,rs=(12,26)); sky(A,870,1040,900,1600,4,rs=(12,26)); A.save('ig/story-fon-7.jpg')
def collagebg():  # тло колажу: картини й підписи ставить бот
    A=S(71); moons(A,872,262,104,.5,n=5,gap=6); mountain(A,-70,430,170,1722,1880,k=.45,gap=10,gold=.3); mountain(A,300,860,590,1764,1880,col='graphite',k=.36,ang=118,gap=10); mountain(A,700,1170,930,1730,1880,k=.4,gap=10); snow(A,60,1020,1690,1800,8,(24,44)); A.line([(0,1880),(1080,1880)],wd=1.4,dark=160)
    stars(A,[(690,170,18),(560,120,11),(170,170,20),(330,110,12),(1010,420,13)],dots=[(450,190,3),(760,400,3),(80,90,3),(640,300,2.6)]); A.save('collage_bg.jpg')
from concurrent.futures import ProcessPoolExecutor
if __name__=='__main__':
    which=sys.argv[1:]; J=[(globals()[f],()) for f in ('avatar','welcome','jarcard','solstice','prologue','letter','ig1','ig2','ig3','ig4','ig5','ig6','ig7','collagebg')]+[(night,(n,)) for n in range(1,13)]
    if which: J=[j for j in J if j[0].__name__ in which]
    with ProcessPoolExecutor(2) as ex:
        for f in [ex.submit(f,*a) for f,a in J]: f.result()
