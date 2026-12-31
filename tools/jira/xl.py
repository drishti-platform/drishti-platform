# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
import json,os,re,zipfile,collections as C
from jira_paths import OUT,IDS,RULES,scrub_words
from keys import carry
from xml.sax.saxutils import escape
m=json.load(open('model.json')); I=m['issues'];CM=m['commits'];ED=m['ED'];ek=m['ek']
ID0=len(I)
PEND_DATE=next((k['date'] for k in I if k['rel']=='2.9.11.i13'),'')
I.append(dict(id=f'DRI-{ID0+1:05d}',type='Story',sum='VaR page: one set of actions in the toolbar; the cards carry only their own Explain',desc='What if, Playground, Scenario matrix and XLSX sit once in the toolbar beside Backtest and MR cube. The VaR and ES cards keep Explain VaR and Explain ES.',epic='VAR',parent=ek['VAR'],status='Done',rel='1.5.1',date='2026-12-20',tag='v1.5.1',repo='drishti-banking',src='drishti-banking/CHANGELOG.md, release 1.5.1',commit='ca2a598b81',areas='console-plugin/banking',tests='test_var_explorer_browser.py, test_var_layout_keeps_everything.py, test_smat.py',conf='High',theme=ED['VAR'][0],target='',nc=1))
m['relinfo'].append(['drishti-banking','1.5.1','1.5.1','2026-12-20','v1.5.1','ca2a598b81'])
# index-repository work of s13 has no changelog: its stories are written here, once, with the release they ship in
for _n,(_s,_d,_a) in enumerate((('Nightly release rehearsal with a clean-room install','Every night: the release dry run, the after-publish check on the local zip and a fresh start with an empty Maven folder (release/nightly, python -m release rehearse).','release'),
        ('Patch lane for small changes','A patch release tests by risk, publishes and installs only the changed product (python -m release publish, after-publish --patch-banking).','release'),
        ('One command set for the whole release: lists, plan, dry-run, publish, after-publish, rehearse','The commit lists, the versions-and-tags table, the throwaway dry run and the checks of the published assets are one standard-library Python command set.','release'),
        ('Jira traceability workbook carries the s13 release','Stories, bugs and tasks of the s13 changelogs are in the workbook under the pending release row of platform.yaml.','docs')),2):
    I.append(dict(id=f'DRI-{ID0+_n:05d}',type='Story',sum=_s,desc=_d,epic='REL-E',parent=ek['REL-E'],status='Done',rel='s13',date=PEND_DATE,tag='s13',repo='drishti-platform',src='drishti-platform/release/README.md',commit='',areas='release',tests='tests/test_release_tools.py',conf='High',theme=ED['REL-E'][0],target='',nc=0))
# s13 work that was planned and delivered without a changelog line: (repo, epic, type, summary, detail, commit)
for _n,(_r,_e,_ty,_s,_d,_c) in enumerate((
    ('drishti-modules','REL-E','Task','SA-CVA module 0.2.0 and the Python module developer guide','sa_cva_py 0.2.0 and energy_analytics_py 0.2.0 run from Python engines named in module.yaml; the guide carries the kit and server steps.','247ad6c'),
    ('drishti-modules','MSDK','Bug','Fixed: the generated "is loaded" acceptance check asks the module\'s console page','The check asks the console page of the module\'s commands, a route that exists for catalogue modules.','942b208'),
    ('drishti-modules','DEPLOY','Bug','Fixed: the module quickstart names the Drishti folder once','The Python module guide says the server\'s commands need DRISHTI_HOME and the conformance step is given its framework folder.','8706a83'),
    ('drishti-api','AP-EXT','Task','Reference comments for 16 public API members','The hand-over and hot-memory types have a reference comment on each member (comments only).','5b002e5'),
    ('drishti','EMB','Task','Design of Drishti Events, a standalone events server','For applications on different origins; settles the overlap with the live channel.',''),
    ('drishti','QA','Task','Report browser tests wait for the chart to stop changing instead of pausing','Size, place, data and axes are waited for; every chart read waits the same way.','008a59caa4')),1000):
    I.append(dict(id=f'DRI-{ID0+_n:05d}',type=_ty,sum=_s,desc=_d,epic=_e,parent=ek[_e],status='Done',rel='s13',date=PEND_DATE,tag='s13',repo=_r,src=_r+'/git log',commit=_c,areas='',tests='',conf='High',theme=ED[_e][0],target='',nc=0))
