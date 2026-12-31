# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
import json,re,subprocess,os,math,glob,collections
from classify import classify
from epics import T,P
from planned import A,DELIVERED
from jira_paths import SRC; R=str(SRC); C=collections
sh=lambda *a:subprocess.run(a,capture_output=True,text=True,errors='replace').stdout
D=json.load(open('items.json')); items=D['items']
ED={c:(t,n,d) for c,t,n,d,_ in T}; ED.update({c:(t,n,d) for c,t,n,d,_,r in P})
clean=lambda s:re.sub(r'\s+',' ',re.sub(r'\[([^\]]+)\]\([^)]*\)',r'\1',s).replace('**','').replace('`','').replace('\\*','*')).strip()
def short(t,n=200):
    t=clean(t).strip(' .:;'); return t if len(t)<=n else t[:n-3].rsplit(' ',1)[0]+'...'
# --- releases
relinfo={}
# a changelog section that says "Unreleased" or "(unreleased)" belongs to the pending row of platform.yaml: its tag and version for that repository
def pending():
    y=open(f'{R}/drishti-platform/platform.yaml',encoding='utf-8').read(); m=re.search(r'^releases:\n(.*?)(?=^\S)',y,re.M|re.S) or re.search(r'^releases:\n(.*)',y,re.M|re.S)
    row=re.search(r'^  ([\w.]+):\n    status: pending\n    date: (\S+)\n(.*?)(?=^  \S|\Z)',m.group(1),re.M|re.S)
    if not row: return {}
    keys={'tools':'drishti-tools','math':'drishti-math','rachana':'drishti-rachana','lake':'drishti-lake','elements':'drishti-elements','api':'drishti-api','ai':'drishti-ai',
          'engines':'drishti-platform-engines','risk':'drishti-risk','drishti':'drishti','genui':'drishti-genui-sample','banking':'drishti-banking','genomics':'drishti-genomics','rupaka':'drishti-rupaka','events':'drishti-events'}
    out={}
    for k,v in re.findall(r'^    (\w+): (v\S+)$',row.group(3),re.M):
        if k in keys: out[keys[k]]=(v[1:].replace('.i_','.i'),'' if row.group(2)=='unreleased' else row.group(2),v)
    return out
PENDING=pending()
TOP={}
for _r,_h,_n in D['rel']:
    TOP.setdefault(_r,_h)           # only the first section of a changelog is the pending one; older "Unreleased" headings are history
def rel_of(repo,h2):
    if (repo,h2) in relinfo: return relinfo[repo,h2]
    if re.match(r'(?i)unreleased|.*\(unreleased\b',h2) and repo in PENDING and h2==TOP.get(repo):
        n,d,tg=PENDING[repo]; relinfo[repo,h2]=(n,d,tg,''); return relinfo[repo,h2]
    tg={t['tag']:t for t in D['tags'][repo]}
    m=re.search(r'`(v[^`]+)`',h2) if repo=='drishti' else None
    v=re.match(r'v?([0-9][\w.]*)',h2); cand=[]
    if m: cand.append(m.group(1))
    if v:
        x=v.group(1).rstrip('.'); cand+=['v'+x,x,'v'+x.replace('.i','.i_')]
    t=next((tg[c] for c in cand if c in tg),None)
    d=re.search(r'\((\d{4}-\d\d-\d\d)',h2)
    name=(v.group(1).rstrip('.') if v else re.split(r'[(:]',h2)[0].strip())
    r=(name,t['date'] if t else (d.group(1) if d else ''),t['tag'] if t else '',(t['c'] or t['o'])[:10] if t else '')
    relinfo[repo,h2]=r; return r
