"""Génère le PDF vectoriel, le Word modifiable et le mémo oral."""
from pathlib import Path
import html, json, math, hashlib
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph, Table, TableStyle, Spacer, Image
from reportlab.graphics.shapes import Drawing, Rect, Circle, Line, String, Polygon, PolyLine
from reportlab.graphics import renderPDF, renderSVG
import pymupdf
from docx import Document
from docx.shared import Cm, Pt, RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from content import AUTHOR, DATE, TITLE, SUBTITLE, PAGES, ORAL, REFS, TEAM

HERE = Path(__file__).resolve().parent
OUT = HERE.parent
FIG = OUT/'figures'
PREVIEW = OUT/'apercus'
for dest in [FIG, PREVIEW]: dest.mkdir(parents=True, exist_ok=True)
W,H = 595.276,841.89
M = 46
CW = W-2*M
NAVY=colors.HexColor('#102D3B')
INK=colors.HexColor('#263F4A')
TEAL=colors.HexColor('#008873')
GOLD=colors.HexColor('#B97824')
MUTED=colors.HexColor('#677C88')
MINT=colors.HexColor('#EAF6F1')
LIGHT=colors.HexColor('#F3F6F7')
BORDER=colors.HexColor('#D7E3E7')
WHITE=colors.white
for name, filename in [('Lato','Lato-Regular.ttf'),('LatoBold','Lato-Bold.ttf'),('LatoItalic','Lato-Italic.ttf')]:
 pdfmetrics.registerFont(TTFont(name, '/usr/share/fonts/truetype/lato/'+filename))
pdfmetrics.registerFontFamily('Lato', normal='Lato', bold='LatoBold', italic='LatoItalic', boldItalic='LatoBold')

def text(d,x,y,s,size=10,color=INK,bold=False,anchor='middle'):
 d.add(String(x,y,s,fontName='LatoBold' if bold else 'Lato',fontSize=size,fillColor=color,textAnchor=anchor))
def arrow(d,x1,y1,x2,y2,color=TEAL,width=1.5,dash=False):
 line=Line(x1,y1,x2,y2,strokeColor=color,strokeWidth=width)
 if dash: line.strokeDashArray=[3,3]
 d.add(line)
 a=math.atan2(y2-y1,x2-x1)
 d.add(Polygon([x2,y2,x2-5*math.cos(a-.45),y2-5*math.sin(a-.45),x2-5*math.cos(a+.45),y2-5*math.sin(a+.45)],fillColor=color,strokeColor=None))
def block(d,x,y,w,h,title,sub='',fill=NAVY):
 d.add(Rect(x,y,w,h,rx=6,fillColor=fill,strokeColor=None))
 text(d,x+w/2,y+h/2+(4 if sub else -3.5),title,11,WHITE,True)
 if sub:text(d,x+w/2,y+h/2-13,sub,9,colors.HexColor('#D7ECE7'))
def node(d,x,y,title,col=NAVY,r=18):
 d.add(Circle(x,y,r,fillColor=col,strokeColor=None))
 text(d,x,y-4,title,11,WHITE,True)

def dependencies():
 d=Drawing(CW,154)
 labels=['P0 · Contrats','P1 · Réseau','P2 · Mesures','P3 · QoS','P4 · Risque','P5 · ML / gel','P6 · Remise']
 for i,t in enumerate(labels):
  x=(i%4)*130;y=91 if i<4 else 6
  d.add(Rect(x,y,112,48,rx=4,fillColor=LIGHT,strokeColor=BORDER))
  text(d,x+56,y+20,t,10,TEAL,True)
  if i<3:arrow(d,x+112,y+24,x+130,y+24)
  if 4<=i<6:arrow(d,x+112,y+24,x+130,y+24)
 arrow(d,446,91,446,68);arrow(d,446,68,56,68);arrow(d,56,68,56,54)
 return d
FIGURES={'dependencies':dependencies()}

