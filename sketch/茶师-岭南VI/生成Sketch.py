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

from PIL import Image
asset=HERE/'素材/茶师VI展板.png';data=asset.read_bytes();iw,ih=Image.open(asset).size
ref='images/'+hashlib.sha256(data).hexdigest()+'.png'
page['name']='茶师 · 岭南新中式 VI';page['layers']=[]
def newboard(name,x,y,w,h):
 global board,current
 board=base('artboard',name,x,y,w,h);board.update(layers=[],hasBackgroundColor=True,backgroundColor=color('#F8F1E7'),includeBackgroundColorInExport=True);page['layers'].append(board);current=board
 return board
def bitmap(x,y,w,h):
 n=base('rectangle','写实效果图 / 位图素材',x,y,w,h)
 for k in ['points','fixedRadius','edited','isClosed','pointRadiusBehaviour','rectangleCornerRadii','needsConvertionToNewRoundCorners','hasConvertedToNewRoundCorners']:n.pop(k,None)
 n.update(_class='bitmap',clippingMask='{{0, 0}, {1, 1}}',fillReplacesImage=False,intendedDPI=72,image={'_class':'MSJSONFileReference','_ref_class':'MSImageData','_ref':ref})
 add(n)
newboard('00 · 完整VI效果展板',0,0,iw,ih);bitmap(0,0,iw,ih)
# Item references use independent bitmap instances and native rectangular masks.
items=[('品牌标志',420,0,710,230),('复古牛皮手提纸袋',15,70,323,535),('国风异形杯套奶茶杯',325,282,493,534),('茶师IP防漏封膜',495,315,706,520),('果糖糖浆瓶贴',707,234,815,545),('透明饮品打包袋',815,180,1115,546),('新中式木质菜单',15,550,376,940),('现萃柠檬茶主视觉',383,530,775,938),('瓦楞打包盒',805,555,1110,754),('门店饮品价目立牌',830,753,1085,997),('扫码点单亚克力立牌',111,940,268,1115),('实木桌牌',273,947,397,1118),('品牌餐巾纸',417,947,596,1124),('定制湿巾',594,973,810,1102),('茶师IP趣味贴纸',219,1121,454,1336),('茶饮集点卡',457,1128,614,1336),('打卡盖章卡',613,1128,807,1337),('迷你帆布打包袋',813,993,1119,1373),('红金品牌丝带',21,1325,809,1401)]
for i,(name,x0,y0,x1,y1) in enumerate(items):
 # Source coordinates based on 1122 x 1402 overview; rescale for source dimensions.
 sx,sy=iw/1122,ih/1402;x0*=sx;x1*=sx;y0*=sy;y1*=sy
 cropw,croph=x1-x0,y1-y0;scale=min(520/cropw,560/croph)
 newboard(f'{i+1:02d} · {name}',1250+(i%4)*720,(i//4)*850,640,770)
 text('物料名称',name,40,30,565,52,29,'#8E201B',True)
 parent=current;g=base('group','独立效果图 / 裁切蒙版',60,110,520,560);g['layers']=[];add(g);current=g
 mask=rect('可调整裁切区域',0,0,520,560,'#F8F1E7');mask['hasClippingMask']=True
 bitmap((520-cropw*scale)/2-x0*scale,(560-croph*scale)/2-y0*scale,iw*scale,ih*scale)
 current=parent;text('素材说明','效果图位图 · 可替换素材 / 不含印刷刀模',40,706,560,28,16,'#735748')
newboard('20 · 设计与生产说明',0,1550,1122,1000)
text('标题','茶师 / 岭南现萃',60,50,1000,70,46,'#8E201B',True)
text('副标题','全套物料矩阵 · 设计交接说明',60,140,1000,45,27,'#735748')
notes=[('视觉方向','岭南骑楼、花窗、花卉与茶师人物；红金、米白、牛皮纸和原木统一呈现。'),('内容结构','完整展板 + 19 个独立素材画板 + 本说明页；物料名称与说明文字可编辑。'),('图层范围','写实物料和标志来自生成展板，为嵌入位图；各物料以独立蒙版分区，可移动替换。'),('印刷准备','本文件为效果提案。生产前需重绘矢量标志、校对文字、制作刀模及出血并打样。'),('二维码说明','图中二维码为视觉示意，正式使用前替换成真实点单链接并验证扫码。'),('品牌说明','本版使用生成展板中的红圆茶师概念标识，与最初 Pepsi 参考图不同。')]
for i,(a,b) in enumerate(notes):
 y=250+i*108;text('说明标题',a,60,y,1000,35,23,'#8E201B',True);text('说明内容',b,60,y+43,1000,35,18,'#513D33')
for n in walk(page):n.pop('sharedStyleID',None)
document['do_objectID']=uid();document['currentPageIndex']=0
document['pages']=[{'_class':'MSJSONFileReference','_ref_class':'MSImmutablePage','_ref':'pages/'+page['do_objectID']}]
for k in ['layerTextStyles','layerStyles','sharedSwatches']:document[k]['objects']=[]
document['fontReferences']=[]
for k in ['colors','colorAssets','images']:document['assets'][k]=[]
meta['pagesAndArtboards']={page['do_objectID']:{'name':page['name'],'artboards':{b['do_objectID']:{'name':b['name']} for b in page['layers']}}}
output=HERE/'茶师-岭南新中式VI.sketch'
with zipfile.ZipFile(output,'w',zipfile.ZIP_DEFLATED) as z:
 for name,obj in [('document.json',document),('meta.json',meta),('user.json',{}),('pages/'+page['do_objectID']+'.json',page)]:z.writestr(name,json.dumps(obj,ensure_ascii=False))
 z.writestr(ref,data)
with zipfile.ZipFile(output) as z:
 assert z.testzip() is None
 assert ref in z.namelist()
 assert len(page['layers'])==21
print(f'{output}: 21 artboards; embedded image {iw}x{ih}; ZIP integrity passed')
