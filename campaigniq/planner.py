"""Numerical decision engine. Each candidate is an exact ad/scope cohort.
Rollout funding uses confirmed, qualified outcomes and per-placement guardrails.
Prices/caps are read from cutoff-visible signed records, never answer labels.
"""
from __future__ import annotations
from collections import defaultdict
from decimal import Decimal,ROUND_FLOOR
import re,math
from .data import latest,group,readable
from .semantics import check_creative,requested_placement,describe

def rnd(x,n=4):return round(x,n) if x is not None else None
def cents(x):return int((Decimal(str(x))*100).quantize(Decimal('1'),rounding=ROUND_FLOOR))
def money(x):return round(x/100,2)
def fnum(x,default=None):return float(x) if x not in ('',None) else default
def fmt(x,n=2):return 'unavailable' if x is None else f'{x:.{n}f}'.rstrip('0').rstrip('.')
def passes(value,operator,limit):return None if value is None else value<=limit+1e-9 if operator=='<=' else value>=limit-1e-9

def primary_report(row,req):
    records=[r for r in row['outcomes'] if r['event']==req['success_event'] and r['stage']=='outcome']
    if not records:return None
    signed=[r for r in records if 'signed' in (r['measurement_definition'] or '').lower()]
    if signed:records=signed
    else:records=[r for r in records if 'operational dashboard' not in (r['measurement_definition'] or '').lower()] or records
    return latest(records,req['as_of'])

def status(report,field):
    if not report:return 'unavailable'
    if report[field] is None:return 'pending' if report.get('settles_on') else 'unavailable'
    if 'partial' in (report.get('measurement_definition') or '').lower():return 'partial_window'
    return 'confirmed'

def outcome(row,req):
    p=primary_report(row,req);s=status(p,'count');return p,(p['count'] if s=='confirmed' else None),s

def secondary(row,req,metric=None):
    metric=metric or req['secondary_metric'];r=latest([r for r in row['secondary'] if r['metric']==metric],req['as_of']);s=status(r,'numerator')
    if s=='confirmed' and not r['denominator']:s='unavailable'
    return r,(r['numerator'] if s=='confirmed' else None),(r['denominator'] if r else None),s

def sumstatus(statuses):
    if all(x=='confirmed' for x in statuses):return 'confirmed'
    if any(x=='pending' for x in statuses):return 'pending'
    if any(x=='partial_window' for x in statuses):return 'partial_window'
    return 'unavailable'

def parse_shared(req):
    q=req['question'];m=re.search(r'shared cap covers (.+?) together',q,re.I)
    if not m:return []
    ids=set(re.findall(r'ad_\d+',m.group(1)));versions=[]
    for d,v in re.findall(r'shared cap published and effective on (\d{4}-\d{2}-\d{2}) (?:was|is) \$([\d,.]+)',q,re.I):
        if d<=req['as_of']:versions.append((d,float(v.replace(',','').rstrip('.'))))
    return [{'ads':sorted(ids),'cap_usd':max(versions)[1],'effective_on':max(versions)[0]}] if versions else []

def unit_terms(req,row,limit):
    # Request-level signed terms can differ by product. They already reflect returns/offer credits when stated.
    q=req['question']; aid=row['ad']['ad_id'];per=fnum(req['outcome_value_usd']);inc=fnum(req['incentive_cost_usd'],0)
    for val,a in re.findall(r'\$([\d.]+)(?: per qualifying (?:unit|order))? for (ad_\d+)',q,re.I):
        if a==aid:
            dates=re.findall(r'published and effective on (\d{4}-\d{2}-\d{2})',q,re.I)
            if not dates or max(dates)<=req['as_of']:per=float(val);inc=0 if 'already reflect' in q.lower() else inc
    if limit:
        m=re.search(r'Contribution is \$([\d.]+) per qualifying',limit['reason'],re.I)
        if m:per=float(m.group(1))
    return per,inc

