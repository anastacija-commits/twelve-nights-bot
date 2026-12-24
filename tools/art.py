import math, numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.ndimage import gaussian_filter, zoom
C=dict(graphite=(72,72,78),indigo=(92,104,126),clay=(206,172,152),ochre=(190,154,92),ice=(184,195,200),ink=(58,58,64))
def smooth(a,b,x):
    t=np.clip((x-a)/(b-a),0,1); return t*t*(3-2*t)
class Art:
    def __init__(s,w,h,seed=1):
        s.w,s.h=w,h; s.r=np.random.default_rng(seed); s.S=2
        s.yy,s.xx=np.mgrid[0:h,0:w].astype(float)
        t=gaussian_filter(s.r.standard_normal((h,w)),1.1)*2.4+gaussian_filter(s.r.standard_normal((h,w)),2.6)*5
        g=np.gradient(t); s.grain=np.clip(.5+t*.16,0,1)
        p=np.array([244,242,236])/255
        s.img=p[None,None]*(1-.034*(g[0]+g[1])[...,None])*(1-.025*s.fbm(500)[...,None])
        s.paper=s.img.copy(); s.pen=Image.new('L',(w*s.S,h*s.S),0); s.pd=ImageDraw.Draw(s.pen)
    def noise(s,sc):
        a=s.r.standard_normal((int(s.h/sc)+4,int(s.w/sc)+4))
        b=zoom(a,(s.h/(a.shape[0]-1),s.w/(a.shape[1]-1)),order=3)[:s.h,:s.w]
        b=np.pad(b,((0,s.h-b.shape[0]),(0,s.w-b.shape[1])),mode='edge'); return np.clip(b/4.4+.5,0,1)
    def fbm(s,sc,o=5):
        t,a,n=0,1.,0.
        for _ in range(o): t=t+a*s.noise(max(sc,1.6)); n+=a; a*=.55; sc/=2.1
        return np.clip((t/n-.5)*2.1+.5,0,1)
    # форми -> маски з ледь живим краєм
    def wob(s,amp=2.2): return (s.fbm(70,4)-.5)*amp*2
    def circle(s,cx,cy,r,amp=2.2): return 1-smooth(-.9,.9,np.hypot(s.xx-cx,s.yy-cy)-r+s.wob(amp))
    def poly(s,pts,amp=1.6):
        im=Image.new('L',(s.w*2,s.h*2),0); ImageDraw.Draw(im).polygon([(x*2,y*2) for x,y in pts],fill=255)
        m=np.asarray(im.resize((s.w,s.h),Image.LANCZOS),float)/255
        e=gaussian_filter(m,3)+(s.fbm(40,4)-.5)*.16*amp; return smooth(.42,.58,e)
    def wash(s,mask,col,k=1.,var=.55,rim=.35,flow=220,grad=None):
        ab=-np.log(np.array(C[col])/255)
        d=mask*(1-var/2+var*s.fbm(flow,6))
        if grad is not None: d=d*grad
        d=d+np.clip(mask-gaussian_filter(mask,6),0,1)*2*rim*mask
        d=np.clip(d*k,0,None)*(.82+.36*s.grain)
        s.img=s.img*np.exp(-d[...,None]*ab)
    # олівець
    def line(s,pts,wd=1.5,dark=190,jit=.35,over=0,dash=None):
        pts=np.array(pts,float)
        if len(pts)==2:
            d=pts[1]-pts[0]; L=np.hypot(*d); u=d/max(L,1e-6)
            if over: pts[0]=pts[0]-u*s.r.uniform(.4,1.2)*over; pts[1]=pts[1]+u*s.r.uniform(.4,1.2)*over
            k=max(3,int(L/14)); pts=pts[0]+np.linspace(0,1,k)[:,None]*(pts[1]-pts[0])
            nn=np.array([-u[1],u[0]]); t=np.linspace(0,L,k); pts=pts+nn*(.55*np.sin(t/47+s.r.uniform(0,6)))[:,None]
        pts=pts+s.r.normal(0,jit*.45,pts.shape)
        if dash:
            seg=np.hypot(*np.diff(pts,axis=0).T); cum=np.r_[0,np.cumsum(seg)]; p=0;i=0
            while p<cum[-1]:
                q=min(p+dash[i%len(dash)],cum[-1])
                if i%2==0:
                    tt=np.linspace(p,q,4); s._seg(np.c_[np.interp(tt,cum,pts[:,0]),np.interp(tt,cum,pts[:,1])],wd,dark)
                p=q;i+=1
        else: s._seg(pts,wd,dark)
    def _seg(s,pts,wd,dark):
        S=s.S; n=len(pts)
        for i in range(n-1):
            v=int(np.clip(dark+s.r.normal(0,14),30,255))
            s.pd.line([tuple(pts[i]*S),tuple(pts[i+1]*S)],fill=v,width=max(1,round(wd*S)))
    def arc(s,cx,cy,r,a0=0,a1=360,**k):
        n=max(12,int(abs(a1-a0)*r/900)+12); a=np.radians(np.linspace(a0,a1,n)); s.line(np.c_[cx+r*np.cos(a),cy+r*np.sin(a)],**k)
    def hatch(s,mask,ang,gap,wd=1.1,dark=120,vary=.5,layer=1.):
        """штрихування: окремий шар, обрізаний маскою"""
        S=s.S; keep=s.pen,s.pd; s.pen=Image.new('L',(s.w*S,s.h*S),0); s.pd=ImageDraw.Draw(s.pen)
        ys,xs=np.where(mask>.5); cx,cy=xs.mean(),ys.mean(); R=np.hypot(xs-cx,ys-cy).max()+8
        a=math.radians(ang); u=np.array([math.cos(a),math.sin(a)]); n=np.array([-u[1],u[0]]); o=-R
        while o<R:
            h=math.sqrt(max(R*R-o*o,0)); p=-h
            while p<h:
                q=p+s.r.uniform(.5,1.1)*R; c=np.array([cx,cy])+n*(o+s.r.normal(0,gap*.14))
                tilt=s.r.normal(0,gap*.22); s._seg(np.array([c+u*p,c+u*(p+q)/2+n*tilt*.5,c+u*min(q,h)+n*tilt]),wd,dark*(1-vary*s.r.random())); p=q-s.r.uniform(0,20)
            o+=gap*s.r.uniform(.75,1.25)
        L=np.asarray(s.pen.resize((s.w,s.h),Image.LANCZOS),float)/255*mask*layer
        s.pen,s.pd=keep; s._lay(L)
    def _lay(s,L,col='ink'):
        a=np.clip(L*(1.28-.85*s.grain),0,1)[...,None]; s.img=s.img*(1-a)+np.array(C[col])/255*a
    def flush(s,col='ink'):
        s._lay(np.asarray(s.pen.resize((s.w,s.h),Image.LANCZOS),float)/255,col); s.pen=Image.new('L',(s.w*s.S,s.h*s.S),0); s.pd=ImageDraw.Draw(s.pen)
    def stitch(s,pts,step=17,ln=10,wd=2.6,col='ink',cross=0):
        """шов: окремі стібки з проколами"""
        pts=np.array(pts,float); seg=np.hypot(*np.diff(pts,axis=0).T); cum=np.r_[0,np.cumsum(seg)]; s.flush(); p=step/2
        at=lambda q:np.array([np.interp(q,cum,pts[:,0]),np.interp(q,cum,pts[:,1])])
        while p+ln<cum[-1]:
            A,B=at(p),at(p+ln); d=(B-A)/max(np.hypot(*(B-A)),1e-6); nn=np.array([-d[1],d[0]])
            if cross: m=(A+B)/2; A,B=m-nn*cross-d*cross*.28+s.r.normal(0,.8,2),m+nn*cross+d*cross*.28+s.r.normal(0,.8,2)
            s._seg(np.array([A,(A+B)/2+s.r.normal(0,.4,2),B]),wd,235)
            for Q in (A,B): s.pd.ellipse([(Q[0]-wd*.75)*s.S,(Q[1]-wd*.75)*s.S,(Q[0]+wd*.75)*s.S,(Q[1]+wd*.75)*s.S],fill=235)
            p+=step
        s.flush(col)
    def feather(s,x,y,L,ang,dark=170,bend=.16):
        a=math.radians(ang); u=np.array([math.cos(a),math.sin(a)]); n=np.array([-u[1],u[0]])
        sp=lambda t:np.array([x,y])+u*L*t+n*L*bend*math.sin(t*2.4)
        s.line([sp(t) for t in np.linspace(0,1,16)],wd=1.25,dark=dark+20,jit=.1)
        for sd in (1,-1):
            t=.2
            while t<.97:
                if s.r.random()<.93:
                    b=L*.2*math.sin(math.pi*min(1,(t-.12)/.92))**.7*s.r.uniform(.85,1.08)*(1 if sd>0 else .78); p=sp(t)
                    s.line([p,p+(u*.62+n*sd*.5)*b*.6,p+(u*1.05+n*sd*.72)*b],wd=.75,dark=dark*s.r.uniform(.55,.9),jit=.12)
                t+=2.6/L*s.r.uniform(.8,1.3)
    def leaf(s,mask,flake=.5,k=1.):
        """сусальне золото: зминання, тріщинки, нерівний край"""
        s.flush()
        e=gaussian_filter(mask,1.6)+(s.fbm(16,4)-.5)*.6*flake; m=smooth(.40,.56,e)*(mask>.02)
        a,b=s.fbm(26,4),s.fbm(9,3); crease=np.exp(-(np.abs(a-.5)/.022)**1.3); fine=np.exp(-(np.abs(b-.5)/.03)**1.3)
        m=m*(1-.8*smooth(.80,.90,s.fbm(13,4))*flake*1.4).clip(0,1)
        g=np.gradient(gaussian_filter(a,1.2)); g=np.gradient(gaussian_filter(a,4)); sheen=np.clip(.52+(g[0]*.6+g[1])*9+(s.fbm(120,3)-.5)*.55+(s.grain-.5)*.22,0,1)
        lo,md,hi=[np.array(c)/255 for c in ((158,124,70),(198,164,102),(230,208,158))]
        t=sheen[...,None]; col=np.where(t<.5,lo+(md-lo)*t*2,md+(hi-md)*(t*2-1))
        col=col*(1-.2*crease-.07*fine)[...,None]
        sh=np.clip(np.roll(gaussian_filter(m,1.6),(2,1),(0,1))-m,0,1); s.img=s.img*(1-.22*sh[...,None])
        M=(m*k)[...,None]; s.img=s.img*(1-M)+col*M
    def s_leaf(s,m):
        s.leaf(m,flake=.16)
    def strokemask(s,pts,wd):
        im=Image.new('L',(s.w*2,s.h*2),0); d=ImageDraw.Draw(im); q=[(float(x)*2,float(y)*2) for x,y in pts]
        d.line(q,fill=255,width=max(1,round(wd*2)),joint='curve'); return np.asarray(im.resize((s.w,s.h),Image.LANCZOS),float)/255
    def text(s,x,y,t,size,wt=300,col='ink',anchor='ls',track=0,alpha=.93):
        t=t.translate({1110:105,1111:239,1030:73,1031:207})   # у шрифті немає і/ї, латинські однакові
        f=ImageFont.truetype(str(__import__('pathlib').Path(__file__).resolve().parent.parent/'fonts'/'Jost.ttf'),size*2); f.set_variation_by_axes([wt])
        im=Image.new('L',(s.w*2,s.h*2),0); d=ImageDraw.Draw(im)
        if track:
            w=sum(f.getlength(c)+track*2 for c in t)-track*2; X=x*2-(w if anchor[0]=='r' else w/2 if anchor[0]=='m' else 0)
            for c in t: d.text((X,y*2),c,font=f,fill=255,anchor='ls'); X+=f.getlength(c)+track*2
        else: d.text((x*2,y*2),t,font=f,fill=255,anchor=anchor)
        L=np.asarray(im.resize((s.w,s.h),Image.LANCZOS),float)/255*alpha*(1.04-.16*s.grain)
        c=np.array(C[col] if isinstance(col,str) and col in C else (244,242,236))/255; s.img=s.img*(1-L[...,None])+c*L[...,None]
    def grade(s):
        '''яскравість +20%: середні тони світліші, колір насиченіший, папір не змінюється'''
        x=np.clip(s.img,0,1)**.85; l=x.mean(-1,keepdims=True); pap=smooth(.80,.93,l)
        return np.clip(l+(x-l)*(1.55*(1-pap)+1*pap),0,1)
    def save(s,p):
        s.flush(); Image.fromarray((s.grade()*255).astype(np.uint8)).save(p,quality=95,subsampling=0)