PENDING_RELS={(r[0],r[2]) for r in m['relinfo'] if not r[3]}
fix=lambda t:scrub_words(t).replace('::',':') if '::' in t[:90] or scrub_words(t)!=t else t
for k in I: k['sum']=fix(k['sum']);k['desc']=scrub_words(k['desc'])
for c in CM: c['sub']=scrub_words(c['sub'])
dt={c['sha'][:10]:c['date'] for c in CM}
for k in I:
    if k['status']=='Done' and not k['date'] and k['rel']!='s15' and not k.get('planned') and (k['repo'],k['rel']) not in PENDING_RELS: k['date']=dt.get(k['commit'],'')
# s15 work of the repositories without a changelog (modules, index): (repo, epic, type, summary, detail, commit)
_nx=len(I)
for _n,(_r,_e,_ty,_s,_d,_c) in enumerate((
    ('drishti-modules','REL-E','Task','Every module changed since s14 carries a new patch version','Each changed catalogue module has a new patch version, with its README change line, pins and catalogue row.','1b2dbb3'),
    ('drishti-modules','ENT','Story','Public and reference tables of the modules declare rows: open','37 public and reference tables are readable by people a row rule limits; every other table stays closed to them.','408f860'),
    ('drishti-modules','ENT','Story','Watch-list entries, aliases and identifiers stay closed to people a row rule limits','Each row is, or names a part of, a listed party, so these tables are not opened.','8ce74d2'),
    ('drishti-modules','CONF','Story','Module doors declared, with acceptance proofs and PLAY measures','Every kind of the catalogue modules declares its acceptance proofs and how a menu entry picks its record; SA-CVA and SA-CCR declare PLAY measures.','b215d2e'),
    ('drishti-modules','CONF','Story','Conformance refuses a module whose Help pages link out of its package','A module ships every page its Help links to.','743c6b3'),
    ('drishti-modules','MCAT','Bug','Fixed: the large-exposures records menu entry has its own label','Each menu label names one door.','855cfa1'),
    ('drishti-platform','REL-E','Story','A part of the release proof can be deferred for named releases, and the release page says so','The PostgreSQL and Aerospike Lake stores are not re-proven in s15 and s16; the release page names it.','db67137'),
    ('drishti-platform','REL-E','Story','Rolling proof of the release on develop pushes','Test legs are proven as changes land, held back by the memory the machine has, and reused while their inputs are unchanged.','d411bef'),
    ('drishti-platform','DOCS','Task','Jira traceability workbook carries the s15 release','Stories, bugs and tasks of the s15 changelogs, with the planned work delivered in s14 and s15.','')),1):
    I.append(dict(id=f'DRI-{_nx+_n:05d}',type=_ty,sum=_s,desc=_d,epic=_e,parent=ek[_e],status='Done',rel='s15',date='',tag='s15',repo=_r,src=_r+'/git log',commit=_c,areas='',tests='',conf='High',theme=ED[_e][0],target='',nc=0))
bad=re.compile('[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]')
def col(i):
    s=''
    while i: i,r=divmod(i-1,26); s=chr(65+r)+s
    return s
class F:
    def __init__(s,f,v): s.f,s.v=f,v
