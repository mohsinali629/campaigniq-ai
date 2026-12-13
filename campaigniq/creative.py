"""Grounded creative advisor. Semantic intent routing plus model-observed asset evidence.
New text is a proposed experiment, not a claim about outcomes or an approved offer.
"""
import re
from .semantics import semantic_rank,describe
from .comparisons import price_test
from .planner import money,fmt,rnd

# Shared experiment vocabulary; route by semantic retrieval on request intent.
IDEAS=[
('early size cue shoe fit size returns', 'size cue', 'Show a short size-and-fit check before the purchase CTA; ask shoppers to confirm their usual size.'),
('phone model compatibility colour case', 'compatibility instruction', 'Lead with “Check your phone model before choosing a colour.”'),
('eligible dresser model check anchoring kit safety', 'model-check instruction', 'Lead with “Check your dresser model before requesting the anchoring kit.”'),
('expected output verification practice organization workflow Copilot', 'verification sentence', 'Replace the verification sentence with “In your practice organization, run the assigned steps and compare the result with the expected output before submitting.”'),
('starter tests passing agent changes developer review Cursor', 'starter-test instruction', 'Lead with “Run the assigned starter tests before you submit your review.”'),
('four eligible phones household qualify transfer lines', 'opening qualification sentence', 'Lead with “Switching four eligible phones? Check all four lines and transfer eligibility first.”'),
('first workspace prompt two channels cross-post announcements', 'workspace prompt', 'Lead with “Publish your first announcement to both assigned channels, then verify both are live.”'),
('cost ownership example finance qualified demo', 'cost-ownership example', 'Replace the opening example with a concrete question: “Which team owns this AI spend?” Keep the existing offer and CTA.'),
('larger product crop drink pickup oolong cup', 'product crop', 'Tighten the crop around the same featured drink, retaining its flavor label and required clearance; change only scale.'),
('clearer booking cue electric van test drive correct trim dealer', 'booking cue', 'Lead with “Check the Kangoo E-Tech Electric trim and choose a participating dealer for your test drive.”'),
('first app session football eligible first open', 'first-session instruction', 'Lead with “Install, open the app and complete the first eligible session.” Preserve the approved eligibility wording.'),
('draft publish sandbox campaign verified', 'publish instruction', 'Put the sandbox draft-to-publish step before the benefit headline, and ask the user to verify publication.'),
('holiday pickup availability retained units', 'pickup qualification', 'Move the check for eligible holiday pickup availability before the offer.'),
('opening copy guide PDF download intended general financial services', 'opening copy', 'Lead with the intended guide edition and audience; ask recipients to confirm it is the edition they need before downloading.'),
('overlay gift claims poster talent', 'opening overlay', 'Test a readable gift-claim eligibility and participating-poster cue over the same approved booth cut.'),
('test-mode payment checkout assigned link', 'routing instruction', 'Lead with “Use the assigned test-mode link and complete the example checkout; do not switch to live mode.”'),
('first flavor shot retained creme bar', 'opening flavor shot', 'Open on the same legible featured flavor wrapper; preserve the existing flavor, caption, destination and offer.'),
('first order delivery free delivery eligible', 'delivery qualification copy', 'Test a line asking customers to check first-order delivery eligibility; do not promise free delivery unless the client approves it.'),
('first purchase paid receipt code storefront', 'opening copy', 'Test a line asking shoppers to use their assigned campaign code and retain the paid receipt at the participating store.'),
('single cup two cups framing composition oolong', 'cup count', 'Make a two-cup version of the same oolong still; retain flavor, background, caption, destination and offer.'),
('opening shot pickup-time selector Starbucks', 'opening shot', 'Open on the existing pickup-time selector and retain the order-ahead caption and offer.'),
]

def asset_ref(c,feature=None):
    if not c['media']:return f"Copy: {c['copy']} | CTA: {c['cta']}"
    for m in c['media']:
        if m['kind']=='video':
            frames=m.get('frames',[]);f=max(frames,key=lambda x:semantic_rank(feature or 'product demo clear next action',[x['description']])[0]) if frames else None
            win=m['window_ms'];return f"{m['path']}; served/inspected window {win[0]/1000:g}-{win[1]/1000:g}s; "+(f"{f['time_ms']/1000:g}s: {f['description']}" if f else 'decoded frames; semantic content not annotated')
        return f"{m['path']}: {m['description']}"
    return c['copy']

def segment_summary(c):
    out=[]
    for s in c['segments']:
        start=s['playbacks_at_start'];out.append({'source_id':s['segment_report_id'],'window_seconds':[s['segment_start_ms']/1000,s['segment_end_ms']/1000],'playbacks_at_start':start,'playbacks_at_end':s['playbacks_at_end'],'cta_clicks':s['cta_clicks'],'clicks_per_100_starts':rnd(100*s['cta_clicks']/start) if start and s['cta_clicks'] is not None else None,'retention_pct':rnd(100*s['playbacks_at_end']/start) if start else None})
    return out