# --- мотиви
def moon(A,cx,cy,r,lit,seam=True,guides=True,gap=7):
    """Одне коло, дві половини: світла (Хурделиця) і темна (Хель). lit — освітлена частка 0..1, світло справа й росте від ночі до ночі."""
    disc=A.circle(cx,cy,r); k=1-2*lit   # термінатор: еліпс
    yy=np.clip((A.yy-cy)/r,-1,1); tx=cx+r*k*np.sqrt(1-yy**2)
    dark=disc*smooth(-1.2,1.2,tx-A.xx+A.wob(1.4)); light=disc*(1-dark/np.maximum(disc,1e-6)) if True else 0
    light=np.clip(disc-dark,0,1)
    A.wash(light,'clay',.42,var=.9,rim=.25,flow=r*.9)
    A.wash(dark,'indigo',1.15,var=.6,rim=.3,flow=r*.8)
    if dark.max()>.6 and (dark>.5).sum()>400:
        A.hatch(dark,58,gap,wd=1.15,dark=165,vary=.5); A.hatch(dark,112,gap*1.5,wd=1.,dark=120,vary=.6)
    ys=np.linspace(-1,1,90); tp=np.c_[cx+r*k*np.sqrt(1-ys**2),cy+r*ys]
    if guides:
        A.arc(cx,cy,r+1,0,372,wd=1.3,dark=165); A.arc(cx,cy,r*1.16,200,338,wd=.8,dark=95)
        A.line([(cx-r*1.32,cy),(cx+r*1.32,cy)],wd=.8,dark=110,dash=(26,7,4,7)); A.line([(cx,cy-r*1.32),(cx,cy+r*1.32)],wd=.8,dark=110,dash=(26,7,4,7))
    if seam: A.leaf(A.strokemask(tp,max(3.2,r*.028)),flake=.32)
    if seam: A.stitch(tp,step=r*.115,ln=r*.05,wd=max(1.6,r*.0085),cross=r*.04)