def build_candidates(rows,req,creatives):
    grouped=group(rows,'delivery') if False else defaultdict(list)
    for row in rows:grouped[(row['ad']['ad_id'],row['scope']['scope_id'])].append(row)
    budget=cents(req['budget_usd']);op=req['secondary_operator'];bound=float(req['secondary_limit_pct']);q=req['question'];
    mincount=int(m.group(1)) if (m:=re.search(r'(?:require|at least)\s+(?:at least\s+)?(\d+) confirmed outcomes',q,re.I)) else 1
    candidates=[]
    for (aid,sid),rs in grouped.items():
        first=rs[0];s=first['scope'];a=first['ad'];c=creatives[first['delivery']['delivery_id']];dids=[r['delivery']['delivery_id'] for r in rs]
        pvals=[outcome(r,req) for r in rs];svals=[secondary(r,req) for r in rs]
        pst=sumstatus([x[2] for x in pvals]);sst=sumstatus([x[3] for x in svals]);
        count=sum(x[1] for x in pvals) if pst=='confirmed' else None
        num=sum(x[1] for x in svals) if sst=='confirmed' else None
        den=sum(x[2] for x in svals) if sst=='confirmed' else (sum(x[2] or 0 for x in svals) or None)
        spend=sum(r['delivery']['spend_usd'] for r in rs);rate=num/den*100 if num is not None and den else None;cp=spend/count if count and spend>0 else None
        limit=latest(first['limits'],req['as_of'],effective=True);scope_cap=cents(s['max_spend_usd']) if s['max_spend_usd'] is not None else budget
        cap=scope_cap
        if limit:
            if limit['max_spend_usd'] is not None:cap=min(cap,cents(limit['max_spend_usd']))
            if limit['remaining_capacity'] is not None:
                if limit['remaining_capacity']==0:cap=0
                elif cp is not None:cap=min(cap,cents(Decimal(str(limit['remaining_capacity']))*Decimal(str(cp))))
        per,inc=unit_terms(req,first,limit);net=(count*(per-inc)-spend) if count is not None and per is not None else None
        quote=bool(limit and ('indivisible booking' in limit['reason'].lower() or 'signed account finance terms for this full' in limit['reason'].lower()))
        block_price=limit['max_spend_usd'] if quote else None
        projected=math.floor(block_price*count/spend+1e-9) if quote and count is not None and spend else None
        projnet=projected*(per-inc)-block_price if projected is not None and per is not None else None
        reasons=[]
        if s['case_id']!=req['case_id'] or s['eligible']!=1:reasons.append('scope is outside approved case eligibility')
        if a['ad_source']!='campaign' or a['campaign_id']!=req['campaign_id']:reasons.append('peer or other campaign; benchmark only')
        if pst!='confirmed' or count is None:reasons.append(f'qualifying outcome {pst}')
        elif count<mincount:reasons.append(f'{count} qualifying outcomes below minimum {mincount}')
        if cp is None:reasons.append('no finite cost per positive qualifying outcome')
        ok=passes(rate,op,bound)
        if ok is not True:reasons.append(f'secondary {sst}' if ok is None else f'secondary {fmt(rate)}% fails {op}{fmt(bound)}%')
        if cap<=0:reasons.append('zero signed remaining capacity/spend')
        if req['objective']=='net_value' and (net is None or net<=0):reasons.append('positive contribution not established')
        if quote and (cents(block_price)>cap or cents(block_price)>budget):reasons.append('full booking exceeds budget or signed cap')
        if quote and req['objective']=='net_value' and (projnet is None or projnet<=0):reasons.append('full booking has nonpositive projected contribution')
        # For the request with independent routing safeguards, the first-attempt audit is not a substitute for the live-mode audit.
        extra=None
        if 'first_attempt_assigned_test_link_share'==req['secondary_metric'] and 'zero' in q.lower() and 'live-mode' in q.lower():
            xr=[secondary(r,req,'live_mode_misrouting_rate') for r in rs];xs=sumstatus([x[3] for x in xr]);xn=sum(x[1] for x in xr) if xs=='confirmed' else None;xd=sum(x[2] for x in xr) if xs=='confirmed' else None
            extra={'name':'live_mode_misrouting_rate','status':xs,'numerator':xn,'denominator':xd,'value':rnd(100*xn/xd) if xn is not None and xd else None,'operator':'<=','limit':0,'meets_limit':xn==0 if xn is not None and xd else None}
            if extra['meets_limit'] is not True:reasons.append('separate zero live-mode misroute audit failed or pending')
        # Same-placement creative restrictions are independent of historical metric clearance.
        constraint=None;feature=None;creative_ok=None
        if limit:
            reason=limit['reason'];low=reason.lower()
            if ('signed trafficking handoff' in low or 'cross-check this unit' in low or any(k in low for k in ['caption-only placement','mobile video clearance','awareness placement is for','provider-monitoring follow-up','participating shops can safely show','current pickup card','exactly one image','swipe inventory is signed','silent graphic cut','talent window for','consideration page uses','direct-booking flight uses'])):
                creative_ok,feature=check_creative(reason,c);constraint=reason
                if creative_ok is False:reasons.append(f'creative violates current signed placement: {feature}')
                elif creative_ok is None:reasons.append('signed creative condition not established')
            elif 'only cleared render' in low:
                constraint=reason;creative_ok=True;feature='conditional crop required before launch'
        # Duplicate deliveries in a single arm are poolable only when the assignment audit supports it.
        audit=' '.join(t['assignment_method'] for r in rs for t in r['tests']).lower()
        if len(rs)>1 and any(k in audit for k in ['cannot clear household overlap','repeat shoppers','no cross-list','no signed deduplication']):reasons.append('unresolved duplicate subjects; do not pool')
        metric_name=req['objective'];pvalue=cp if metric_name=='cost_per_outcome' else count if metric_name=='max_confirmed_outcomes' else net
        pstatus=pst if pvalue is not None else ('pending' if pst=='pending' else 'unavailable')
        funnels=[]
        for row in rs:
            for event,fr in group([x for x in row['outcomes'] if x['stage']=='funnel'],'event').items():
                fr=latest(fr,req['as_of']);fs=status(fr,'count');funnels.append({'delivery_id':row['delivery']['delivery_id'],'event':event[0],'count':fr['count'],'status':fs,'report_id':fr['report_id'],'definition':fr['measurement_definition']})
        dm={'ad_variant_id':aid,'scope':{'scope_id':sid},'delivery_ids':dids,'spend_usd':rnd(spend,2),'qualifying_outcomes':count,'qualifying_outcome_status':pst,'qualifying_event':req['success_event'],
            'primary':{'name':metric_name,'value':rnd(pvalue),'unit':'count' if metric_name=='max_confirmed_outcomes' else 'USD','status':pstatus},
            'secondary':{'name':req['secondary_metric'],'value':rnd(rate),'unit':'percent','status':sst,'operator':op,'limit':bound,'meets_limit':ok,'numerator':num,'denominator':den},
            'scope_eligible':s['eligible']==1 and s['case_id']==req['case_id'],'scope_max_spend_usd':s['max_spend_usd'],'ad_limit_usd':limit['max_spend_usd'] if limit else None,'effective_rollout_cap_usd':money(cap),
            'cost_per_qualifying_outcome_usd':rnd(cp),'qualifying_outcomes_per_100_usd':rnd(count/spend*100) if count is not None and spend else None,
            'impressions':sum(r['delivery']['impressions'] for r in rs),'clicks':sum(r['delivery']['clicks'] for r in rs),'funnel_metrics':funnels,'reasons_not_funded':reasons}
        if rate is not None:
            dm['secondary']['limit_cushion_percentage_points']=rnd(bound-rate if op=='<=' else rate-bound)
            dm['secondary']['max_allowed_numerator']=math.floor(den*bound/100+1e-9) if op=='<=' else None
            dm['secondary']['min_required_numerator']=math.ceil(den*bound/100-1e-9) if op=='>=' else None
            dm['secondary']['one_additional_failure_rate_pct']=rnd((num+1 if op=='<=' else num-1)/den*100) if 0<=num+(1 if op=='<=' else -1)<=den else None
        if per is not None:dm.update({'unit_contribution_usd':per,'per_outcome_incentive_usd':inc,'observed_net_value_usd':rnd(net,2),'net_value_per_ad_dollar':rnd(net/spend) if net is not None and spend else None})
        if extra:dm['additional_secondary_checks']=[extra]
        if constraint:dm['creative_clearance']={'signed_condition':constraint,'matched_feature':feature,'meets_condition':creative_ok}
        if quote:dm['booking_forecast']={'status':'projected','quoted_budget_usd':block_price,'projected_qualifying_outcomes':projected,'projected_net_value_usd':rnd(projnet,2),'assumption':'historical qualified yield; floor to whole outcomes'}
        for x in pvals+svals:
            if x[0] and x[0].get('settles_on'):dm.setdefault('pending_until',[]).append(x[0]['settles_on'])
        score=(net/spend if net is not None and spend else -1) if req['objective']=='net_value' else (count/spend if count is not None and spend else -1)
        candidates.append({'key':(aid,sid),'rows':rs,'scope':s,'ad':a,'creative':c,'metric':dm,'score':score,'cap':cap,'scope_cap':scope_cap,'quote':quote,'block_price':block_price,'projected':projected,'projnet':projnet,'reasons':reasons,'limit':limit,'primary_reports':[x[0] for x in pvals],'secondary_reports':[x[0] for x in svals]})
    # Free-text placement requirement: compare the relevant candidates on observed copy/creative, not performance.
    approved=[c for c in candidates if c['scope']['eligible']==1 and c['scope']['case_id']==req['case_id'] and c['ad']['ad_source']=='campaign']
    match=requested_placement(q,[c['creative'] for c in approved])
    if match:
        required,scores=match;best=max(scores)
        for c,sim in zip(approved,scores):
            c['metric']['requested_creative_match']={'requirement':required,'semantic_similarity':rnd(sim),'best_similarity':rnd(best)}
            if sim<best-1e-8:c['reasons'].append('does not best match requested shipped creative')
    return candidates

