# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
import re,sys,os
sys.path.insert(0,os.path.dirname(__file__))
from epics import T,P
G=[(c,re.compile('(?<![a-z])(?:'+r+')',re.I)) for c,_,_,_,r in T]; PR={}
for c,_,_,_,r,repo in P: PR.setdefault(repo,[]).append((c,re.compile('(?<![a-z])(?:'+r+')',re.I)))
W={'QA':.55,'DOCS':.6,'REL-E':.65,'CAPS':.5,'CONF':.7,'LOAD':.75,'MOD':.8,'PACK':.75,'CONN':.8,'SUTRA':.7,'PERF':.6,'ADMIN':.6,'CLI':.7,'JAVA':.8,'LAKE':.8,'TRD':.8,'AUTH':.9,'SRCH':.8,'TBL':.9,'FUNC':.85,'OPS':.7,'THEME':.75,'CORE':.7,'REG':.7,'MODEL':.85,'BIREP':.9,'BANK':.75,'TEST-D':.7,'LIVE':.8,'NET':.85,'DEPLOY':.7,'REL':.85,'CONTR':.8,'LIC':.9,'PLAN':.8,'AI':.9,'MKT':.8,'MOB':1.05,'VAR':1.0,'COLL':.8,'FRTB':1.1,'GENUI':1.15,'ICE':1.1,'BLOT':1.2,'PIVOT':1.1,'CUBE':.95,'EXPL':.9,'HELP':1,'CACHE':.95}
REPO_DEF={'drishti-banking':'BANK','drishti-genomics':'GENO','drishti-platform-engines':'PENG','drishti-engines':'PENG','drishti-modules':'MCAT','drishti-platform':'REL-E','drishti-publication':'DOCS','drishti':'CORE'}
def classify(repo,title,body='',ctx='',typ=''):
    rules=PR.get(repo)
    if rules and len(rules)==1: return rules[0][0],9
    glob=rules is None; rules=rules or G; best=(0,None)
    body=body[:700]
    for i,(c,r) in enumerate(rules):
        w=W.get(c,1.0) if glob else 1.0
        t=list(r.finditer(title)); s=0
        if t:
            s+=6+1.2*min(len(t)-1,2)+min(2.5,sum(len(m.group()) for m in t)/8)-min(1.5,t[0].start()/70)
        b=len({m.group().lower() for m in r.finditer(body)}); s+=min(3,b*.8)
        if ctx and r.search(ctx): s+=.8
        s*=w
        if s>best[0]+1e-9: best=(s,c)
    if best[1] is None or (best[0]<1.6): 
        d=REPO_DEF.get(repo); 
        return (best[1] or d or rules[-1][0]),best[0]
    return best[1],best[0]