def esc(t):return html.escape(str(t)).replace('\n','<br/>')
def style(kind='body',scale=1):
 size,lead,font,color={
  'body':(10.3,14.4,'Lato',INK),'lead':(12.2,17.2,'Lato',MUTED),'h':(12,16,'LatoBold',TEAL),
  'title':(25,29.5,'LatoBold',NAVY),'cell':(9.7,13.1,'Lato',INK),'head':(9.4,12.5,'LatoBold',WHITE),
  'small':(8.8,12.4,'Lato',MUTED),'code':(10,14.8,'Lato',NAVY),'note':(10.1,14.2,'Lato',INK)
 }[kind]
 return ParagraphStyle(kind,fontName=font,fontSize=size*scale,leading=lead*scale,textColor=color)
def para(text,kind='body',scale=1,raw=False):return Paragraph(text if raw else esc(text),style(kind,scale))
def table(headers,rows,widths,scale=1):
 data=[[para(x,'head',scale) for x in headers]]+[[para(x,'cell',scale) for x in r] for r in rows]
 t=Table(data,colWidths=[CW*w for w in widths])
 t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),NAVY),('ROWBACKGROUNDS',(0,1),(-1,-1),[WHITE,LIGHT]),('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),8),('RIGHTPADDING',(0,0),(-1,-1),8),('TOPPADDING',(0,0),(-1,-1),7*scale),('BOTTOMPADDING',(0,0),(-1,-1),7*scale),('LINEBELOW',(0,1),(-1,-1),.3,BORDER)]))
 return t
def note(text,kind='note',scale=1):
 t=Table([[para(text,kind,scale)]],colWidths=[CW])
 t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,-1),MINT if kind=='note' else LIGHT),('LINEBEFORE',(0,0),(0,-1),2.4,TEAL),('LEFTPADDING',(0,0),(-1,-1),12),('RIGHTPADDING',(0,0),(-1,-1),12),('TOPPADDING',(0,0),(-1,-1),10),('BOTTOMPADDING',(0,0),(-1,-1),10)]))
 return t
PAGE_MAP={p['key']:i+2 for i,p in enumerate(PAGES)}

def flows(blocks,scale=1):
 f=[]
 for kind,value in blocks:
  if kind in ['p','h','small']:
   f += [para(value,'body' if kind=='p' else kind,scale),Spacer(1,8*scale)]
  elif kind in ['note','code','definition']:
   f += [note(value,'note' if kind=='definition' else kind,scale),Spacer(1,11*scale)]
  elif kind=='table':
   f += [table(*value,scale),Spacer(1,11*scale)]
  elif kind=='figure':
   f += [FIGURES[value],Spacer(1,12)]
  elif kind=='capture':
   filename, caption, max_height = value
   shot = Image(str(HERE/'captures'/filename))
   ratio = min(CW/shot.imageWidth, max_height/shot.imageHeight)
   shot.drawWidth = shot.imageWidth * ratio
   shot.drawHeight = shot.imageHeight * ratio
   shot.hAlign = 'LEFT'
   f += [shot, Spacer(1,5), para(caption,'small',scale), Spacer(1,14)]
  elif kind in ['bullets','steps']:
   for i,item in enumerate(value):
    t=Table([[para('•' if kind=='bullets' else f'{i+1:02d}','h',scale),para(item,'body',scale)]],colWidths=[25,CW-25])
    t.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),0),('RIGHTPADDING',(0,0),(-1,-1),0),('TOPPADDING',(0,0),(-1,-1),0),('BOTTOMPADDING',(0,0),(-1,-1),7*scale)]))
    f.append(t)
   f.append(Spacer(1,3))
  elif kind=='toc':
   for key,label in value:
    f += [para(f'<link href="#{key}" color="#102D3B">{esc(label)}</link>  <font color="#008873">{PAGE_MAP[key]:02d}</font>','body',scale,True),Spacer(1,5)]
  elif kind=='refs':
   links=' · '.join(f'<link href="{REFS[k][1]}" color="#008873">{k} · {esc(REFS[k][0])}</link>' for k in value)
   f += [para(links,'small',scale,True),Spacer(1,6)]
  elif kind=='resources':
   for k in value:
    title,url,desc=REFS[k]
    f += [para(f'<link href="{url}" color="#008873">{k} · {esc(title)}</link>','h',scale,True),Spacer(1,3),para(desc,'body',scale),Spacer(1,11*scale)]
  elif kind=='qa':
   q,a=value
   f += [para(q,'h',scale),Spacer(1,3),para(a,'body',scale),Spacer(1,12*scale)]
 return f

