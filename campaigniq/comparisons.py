"""Cutoff-matched comparisons, experimental design, and test feasibility."""
from collections import defaultdict
from datetime import date,timedelta
import math,re
from .planner import outcome,secondary,passes,rnd,fmt
from .semantics import semantic_rank,describe

def completed(rows,req):
    groups=defaultdict(lambda:defaultdict(list)); results=[]
    for r in rows:
        for t in r['tests']:groups[t['comparison_id']][t['arm_id']].append((r,t))
    for cid,arms in groups.items():
        if len(arms)<2:continue
        records=[];varied=set();fixed=set();allrows=[r for entries in arms.values() for r,t in entries];assign=[]
        for aid,entries in sorted(arms.items()):
            details=[];methods=[]
            for r,t in entries:
                p,n,ps=outcome(r,req);s,u,d,ss=secondary(r,req);sp=r['delivery']['spend_usd'];rate=100*u/d if u is not None and d else None
                details.append({'delivery_id':r['delivery']['delivery_id'],'ad_variant_id':r['ad']['ad_id'],'scope_id':r['scope']['scope_id'],'spend_usd':sp,'qualifying_outcomes':n,'outcome_status':ps,'cost_per_outcome_usd':rnd(sp/n) if n else None,'secondary_numerator':u,'secondary_denominator':d,'secondary_rate_pct':rnd(rate),'secondary_status':ss,'meets_limit':passes(rate,req['secondary_operator'],float(req['secondary_limit_pct']))})
                methods.append(t['assignment_method']);assign.append(t['assignment_method'])
            audit=' '.join(methods).lower();pool=len(entries)==1 or (any(x in audit for x in ['disjoint','deduplicat','nonoverlap','non-overlap','unique subjects','mutually exclusive']) and not any(x in audit for x in ['unresolved','cannot clear','repeat shoppers','no cross-list','not deduplicat','no signed deduplication']))
            result={'arm_id':aid,'deliveries':details,'assignment':methods,'pooling_supported':pool}
            if pool:
                sp=sum(d['spend_usd'] for d in details);n=sum(d['qualifying_outcomes'] for d in details) if all(d['outcome_status']=='confirmed' for d in details) else None;u=sum(d['secondary_numerator'] for d in details) if all(d['secondary_status']=='confirmed' for d in details) else None;den=sum(d['secondary_denominator'] or 0 for d in details);rate=100*u/den if u is not None and den else None
                result.update(spend_usd=sp,qualifying_outcomes=n,cost_per_outcome_usd=rnd(sp/n) if n else None,secondary_numerator=u,secondary_denominator=den,secondary_rate_pct=rnd(rate),meets_limit=passes(rate,req['secondary_operator'],float(req['secondary_limit_pct'])))
            records.append(result)
        for key,label in [('ad_copy','copy'),('cta','CTA'),('media_path','media asset')]:
            (varied if len({r['ad'][key] for r in allrows})>1 else fixed).add(label)
        for key in ['country','region','audience','platform','channel','device','os','language','age_band']:
            (varied if len({r['scope'][key] for r in allrows})>1 else fixed).add(key)
        if len({r['delivery']['delivery_date'] for r in allrows})==1:fixed.add('delivery date')
        if len({a.get('spend_usd') for a in records})==1 and records[0].get('spend_usd') is not None:fixed.add('arm spend')
        windows={tuple((s['segment_start_ms'],s['segment_end_ms']) for s in r['segments']) for r in allrows}
        if len(windows)>1 and all(r['segments'] for r in allrows):varied.add('served video window')
        design=' '.join(t['changed_element'] for es in arms.values() for _,t in es)
        held=' '.join(t['held_fixed'] for es in arms.values() for _,t in es)
        text=[]
        for a in records:
            if not a['pooling_supported']:text.append(f"{a['arm_id']}: assignment does not establish distinct subjects; do not combine deliveries."); ds=a['deliveries']
            else:ds=[a]
            for d in ds:
                text.append(f"{a['arm_id']} ({d.get('delivery_id',', '.join(x['delivery_id'] for x in a['deliveries']))}): ${fmt(d['spend_usd'])} / {fmt(d['qualifying_outcomes'])} settled {req['success_event']} = ${fmt(d['cost_per_outcome_usd'])} per outcome; {req['secondary_metric']} {fmt(d['secondary_numerator'])}/{fmt(d['secondary_denominator'])} = {fmt(d['secondary_rate_pct'])}%, limit {'passed' if d['meets_limit'] is True else 'failed' if d['meets_limit'] is False else 'not established (pending/unavailable)'}." )
        good=[a for a in records if a.get('meets_limit') is True and a.get('cost_per_outcome_usd') is not None];good.sort(key=lambda a:a['cost_per_outcome_usd'])
        if good:text.append(f"{good[0]['arm_id']} has the lowest supported cost among cleared measured arms; current placement eligibility and caps still apply.")
        randomized=any('random' in m.lower() for m in assign) and not any(any(x in m.lower() for x in ['not random','unresolved','cannot clear','repeat shoppers','no cross-list']) for m in assign)
        text.append('Treat the result as a comparison of the whole delivered variants; do not attribute the difference to one element if other dimensions or creative elements changed.' if len(varied)>1 or not randomized or not all(a['pooling_supported'] for a in records) else 'Recorded assignment supports a controlled comparison if the stated fixed conditions hold; the result applies to these cohorts, not automatically to other markets.')
        results.append({'status':'analyzed','comparison_id':cid,'arms':sorted(arms),'varied':sorted(varied) or ['recorded creative treatment'],'held_fixed':sorted(fixed),'finding':' '.join(text),'recorded_design':design,'recorded_controls':held,'arm_results':records})
    return results

