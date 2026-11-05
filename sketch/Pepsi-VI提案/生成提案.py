#!/usr/bin/env python3
"""Build native, editable Sketch layers. Run from any working directory.

Uses the repository's existing validated Sketch document as a format template.
Product photos are separate replaceable bitmap layers; no page screenshot layers.
"""
from pathlib import Path
import copy, json, zipfile, uuid, hashlib, html, re

HERE = Path(__file__).resolve().parent
TEMPLATE = HERE.parent / '会员中心/会员中心.sketch'
W, H = 426, 924
GREEN, INK = '#00B95B', '#151916'
uid = lambda: str(uuid.uuid4()).upper()
clone = copy.deepcopy
with zipfile.ZipFile(TEMPLATE) as z:
    document = json.loads(z.read('document.json'))
    meta = json.loads(z.read('meta.json'))
    page = json.loads(z.read(next(n for n in z.namelist() if n.startswith('pages/') and n.endswith('.json'))))

def walk(n):
    yield n
    for c in n.get('layers', []): yield from walk(c)

templates = {}
for layer in walk(page): templates.setdefault(layer['_class'], clone(layer))
base_style = clone(templates['rectangle']['style'])
base_style['fills'] = []
base_style['borders'] = []
fill_template = clone(templates['rectangle']['style']['fills'][0])
border_template = clone(templates['shapePath']['style']['borders'][0])
image_data = {}
styles = {'text': {}, 'shape': {}}

def color(value):
    value = value.lstrip('#')
    return {'_class':'color','red':int(value[:2],16)/255,'green':int(value[2:4],16)/255,'blue':int(value[4:6],16)/255,'alpha':int(value[6:8],16)/255 if len(value)==8 else 1}

def style(fill=None, stroke=None, weight=1, gradient=None):
    s = clone(base_style); s['do_objectID'] = uid()
    if fill or gradient:
        f = clone(fill_template); f['color'] = color(fill or '#FFFFFF')
        if gradient:
            f['fillType'] = 1
            f['gradient']['from'], f['gradient']['to'] = gradient[0], gradient[1]
            f['gradient']['stops'] = [{'_class':'gradientStop','position':pos,'color':color(c)} for pos,c in gradient[2]]
        s['fills'] = [f]
    if stroke:
        b = clone(border_template); b['color'] = color(stroke); b['thickness'] = weight
        s['borders'] = [b]
    return s

def base(kind, name, x, y, w, h):
    n = clone(templates[kind]); n['do_objectID'] = uid(); n['name'] = name
    n['frame'] = {'_class':'rect','x':x,'y':y,'width':w,'height':h,'constrainProportions':False}
    n['isLocked'] = False; n['hasClippingMask'] = False; n['shouldBreakMaskChain'] = False
    n.pop('sharedStyleID',None)
    n['style'] = style()
    return n

board = base('artboard', '蓝蓝门店 · 首页', 0,0,W,H); board['layers'] = []
board['backgroundColor'] = color('#F5F6F6'); board['hasBackgroundColor'] = True
page = base('page','01 · 蓝蓝门店首页',0,0,0,0); page['layers'] = [board]
board['includeBackgroundColorInExport'] = True
board['exportOptions']['exportFormats'] = [{'_class':'exportFormat','absoluteSize':0,'fileFormat':'png','name':'@2x','namingScheme':0,'scale':2,'visibleScaleType':0}]
current = board

def group(name,x=0,y=0,w=W,h=H):
    global current
    n = base('group',name,x,y,w,h); n['layers'] = []; board['layers'].append(n); current = n
    return n

def add(n): current['layers'].append(n); return n

def rect(name,x,y,w,h,fill=None,r=0,stroke=None,weight=1,gradient=None):
    n=base('rectangle',name,x,y,w,h); n['style']=style(fill,stroke,weight,gradient)
    for p in n['points']: p['cornerRadius']=r
    n['fixedRadius']=r; return add(n)

def oval(name,x,y,w,h,fill=None,stroke=None,weight=1):
    n=base('oval',name,x,y,w,h); n['style']=style(fill,stroke,weight); return add(n)