def total_height(flowables):return sum(f.wrap(CW,1000)[1] for f in flowables)
def draw_flows(c,fs,y):
 for f in fs:
  _,h=f.wrap(CW,1000)
  f.drawOn(c,M,y-h)
  y-=h
 return y
def footer(c,num,total,label):
 c.setStrokeColor(BORDER);c.setLineWidth(.6);c.line(M,47,W-M,47)
 c.setFillColor(MUTED);c.setFont('Lato',8)
 c.drawString(M,32,label)
 c.drawRightString(W-M,32,f'{num:02d} / {total:02d}')
def cover(c,total):
 c.setFillColor(NAVY);c.rect(0,0,W,H,stroke=0,fill=1)
 c.setFillColor(TEAL);c.rect(M,H-78,45,5,stroke=0,fill=1)
 c.setFont('LatoBold',10);c.setFillColor(WHITE);c.drawString(M,H-110,'GROUPE 10 · PROJET 11 · RÉALISATION')
 c.setFont('LatoBold',37)
 for i,t in enumerate(['Construire.','Intégrer.','Vérifier.']):c.drawString(M,H-185-i*48,t)
 c.setFont('Lato',15);c.setFillColor(colors.HexColor('#C1D4DC'));c.drawString(M,445,'Un plan commun pour les sept membres')
 c.setFont('Lato',12)
 for y,t in [(399,'Responsabilités et interfaces'),(373,'Dépendances et points de passage'),(347,'Suivi partagé et dépôt unique')]:c.drawString(M,y,t)
 c.setFont('LatoBold',15);c.setFillColor(WHITE);c.drawString(M,236,'Remise définitive : 30 novembre 2026')
 c.setFont('Lato',10.5);c.setFillColor(colors.HexColor('#C1D4DC'));c.drawString(M,204,'Ingénierie des réseaux et protocoles · GL3')
 c.drawString(M,166,'Version 1.0 · '+DATE)
 c.drawString(M,145,'Ordre par dépendances · aucune durée imposée par tâche')
 c.setFont('Lato',8.5);c.drawString(M,42,'PDF + Google Sheet + dépôt GitHub');c.drawRightString(W-M,42,f'01 / {total:02d}')
 c.bookmarkPage('couverture');c.addOutlineEntry('Couverture','couverture',0);c.showPage()

def build_pdf(path,pages,has_cover=False):
 c=Canvas(str(path),pagesize=(W,H),pageCompression=1)
 c.setTitle(TITLE if has_cover else 'Mémo oral — Abdelaziz Mseddi')
 c.setAuthor(AUTHOR)
 c.setSubject(SUBTITLE)
 count=len(pages)+int(has_cover)
 if has_cover:cover(c,count)
 checks=[]
 for i,page in enumerate(pages):
  num=i+1+int(has_cover)
  c.setFillColor(TEAL);c.setFont('LatoBold',9.2);c.drawString(M,H-47,page['section'])
  y=H-68
  title=para(page['title'],'title');y=draw_flows(c,[title,Spacer(1,12)],y)
  y=draw_flows(c,[para(page['lead'],'lead'),Spacer(1,18)],y)
  avail=y-66
  scale=1
  fs=flows(page['blocks'],scale)
  while total_height(fs)>avail and scale>.90:
   scale=round(scale-.01,2);fs=flows(page['blocks'],scale)
  if total_height(fs)>avail:
   raise ValueError(f"Page {num} {page['key']} trop longue : {total_height(fs):.1f} > {avail:.1f}")
  bottom=draw_flows(c,fs,y)
  checks.append(dict(page=num,key=page['key'],text_scale=scale,bottom=round(bottom,2)))
  c.bookmarkPage(page['key']);c.addOutlineEntry(page['title'],page['key'],level=0)
  footer(c,num,count,'GROUPE 10 · PLAN DE RÉALISATION' if has_cover else 'ABDELAZIZ MSEDDI · MÉMO ORAL PERSONNEL')
  c.showPage()
 c.save()
 return checks

