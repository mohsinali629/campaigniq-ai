"""Independent arithmetic and trace-grounding checks for each generated plan.
Checks invariants and source consistency; no hidden ground truth is claimed.
"""
from pathlib import Path
import sys, argparse, csv, json, math, hashlib, re
from collections import defaultdict
from decimal import Decimal
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from campaigniq.data import Corpus,read_requests
from main import FIELDS

def close(a,b,tol=.00011):return a is None and b is None or a is not None and b is not None and abs(a-b)<=tol

def evaluate(req,out,trace,corpus):
    issues=[]; checks=[];review=[];cut=req['as_of'];tools={t['tool']:t['result'] for t in trace['tools']};rows=tools['query_performance'];byid={r['delivery']['delivery_id']:r for r in rows};retrieved=set(byid);allowed=set([req['campaign_id']]);
    def check(ok,msg):
        if not ok:issues.append(msg)
    check(tools['get_brief']['campaign_id']==req['campaign_id'],'wrong brief')
    check(tools['get_brief']['text']==corpus.briefs[req['campaign_id']][1],'brief retrieval mismatch')
    expected={d['delivery_id'] for s in corpus.case_scopes[(req['case_id'],)] for d in corpus.by_scope[(s['scope_id'],)] if d['delivery_date']<=cut}
    check(expected<=retrieved,'missing current case delivery')
    for r in rows:
        d=r['delivery'];check(d['delivery_date']<=cut and corpus.delivery[d['delivery_id']]==d,'delivery mismatch or future date')
        allowed.update([d['delivery_id'],r['scope']['scope_id'],r['ad']['ad_id']]);check(r['ad']==corpus.ads[d['ad_id']] and r['scope']==corpus.scopes[d['scope_id']],'bad joins')
        for t,key in [('outcomes','report_id'),('secondary','report_id'),('limits','limit_id'),('segments','segment_report_id'),('tests','comparison_id')]:
            for z in r[t]:
                allowed.add(z[key]);check(z['reported_on']<=cut and z.get('effective_on',cut)<=cut,'future report in trace')
    checks.append('brief, case coverage, joins, cutoff')
    for peer in tools.get('inspect_named_peers',[]):
        ad=corpus.ads[peer['ad_id']];check(ad['ad_source']=='peer' and ad['campaign_id']==req['campaign_id'] and ad['brand'].casefold() in req['question'].casefold(),'peer catalog outside request');allowed.add(peer['ad_id'])
    refs={r['source_id'] for r in out['evidence_refs_json']};check(refs<=allowed,'unknown source reference');check(req['campaign_id'] in refs,'missing brief citation')
    for c in tools['inspect_creative']+tools.get('inspect_named_peers',[]):
        check(c['delivery_id'] in retrieved or (c['delivery_id'] is None and c in tools.get('inspect_named_peers',[])),'creative outside retrieval')
        for m in c['media']:
            check(m['sha256']==hashlib.sha256((corpus.root/m['path']).read_bytes()).hexdigest(),'asset hash mismatch')
            if m['kind']=='video':check(all(m['window_ms'][0]<=f['time_ms']<=m['window_ms'][1] for f in m['frames']),'out-of-window visual assertion')
    checks.append('source references, actual media hash and served frame bounds')
    ms={(m['ad_variant_id'],m['scope']['scope_id']):m for m in out['decision_metrics_json']};alloc=out['allocations_json'];spend=Decimal('0');scope_spend=defaultdict(Decimal);ad_spend=defaultdict(Decimal);seen=set()
    # Independently reconstruct the report values from the original database, not the planner's candidates.
    for k,m in ms.items():
        records=[];secs=[];sp=0
        for did in m['delivery_ids']:
            if did not in byid:issues.append('metric cites missing delivery');continue
            r=byid[did];check(k==(r['ad']['ad_id'],r['scope']['scope_id']),'metric joins different cohorts');sp+=corpus.delivery[did]['spend_usd']
            ps=[z for z in corpus.outcomes[(did,)] if z['reported_on']<=cut and z['event']==req['success_event'] and z['stage']=='outcome'];signed=[z for z in ps if 'signed' in (z.get('measurement_definition') or '').lower()];ps=signed or [z for z in ps if 'operational dashboard' not in (z.get('measurement_definition') or '').lower()] or ps
            if ps:
                p=sorted(ps,key=lambda z:(z['reported_on'],z['report_id']))[-1];records.append(p['count'] if 'partial' not in (p['measurement_definition'] or '').lower() else None);check(p['report_id'] in refs,'missing primary citation')
            else:records.append(None)
            s=[z for z in corpus.secondary[(did,)] if z['reported_on']<=cut and z['metric']==req['secondary_metric']]
            if s:
                z=sorted(s,key=lambda z:(z['reported_on'],z['report_id']))[-1];secs.append((z['numerator'],z['denominator']) if z['denominator'] and 'partial' not in (z.get('measurement_definition') or '').lower() else (None,None));check(z['report_id'] in refs,'missing secondary citation')
            else:secs.append((None,None))
        n=sum(records) if records and None not in records else None;rate=100*sum(a for a,b in secs)/sum(b for a,b in secs) if secs and all(a is not None and b for a,b in secs) else None
        check(m['qualifying_outcomes']==n,'wrong settled qualifying count');check(close(m['spend_usd'],sp,.011),'incorrect cohort spend');check(close(m['secondary']['value'],rate),'wrong weighted secondary rate');check(close(m['cost_per_qualifying_outcome_usd'],sp/n if n else None),'wrong CPA');ok=(rate<=float(req['secondary_limit_pct'])+1e-9 if req['secondary_operator']=='<=' else rate>=float(req['secondary_limit_pct'])-1e-9) if rate is not None else None;check(m['secondary']['meets_limit']==ok,'wrong secondary decision')
        if req['objective']=='net_value' and n is not None and m.get('unit_contribution_usd') is not None:check(close(m['primary']['value'],n*(m['unit_contribution_usd']-m.get('per_outcome_incentive_usd',0))-sp,.011),'wrong net value')
    checks.append('recomputed spend, qualifying counts, CPA, secondary rates, net arithmetic')
    for a in alloc:
        k=(a['ad_variant_id'],a['scope']['scope_id']);v=Decimal(str(a['allocation_usd']));spend+=v;scope_spend[k[1]]+=v;ad_spend[k[0]]+=v;check(k not in seen and v>0 and v==v.quantize(Decimal('.01')),'duplicate or invalid allocation');seen.add(k)
        check(k in ms,'allocation missing decision metrics')
        if k not in ms:continue
        m=ms[k];s=corpus.scopes[k[1]];ad=corpus.ads[k[0]];check(s['case_id']==req['case_id'] and s['eligible']==1 and ad['campaign_id']==req['campaign_id'] and ad['ad_source']=='campaign','ineligible allocation');check(m['qualifying_outcome_status']=='confirmed' and (m['qualifying_outcomes'] or 0)>0 and m['secondary']['meets_limit'] is True,'funded pending/zero/failed cohort');check(float(v)<=m['effective_rollout_cap_usd']+1e-9 and not m['reasons_not_funded'],'funded unsupported cap or reason');check(m.get('creative_clearance',{}).get('meets_condition',True) is True,'funded rejected creative');check(all(x['meets_limit'] is True for x in m.get('additional_secondary_checks',[])),'funded failed additional audit')
        ls=[z for z in corpus.limits[k[::-1]] if z['effective_on']<=cut and z['reported_on']<=cut]
        if ls:
            l=max(ls,key=lambda z:(z['effective_on'],z['reported_on'],z['limit_id']));check(l['max_spend_usd'] is None or float(v)<=l['max_spend_usd']+1e-9,'exceeds signed ad limit');check(l['remaining_capacity'] is None or l['remaining_capacity']>0 and float(v)<=l['remaining_capacity']*m['spend_usd']/m['qualifying_outcomes']+.011,'exceeds fulfillment cap')
        if 'booking_forecast' in m:
            f=m['booking_forecast'];check(len(alloc)==1 and float(v)==f['quoted_budget_usd'],'indivisible booking split');check(f['projected_qualifying_outcomes']==math.floor(float(v)*m['qualifying_outcomes']/m['spend_usd']+1e-9),'wrong booking forecast');check(req['objective']!='net_value' or f['projected_net_value_usd']>0,'nonpositive booking net')
    for sid,v in scope_spend.items():
        cap=corpus.scopes[sid]['max_spend_usd'];check(cap is None or float(v)<=cap+1e-9,'exceeds scope cap')
    m=re.search(r'shared cap covers (.+?) together',req['question'],re.I)
    if m:
        ids=re.findall(r'ad_\d+',m.group(1));caps=[(d,Decimal(v.rstrip('.'))) for d,v in re.findall(r'shared cap published and effective on (\d{4}-\d{2}-\d{2}) (?:was|is) \$([\d.]+)',req['question'],re.I) if d<=cut];check(not caps or sum(ad_spend[a] for a in ids)<=max(caps)[1],'exceeds shared cap')
    check(spend+Decimal(str(out['unallocated_budget_usd']))==Decimal(req['budget_usd']) and out['unallocated_budget_usd']>=0,'budget does not reconcile');checks.append('budget, eligibility, caps, positive settled results, secondary and placement gates')
    present={t['comparison_id']:t for t in out['comparisons_json'] if t['status']=='analyzed'};recorded=defaultdict(set)
    for r in rows:
        for t in r['tests']:recorded[t['comparison_id']].add(t['arm_id'])
    for cid,arms in recorded.items():
        if len(arms)>1:check(cid in present and set(present[cid]['arms'])==arms,'missing/mismatched completed arms')
    for t in out['comparisons_json']:
        check(all(isinstance(t[k],list) and all(isinstance(v,str) for v in t[k]) for k in ['arms','varied','held_fixed']),'comparison array shape')
        if t['status']=='analyzed':
            check(t['comparison_id'] in refs,'comparison missing citation')
            for a in t['arm_results']:
                for d in a['deliveries']:check(d['delivery_id'] in retrieved and any(x['comparison_id']==t['comparison_id'] and x['arm_id']==a['arm_id'] for x in byid[d['delivery_id']]['tests']),'wrong arm membership')
        else:
            check(t['comparison_id'] is None and bool(t['decision_rule']) and len(t['arms'])==2,'bad proposed test')
            if 'estimated_cost_usd' in t:
                check(t['available_for_test_usd']==out['unallocated_budget_usd'] and t['fits_budget']==(t['estimated_cost_usd']<=out['unallocated_budget_usd']),'test budget mismatch')
                if 'media_per_arm_usd' in t:check(t['estimated_cost_usd']==2*t['media_per_arm_usd']+t['setup_fee_usd'],'two-arm setup price mismatch')
            if 'fits_deadline' in t:check(t['fits_deadline']==(t['settles_on']<=t.get('result_deadline',req['decision_deadline'])),'settlement deadline mismatch')
    for c in out['creative_recommendations_json']:check(c['source_id'] in refs and bool(c['reference']) and bool(c['proposed_change']),'creative claim missing cited evidence')
    checks.append('recorded arm coverage, test structure/price/deadline, creative citations')
    if out['creative_recommendations_json']:review.append('creative semantics not independently human-graded')
    if out['comparisons_json']:review.append('qualitative comparison/design adequacy not externally graded')
    return issues,checks,review