def cell(r,c,v,st):
    ref=f'{col(c)}{r}'
    if isinstance(v,F): return f'<c r="{ref}" s="{st}"><f>{escape(v.f)}</f><v>{v.v}</v></c>'
    if v is None or v=='': return f'<c r="{ref}" s="{st}"/>'
    if isinstance(v,(int,float)): return f'<c r="{ref}" s="{st}"><v>{v}</v></c>'
    return f'<c r="{ref}" s="{st}" t="inlineStr"><is><t xml:space="preserve">{escape(re.sub(r'<?[\w.]+@gmail\.com>?','the owner',bad.sub("",str(v)))[:32000])}</t></is></c>'
def sheet(rows,w,head=1,filt=True,style=lambda i,r:None):
    n=max(len(r) for r in rows); x=['<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetViews><sheetView workbookViewId="0" showGridLines="0">'+(f'<pane ySplit="{head}" topLeftCell="A{head+1}" activePane="bottomLeft" state="frozen"/>' if head else '')+'</sheetView></sheetViews><sheetFormatPr defaultRowHeight="14"/><cols>'+''.join(f'<col min="{i}" max="{i}" width="{q}" customWidth="1"/>' for i,q in enumerate(w,1))+'</cols><sheetData>']
    for i,r in enumerate(rows,1):
        st=1 if i==head else (style(i,r) or 0)
        x.append(f'<row r="{i}">'+''.join(cell(i,j,v,st) for j,v in enumerate(r,1))+'</row>')
    x.append('</sheetData>'+(f'<autoFilter ref="A{head}:{col(n)}{len(rows)}"/>' if filt else '')+'<pageMargins left="0.5" right="0.5" top="0.5" bottom="0.5" header="0.3" footer="0.3"/><pageSetup orientation="landscape" fitToHeight="0"/></worksheet>'); return ''.join(x)
# permanent IDs: ids.json remembers every item and epic; new ones get the next free number
import hashlib
reg=json.load(open(IDS)) if os.path.exists(IDS) else {'items':{},'epics':{},'built':''}
reg.setdefault('keys',{})
if os.path.exists(OUT): print('Jira keys carried over from the existing workbook:',carry(reg,OUT))
new={};occ=C.Counter();old=dict(ek)
for c in m['order']: reg['epics'].setdefault(c,f"EPIC-{len(reg['epics'])+1:03d}"); ek[c]=reg['epics'][c]
nx=max([int(v[4:]) for v in reg['items'].values()] or [0])
for k in I:
    b='|'.join(['plan',k['repo'],'',k['type'],k['sum']] if k.get('planned') else ['done',k['repo'],k['rel'],k['type'],k['sum']]); occ[b]+=1; b+=f'|{occ[b]}'
    if b not in reg['items'] and k['status']!='To Do' and not k.get('planned'):          # a section that said "Unreleased" and now carries its release: the item keeps its id
        a_=b.replace('|'+k['rel']+'|','|Unreleased|',1)
        if a_ in reg['items']: reg['items'][b]=reg['items'][a_]                    # the old key stays: a key of the register is never removed
    if b not in reg['items']: nx+=1; reg['items'][b]=f'DRI-{nx:05d}'
    new[k['id']]=reg['items'][b]