def price_test(q,notes,remaining,deadline):
    text=q+' '+notes; lower=text.lower();res={};
    from datetime import datetime
    result_date=re.search(r"by ([A-Za-z]+ \d{1,2})",q,re.I)
    if result_date:
        try:deadline=datetime.strptime(result_date.group(1)+" "+deadline[:4],"%B %d %Y").date().isoformat()
        except ValueError:pass
    per=re.search(r'\$([\d.]+)(?:\s+of\s+media)?\s+(?:for\s+each\s+arm|per\s+arm|for each arm)|\$([\d.]+)-per-arm',text,re.I)
    fee=re.search(r'\$([\d.]+)\s+(?:one-time\s+)?setup|setup (?:fee|is) \$([\d.]+)|setup is \$([\d.]+)',text,re.I)
    if per:
        value=float(next(x for x in per.groups() if x));f=float(next(x for x in fee.groups() if x)) if fee else 0;cost=2*value+f
        res.update(estimated_cost_usd=cost,available_for_test_usd=remaining,fits_budget=cost<=remaining+1e-9,media_per_arm_usd=value,setup_fee_usd=f)
    # Evaluate all named mutually-exclusive experiment schedules, rather than blending cohorts.
    if 'standard costs' in lower and 'accelerated costs' in lower:
        alternatives=[]
        for name in ['Standard','Accelerated']:
            clause=re.search(name+r' costs \$([\d.]+) total, needs (\d+).*?(?=\. |$)',text,re.I)
            if not clause:continue
            v=float(clause.group(1));size=int(clause.group(2));body=clause.group();avail=re.search(r'(\d+) (?:approved unique users|available) per arm in total',body);daily=re.search(r'(\d+) per arm per day',body);start=re.search(r'Start ([A-Za-z]+ \d+)',text)
            if not daily:daily=re.search(r'delivers (\d+) per arm per day',body)
            n=int(avail.group(1)) if avail else None;d=int(daily.group(1)) if daily else None
            settle=None
            if start and d:
                from datetime import datetime
                sd=datetime.strptime(start.group(1)+' '+deadline[:4],'%B %d %Y').date();settle=(sd+timedelta(days=math.ceil(size/d)+2)).isoformat()
            alternatives.append({'slot':name,'estimated_cost_usd':v,'required_per_arm':size,'unique_available_per_arm':n,'per_arm_per_day':d,'settles_on':settle,'fits_budget':v<=remaining,'fits_deadline':settle<=deadline if settle else None,'fits_sample':n>=size if n is not None else None})
        if alternatives:
            feasible=[a for a in alternatives if a['fits_budget'] and a['fits_deadline'] and a['fits_sample']];best=max(feasible,key=lambda a:a['required_per_arm']) if feasible else min(alternatives,key=lambda a:a['estimated_cost_usd']);res.update(best,available_for_test_usd=remaining,alternatives=alternatives,feasible=bool(feasible),result_deadline=deadline)
    # The experiment must have enough distinct subjects and complete the follow-up window.
    m=re.search(r'(\d+) (?:distinct eligible recipients|unique eligible people|assigned users)(?: per arm)?',text,re.I);a=re.search(r'(\d+) available per arm',text,re.I);daily=re.search(r'(\d+) (?:assigned per arm per day|per arm each day)',text,re.I);start=re.search(r'(?:begins|starts|start date is) (\d{4}-\d{2}-\d{2})',text,re.I)
    if not start:
        x=re.search(r'test slot is ([A-Za-z]+ \d+)',text,re.I)
        if x:
            from datetime import datetime
            sd=datetime.strptime(x.group(1)+' '+deadline[:4],'%B %d %Y').date()
        else:sd=None
    else:sd=date.fromisoformat(start.group(1))
    if m and a and daily and sd and 'alternatives' not in res:
        n=int(m.group(1));avail=int(a.group(1));d=int(daily.group(1));settle=(sd+timedelta(days=math.ceil(n/d)+2)).isoformat();res.update(required_per_arm=n,unique_available_per_arm=avail,per_arm_per_day=d,delivery_start=sd.isoformat(),settles_on=settle,fits_sample=avail>=n,fits_deadline=settle<=deadline,result_deadline=deadline,feasible=avail>=n and settle<=deadline and res.get("fits_budget",False))
    return res