def export_figures():
 for key,d in FIGURES.items():
  renderPDF.drawToFile(d,str(FIG/(key+'.pdf')))
  renderSVG.drawToFile(d,str(FIG/(key+'.svg')))
  with pymupdf.open(FIG/(key+'.pdf')) as pdf:
   pdf[0].get_pixmap(matrix=pymupdf.Matrix(2.5,2.5),alpha=False).save(str(FIG/(key+'.png')))

def shade(cell,fill):
 pr=cell._tc.get_or_add_tcPr();e=OxmlElement('w:shd');e.set(qn('w:fill'),fill);pr.append(e)
def add_link(paragraph,label,url):
 from docx.opc.constants import RELATIONSHIP_TYPE as RT
 rel=paragraph.part.relate_to(url,RT.HYPERLINK,is_external=True)
 link=OxmlElement('w:hyperlink');link.set(qn('r:id'),rel)
 run=OxmlElement('w:r');pr=OxmlElement('w:rPr');color=OxmlElement('w:color');color.set(qn('w:val'),'008873');pr.append(color);run.append(pr)
 t=OxmlElement('w:t');t.text=label;run.append(t);link.append(run);paragraph._p.append(link)

def build_docx():
 doc=Document();sec=doc.sections[0]
 sec.page_width=Cm(21);sec.page_height=Cm(29.7)
 sec.top_margin=Cm(1.55);sec.bottom_margin=Cm(1.6);sec.left_margin=Cm(1.65);sec.right_margin=Cm(1.65)
 style=doc.styles['Normal'];style.font.name='Lato';style.font.size=Pt(10)
 style.font.color.rgb=RGBColor.from_string('263F4A');style.paragraph_format.space_after=Pt(6);style.paragraph_format.line_spacing=1.1
 for name,size,color in [('Title',31,'102D3B'),('Heading 1',24,'102D3B'),('Heading 2',12,'008873')]:
  st=doc.styles[name];st.font.name='Lato';st.font.size=Pt(size);st.font.color.rgb=RGBColor.from_string(color)
  st.paragraph_format.space_after=Pt(8)
 footer_p=sec.footer.paragraphs[0]
 footer_p.text='PROJET 11 · CONCEPTION COLLECTIVE  |  '
 field=OxmlElement('w:fldSimple');field.set(qn('w:instr'),'PAGE');footer_p._p.append(field)
 for run in footer_p.runs:run.font.size=Pt(8);run.font.color.rgb=RGBColor.from_string('677C88')
 doc.add_paragraph('GROUPE 10 · PLAN DE RÉALISATION','Subtitle')
 doc.add_paragraph('Concevoir le\nréseau émulé.','Title')
 doc.add_paragraph(TITLE,'Subtitle')
 doc.add_paragraph('SDN (Software-Defined Networking) : réseau piloté par un logiciel.')
 doc.add_picture(str(FIG/'routing.png'),width=Cm(17.5))
 doc.add_paragraph('Groupe GL3 · 7 contributions techniques','Heading 2')
 doc.add_paragraph(SUBTITLE)
 doc.add_paragraph('Version collective 1.1 · '+DATE)
 doc.add_paragraph('Choix proposés pour revue. Validation expérimentale à réaliser.')
 for page in PAGES:
  doc.add_page_break()
  doc.add_paragraph(page['section'],'Subtitle')
  doc.add_paragraph(page['title'],'Heading 1')
  lead=doc.add_paragraph(page['lead']);lead.runs[0].italic=True
  for kind,value in page['blocks']:
   if kind in ['p','h','small','note','code','definition']:
    p=doc.add_paragraph(value,'Heading 2' if kind=='h' else None)
    if kind=='small':
     for r in p.runs:r.font.size=Pt(8.7)
    if kind in ['note','code','definition']:
     pr=p._p.get_or_add_pPr();e=OxmlElement('w:shd');e.set(qn('w:fill'),'EAF6F1' if kind in ['note','definition'] else 'F3F6F7');pr.append(e)
   elif kind=='figure':doc.add_picture(str(FIG/(value+'.png')),width=Cm(17.5))
   elif kind=='table':
    headers,rows,widths=value;t=doc.add_table(rows=1,cols=len(headers));t.autofit=False
    for j,(label,frac) in enumerate(zip(headers,widths)):
     t.columns[j].width=Cm(17.5*frac);t.rows[0].cells[j].text=label;shade(t.rows[0].cells[j],'102D3B')
     for r in t.rows[0].cells[j].paragraphs[0].runs:r.bold=True;r.font.color.rgb=RGBColor(255,255,255)
    pr=t.rows[0]._tr.get_or_add_trPr();e=OxmlElement('w:tblHeader');pr.append(e)
    for i,row in enumerate(rows):
     cells=t.add_row().cells
     for j,txt in enumerate(row):
      cells[j].text=str(txt);cells[j].width=Cm(17.5*widths[j])
      if i%2:shade(cells[j],'F3F6F7')
    for row in t.rows:
     trpr=row._tr.get_or_add_trPr();e=OxmlElement('w:cantSplit');trpr.append(e)
     for cell in row.cells:
      for p in cell.paragraphs:
       p.paragraph_format.space_after=Pt(5);p.paragraph_format.space_before=Pt(5)
       for r in p.runs:r.font.size=Pt(9)
    doc.add_paragraph('')
   elif kind in ['bullets','steps']:
    for i,item in enumerate(value):doc.add_paragraph(('• ' if kind=='bullets' else f'{i+1}. ')+item)
   elif kind=='toc':
    for key,label in value:doc.add_paragraph(label+' (PDF : p. '+str(PAGE_MAP[key])+')')
   elif kind=='refs':
    p=doc.add_paragraph()
    for k in value:add_link(p,k+' · '+REFS[k][0]+'   ',REFS[k][1])
   elif kind=='resources':
    for k in value:
     title,url,desc=REFS[k];p=doc.add_paragraph();add_link(p,k+' · '+title,url);doc.add_paragraph(desc)
 doc.core_properties.title=TITLE;doc.core_properties.author=AUTHOR;doc.core_properties.subject=SUBTITLE
 doc.save(OUT/'Projet_11_Conception_Collective.docx')