for k in I: k['parent']=new.get(k['parent']) or ek[k['epic']]; k['id']=new[k['id']]
for c in CM: c['item']=', '.join(new[z] for z in c['item'].split(', ') if z)
order=m['order']; byE=C.defaultdict(list); kids=C.defaultdict(list)
for k in I: (kids[k['parent']] if k['type']=='Sub-task' else byE[k['epic']]).append(k)
H=['Item ID','Jira key','Issue type','Parent ID','Epic','Summary','Description','Status','Target sprint','Theme','Released in','Release date','Git tag','Repository','Changelog commit','Linked commits','Code areas (changelog commit)','Tests (changelog commit)','Source','Epic match']
J=[H];ex=lambda k:[k['id'],'',k['type'],k['parent'],ED[k['epic']][1],k['sum'],k['desc'],k['status'],k['target'],k['theme'],k['rel'],k['date'],k['tag'],k['repo'],k['commit'],k['nc'] or '',k['areas'],k['tests'],k['src'],k['conf']]
epr=[['Epic ID','Jira key','Theme','Epic','What it covers','Items','Done','To do','Stories','Bugs','Tasks','Sub-tasks','First release date','Latest release date']]
ALL=len(I)+len(order)+1
for i,c in enumerate(order,2):
    t,n,d=ED[c]; L=[k for k in I if k['epic']==c]; dd=sorted(k['date'] for k in L if k['date']); q=lambda f,v:sum(k[f]==v for k in L)
    J.append([ek[c],'','Epic','',n,n,d,'In progress' if q('status','To Do') and q('status','Done') else 'Done' if q('status','Done') else 'To Do','',t]+['']*8+['Epics sheet',''])
    for k in sorted(byE[c],key=lambda k:(k['status']!='Done',k['date'],k['id'])):
        J.append(ex(k)); J+= [ex(s) for s in kids[k['id']]]
    a=lambda x,v:F(f"COUNTIFS('Jira items'!$E$2:$E${ALL},$D{i},'Jira items'!${x}$2:${x}${ALL},\"{v}\")",0)
    row=[ek[c],'',t,n,d,F(f'G{i}+H{i}',len(L))]+[F(a(x,v).f+("-('Jira items'!$A$1=\"\")" if 0 else ''),q(f,v)) for x,f,v in (('H','status','Done'),('H','status','To Do'),('C','type','Story'),('C','type','Bug'),('C','type','Task'),('C','type','Sub-task'))]+[dd[0] if dd else '',dd[-1] if dd else '']
    # the epic row itself is excluded from status counts
    for z in (6,7): 
        v='Done' if z==6 else 'To Do'; row[z]=F(f"COUNTIFS('Jira items'!$E$2:$E${ALL},$D{i},'Jira items'!$H$2:$H${ALL},\"{v}\",'Jira items'!$C$2:$C${ALL},\"<>Epic\")",row[z].v)
    epr.append(row)