PH=[.070,.110,.160,.214,.299,.395,.5,.602,.707,.804,.889,.952]
MN=['січень','лютий','березень','квітень','травень','червень','липень','серпень','вересень','жовтень','листопад','грудень']
def rot(pts,cx,cy,a):
    a=math.radians(a); c,q=math.cos(a),math.sin(a); return [(cx+x*c-y*q,cy+x*q+y*c) for x,y in pts]
def duvet(A,cx,cy,a,deg,col='ice',k=.75,n=4):
    """Перина: квадрат, прошитий сіткою, з сирим краєм і припуском на шов"""
    P=lambda h:rot([(-h,-h),(h,-h),(h,h),(-h,h)],cx,cy,deg); m=A.poly(P(a))
    A.wash(m,col,k,var=.9,rim=.45,flow=a*.8)
    q=P(a); 
    for i in range(4): A.line([q[i],q[(i+1)%4]],wd=1.4,dark=170,over=a*.07)
    q=P(a*.91); A.stitch(q+[q[0]],step=a*.075,ln=a*.042,wd=max(1.5,a*.009))
    for i in range(1,n):
        t=-a*.91+2*a*.91*i/n
        A.line(rot([(t,-a*.91),(t,a*.91)],cx,cy,deg),wd=.9,dark=115); A.line(rot([(-a*.91,t),(a*.91,t)],cx,cy,deg),wd=.9,dark=115)
    return m
