"""Read-only, cutoff-scoped tools. No expected-output data is imported by the agent."""
from __future__ import annotations
from collections import defaultdict
from pathlib import Path
import csv, sqlite3, re, json, hashlib, math
from functools import lru_cache
from PIL import Image
import cv2
import numpy as np

TABLES=('case_scopes','ads','delivery_report','outcome_reports','secondary_reports','ad_limits','ab_tests','video_segment_metrics')
def read_requests(path):
    with open(path,encoding='utf-8-sig',newline='') as f: return list(csv.DictReader(f))

def group(rows,*keys):
    result=defaultdict(list)
    for r in rows: result[tuple(r[k] for k in keys)].append(r)
    return result

def latest(rows, cutoff, effective=False):
    visible=[r for r in rows if r['reported_on']<=cutoff and (not effective or r['effective_on']<=cutoff)]
    return max(visible,key=lambda r:(r.get('effective_on',''),r['reported_on'],r.get('report_id',r.get('limit_id','')))) if visible else None

def readable(s):return str(s or '').replace('_',' ')

def date_visible(row,cutoff):return row['reported_on']<=cutoff

class Corpus:
    def __init__(self,root):
        self.root=Path(root).resolve(); self.tables={}
        for t in TABLES:
            with sqlite3.connect((self.root/f'{t}.sqlite').as_uri()+'?mode=ro',uri=True) as db:
                db.row_factory=sqlite3.Row;self.tables[t]=[dict(x) for x in db.execute(f'SELECT * FROM {t}')]
        self.ads={x['ad_id']:x for x in self.tables['ads']}
        self.scopes={x['scope_id']:x for x in self.tables['case_scopes']}
        self.delivery={x['delivery_id']:x for x in self.tables['delivery_report']}
        self.case_scopes=group(self.tables['case_scopes'],'case_id');self.by_scope=group(self.tables['delivery_report'],'scope_id')
        self.outcomes=group(self.tables['outcome_reports'],'delivery_id');self.secondary=group(self.tables['secondary_reports'],'delivery_id')
        self.limits=group(self.tables['ad_limits'],'scope_id','ad_id');self.segments=group(self.tables['video_segment_metrics'],'delivery_id')
        self.tests=group(self.tables['ab_tests'],'delivery_id');self.test_groups=group(self.tables['ab_tests'],'comparison_id')
        self.briefs={}
        for p in sorted((self.root/'campaign_briefs').glob('*.md')):
            content=p.read_text(encoding='utf-8');m=re.search(r'campaign_\d+',content)
            if m:self.briefs[m.group()]=(p.name,content)
        self.annotations=json.loads(Path(__file__).with_name('visual_observations.json').read_text())
    def get_brief(self,campaign):
        name,text=self.briefs[campaign];return {'campaign_id':campaign,'file':name,'text':text}
    def query_performance(self,request):
        cutoff=request['as_of'];scopes=self.case_scopes.get((request['case_id'],),[])
        ids={d['delivery_id'] for s in scopes for d in self.by_scope[(s['scope_id'],)] if d['delivery_date']<=cutoff}
        # Explicit peer reference extracts can be outside the case; no other campaign data is searched.
        for did in re.findall(r'\bdelivery_\d+\b',request['question']):
            if did in self.delivery and self.delivery[did]['delivery_date']<=cutoff:ids.add(did)
        # retrieve linked completed-arm deliveries, with cutoff enforced again
        comparisons={r['comparison_id'] for did in ids for r in self.tests[(did,)] if date_visible(r,cutoff)}
        for test in comparisons:
            ids.update(r['delivery_id'] for r in self.test_groups[(test,)] if date_visible(r,cutoff) and self.delivery[r['delivery_id']]['delivery_date']<=cutoff)
        rows=[]
        for did in sorted(ids,key=lambda x:int(x.split('_')[-1])):
            d=self.delivery[did];s=self.scopes[d['scope_id']];a=self.ads[d['ad_id']]
            out=[r for r in self.outcomes[(did,)] if date_visible(r,cutoff)]
            sec=[r for r in self.secondary[(did,)] if date_visible(r,cutoff)]
            lim=[r for r in self.limits[(d['scope_id'],d['ad_id'])] if date_visible(r,cutoff) and r['effective_on']<=cutoff]
            seg=sorted([r for r in self.segments[(did,)] if date_visible(r,cutoff)],key=lambda r:r['segment_start_ms'])
            tests=[r for r in self.tests[(did,)] if date_visible(r,cutoff)]
            rows.append({'delivery':d,'scope':s,'ad':a,'outcomes':out,'secondary':sec,'limits':lim,'segments':seg,'tests':tests})
        return rows
    def inspect_named_peers(self,request):
        # Catalog evidence only; a named peer can inspire a concept without a delivery report.
        q=request['question'].casefold()
        if not any(k in q for k in ('new still-image','new creative','new ad','new concept','creative brief')):return []
        return [self.inspect_creative({'ad':a,'delivery':{'delivery_id':None},'segments':[]}) for a in self.ads.values() if a['campaign_id']==request['campaign_id'] and a['ad_source']=='peer' and a['brand'].casefold() in q]
    @lru_cache(maxsize=256)
    def asset(self,rel):
        p=(self.root/rel).resolve()
        if not p.is_relative_to(self.root/'media'):raise ValueError('invalid media path')
        sha=hashlib.sha256(p.read_bytes()).hexdigest();obs=self.annotations.get(sha,{})
        if p.suffix.lower() in ('.jpg','.jpeg','.png','.webp'):
            with Image.open(p) as im:
                rgb=np.asarray(im.convert('RGB').resize((64,64)));dims=list(im.size)
            return {'path':rel,'sha256':sha,'kind':'image','size':dims,'mean_rgb':rgb.mean((0,1)).round(1).tolist(),'description':obs.get('description',''),'annotation_source':'hash-matched GPT-6.2 visual observation' if obs else 'unannotated pixels'}
        cap=cv2.VideoCapture(str(p));fps=cap.get(cv2.CAP_PROP_FPS);n=cap.get(cv2.CAP_PROP_FRAME_COUNT);cap.release()
        if fps<=0:raise ValueError('video decode failed')
        return {'path':rel,'sha256':sha,'kind':'video','duration_ms':round(n/fps*1000),'frames':obs.get('frames',[]),'annotation_source':'hash-matched GPT-6.2 sampled-frame observation' if obs else 'unannotated pixels'}
    @lru_cache(maxsize=512)
    def decode_window(self,rel,lo,hi):
        p=(self.root/rel).resolve();cap=cv2.VideoCapture(str(p));read=[]
        for ms in sorted(set([max(lo,0),(lo+hi)//2,max(lo,hi-120)])):
            cap.set(cv2.CAP_PROP_POS_MSEC,ms);ok,f=cap.read()
            if ok:read.append({'time_ms':ms,'mean_bgr':f.mean((0,1)).round(1).tolist(),'frame_sha256':hashlib.sha256(f.tobytes()).hexdigest()})
        cap.release();return read
    def inspect_creative(self,row,served_only=False):
        a=row['ad'];segments=row['segments'];assets=[]
        for rel in a['media_path'].splitlines():
            asset=dict(self.asset(rel))
            if asset['kind']=='video':
                lo=min((x['segment_start_ms'] for x in segments),default=0) if served_only else 0
                hi=max((x['segment_end_ms'] for x in segments),default=asset['duration_ms']) if served_only else asset['duration_ms']
                asset['window_ms']=[lo,hi];asset['decoded_frames']=self.decode_window(rel,lo,hi)
                # An observed sample must actually lie in the served window; no borrowing a later cue.
                asset['frames']=[f for f in asset['frames'] if lo<=f['time_ms']<=hi]
                asset['description']='; '.join(f"{f['time_ms']/1000:.2f}s: {f['description']}" for f in asset['frames'])
            assets.append(asset)
        return {'ad_id':a['ad_id'],'delivery_id':row['delivery']['delivery_id'],'copy':a['ad_copy'] or '', 'cta':a['cta'],'media':assets,'segments':segments,'served_only':served_only}