# --- commits
REPOS='drishti drishti-rachana drishti-elements drishti-lake drishti-risk drishti-math drishti-platform-engines drishti-rupaka drishti-banking drishti-genomics drishti-genui-sample drishti-api drishti-ai drishti-tools drishti-events drishti-modules drishti-platform drishti-publication'.split()
commits=[];seen=set();by={}
for repo in REPOS:
    p=f'{R}/{repo}'; first={}
    for t in D['tags'][repo]:
        prev=[ '^'+x['tag'] for x in D['tags'][repo][:D['tags'][repo].index(t)]]
        for s in sh('git','-C',p,'rev-list',t['tag'],*prev[-40:]).split(): first.setdefault(s,t['tag'])
    log=sh('git','-C',p,'log','--no-merges','--name-only','--format=%x01%H%x02%aI%x02%s')
    for b in log.split('\x01')[1:]:
        h,_,f=b.partition('\n'); s,d,sub=h.split('\x02',2); fs=[x for x in f.split('\n') if x.strip()]
        k=(d,sub)
        ar=C.Counter('/'.join(x.split('/')[:-1][:3]) or '(root)' for x in fs)
        c=dict(repo=repo,sha=s,date=d[:10],sub=sub,rel=first.get(s,'(after the last tag)'),areas=', '.join(a for a,_ in ar.most_common(3)),nf=len(fs),tests=[x.split('/')[-1] for x in fs if re.search(r'(^|/)(test_[^/]*\.py|[^/]*(Test|IT)\.java|[^/]*\.test\.m?js)$',x)])
        by[s]=c
        if k in seen: continue
        seen.add(k); commits.append(c)
# --- issues
issues=[];n=0
def add(**k):
    global n; n+=1; k['id']=f'DRI-{n:05d}'; issues.append(k); return k['id']
used=C.Counter(); prep=[]
for x in items:
    if re.match(r'(Part of Drishti|Known items of|Upgrade:|When you upgrade)',x['title']): continue
    code,sc=classify(x['repo'],x['title'],x['body'],x['h3'])
    t=x['title']; b=t+' '+x['body'][:120]
    ty='Bug' if re.match(r'(Fixed|Fix|Fixes)\b',t) or re.search(r'\((a leak )?fixed\)',t) else 'Task' if re.match(r'(Docs?|Tests?|Drill|Build|Plan|Design|Decks?|Proof|Measured|Soak|Documentation|Version|Tutorial \d+ pict)\b',t,re.I) or code in('QA','DOCS','REL-E','PLAN','EL-DOC','RA-DOC','LK-DOC','MA-DOC') else 'Story'
    prep.append((x,code,sc,ty)); used[code]+=1
pl=[]
for l in A.split('\n'):
    e,ty,s,d,tg=l.split('|'); pl.append((e,ty,s,d,tg,'Sprint plan and roadmap'))
def bullets(f,repo,src,sec=None):
    t=open(f'{R}/{f}').read(); h=''
    for m in re.finditer(r'^## (.+)$|^- \*\*(.+?)\*\*((?:.|\n(?!- |\n|#))*)|^(\d)\. \*\*(.+?)\*\*((?:.|\n(?!\d\. |\n|#))*)|^\*\*(.+?)\*\*((?:.|\n(?!\n|\*\*|#))*)',t,re.M):
        if m.group(1): h=clean(m.group(1)); continue
        a=m.group(2) or m.group(5) or m.group(7); b=clean((m.group(3) or m.group(6) or m.group(8) or ''))
        if repo=='drishti-rachana' and re.match(r'(Speed as|The language in)',a): pass
        s=clean(a).strip('. :'); code,_=classify(repo,s,b,h)
        if len(s)>3: pl.append((code,'Story',s if len(s)>14 else f'{s}: '+short(b,90),b,'Later (not scheduled)',src+(', '+h if h else '')))