def catalogue():
 hosts=[]
 for i,(name,role,switch,port) in enumerate([('h1','client','s1',1),('h2','service','s4',3),('h3','generateur','s2',3),('h4','recepteur','s4',4)],11):
  hosts.append(dict(id=name,role=role,ipv4_cidr=f'10.11.0.{i}/24',mac=f'00:00:00:00:00:{i}',interface=f'{name}-eth0',switch=switch,switch_port=port,default_gateway=None))
 switches=[dict(id=f's{i}',dpid=f'{i:016x}',openflow='1.3',fail_mode='secure') for i in range(1,5)]
 links=[]
 for key,a,ap,b,bp,cap,delay,queue,kind in [
  ('L12','s1',2,'s2',1,10_000_000,2,50,'transit'),('L24','s2',2,'s4',1,10_000_000,2,50,'transit'),
  ('L13','s1',3,'s3',1,10_000_000,5,50,'transit'),('L34','s3',2,'s4',2,10_000_000,5,50,'transit'),
  ('H1','h1',0,'s1',1,100_000_000,0,100,'access'),('H2','h2',0,'s4',3,100_000_000,0,100,'access'),
  ('H3','h3',0,'s2',3,100_000_000,0,100,'access'),('H4','h4',0,'s4',4,100_000_000,0,100,'access')]:
  endpoints=[dict(node=n,interface=f'{n}-eth{p}',port=p,dpid=f'{int(n[1:]):016x}' if n.startswith('s') else None) for n,p in [(a,ap),(b,bp)]]
  arcs=[dict(arc_id=f'{key}:{src}>{dst}',source=src,destination=dst,apply_at_egress=f'{src}-eth{port}',capacity_bps=cap,delay_ms=delay,loss_percent=0,jitter_ms=0,queue_limit_packets=queue) for src,port,dst in [(a,ap,b),(b,bp,a)]]
  links.append(dict(link_id=key,kind=kind,mtu_bytes=1500,endpoints=endpoints,directions=arcs))
 data=dict(schema_version='collective-1.1',topology_id='p11-diamond-4s4h',revision=1,status='proposed_not_deployed',author=AUTHOR,date='2026-11-13',
  controller=dict(address='127.0.0.1',tcp_port=6653,connection_mode='out-of-band',application_candidate='OS-Ken',validated_version=None),
  address_plan=dict(network='10.11.0.0/24',broadcast='10.11.0.255',ipv6_in_scope=False),
  hosts=hosts,switches=switches,links=links,
  arp_static_pairs=[['h1','h2'],['h3','h4']],
  paths=dict(A=['h1','s1','s2','s4','h2'],B=['h1','s1','s3','s4','h2'],fixed=['h3','s2','s4','h4']),
  policy=dict(default_action='drop',normal_action=False,external_data_connection=False,allowed_host_pairs=[['h1','h2'],['h3','h4']],reverse_paths_required=True,probe_rules_separate=True),
  timing=dict(run_s=300,warmup_s=30,reference_s=30,event_start_s=60,event_end_s=120,recovery_s=180),
  pending_validation=['Software versions and controller entry point','VM resources and CPU limits','qdisc hierarchy and offload settings','Rate and delay tolerances'])
 raw=json.dumps(data,ensure_ascii=False,indent=2)+'\n'
 (OUT/'topologie.proposee.json').write_text(raw,encoding='utf-8')
 digest=hashlib.sha256(raw.encode()).hexdigest()
 (OUT/'topologie.proposee.sha256').write_text(digest+'  topologie.proposee.json\n')
 return data

