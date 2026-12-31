# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
import re,subprocess,json,os
from jira_paths import SRC; R=str(SRC)
REPOS='drishti drishti-banking drishti-elements drishti-rachana drishti-lake drishti-risk drishti-math drishti-platform-engines drishti-rupaka drishti-genomics drishti-genui-sample drishti-api drishti-ai drishti-tools drishti-events'.split()
def clean(s):
    s=re.sub(r'<!--.*?-->','',s,flags=re.S); s=re.sub(r'\[([^\]]+)\]\([^)]*\)',r'\1',s)
    s=s.replace('**','').replace('`','').replace('&lt;','<').replace('&gt;','>').replace('&amp;','&')
    return re.sub(r'\s+',' ',s).strip()
def title(raw):
    m=re.match(r'\s*(?:Fixed: ?|New: ?)?\*\*(.+?)\*\*',raw,re.S)
    t=clean(m.group(1)) if m else ''
    full=clean(raw)
    if raw.lstrip().startswith('Fixed') and t and not t.startswith('Fixed'): t='Fixed: '+t
    if len(t)<14 or re.match(r"(Fixed|Fix|Changed|Added|Tests?|Docs?|Proof|Engine|Console|Security|Server|Lake|Filters)\b[^:]{0,22}$",t):
        k=re.match(r"\s*\*\*(.+?)\*\*[:.]?\s*",raw,re.S); rest=clean(raw[k.end():]) if k else full; s=re.split(r"(?<=[a-z0-9)\]”\x22])[.;](?=\s)",rest)[0]; t=(t+": "+s) if k and t and s else (s or t)
    t=t.rstrip('.:; ')
    if len(t)>170: t=t[:167].rsplit(' ',1)[0]+'...'
    return t
def tags(repo):
    o=subprocess.run(['git','-C',f'{R}/{repo}','for-each-ref','refs/tags','--sort=creatordate','--format=%(refname:short)|%(creatordate:short)|%(objectname)|%(*objectname)'],capture_output=True,text=True).stdout
    return [dict(zip(('tag','date','o','c'),l.split('|'))) for l in o.splitlines()]
out=[];rel=[]
for repo in REPOS:
    p=f'{R}/{repo}'; lines=open(p+'/CHANGELOG.md').read().split('\n')
    bl=subprocess.run(['git','-C',p,'blame','-w','--line-porcelain','HEAD','--','CHANGELOG.md'],capture_output=True,text=True).stdout
    bc={};cur=None
    for l in bl.split('\n'):
        m=re.match(r'([0-9a-f]{40}) \d+ (\d+)',l)
        if m: bc[int(m.group(2))]=m.group(1)
    h2=h3='';it=None;fence=False;hs=None;com=False
    def push(x):
        if x and clean(' '.join(x['raw'])): out.append(x)
    for n,l in enumerate(lines,1):
        if l.startswith('<!--') : com='-->' not in l; continue
        if com: com='-->' not in l; continue
        if l.startswith('```'): fence=not fence
        if l.startswith('## '):
            push(it);it=None;push(hs);hs=None;h2=l[3:].strip();h3='';rel.append((repo,h2,n));continue
        if not h2: continue
        if l.startswith('### '):
            push(it);it=None;push(hs);h3=l[4:].strip();hs=dict(repo=repo,h2=h2,h3=h3,line=n,commit=bc.get(n),kind='section',raw=[],subs=[]);continue
        m=re.match(r'[-*] (.*)',l)
        if m and not fence:
            push(it);it=dict(repo=repo,h2=h2,h3=h3,line=n,commit=bc.get(n),kind='bullet',raw=[m.group(1)],subs=[]);continue
        m=re.match(r'  +[-*] (.*)',l)
        if m and it and not fence: it['subs'].append(dict(line=n,commit=bc.get(n),raw=[m.group(1)]));continue
        if it and (l.startswith(' ') or (l.strip() and fence)):
            (it['subs'][-1] if it['subs'] else it)['raw'].append(l.strip())
        elif l.strip():
            if it: push(it);it=None
            if l.startswith('|') : continue
            if hs: hs['raw'].append(l)
            else:
                if not out or out[-1].get('kind')!='para' or out[-1]['h2']!=h2 or lines[n-2].strip()=='' : out.append(dict(repo=repo,h2=h2,h3=h3,line=n,commit=bc.get(n),kind='para',raw=[l],subs=[]))
                else: out[-1]['raw'].append(l)
    push(it);push(hs)
for x in out:
    r=' '.join(x.pop('raw')); x['body']=clean(r); x['title']=clean(x['h3']) if x['kind']=='section' else title(r); 
    for s in x['subs']:
        q=' '.join(s.pop('raw')); s['body']=clean(q); s['title']=title(q)
json.dump(dict(items=out,rel=rel,tags={r:tags(r) for r in REPOS+['drishti-modules','drishti-platform','drishti-publication']}),open('parsed.json','w'))
from collections import Counter
print(len(out),Counter(x['kind'] for x in out),sum(len(x['subs']) for x in out)); print(Counter(x['repo'] for x in out))
