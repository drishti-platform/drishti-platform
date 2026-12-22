# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
import json,re
from jira_paths import ALT
from classify import classify
from epics import T,P
d=json.load(open('parsed.json'));it=d['items'];seen=set();out=[]
def scrub(s):
    s=re.sub(r'\s*\((?=[^()]*\b(?:'+ALT+r')\b)[^()]*\)','',s)
    s=re.sub(r'\b(?:'+ALT+r')\b(?=.{0,20}(?:ruling|review|gate|plan|batch))','Review',s)
    return s.replace('\\*','*')
for x in it:
    k=(x['repo'],x['title'],x['body'][:200])
    if k in seen or not x['title']: continue
    seen.add(k); x['title']=scrub(x['title']);x['body']=scrub(x['body'])
    for s in x['subs']: s['title']=scrub(s['title']);s['body']=scrub(s['body'])
    x['id']=len(out)+1; x['guess'],x['score']=classify(x['repo'],x['title'],x['body'],x['h3']); out.append(x)
d['items']=out; json.dump(d,open('items.json','w'))
import os
os.makedirs('cls',exist_ok=True)          # the helper files for a reader who classifies by hand
n=6; per=-(-len(out)//n)
for i in range(n):
    with open(f'cls/in{i+1}.txt','w') as f:
        for x in out[i*per:(i+1)*per]:
            b=x['body']; b=b[len(x['title']):] if b.startswith(x['title']) else b
            f.write(f"{x['id']}|{x['repo'].replace('drishti-','')}|{x['guess']}|{x['title']}|{b[:150].strip(' .:|')}\n")
with open('cls/epics.txt','w') as f:
    f.write('CODE | theme | name | what belongs there\n## Platform epics: for items of any repository\n')
    for c,t,n_,ds,_ in T: f.write(f'{c} | {t} | {n_} | {ds}\n')
    f.write('## Product epics: only for items of that repository\n')
    for c,t,n_,ds,_,r in P: f.write(f"{c} | {r.replace('drishti-','')} | {n_} | {ds}\n")
print(len(out),per)