assert len(J)==ALL,(len(J),ALL)
rk={'Paused':9,'S13':0,'S14':1,'S14 or later':2,'S15':3,'S16':4,'S17':5,'S18 or later':6,'After the S14 design':7,'Later':8}
PL=[['Item ID','Jira key','Target sprint','Theme','Epic','Issue type','Feature','Detail','Repository','Source']]+[[k['id'],'',k['target'],k['theme'],ED[k['epic']][1],k['type'],k['sum'],k['desc'],k['repo'],k['src']] for k in sorted([k for k in I if k['status']=='To Do'],key=lambda k:(rk.get(k['target'],9),k['theme'],k['id']))]
INV=[['Feature ID','Kind','Feature','What it does','Epic ID','Epic','Repository','Source']]+[[f'FEAT-{i:04d}',v[0],v[1],v[2],ek[v[5]],ED[v[5]][1],v[3],v[4]] for i,v in enumerate(m['inv'],1)]
rc=C.Counter((k['repo'],k['rel']) for k in I if k['status']=='Done'); 
RL=[['Repository','Release','Release date','Git tag','Tag commit','Items']]; q=len(RL)
for i,(rp,h,n,d,t,s) in enumerate(sorted(m['relinfo'],key=lambda r:(r[0],r[3]),reverse=False),2): RL.append([rp,n,d,t,s,rc[rp,n]])
COM=[['Commit','Date','Repository','Commit message','First release tag','Epic ID','Epic','Linked item','How it was linked','Code areas','Files','Test files']]+[[c['sha'][:10],c['date'],c['repo'],scrub_words(c['sub'])[:300],c['rel'],ek[c['epic']],ED[c['epic']][1],c['item'],c['how'],c['areas'],c['nf'],len(c['tests'])] for c in sorted(CM,key=lambda c:c['date'],reverse=True)]
cnt=lambda s,c,v,n:F(f"COUNTIF('{s}'!{c}2:{c}{n},\"{v}\")",sum(1 for r in {'Jira items':J}[s][1:] if r[2 if c=='C' else 7]==v))
R=[['Drishti: Jira traceability workbook'],['Built 31 December 2026 from the repositories at the tags of the released versions, the s15 release as it stands before its tags, and the forward plan.'],[''],
['Contents','Rows','What it holds'],
['Epics',F(f"COUNTA(Epics!A2:A{len(epr)})",len(epr)-1),'Capability areas, grouped by theme, with counts'],
['Jira items',F(f"COUNTA('Jira items'!A2:A{len(J)})",len(J)-1),'Every epic with its stories, bugs, tasks and sub-tasks beneath it: released work and planned work'],
['Planned features',F(f"COUNTA('Planned features'!A2:A{len(PL)})",len(PL)-1),'What is still to be built, by target sprint (the same items as in Jira items)'],
['Current features',F(f"COUNTA('Current features'!A2:A{len(INV)})",len(INV)-1),'What the product holds today: endpoints, commands, functions, modules, fragments, libraries, guides'],
['Releases',F(f"COUNTA(Releases!A2:A{len(RL)})",len(RL)-1),'Every changelog release with its tag'],
['Commits',F(f"COUNTA(Commits!A2:A{len(COM)})",len(COM)-1),'Every change in git, with its release, epic and linked item'],[''],
['Items by type','Rows','']]+[[v,cnt('Jira items','C',v,len(J)),''] for v in ('Epic','Story','Bug','Task','Sub-task')]+[[''],['How to use it','',''],
['1. Jira key','','Empty until you paste the key Jira gives each item or epic. Rebuilding the workbook carries every filled key over.'],
['2. Import','','Save Jira items as CSV. Map Item ID to Work item ID and Parent ID to Parent; Summary, Issue type, Description and Status map by name.'],
['3. Trace','','From an item: Released in, Git tag, Changelog commit, Tests. From a commit: Linked item. Filter Commits by Linked item for the reverse.'],[''],
['What to know','',''],
['Epic match','','Epics were assigned by keyword rules and not read one by one. High, Medium and Low say how strong the match was: review Low first.'],
['Linked commits','','"Exact" means the commit wrote that changelog entry. "Suggested by wording" is a text match and needs a check. A blank means no good match.'],
['Changelog commit','','The commit that last wrote the entry. It can be a documentation commit rather than the code change.'],
['Status','','Done: in a released changelog. To Do: planned. "Later" has no sprint yet.'],
['Release dates','','The date of the git tag. Where a release has no tag: the changelog date, else the commit date.'],
['History','','Commits copied when a repository was split are listed once. Dates and versions come from git.']]
def S(name):
    ts={'Epic':2,'Bug':4,'Sub-task':5}
    if name=='J': return lambda i,r:ts.get(r[2],3)
    if name=='R': return lambda i,r:6 if i==1 else 1 if r[0] in('Contents','Items by type','How to use it','What to know') else 3
    return lambda i,r:3
for _t in (epr,J,PL):
    for _r in _t[1:]: _r[1]=reg['keys'].get(_r[0],'')