def mountain(A,x0,x1,xp,yp,yb,col='indigo',k=.55,ang=64,gap=9,gold=0):
    m=A.poly([(x0,yb),(xp,yp),(x1,yb)]); g=1-.75*smooth(yp,yb,A.yy); A.wash(m,col,k,var=.9,rim=.3,grad=g)
    r=A.poly([(xp,yp),(x1,yb),(xp+(x1-xp)*.18,yb)]); A.hatch(r,ang,gap,wd=1.,dark=125,vary=.6)
    if gold:
        g1,g2=gold,gold*.72; L=(xp+(x0-xp)*g1,yp+(yb-yp)*g1); R=(xp+(x1-xp)*g2,yp+(yb-yp)*g2); A.leaf(A.poly([(xp,yp),R,(xp+(R[0]-xp)*.35,R[1]+(L[1]-yp)*.12),(xp,yp+(L[1]-yp)*.8),L],.6),flake=.6)
    A.line([(x0,yb),(xp,yp)],wd=1.4,dark=170,over=12); A.line([(xp,yp),(x1,yb)],wd=1.4,dark=170,over=12); A.line([(xp,yp-26),(xp,yb+18)],wd=.8,dark=100,dash=(18,6,3,6))
def snow(A,x0,x1,y0,y1,n,L=(22,60),slant=-6):
    for _ in range(n):
        x,y=A.r.uniform(x0,x1),A.r.uniform(y0,y1); A.feather(x,y,A.r.uniform(*L),90+A.r.uniform(-55,55),dark=A.r.uniform(130,190),bend=A.r.uniform(-.2,.2))