def main():
    p=argparse.ArgumentParser();root=Path(__file__).resolve().parents[2];p.add_argument('--dataset',type=Path,default=root/'dataset');p.add_argument('--output',type=Path,default=root/'output.csv');p.add_argument('--trace',type=Path,default=Path(__file__).parent/'scored_traces.jsonl');p.add_argument('--report',type=Path,default=Path(__file__).parent/'evaluation.md');a=p.parse_args();c=Corpus(a.dataset);reqs=read_requests(a.dataset/'marketing_requests.csv');raw=a.output.read_bytes();assert b'\x00' not in raw and b'\r' not in raw
    with a.output.open(encoding='utf-8',newline='') as f:
        reader=csv.DictReader(f);assert reader.fieldnames==FIELDS;outs=list(reader)
    assert len(outs)==len(reqs) and [x['case_id'] for x in outs]==[x['case_id'] for x in reqs]
    traces=[json.loads(x) for x in a.trace.read_text(encoding='utf-8').splitlines()];assert len(traces)==len(reqs);results=[]
    for r,o,t in zip(reqs,outs,traces):
        d={k:json.loads(v) if k.endswith('_json') else float(v) if k=='unallocated_budget_usd' else v for k,v in o.items()};assert all(isinstance(d[k],list) and all(isinstance(x,dict) for x in d[k]) for k in FIELDS if k.endswith('_json'));assert d==t['decision'] and r['case_id']==t['case_id'];errs,checks,review=evaluate(r,d,t,c);results.append((r['case_id'],errs,checks,review,len(d['allocations_json']),d['unallocated_budget_usd']))
    ok=sum(not x[1] for x in results);lines=['# CampaignIQ evaluation','',f'**Automated invariant verdicts: {ok}/{len(results)} pass.**','', 'These checks independently reconstruct recorded counts and rates, validate trace/citation grounding, and test allocation constraints. They are not official hidden-answer accuracy or a substitute for human judgment of creative advice.','',f'CSV SHA-256: `{hashlib.sha256(raw).hexdigest()}`','', '| Case | Verdict | Funded placements | Unallocated USD | Checks / review limits |','|---|---|---:|---:|---|']
    for cid,errs,checks,review,n,left in results:lines.append(f"| {cid} | {'FAIL' if errs else 'PASS'} | {n} | {left:.2f} | "+('; '.join(errs) if errs else '; '.join(checks+review))+' |')
    a.report.write_text('\n'.join(lines)+'\n',encoding='utf-8');print(f'Independent checks: {ok}/{len(results)} passed; failures: '+str([(x[0],x[1]) for x in results if x[1]]));return int(ok!=len(results))
if __name__=='__main__':raise SystemExit(main())