def text(name,value,x,y,w,h,size=12,fill=INK,bold=False,align=0):
    n=base('text',name,x,y,w,h)
    attrs=clone(templates['text']['attributedString']['attributes'][0]['attributes'])
    attrs['MSAttributedStringFontAttribute']['attributes']={'name':'NotoSansCJKsc-Bold' if bold else 'NotoSansCJKsc-Regular','size':size}
    attrs['MSAttributedStringColorAttribute']=color(fill)
    attrs['paragraphStyle'].update(alignment=align,minimumLineHeight=h,maximumLineHeight=h)
    n['attributedString']={'_class':'attributedString','string':value,'attributes':[{'_class':'stringAttribute','location':0,'length':len(value.encode('utf-16-le'))//2,'attributes':clone(attrs)}]}
    n['style']['textStyle']={'_class':'textStyle','encodedAttributes':attrs,'verticalAlignment':0}
    n['glyphBounds']='{{0, 0}, {'+str(w)+', '+str(h)+'}}'
    key=(size,fill,bold,align,h)
    if key not in styles['text']:
        styles['text'][key]={'_class':'sharedStyle','do_objectID':uid(),'name':f'文字/{size}/{"粗体" if bold else "常规"}/{fill}','value':clone(n['style'])}
    n['sharedStyleID']=styles['text'][key]['do_objectID']
    return add(n)

def path(name, pts, fill=None, stroke=None, weight=1, closed=False):
    # Each point is absolute x,y or (x,y, incoming_x,incoming_y,outgoing_x,outgoing_y).
    xs=[p[0] for p in pts]; ys=[p[1] for p in pts]
    x,y=min(xs),min(ys); w,h=max(max(xs)-x,.01),max(max(ys)-y,.01)
    n=base('shapePath',name,x,y,w,h); n['style']=style(fill,stroke,weight); n['isClosed']=closed
    def norm(a,b): return '{'+str((a-x)/w)+', '+str((b-y)/h)+'}'
    n['points']=[]
    for p in pts:
        point=norm(*p[:2]); q={'_class':'curvePoint','cornerRadius':0,'cornerStyle':0,'curveMode':1,'point':point,'curveFrom':point,'curveTo':point,'hasCurveFrom':False,'hasCurveTo':False}
        if len(p)==6:
            q.update(curveMode=4,curveTo=norm(p[2],p[3]),curveFrom=norm(p[4],p[5]),hasCurveTo=True,hasCurveFrom=True)
        n['points'].append(q)
    return add(n)

def image(name,asset,x,y,w,h,r=0):
    global current
    data=(HERE/'素材'/asset).read_bytes(); digest=hashlib.sha256(data).hexdigest(); ref='images/'+digest+'.png'; image_data[ref]=data
    # Separate masking group means replacing a photo cannot affect adjacent layers.
    parent=current; n=base('group',name,x,y,w,h); n['layers']=[]; parent['layers'].append(n); current=n
    mask=rect('圆角蒙版',0,0,w,h,'#FFFFFF',r); mask['hasClippingMask']=True
    # Bitmap frame follows its source aspect ratio; clip centrally to the target.
    from PIL import Image
    with Image.open(HERE/'素材'/asset) as im: iw,ih=im.size
    scale=max(w/iw,h/ih); bw,bh=iw*scale,ih*scale
    b=base('rectangle','可替换摄影素材',(w-bw)/2,(h-bh)/2,bw,bh)
    for key in ['points','fixedRadius','edited','isClosed','pointRadiusBehaviour','rectangleCornerRadii','needsConvertionToNewRoundCorners','hasConvertedToNewRoundCorners']:
        b.pop(key,None)
    b['_class']='bitmap'; b.update(clippingMask='{{0, 0}, {1, 1}}',fillReplacesImage=False,intendedDPI=72,image={'_class':'MSJSONFileReference','_ref_class':'MSImageData','_ref':ref})
    add(b); current=parent

def plus(x,y,r=9):
    oval('加购按钮',x-r,y-r,2*r,2*r,GREEN)
    path('加号/横',[(x-4,y),(x+4,y)],stroke='#FFFFFF',weight=1.4)
    path('加号/竖',[(x,y-4),(x,y+4)],stroke='#FFFFFF',weight=1.4)

def chevron(x,y,c='#666666',s=3): path('向右箭头',[(x-s,y-s),(x,y),(x-s,y+s)],stroke=c,weight=1.2)

def cart(x,y,s=1,c='#FFFFFF'):
    def p(points): return [(x+a*s,y+b*s) for a,b in points]
    path('购物车/车框',p([(0,0),(4,0),(7,15),(20,15),(24,4),(5,4)]),stroke=c,weight=1.5*s)
    path('购物车/篮底',p([(7,15),(7,18),(20,18)]),stroke=c,weight=1.4*s)
    oval('购物车/轮一',x+7*s,y+20*s,3*s,3*s,c); oval('购物车/轮二',x+18*s,y+20*s,3*s,3*s,c)

# Proposal: original vector construction, no flattened artboards.
BLUE,RED,WHITE,NAVY='#2454A4','#EF1235','#FFFFFF','#102544'
W,H=1440,1000
page['name']='Pepsi · 畅快流动 / VI Proposal';page['layers']=[]
boards=[]
def sheet(num,title,subtitle,bg=WHITE):
    global board,current
    board=base('artboard',f'{num:02d} · {title}',((num-1)%2)*1560,((num-1)//2)*1120,W,H)
    board.update(layers=[],backgroundColor=color(bg),hasBackgroundColor=True,includeBackgroundColorInExport=True)
    page['layers'].append(board);boards.append(board);current=board
    c=WHITE if bg in [BLUE,NAVY,RED] else NAVY
    text('栏目','PEPSI  /  VISUAL IDENTITY PROPOSAL',64,38,1050,24,15,c,True)
    text('页码',f'{num:02d} / 10',1260,38,120,24,15,c)
    rect('页眉线',64,82,1312,1,c)
    text('版面标题',title,64,113,1250,65,44,c,True)
    text('版面说明',subtitle,66,190,1260,32,18,c)
    text('页脚','CONCEPT DESIGN  ·  2026     /     非官方视觉探索 · 非生产规范',64,949,1200,22,13,c)

def globe(x,y,s,mono=None):
    # White carrier preserves the wave and blue cap on coloured backgrounds.
    oval('标志 / 白色承托',x-.06*s,y-.06*s,1.12*s,1.12*s,WHITE)
    def P(ps):return [tuple([x+v*s if i%2==0 else y+v*s for i,v in enumerate(p)]) for p in ps]
    path('标志 / 红色上弧',P([(0.10,.79,.10,.79,-.17,.37),(.80,.10,.49,-.12,.80,.10),(.10,.79,.69,.53,.10,.79)]),fill=mono or RED,closed=True)
    path('标志 / 蓝色下弧',P([(.11,.82,.11,.82,.48,1.22),(.93,.23,1.14,.69,.93,.23),(.11,.82,1.04,.70,.11,.82)]),fill=mono or BLUE,closed=True)

def logo(x,y,s,c=BLUE):
    globe(x,y,s);text('字标 / 示意重建','pepsi',x-.02*s,y+1.01*s,s*1.2,s*.40,s*.35,c)

def wave(x,y,w,h,c=WHITE):
    path('辅助图形 / 流动弧',[(x,y+h*.78,x,y+h*.78,x+w*.45,y+h*.32),(x+w,y,x+w*.82,y+h*.9,x+w,y),(x+w,y+h),(x,y+h)],fill=c,closed=True)

sheet(1,'畅快流动','FLOW INTO THE MOMENT  /  以圆弧、留白与高饱和撞色，表达每一次轻松释放。',BLUE)
rect('主视觉红块',920,270,456,600,RED)
oval('主视觉白圆',971,340,350,350,WHITE)
globe(1010,380,270)
text('主标语','让快乐',64,320,850,140,108,WHITE,True)
text('主标语续','自在发生。',64,465,900,140,108,WHITE,True)
text('概念注释','A NEW WAVE OF REFRESHMENT',70,700,800,45,26,WHITE)
text('提案范围','基础识别 / 视觉语言 / 品牌触点',70,780,800,36,22,WHITE)
sheet(2,'识别核心','保留参考图的红蓝圆形、白色流线与小写字标，建立清晰而轻盈的识别。')
logo(190,300,310)
text('设计关键词','圆 / 流动 / 释放',750,320,600,70,43,BLUE,True)
for i,(a,b) in enumerate([('01  圆形凝聚','以完整轮廓构建远距离识别。'),('02  弧线连接','以向上流动的白色间隙传递动感。'),('03  红蓝对话','热烈与清爽相遇，留白让画面呼吸。')]):
 text('关键词',a,750,450+i*120,600,35,24,NAVY,True);text('释义',b,750,493+i*120,600,28,18,NAVY)
sheet(3,'标志使用规范','以图形直径 D 为参照；本页尺寸为提案建议，最终请以官方矢量母版校准。')
rect('安全区底',90,290,650,560,'#F0F4FA');logo(270,355,270)
for x in [200,610]:rect('保护区竖线',x,315,1,470,BLUE)
for y in [315,785]:rect('保护区横线',200,y,411,1,BLUE)
text('保护区注记','四周最小留白 ≥ 0.25D',225,815,520,35,23,BLUE)
text('最小尺寸标题','最小使用尺寸',850,300,450,40,30,NAVY,True)
logo(860,390,105);text('尺寸','数字端图形 ≥ 32 px\n印刷图形 ≥ 12 mm',1050,400,310,75,21,NAVY)
text('规则','保持比例与白色流线\n不拉伸、不旋转、不加投影\n复杂背景使用纯色承托区',850,630,500,125,23,NAVY)
sheet(4,'品牌色彩','屏幕端以 RGB / HEX 为准；印刷色需打样确认，不在本提案中指定 Pantone。')
for i,(c,n,hx,rgb) in enumerate([(BLUE,'清爽蓝',BLUE,'36 / 84 / 164'),(RED,'活力红',RED,'239 / 18 / 53'),(WHITE,'呼吸白',WHITE,'255 / 255 / 255')]):
 x=64+i*448;rect('色卡',x,290,416,330,c,stroke='#DEE5EF');text('色名',n,x,650,400,44,30,NAVY,True);text('色值',f'HEX  {hx}\nRGB  {rgb}',x,715,400,70,21,NAVY)
text('配色比例','推荐版面比例：蓝 60%  /  白 30%  /  红 10%  ·  可按传播场景调整',64,860,1290,38,23,BLUE)
sheet(5,'字体与信息层级','中文采用思源黑体风格，英文采用简洁无衬线；品牌字标仅作标志使用。')
text('字体样张','畅快，自有引力。',64,310,1300,130,92,BLUE,True)
text('英文字样','MAKE ROOM FOR JOY.',68,475,1300,90,64,NAVY,True)
for i,(a,b) in enumerate([('H1 / 64–108','传播主标题 · 短句与大留白'),('H2 / 30–44','分区标题 · 建立阅读节奏'),('BODY / 18–24','功能信息 · 清晰、简洁、易读')]):
 x=64+i*445;rect('分栏线',x,660,400,3,RED);text('层级名',a,x,700,410,45,28,BLUE,True);text('层级说明',b,x,770,410,35,20,NAVY)
sheet(6,'辅助图形系统','从标志的流动间隙提取弧面；作为裁切图形使用，不改变标志本身。')
for i,c in enumerate([BLUE,RED,NAVY]):
 x=64+i*448;rect('图形容器',x,300,416,440,c);wave(x,370,416,300)
 text('图形标签',['01  单弧 / 简洁','02  对比 / 活力','03  深色 / 聚焦'][i],x,785,420,42,27,NAVY,True)
sheet(7,'办公与随行触点','名片、信纸与手提袋的平面应用示意；尺寸与出血在生产阶段单独设定。','#F0F4FA')
rect('名片背面',64,300,525,290,BLUE);globe(270,338,165)
rect('名片正面',64,630,525,230,WHITE);text('姓名','Alex Chen',100,670,430,40,29,BLUE,True);text('职位信息','Brand Experience\nhello@example.com',100,737,430,65,19,NAVY)
rect('信纸',650,280,350,610,WHITE);globe(687,320,75);text('信纸抬头','A refreshing perspective.',686,450,280,35,19,BLUE,True)
for i in range(8):rect('信纸文字占位',686,530+i*28,240 if i%3 else 190,2,'#CCD6E5')
rect('手提袋',1060,440,316,420,BLUE);path('袋绳',[(1130,440),(1130,330),(1300,330),(1300,440)],stroke=NAVY,weight=9);globe(1147,525,160);text('袋面短句','CARRY THE JOY',1090,755,270,35,21,WHITE,True)
sheet(8,'包装概念','标准款与特别款的罐身平面概念；不包含营养标签、条码及法定包装信息。')
for i,(c,label) in enumerate([(BLUE,'ORIGINAL'),(WHITE,'PURE MOMENT'),(RED,'JOY EDITION')]):
 x=160+i*425;rect('罐身',x,300,260,540,c,40,stroke='#CAD2DC');rect('罐顶',x+14,284,232,24,'#C6CED9',12);rect('罐底',x+16,830,228,18,'#B8C3D1',9)
 oval('标志承托',x+39,380,182,182,WHITE);globe(x+60,400,140)
 text('包装字标','pepsi',x+48,588,200,65,45,BLUE if c==WHITE else WHITE)
 text('系列名',label,x+25,715,235,30,17,BLUE if c==WHITE else WHITE,True)
text('包装说明','330 mL  /  概念展示 · 非可直接印刷文件',64,882,1250,30,19,NAVY)
sheet(9,'户外传播','以大字、少信息与流动弧形构建可快速识别的传播画面。','#F0F4FA')
rect('海报蓝底',64,280,800,600,BLUE);wave(64,555,800,325,WHITE)
text('海报标题','此刻，\n尽兴就好。',110,340,720,210,77,WHITE,True);globe(650,677,140)
rect('竖版海报',920,280,456,600,RED);oval('白色识别圆',1040,337,210,210,WHITE);globe(1065,360,160)
text('竖版标题','OPEN\nYOUR\nMOMENT.',958,605,380,190,52,WHITE,True)
sheet(10,'数字社交与交付','建立统一的封面、活动卡片与头像，适应移动端的快速阅读。',NAVY)
for i,c in enumerate([BLUE,RED,WHITE]):
 x=64+i*448;rect('社交方图',x,300,416,416,c)
 if i==0:
  text('社交文案','今天，\n来点畅快。',x+30,350,370,150,52,WHITE,True);globe(x+260,555,110)
 elif i==1:
  oval('头像承托',x+88,360,240,240,WHITE);globe(x+118,389,180)
 else:
  text('活动信息','THE JOY\nSTARTS HERE',x+28,340,370,130,41,BLUE,True);rect('行动按钮',x+28,570,360,66,BLUE,33);text('行动文字','一起开启快乐 →',x+60,586,300,35,24,WHITE,True)
text('交付说明','10 个原生画板 / 可编辑文字与矢量 / 独立 SVG 预览 / 可重复生成脚本',64,785,1300,42,25,WHITE)
text('交付备注','参考 Logo 的人工矢量重建与字标示意；正式生产前替换为品牌官方母版。',64,855,1300,34,20,WHITE)

# Normalise multiline leading. Native text remains editable.
for n in walk(page):
 if n['_class']=='text':
  a=n['attributedString']['attributes'][0]['attributes']; lines=n['attributedString']['string'].count('\n')+1
  if lines>1:
   h=n['frame']['height']/lines;a['paragraphStyle'].update(minimumLineHeight=h,maximumLineHeight=h)
   n['style']['textStyle']['encodedAttributes']=clone(a)
  n.pop('sharedStyleID',None)
document.update(do_objectID=uid(),currentPageIndex=0,pages=[{'_class':'MSJSONFileReference','_ref_class':'MSImmutablePage','_ref':'pages/'+page['do_objectID']}])
for k in ['layerTextStyles','layerStyles','sharedSwatches']:document[k]['objects']=[]
document['fontReferences']=[]
document['assets']['colors']=[];document['assets']['colorAssets']=[];document['assets']['images']=[]
meta['pagesAndArtboards']={page['do_objectID']:{'name':page['name'],'artboards':{b['do_objectID']:{'name':b['name']} for b in boards}}}
with zipfile.ZipFile(HERE/'Pepsi-VI提案.sketch','w',zipfile.ZIP_DEFLATED) as z:
 for name,obj in [('document.json',document),('meta.json',meta),('user.json',{}),('pages/'+page['do_objectID']+'.json',page)]:z.writestr(name,json.dumps(obj,ensure_ascii=False))
# SVG preview generated from the same native layer geometry.
def css(c):return '#'+''.join(f'{round(c[k]*255):02x}' for k in ['red','green','blue'])
def xy(s):return tuple(map(float,s.strip('{}').split(',')))
def render(n):
 f=n['frame'];x,y,w,h=[f[k] for k in ['x','y','width','height']];s=n.get('style',{});fill=s.get('fills',[]);stroke=s.get('borders',[])
 attrs=f'fill="{css(fill[0]["color"]) if fill else "none"}"'
 if stroke:attrs+=f' stroke="{css(stroke[0]["color"])}" stroke-width="{stroke[0]["thickness"]}"'
 cl=n['_class']
 if cl=='text':
  a=n['attributedString']['attributes'][0]['attributes'];fs=a['MSAttributedStringFontAttribute']['attributes']['size'];c=css(a['MSAttributedStringColorAttribute']);v=n['attributedString']['string'].split('\n');lead=h/len(v)
  return ''.join(f'<text x="{x}" y="{y+i*lead+fs}" font-size="{fs}" fill="{c}" font-family="Noto Sans CJK SC, sans-serif" font-weight="{700 if "Bold" in a["MSAttributedStringFontAttribute"]["attributes"]["name"] else 400}">{html.escape(t)}</text>' for i,t in enumerate(v))
 if cl=='rectangle':return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{n.get("fixedRadius",0)}" {attrs}/>'
 if cl=='oval':return f'<ellipse cx="{x+w/2}" cy="{y+h/2}" rx="{w/2}" ry="{h/2}" {attrs}/>'
 if cl=='shapePath':
  ps=n['points'];p=xy(ps[0]['point']);d=f'M {x+p[0]*w} {y+p[1]*h}'
  for a,b in zip(ps,ps[1:]+([ps[0]] if n['isClosed'] else [])):
   end=xy(b['point']);ca=xy(a['curveFrom']);cb=xy(b['curveTo'])
   if a['hasCurveFrom'] or b['hasCurveTo']:d+=f' C {x+ca[0]*w} {y+ca[1]*h} {x+cb[0]*w} {y+cb[1]*h} {x+end[0]*w} {y+end[1]*h}'
   else:d+=f' L {x+end[0]*w} {y+end[1]*h}'
  if n['isClosed']:d+=' Z'
  return f'<path d="{d}" {attrs}/>'
 return ''.join(render(c) for c in n.get('layers',[]))
pre=HERE/'预览';pre.mkdir(exist_ok=True)
for i,b in enumerate(boards,1):
 svg=f'<svg xmlns="http://www.w3.org/2000/svg" width="1440" height="1000" viewBox="0 0 1440 1000"><rect width="1440" height="1000" fill="{css(b["backgroundColor"])}"/>'+''.join(render(c) for c in b['layers'])+'</svg>'
 (pre/f'{i:02d}.svg').write_text(svg)
(HERE/'提案总览.html').write_text('<!doctype html><meta charset="utf-8"><title>Pepsi VI 提案</title><style>body{margin:24px;background:#dde3eb;display:grid;grid-template-columns:1fr 1fr;gap:24px}img{width:100%;box-shadow:0 8px 24px #10254422}</style>'+''.join(f'<img src="预览/{i:02d}.svg">' for i in range(1,11)))
print('Created',len(boards),'artboards;',sum(1 for n in walk(page)),'native layers')