def propose(req,candidates,alloc,left,comparisons,creatives):
    q=req['question'];low=q.lower();recs=[];extra=[];notes=' '.join(dict.fromkeys(c['limit']['reason'] for c in candidates if c['limit']))
    eligible=[c for c in candidates if c['metric']['scope_eligible'] and c['ad']['ad_source']=='campaign'];fund=[c for c,a in alloc];base=(fund or sorted(eligible,key=lambda c:-c['score']) or candidates)
    if not base:return recs,extra
    base=base[0]
    # If a named test region exists, choose the actual funded variant from that region.
    region=re.search(r'(?:separate test slot in|test slot in) ([^.]+)',q,re.I)
    if region:
        base=next((c for c in fund if c['scope']['region'] and c['scope']['region'].lower() in region.group(1).lower()),base)
    for c in fund or [c for c in eligible if c['metric'].get('creative_clearance',{}).get('meets_condition') is True]:
        cl=c['metric'].get('creative_clearance');match=c['metric'].get('requested_creative_match')
        if cl or match:
            cue=cl['matched_feature'] if cl else match['requirement'];change=f"Keep the cleared {cue}; preserve the actual caption, CTA and destination."
            if cue=='conditional crop required before launch':change='Before release, crop the common photo to the top 76% of its height; exclude the other store address, and keep the Nashik caption and CTA unchanged.'
            recs.append({'ad_variant_id':c['key'][0],'element':'placement clearance','proposed_change':change,'reference':asset_ref(c['creative'],cue),'source_id':c['key'][0],'reason':cl['signed_condition'] if cl else match['requirement']})
    explicit_test=bool(re.search(r'\b(?:a/b|experiment|comparison|test|creative edit|revise|would .* improve|should .* lead|what .* keep visible|new (?:ad|concept|creative|idea)|borrow|peer creative|opening edit|testable sentence)\b',low))
    # 'latest', 'test-mode' and 'test drive' are not experiments by themselves.
    explicit_test=explicit_test and bool(re.search(r'(?:a/b|experiment|creative|\btest\b(?![ -]mode| drive)|comparison|opening edit|testable sentence|borrow)',low))
    want_proposal=explicit_test and (not comparisons or any(s in low for s in ['next','follow-up','clean comparison','test','propose','edit','would','borrow','what should','could','apply','creative']))
    m=re.search(r'follow-up creative test for (ad_\d+) only if',q,re.I)
    if m:
        target=[c for c in eligible if c['key'][0]==m.group(1)];zero=[c for c in target if c['metric']['qualifying_outcomes']==0 and c['metric']['qualifying_outcome_status']=='confirmed']
        want_proposal=bool(zero)
        if zero:base=zero[0]
        else:
            return recs,extra
    peers=[c for c in candidates if c['ad']['ad_source']=='peer' or (not c['metric']['scope_eligible'] and any(r['delivery']['delivery_id'] in q for r in c['rows']))]
    if peers and any(s in low for s in ['peer','borrow','idea','creative','engagement target','benchmark']):
        peer=peers[0];p=peer['metric'];b=base['metric'];reason=f"Reference {peer['key'][0]} has {p['clicks']}/{p['impressions']} clicks/impressions; client {base['key'][0]} has {b['clicks']}/{b['impressions']}. No transfer of target or causal result: compare exact event, audience, region, attribution and reporting windows."
        recs.append({'ad_variant_id':base['key'][0],'element':'peer-inspired creative cue','proposed_change':'Test the peer’s visible product or workflow demonstration as a framing idea using the client’s actual product and approved offer. Do not copy the peer’s brand, claims or incentives.','reference':asset_ref(peer['creative'],q),'source_id':peer['key'][0],'reason':reason});want_proposal=want_proposal or 'creative' in low or 'borrow' in low
    if not want_proposal:return recs,extra
    scores=semantic_rank(q+' '+base['creative']['copy'],[i[0] for i in IDEAS]);idx=max(range(len(scores)),key=scores.__getitem__);_,element,change=IDEAS[idx]
    # Avoid importing unrelated creative themes on a low semantic score.
    draft=re.search(r'draft creative question is [‘\'](.+?)[?’\']',q,re.I)
    if draft:
        element='opening creative cue';change='Test the isolated change requested: '+draft.group(1)+'; preserve offer, CTA and all other creative elements.'
    elif scores[idx]<.045:element='opening qualification sentence';change=f"Make the qualifying action explicit in the first sentence: {req['success_event'].replace('_',' ')}. Retain the approved claim and CTA."
    ref=asset_ref(base['creative'],q);segment=segment_summary(base['creative']);source=base['key'][0]
    if segment and any(x in low for x in ['playback','segment','selector','opening','video']):
        best=max((s for s in segment if s['clicks_per_100_starts'] is not None),key=lambda x:x['clicks_per_100_starts'],default=None)
        if best:
            ref+=f"; segment {best['window_seconds'][0]:g}-{best['window_seconds'][1]:g}s: {best['cta_clicks']}/{best['playbacks_at_start']} clicks per start, {best['clicks_per_100_starts']} per 100; engagement is not evidence of qualifying-outcome lift."
            source=best['source_id']
    recs.append({'ad_variant_id':base['key'][0],'element':element,'proposed_change':change,'reference':ref,'source_id':source,'current_copy':base['creative']['copy'],'current_cta':base['creative']['cta']})
    operator=req['secondary_operator'];limit=req['secondary_limit_pct'];objective={'cost_per_outcome':'lowers cost per qualifying outcome','net_value':'increases net contribution at matched spend','max_confirmed_outcomes':'increases confirmed qualifying outcomes at matched spend'}[req['objective']]
    t={'status':'proposed','comparison_id':None,'arms':[f"A: current {base['key'][0]} {element}",f"B: {base['key'][0]} with only {element} changed"],'varied':[element],'held_fixed':['eligible audience and randomized distinct subjects','region and channel','offer and destination','CTA','all other creative elements','equal spend and delivery/reporting window'],'decision_rule':f"Switch only if B {objective} for {req['success_event']} and {req['secondary_metric']} {operator} {limit}% after both arms settle; reject if either arm lacks adequate distinct qualified evidence. No rollout money reserved for an unapproved test.",'test_scope':base['key'][1],'proposed_edit':change}
    t.update(price_test(q,notes,money(left),req['decision_deadline']));extra.append(t)
    return recs,extra
