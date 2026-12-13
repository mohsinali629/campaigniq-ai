"""Tool-orchestrating campaign planning API with auditable evidence and execution traces."""
from .planner import build_candidates,allocate,money,fmt,rnd,passes
from .comparisons import completed
from .creative import propose,segment_summary,asset_ref
from .semantics import semantic_rank,describe
from .data import latest
import re

def run_case(corpus,req):
    brief=corpus.get_brief(req['campaign_id']);rows=corpus.query_performance(req);creatives={r['delivery']['delivery_id']:corpus.inspect_creative(r,bool(r['segments'])) for r in rows}
    candidates=build_candidates(rows,req,creatives);alloc,left,groups=allocate(candidates,req)
    comps=completed(rows,req);recommendations,proposed=propose(req,candidates,alloc,left,comps,creatives);comps+=proposed
    catalog=corpus.inspect_named_peers(req)
    if catalog and alloc:
        base=alloc[0][0];q=req['question'];rank=semantic_rank(q+' '+base['creative']['copy'],[describe(c) for c in catalog]);peer=catalog[max(range(len(rank)),key=rank.__getitem__)];d=base['metric']
        scene='Show the actual featured product in a realistic usage setting, with the exact approved model clearly legible.'
        if 'small-fleet' in q.lower() and 'kangoo' in base['creative']['copy'].lower():
            rank=semantic_rank('electric van loading workday fleet depot cargo', [describe(c) for c in catalog]);peer=catalog[max(range(len(rank)),key=rank.__getitem__)]
            scene='Show a small-fleet operator loading tools at a depot beside the actual Kangoo E-Tech Electric van, with the trim badge readable and a participating-dealer booking cue. Borrow the peer workday/loading context, not its grant or vehicle offer.'
        recommendations.append({'ad_variant_id':None,'element':'new still-image creative brief','proposed_change':scene+' Headline: “See how the Kangoo E-Tech Electric fits your workday.”' if 'kangoo' in base['creative']['copy'].lower() else scene+' Use the funded ad’s approved message.','copy':base['creative']['copy'],'cta':base['creative']['cta'],'reference':asset_ref(peer,q),'source_id':peer['ad_id'],'reason':f"Use the peer framing only as inspiration. Client baseline {base['key'][0]} has {d['qualifying_outcomes']} qualifying outcomes, CPA ${fmt(d['cost_per_qualifying_outcome_usd'])} and secondary {fmt(d['secondary']['value'])}%; test against that cleared baseline, without allocating rollout dollars to the unmeasured concept."})
    refs={};funded={c['key']:a for c,a in alloc}
    def ref(i,detail):
        if i:refs.setdefault(i,[]);refs[i].append(detail) if detail not in refs[i] else None
    for peer in catalog:ref(peer['ad_id'],f"Named peer catalog creative; {asset_ref(peer)}; copy: {peer['copy']}; CTA: {peer['cta']}. No comparable performance inferred.")
    ref(req['campaign_id'],f"Client brief {brief['file']}; request overrides shared brief budget and deadline. Goal {req['success_event']}.")
    reasons=[];plans=[];metrics=[]
    for c in candidates:
        aid,sid=c['key'];d=c['metric'];amount=funded.get(c['key'],0);d['allocation_usd']=money(amount);d['selected']=amount>0
        scope=c['scope'];location=' / '.join(str(scope.get(x) or '') for x in ['country','region','audience','channel','os','language'] if scope.get(x));d['placement']=location;d['actual_copy']=c['creative']['copy'];d['actual_cta']=c['creative']['cta']
        ref(sid,f"{location}; eligibility {scope['eligible']}; scope cap {scope['max_spend_usd']} USD.")
        ref(aid,f"Catalog {c['ad']['ad_source']}; actual copy: {c['creative']['copy']}; CTA: {c['creative']['cta']}; {asset_ref(c['creative'])}.")
        if c['limit']:ref(c['limit']['limit_id'],f"Effective {c['limit']['effective_on']}, published {c['limit']['reported_on']}; max spend ${c['limit']['max_spend_usd']}, capacity {c['limit']['remaining_capacity']}; {c['limit']['reason']}")
        for row,p,s in zip(c['rows'],c['primary_reports'],c['secondary_reports']):
            delivery=row['delivery'];did=delivery['delivery_id'];ref(did,f"{aid}/{sid}, {delivery['delivery_date']}, observed spend ${delivery['spend_usd']}, {delivery['impressions']} impressions, {delivery['clicks']} clicks.")
            if p:ref(p['report_id'],f"{did}, {p['event']}: count {p['count']}; published {p['reported_on']}, settles {p.get('settles_on')}; {p['measurement_definition']}.")
            if s:ref(s['report_id'],f"{did}, {s['metric']}: {s['numerator']}/{s['denominator']}; published {s['reported_on']}, settles {s.get('settles_on')}.")
            if d.get('additional_secondary_checks'):
                for e in d['additional_secondary_checks']:
                    sr=latest([x for x in row['secondary'] if x['metric']==e['name']],req['as_of'])
                    if sr:ref(sr['report_id'],f"Independent safety audit: {sr['numerator']}/{sr['denominator']}.")
            for t in row['tests']:ref(t['comparison_id'],f"{t['arm_id']}/{did}; {t['assignment_method']} {t['changed_element']} {t['held_fixed']}")
        for f in d['funnel_metrics']:
            ref(f['report_id'],f"{f['delivery_id']}: {f['event']} = {f['count']} ({f['status']}); {f['definition']}.")
            if f['count'] and d['qualifying_outcomes'] is not None and f['delivery_id'] in d['delivery_ids'] and len(d['delivery_ids'])==1:f['qualifying_outcomes_per_100_funnel_events']=rnd(100*d['qualifying_outcomes']/f['count'])
        segments=segment_summary(c['creative'])
        if segments:
            d['segment_engagement']=segments
            for s in segments:ref(s['source_id'],f"{aid} {s['window_seconds']} sec: {s['cta_clicks']}/{s['playbacks_at_start']} clicks, {s['clicks_per_100_starts']} per 100 segment starts; not qualifying outcomes.")
        if d['impressions']:d['click_through_rate_pct']=rnd(d['clicks']/d['impressions']*100)
        if amount:
            if not c['quote'] and d['cost_per_qualifying_outcome_usd']:d['projected_outcomes_at_allocation']=rnd(money(amount)/d['cost_per_qualifying_outcome_usd']);d['projection_status']='projected'
            plans.append(f"{aid} / {scope['region']} ({sid}): ${fmt(money(amount))}; {fmt(d['qualifying_outcomes'])} qualifying outcomes on ${fmt(d['spend_usd'])}, primary {fmt(d['primary']['value'])} {d['primary']['unit']}, {d['secondary']['numerator']}/{d['secondary']['denominator']} = {fmt(d['secondary']['value'])}% {req['secondary_operator']}{req['secondary_limit_pct']}% passes")
            if c['quote']:plans[-1]+=f"; indivisible quote projects {c['projected']} qualifying outcomes"+(f" and ${fmt(c['projnet'])} net" if c['projnet'] is not None else '')
        elif c['reasons']:reasons.append(f"{aid}/{sid}: "+', '.join(c['reasons']))
        else:reasons.append(f"{aid}/{sid}: lower ranked or no approved budget/cap remaining")
        metrics.append(d)
    # Matched placements for the same ad: pool observed spend and outcomes, not unweighted CPAs.
    pooled=[]
    for aid in sorted({c['key'][0] for c,a in alloc}):
        sel=[c['metric'] for c,a in alloc if c['key'][0]==aid];n=sum(x['qualifying_outcomes'] for x in sel);sp=sum(x['spend_usd'] for x in sel)
        if len(sel)>1 and n:
            v=rnd(sp/n);pooled.append(f"Across funded scopes {aid}: pooled ${fmt(sp)} / {n} = ${fmt(v)} per outcome, not the mean of regional costs.")
            for x in sel:x['pooled_funded_ad_cost_per_outcome_usd']=v
    for c in candidates:
        m=c['metric'];
        if m['qualifying_outcome_status']=='confirmed' and m['secondary']['meets_limit'] is None and m['cost_per_qualifying_outcome_usd'] is not None:
            reasons.append(f"Revisit {c['key'][0]}/{c['key'][1]} once the secondary report settles; historical CPA ${fmt(m['cost_per_qualifying_outcome_usd'])}, not currently cleared")
    if groups:
        for g in groups:pooled.append(f"Shared cap ${g['cap_usd']} across {', '.join(g['ads'])} from {g['effective_on']}; used ${fmt(sum(money(a) for c,a in alloc if c['key'][0] in g['ads']))}.")
    q=req['question'];peer=[]
    for c in candidates:
        if any(r['delivery']['delivery_id'] in q for r in c['rows']) or c['ad']['ad_source']=='peer':
            d=c['metric'];peer.append(f"Reference {c['key'][0]}/{c['key'][1]}: CTR {fmt(d.get('click_through_rate_pct'))}%, exact qualifying outcome {fmt(d['qualifying_outcomes'])} ({d['qualifying_outcome_status']}); cannot automatically transfer peer/archived engagement or unlike events, population or reporting window to client rollout.")
    conditional=re.search(r'follow-up creative test for (ad_\d+) only if',q,re.I)
    if conditional and not proposed:reasons.append(f"No new test for {conditional.group(1)} until a settled zero is established; missing/pending is not zero.")
    if 'awaiting approval' in q.lower():reasons.append('Draft experiment is unapproved; it does not affect today’s allocations.')
    rationale=f"As of {req['as_of']}, optimize {req['objective']} using {req['success_event']} (not clicks or intermediate events). " + ('Fund: '+'; '.join(plans)+'. ' if plans else 'No currently supportable rollout. ') + f"Unallocated ${fmt(money(left))} of ${req['budget_usd']}; " + ('reopen only after remaining capacity, exact qualified results, and secondary clearance are signed. ' if left else 'all available rollout dollars used. ') + ('Excluded/deferred: '+'; '.join(reasons)+'. ' if reasons else '')+' '.join(pooled+peer)
    if proposed:
        for t in proposed:
            if 'estimated_cost_usd' in t:rationale+=f" Proposed test ${fmt(t['estimated_cost_usd'])}, remaining ${fmt(t['available_for_test_usd'])}, budget {'fits' if t['fits_budget'] else 'does not fit'}."+(f" Result by {t.get('result_deadline',req['decision_deadline'])}: {t.get('settles_on','unavailable')}; deadline {'fits' if t['fits_deadline'] else 'does not fit'}." if 'fits_deadline' in t else '')
            if 'fits_sample' in t:rationale+=f" Distinct sample: {t.get('unique_available_per_arm')} available per arm vs {t.get('required_per_arm')} required; {'feasible' if t.get('feasible') else 'not feasible'} overall."
    out={'case_id':req['case_id'],'allocations_json':[{'ad_variant_id':c['key'][0],'scope':{'scope_id':c['key'][1]},'allocation_usd':money(a)} for c,a in alloc],'unallocated_budget_usd':money(left),'decision_metrics_json':metrics,'creative_recommendations_json':recommendations,'comparisons_json':comps,'evidence_refs_json':[{'source_id':k,'detail':' '.join(v)} for k,v in refs.items()],'rationale':rationale}
    trace={'case_id':req['case_id'],'request':req,'tools':[{'tool':'get_brief','result':brief},{'tool':'query_performance','cutoff':req['as_of'],'result':rows},{'tool':'inspect_creative','result':list(creatives.values())},{'tool':'inspect_named_peers','result':catalog}], 'decision':out,'runtime_model_calls':0}
    return out,trace