def ruler(A,x0,x1,y,n=12,mark=None,h=14):
    A.line([(x0,y),(x1,y)],wd=1.1,dark=150)
    for i in range(n+1):
        x=x0+(x1-x0)*i/n; A.line([(x,y-(h if i%3==0 else h*.55)),(x,y+(h if i%3==0 else h*.0+2))],wd=1.1,dark=150)
    if mark:
        a,b=x0+(x1-x0)*(mark-1)/n,x0+(x1-x0)*mark/n; A.leaf(A.poly([(a,y-h*.6),(b,y-h*.6),(b,y+h*.6),(a,y+h*.6)],.3),flake=.3)

def goldfeather(A,x,y,L,ang):
    a=math.radians(ang); u=np.array([math.cos(a),math.sin(a)]); n=np.array([-u[1],u[0]]); q=[]
    for sd in (1,-1):
        ts=np.linspace(.16,1,18); ts=ts if sd>0 else ts[::-1]
        for t in ts: q.append(tuple(np.array([x,y])+u*L*t+n*L*.16*math.sin(t*2.4)+n*sd*L*.135*math.sin(math.pi*min(1,(t-.12)/.9))**.7))
    A.leaf(A.poly(q,.4),flake=.45); A.feather(x,y,L,ang,dark=120)

def star(A,x,y,r,rot=0):
    """чотирикутна зірка з сусального золота"""
    q=[]
    for i in range(8):
        a=math.radians(rot-90+45*i); R=r if i%2==0 else r*.2
        if i%4==2: R*=.72
        q.append((x+R*math.cos(a),y+R*math.sin(a)))
    im=Image.new('L',(A.w*3,A.h*3),0); ImageDraw.Draw(im).polygon([(a*3,b*3) for a,b in q],fill=255); return np.asarray(im.resize((A.w,A.h),Image.LANCZOS),float)/255
def stars(A,pts,link=False,dots=()):
    """pts: (x,y,r). Зірки, крапки й тонке олівцеве сузір'я"""
    if link:
        for a,b in zip(pts,pts[1:]):
            d=np.array(b[:2],float)-a[:2]; L=np.hypot(*d); u=d/L; A.line([np.array(a[:2])+u*(a[2]+5),np.array(b[:2])-u*(b[2]+5)],wd=.8,dark=105,dash=(7,6))
    m=0
    for x,y,r in pts: m=np.maximum(m,star(A,x,y,r,A.r.uniform(-5,5)))
    for x,y,r in dots: m=np.maximum(m,1-smooth(r-.7,r+.7,np.hypot(A.xx-x,A.yy-y)))
    A.s_leaf(m)