bullets('drishti-banking/docs/UNDER_CONSTRUCTION.md','drishti-banking','Banking: under construction')
bullets('drishti-elements/docs/ROADMAP.md','drishti-elements','Elements roadmap')
bullets('drishti-rachana/docs/ROADMAP.md','drishti-rachana','Rachana roadmap')
bullets('drishti-ai/docs/ROADMAP.md','drishti-ai','AI library roadmap')
for m in re.finditer(r'^\| \*\*([\w-]+)\*\*: (.+?) \| (\w+) \|',open(f'{R}/drishti/docs/admin/UNDER_CONSTRUCTION.md').read(),re.M):
    b=clean(m.group(2)); s=re.split(r'[:;(]',b)[0].strip(); c,_=classify('drishti',m.group(1).replace('-',' ')+' '+s,b); pl.append((c,'Story',short(s,150),b,'Later (not scheduled)','Framework: under construction'))
for m in re.finditer(r'\{id: (\w+),(.*?)about: "(.*?)"',open(f'{R}/drishti-modules/catalogue.yaml').read()):
    if 'state: planned' in m.group(2): pl.append(('MCAT','Story','Module: '+m.group(1).replace('_',' '),m.group(3),'Later (not scheduled)','Module catalogue'))
for m in re.finditer(r'^## (.+)\n+((?:.+\n)+)',open(f'{R}/drishti-lake/docs/ROADMAP.md').read(),re.M): 
    if not re.search('not planned|Open items',m.group(1)): pl.append(('LK-STORE','Story',clean(m.group(1)),clean(m.group(2)),'Later (not scheduled)','Lake roadmap'))
for p_ in pl: used[p_[0]]+=1
order=[c for c in ED if used[c]]; ek={}
for i,c in enumerate(order,1): ek[c]=f'EPIC-{i:03d}'
subj=[]
for x,code,sc,ty in prep:
    r=rel_of(x['repo'],x['h2']); cm=by.get(x['commit']) or {}
    i=add(type=ty,sum=short(x['title']),desc=x['body'][:1500],epic=code,parent=ek[code],status='Done',rel=r[0],date=r[1],tag=r[2],repo=x['repo'],src=f"{x['repo']}/CHANGELOG.md, line {x['line']}",commit=(x['commit'] or '')[:10],areas=cm.get('areas',''),tests=', '.join(cm.get('tests',[])[:4]),conf='High' if sc>=6.5 else 'Medium' if sc>=3 else 'Low',theme=ED[code][0],target='')
    subj.append((i,x['repo'],x['title']+' '+x['body'][:400],r[1],code)); 
    if x['commit']: C
    x['jid']=i
    kids=[(s['title'],s['body'],s['line'],s['commit'],'Sub-task') for s in x['subs']]
    for m in re.finditer(r'(?:^|(?<=[.)] ))(Tests?|Docs?|Documentation|Measured|Settings?|Server|Console)( \([^)]*\))?: ([^.]{15,}(?:\.(?! )[^.]*)*)',x['body']):
        if m.start()>0: kids.append((m.group(1)+': '+m.group(3),m.group(0),x['line'],x['commit'],'Sub-task'))
    for t,b,l,c,k in kids: add(type=k,sum=short(t),desc=b[:1000],epic=code,parent=i,status='Done',rel=r[0],date=r[1],tag=r[2],repo=x['repo'],src=f"{x['repo']}/CHANGELOG.md, line {l}",commit=(c or '')[:10],areas='',tests='',conf='',theme=ED[code][0],target='')
rp=lambda c:next((r for a,_,_,_,_,r in P if a==c),'drishti-banking' if ED[c][0]=='Risk and capital' else 'drishti-modules' if c in('MCAT','MSDK') else 'drishti')
pk=[]
for e,ty,s,d,tg,src in pl:
    r=DELIVERED.get(s,'')
    pk.append(add(type=ty,sum=short(s),desc=d[:1500],epic=e,parent=ek[e],status='Done' if r else 'To Do',rel=r,date='2026-12-30' if r=='s14' else '',tag=r,repo=rp(e),src=src,commit='',areas='',tests='',conf='',theme=ED[e][0],target=tg,planned=True))