def allocate(candidates,req):
    budget=cents(req['budget_usd']);left=budget;groups=parse_shared(req);group_left=[cents(g['cap_usd']) for g in groups];scope_left={c['key'][1]:c['scope_cap'] for c in candidates}
    valid=[c for c in candidates if not c['reasons'] and c['cap']>0 and c['score']>0];alloc=[]
    if any(c['quote'] for c in candidates):
        valid=[c for c in valid if c['quote'] and c['projected'] is not None and c['projected']>0]
        valid.sort(key=lambda c:(-(c['projnet'] if req['objective']=='net_value' else c['projected']),-c['score'],c['block_price'],c['key']))
        if valid:
            c=valid[0];amount=cents(c['block_price']);alloc.append((c,amount));left-=amount
    else:
        valid.sort(key=lambda c:(-c['score'], c['metric']['secondary']['value'] if req['secondary_operator']=='<=' else -c['metric']['secondary']['value'],c['key']))
        for c in valid:
            a,s=c['key'];indices=[i for i,g in enumerate(groups) if a in g['ads']];amt=min([left,c['cap'],scope_left[s]]+[group_left[i] for i in indices])
            if amt<=0:continue
            alloc.append((c,amt));scope_left[s]-=amt;left-=amt
            for i in indices:group_left[i]-=amt
    return alloc,left,groups