def darkstars(A,cx,cy,r,side,n):
    """золоті цятки на темній половині місяця"""
    m=0;k=0
    while k<n:
        x,y=A.r.uniform(-.86,.86),A.r.uniform(-.86,.86)
        if x*x+y*y<.74 and side(x,y):
            q=A.r.choice([.009,.012,.016])*r+.6; m=np.maximum(m,star(A,cx+x*r,cy+y*r,q*4.2) if A.r.random()<.35 else 1-smooth(q-.6,q+.7,np.hypot(A.xx-cx-x*r,A.yy-cy-y*r))); k+=1
    if n: A.s_leaf(m)
def moons(A,cx,cy,r,lit,n=9,**k):
    moon(A,cx,cy,r,lit,**k); q=1-2*lit; n=int(round(n*min(1,(1-lit)*1.5)))
    darkstars(A,cx,cy,r,lambda x,y:x<q*math.sqrt(max(0,1-y*y))-.13,n if lit<.86 else 0)
def note(A,cx,cy,w,h,deg,col,k=.6,gold=False):
    P=rot([(-w/2,-h/2),(w/2,-h/2),(w/2,h/2),(-w/2,h/2)],cx,cy,deg); m=A.poly(P,.8)
    if gold: A.leaf(m,flake=.35)
    else: A.wash(m,col,k,var=.8,rim=.4,flow=60)
    for i in range(4): A.line([P[i],P[(i+1)%4]],wd=1.1,dark=165,over=4)
    A.line(rot([(-w/2,0),(w/2,0)],cx,cy,deg),wd=.8,dark=110)
def jar(A,cx,base,w,h,notes=13,lid=True,dims=True):
    nk=w*.36; sh=base-h*.74; top=base-h*.9; e=w*.07
    body=[(cx-w/2,base-e),(cx-w/2,sh),(cx-nk,top),(cx+nk,top),(cx+w/2,sh),(cx+w/2,base-e),(cx+w/2-e,base),(cx-w/2+e,base)]
    A.wash(A.poly(body),'ice',.5,var=.9,rim=.6,flow=w*.7)
    cols=['clay','ice','indigo','clay','graphite','ice','clay']; s=w*.23
    for i in range(notes):
        r,c=divmod(i,3); x=cx+(c-1)*w*.265+A.r.uniform(-.03,.03)*w+(.05*w if r%2 else -.02*w); y=base-e-s*.5-r*h*.135+A.r.uniform(-.02,.02)*h
        note(A,x,y,s*1.15,s*.78,A.r.uniform(-28,28),cols[i%7],.55 if cols[i%7]!='indigo' else .85,gold=(i==notes-1))
    q=body
    for a,b in zip(q,q[1:]+q[:1]): A.line([a,b],wd=1.6,dark=185,over=3)
    if lid:
        L=[(cx-nk*1.12,top-h*.085),(cx+nk*1.12,top-h*.085),(cx+nk*1.12,top),(cx-nk*1.12,top)]; m=A.poly(L,.6); A.wash(m,'indigo',1.,var=.5); A.hatch(m,62,6,dark=140)
        for i in range(4): A.line([L[i],L[(i+1)%4]],wd=1.4,dark=180,over=5)
    else:
        for yy_ in (top,top-h*.07): A.line([(cx-nk,yy_),(cx+nk,yy_)],wd=1.4,dark=175,over=4)
        for sx in (-1,1): A.line([(cx+sx*nk,top),(cx+sx*nk,top-h*.07)],wd=1.4,dark=175)
    if dims:
        A.line([(cx,top-h*.17),(cx,base+h*.07)],wd=.8,dark=95,dash=(22,7,4,7)); X=cx+w*.72
        A.line([(X,top),(X,base)],wd=.9,dark=120)
        for y in (top,base): A.line([(X-9,y+6),(X+9,y-6)],wd=1.2,dark=160); A.line([(cx+w*.52,y),(X+14,y)],wd=.7,dark=85)
        A.line([(cx-w*.8,base),(cx+w*.86,base)],wd=1.2,dark=150,over=6)