# --- link commits to items
tok=lambda s:[w for w in re.findall(r'[a-zA-Z][a-zA-Z0-9_]{2,}',s.lower()) if w not in STOP]
STOP=set('the and for with from that this its are was not one new now into every each all can has have docs test tests fixed added changed drishti merge'.split())
df=C.Counter(); docs=[]
for i,repo,tx,dt,code in subj:
    v=C.Counter(tok(tx)); docs.append((i,repo,dt,code,v)); df.update(v.keys())
N=len(docs); idf={w:math.log(N/(1+k)) for w,k in df.items()}; inv=C.defaultdict(list)
for j,(i,repo,dt,code,v) in enumerate(docs):
    nr=math.sqrt(sum((min(q,2)*idf[w])**2 for w,q in v.items())) or 1
    for w,q in v.items():
        if idf[w]>1.5: inv[w].append((j,min(q,2)*idf[w]/nr))
exact={}
for x,_,_,_ in prep: exact.setdefault(x['commit'],[]).append(x['jid'])
code_of={k['id']:k['epic'] for k in issues}; links=C.Counter()
for c in commits:
    e=exact.get(c['sha'])
    if e: c['item']=', '.join(e[:6]);c['how']='Exact: the commit wrote the changelog entry'; c['epic']=code_of[e[0]]
    else:
        w=set(tok(c['sub'])); nq=math.sqrt(sum(idf.get(t,8)**2 for t in w)) or 1; sc=C.Counter()
        for t in w:
            for j,g in inv.get(t,()): 
                if docs[j][1]==c['repo']: sc[j]+=g*idf[t]/nq
        best=None
        for j,s in sc.most_common(12):
            if not docs[j][2] or c['date']<=docs[j][2]: best=(j,s);break
        if best and best[1]>=.22 and len(w)>2: c['item']=docs[best[0]][0];c['how']=f"Suggested by wording ({best[1]:.2f})";c['epic']=docs[best[0]][3]
        else: c['item']='';c['how']='';c['epic'],_=classify(c['repo'],c['sub'],c['areas'])
        if c['epic'] not in ek: c['epic']=order[0]
    for z in filter(None,c['item'].split(', ')): links[z]+=1
for k in issues: k['nc']=links[k['id']]
# --- inventory
inv2=[]
def feat(kind,name,about,repo,src,epic=None):
    name=clean(name);about=clean(about)
    if name: inv2.append((kind,name[:200],about[:400],repo,src,epic or classify(repo if repo in('drishti-elements','drishti-rachana') else 'drishti',name,about)[0]))
f='drishti/docs/guides/API_REFERENCE.md'; h=''; su=set()
for l in open(f'{R}/{f}'):
    if l.startswith('#'): h=clean(l.lstrip('# '))
    m=re.match(r'\| `?(GET|POST|PUT|DELETE|PATCH)`? \| `([^`]+)` \|(.*)\|\s*$',l)
    if m and (m.group(1),m.group(2)) not in su: su.add((m.group(1),m.group(2))); feat('REST endpoint',m.group(1)+' '+m.group(2),m.group(3)+' ['+h+']','drishti',f)
f='drishti/docs/guides/FUNCTIONS.md'
for l in open(f'{R}/{f}'):
    m=re.match(r'\| `([\w.]+)` \| ([^|]*)\|[^|]*\| ([^|]*)\|',l)
    if m: feat('Expression function',m.group(1)+'('+clean(m.group(2))+')',m.group(3),'drishti',f,'FUNC')
f='drishti/docs/guides/COMMAND_CATALOG.md'
for l in open(f'{R}/{f}'):
    m=re.match(r'\| `([^`]+)` \|(.*)\|',l)
    if m: feat('Command',m.group(1),m.group(2).replace('|',' - '),'drishti',f)
f='drishti/docs/guides/CLI_REFERENCE.md'; su=set()
for m in re.finditer(r'drishti\.py ([a-z][a-z-]*(?: [a-z][a-z-]+)?)',open(f'{R}/{f}').read()):
    if m.group(1) not in su: su.add(m.group(1)); feat('Operator command','drishti.py '+m.group(1),'','drishti',f,'CLI')