def validate_catalogue(data):
 assert len(data['hosts'])==4 and len(data['switches'])==4 and len(data['links'])==8
 seen=set();adj={}
 for link in data['links']:
  a,b=link['endpoints']
  for endpoint in [a,b]:
   key=(endpoint['node'],endpoint['port']);assert key not in seen;seen.add(key)
  adj.setdefault(a['node'],set()).add(b['node']);adj.setdefault(b['node'],set()).add(a['node'])
  assert len(link['directions'])==2
 for path in data['paths'].values():
  for a,b in zip(path,path[1:]):assert b in adj[a]
 assert sum([data['timing'][k] for k in ['warmup_s','reference_s','recovery_s']])+60==300

if __name__=='__main__':
 checks=build_pdf(OUT/'Groupe 10 - Coordination de réalisation.pdf',PAGES,True)
 (HERE/'layout_checks.json').write_text(json.dumps(checks,indent=2))
 print(json.dumps(dict(pages=len(PAGES)+1,minimum_scale=min(x['text_scale'] for x in checks),output=str(OUT)),ensure_ascii=False))
 with pymupdf.open(OUT/'Groupe 10 - Coordination de réalisation.pdf') as pdf:
  for i,page in enumerate(pdf):page.get_pixmap(matrix=pymupdf.Matrix(1,1),alpha=False).save(str(PREVIEW/f'page_{i+1:02d}.png'))