def envelope(A,cx,cy,w,h,deg,col='clay',lit=.5):
    R=lambda p:rot(p,cx,cy,deg); B=R([(-w/2,-h/2),(w/2,-h/2),(w/2,h/2),(-w/2,h/2)]); A.wash(A.poly(B),col,.5,var=.9,rim=.4,flow=w*.5)
    F=R([(-w/2,-h/2),(w/2,-h/2),(0,h*.12)]); A.wash(A.poly(F),'ice',.75,var=.8,rim=.4,flow=w*.4)
    for i in range(4): A.line([B[i],B[(i+1)%4]],wd=1.5,dark=180,over=9)
    A.line([F[0],F[2]],wd=1.3,dark=170,over=7); A.line([F[1],F[2]],wd=1.3,dark=170,over=7)
    for sx in (-1,1): A.line(R([(sx*w/2,h/2),(sx*w*.08,h*.06)]),wd=.9,dark=105)
    q=R([(-w*.47,-h*.44),(-w*.47,h*.44),(w*.47,h*.44),(w*.47,-h*.44)]); A.stitch(q,step=w*.034,ln=w*.019,wd=max(1.5,w*.004))
    x,y=F[2]; moons(A,x,y,h*.19,lit,n=4,guides=False,gap=5)
def woman(A,x,yb,h,col,k,hatch=0):
    """постать у хустці: трапеція, коло, світле обличчя"""
    r=h*.088; hy=yb-h+r*1.5; W=h*.27
    L=[(-W,yb),(-W*.84,yb-h*.36),(-W*.68,yb-h*.60),(-W*.44,yb-h*.715),(-W*.2,yb-h*.75)]
    P=[(x+a,b) for a,b in L]+[(x-a,b) for a,b in L[::-1]]
    H=[(x-r*1.42,hy+r*.1),(x-r*1.12,hy-r*.95),(x-r*.45,hy-r*1.45),(x+r*.45,hy-r*1.45),(x+r*1.12,hy-r*.95),(x+r*1.42,hy+r*.1),(x+r*1.25,hy+r*1.35),(x,hy+r*2.5),(x-r*1.25,hy+r*1.35)]
    face=A.circle(x,hy+r*.12,r*.86,1.); hood=A.poly(H,.6); body=A.poly(P,.7)
    g=1-.45*smooth(yb-h*.7,yb,A.yy); A.wash(np.clip(body-hood*.0,0,1)*(1-face),col,k,var=.8,rim=.35,flow=h*.4,grad=g)
    A.wash(hood*(1-face),col,k*.75,var=.6,rim=.4,flow=h*.2); A.wash(face,'clay',.5,var=.6,rim=.3,flow=60)
    if hatch: A.hatch(A.poly([(x,yb-h*.70)]+[(x-a,b) for a,b in L[::-1]]+[(x,yb)],.5),70,8,dark=hatch)
    for a,b in zip(P,P[1:]): A.line([a,b],wd=1.2,dark=150)
    for a,b in zip(H,H[1:]+H[:1]): A.line([a,b],wd=1.1,dark=140)
    A.arc(x,hy+r*.12,r*.87,0,370,wd=1.,dark=135); return x,yb-h*.50
def lineage(A,x0,yb,h,n=6,dx=92,dy=0.0):
    hs=[]
    for i in range(n-1,-1,-1):
        t=i/(n-1); hs.append(woman(A,x0+dx*i,yb-dy*i,h*[1,.93,1.05,.96,1.08,.99][i%6],'indigo' if i<3 else 'ice',(1.05 if i==0 else .75*(1-t)+.38) if i<3 else .9-.1*i, 130 if i==0 else 0))
    hs=hs[::-1]; A.leaf(A.strokemask(hs,3.6),flake=.2); A.stitch(hs,step=26,ln=13,wd=2.2,cross=6)