for p in sorted(set(glob.glob(f'{R}/drishti/modules/*/module.yaml')+glob.glob(f'{R}/drishti-*/modules/*/module.yaml')+[f'{R}/drishti-genomics/module.yaml'])):
    t=open(p).read(); rel=p[len(R)+1:]; repo=rel.split('/')[0]; g=lambda k:(re.search(rf'^{k}: *"?(.*?)"?$',t,re.M) or [0,''])[1]
    ep={'drishti-banking':'BANK','drishti-genomics':'GENO','drishti-rupaka':'BIREP','drishti':'MOD'}.get(repo,'MCAT'); feat('Module',g('title') or g('id'),g('about'),repo,rel,ep)
    fy=os.path.join(os.path.dirname(p),'functions.yaml')
    if os.path.exists(fy):
        for m in re.finditer(r'\{(word|name): ([\w-]+),(.*)\}',open(fy).read()):
            ab=re.search(r'about: "(.*?)"',m.group(3)); feat('Module command' if m.group(1)=='word' else 'Module function or tool',m.group(2),(ab[1] if ab else '')+f" [{g('title')}]",repo,rel.replace('module.yaml','functions.yaml'),ep)
    else:
        for m in re.finditer(r'- \{word: (\w+)(.*)\}',t): feat('Module command',m.group(1),g('title'),repo,rel,ep)
for a in json.load(open(f'{R}/drishti-rachana/docs/fragment-catalogue.json'))['libraries']:
    pass
fc=json.load(open(f'{R}/drishti-rachana/docs/fragment-catalogue.json'))
for a in fc.get('fragments',[]): feat('Sutra fragment',a['id'],a.get('summary',''),'drishti-rachana','drishti-rachana/docs/fragment-catalogue.json','RA-FRAG')
for p in sorted(glob.glob(f'{R}/drishti-elements/elements/*/drishti_library.json')):
    j=json.load(open(p)); nm=p.split('/')[-2]; feat('Elements library',nm,str(j.get('summary') or j.get('description') or j.get('about') or ''),'drishti-elements',p[len(R)+1:])
for d_,k in (('drishti/plugins','Connector plug-in'),('drishti/capabilities','Server capability')):
    for p in sorted(glob.glob(f'{R}/{d_}/drishti-*')): feat(k,p.split('/')[-1],'','drishti',d_)
for p in sorted(glob.glob(f'{R}/drishti/docs/*/*.md')+glob.glob(f'{R}/drishti-*/docs/*.md')+glob.glob(f'{R}/drishti-*/docs/tutorials/*.md')+glob.glob(f'{R}/drishti-banking/modules/*/guides/*.md')+glob.glob(f'{R}/drishti-banking/docs/tutorials/*/*.md')):
    if re.search(r'/(plans|strategy|requirements|UNDER_CONS|api)/?',p): continue
    t=open(p,errors='replace').read(); m=re.search(r'^title: *"?(.+?)"?$',t,re.M) or re.search(r'^# (.+)$',t,re.M)
    if m: feat('Guide or tutorial',m[1],'',p[len(R)+1:].split('/')[0],p[len(R)+1:],'DOCS')
inv2=[v if v[5] in ek else v[:5]+(('MCAT' if 'MCAT' in ek else order[0]),) for v in inv2]
json.dump(dict(issues=issues,commits=commits,inv=inv2,order=order,ek=ek,ED=ED,planned=pk,relinfo=[[*k,*v] for k,v in relinfo.items()]),open('model.json','w'))
print('issues',len(issues),C.Counter(k['type'] for k in issues),C.Counter(k['status'] for k in issues),'epics',len(order),'commits',len(commits),C.Counter(c['how'][:5] for c in commits),'inv',len(inv2),C.Counter(v[0] for v in inv2)); print(C.Counter(k['conf'] for k in issues)); print('no date',C.Counter((k['repo'],k['rel']) for k in issues if k['status']=='Done' and not k['date']).most_common(12))