SH=[('Read me',sheet(R,[24,10,120],0,False,S('R'))),('Epics',sheet(epr,[11,11,24,42,70,8,8,8,8,8,8,10,16,17],1,True,S('E'))),('Jira items',sheet(J,[12,11,11,12,34,70,80,11,18,24,13,12,18,20,14,10,40,40,38,10],1,True,S('J'))),('Planned features',sheet(PL,[12,11,20,24,36,11,64,90,20,40],1,True,S('P'))),('Current features',sheet(INV,[11,22,60,90,11,36,22,50],1,True,S('P'))),('Releases',sheet(RL,[24,16,14,22,14,8],1,True,S('P'))),('Commits',sheet(COM,[12,12,24,100,20,11,36,24,34,60,7,9],1,True,S('P')))]
fnt=lambda sz,b='',c='FF1F2937':f'<font>{b}<sz val="{sz}"/><color rgb="{c}"/><name val="Arial"/></font>'
fill=lambda c:f'<fill><patternFill patternType="solid"><fgColor rgb="{c}"/></patternFill></fill>'
xf=lambda f,g,b=1,w=0:f'<xf numFmtId="0" fontId="{f}" fillId="{g}" borderId="{b}" xfId="0" applyFont="1" applyFill="1" applyAlignment="1"><alignment vertical="top"{" wrapText=\"1\"" if w else ""}/></xf>'
sty='<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><fonts count="6">'+fnt(10)+fnt(10,'<b/>','FFFFFFFF')+fnt(10,'<b/>')+fnt(10,'','FFB42318')+fnt(9,'','FF6B7280')+fnt(16,'<b/>')+'</fonts><fills count="4"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'+fill('FF1E3A5F')+fill('FFDCE6F2')+'</fills><borders count="2"><border><left/><right/><top/><bottom/><diagonal/></border><border><left/><right/><top/><bottom style="hair"><color rgb="FFD1D5DB"/></bottom><diagonal/></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="7">'+xf(0,0,0)+xf(1,2)+xf(2,3)+xf(0,0)+xf(3,0)+xf(4,0)+xf(5,0,0)+'</cellXfs></styleSheet>'
out=str(OUT); os.makedirs(os.path.dirname(out),exist_ok=True)
ns='http://schemas.openxmlformats.org/'
with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
    z.writestr('[Content_Types].xml',f'<?xml version="1.0" encoding="UTF-8"?><Types xmlns="{ns}package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'+''.join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' for i in range(1,len(SH)+1))+'</Types>')
    z.writestr('_rels/.rels',f'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="{ns}package/2006/relationships"><Relationship Id="rId1" Type="{ns}officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
    dn=''.join(f'<definedName name="_xlnm._FilterDatabase" localSheetId="{i}" hidden="1">\'{n}\'!$A$1:${col(len(r[0]))}${len(r)}</definedName>' for i,(n,r) in enumerate([('Epics',epr),('Jira items',J),('Planned features',PL),('Current features',INV),('Releases',RL),('Commits',COM)],1))
    z.writestr('xl/workbook.xml',f'<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="{ns}spreadsheetml/2006/main" xmlns:r="{ns}officeDocument/2006/relationships"><sheets>'+''.join(f'<sheet name="{n}" sheetId="{i}" r:id="rId{i}"/>' for i,(n,_) in enumerate(SH,1))+f'</sheets><definedNames>{dn}</definedNames><calcPr calcId="191029" fullCalcOnLoad="1"/></workbook>')
    z.writestr('xl/_rels/workbook.xml.rels',f'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="{ns}package/2006/relationships">'+''.join(f'<Relationship Id="rId{i}" Type="{ns}officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in range(1,len(SH)+1))+f'<Relationship Id="rId99" Type="{ns}officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>')
    z.writestr('xl/styles.xml',sty)
    for i,(_,x) in enumerate(SH,1): z.writestr(f'xl/worksheets/sheet{i}.xml',x)
reg['built']=hashlib.sha256(open(out,'rb').read()).hexdigest(); json.dump(reg,open(IDS,'w'),indent=0)
print(out,os.path.getsize(out)//1024,'KB',[len(x)-1 for x in (epr,J,PL,INV,RL,COM)])
txt=json.dumps([J,PL,INV,COM]); print({w:len(re.findall(w,txt)) for w in [re.escape(w) for w,_ in RULES]+[r'/home/','@gmail']})
import random; random.seed(5)
_pool=[r for r in J if r[2] in('Story','Bug')]
for r in random.sample(_pool,min(12,len(_pool))): print(r[4][:34],'|',r[5][:80],'|',r[19])
