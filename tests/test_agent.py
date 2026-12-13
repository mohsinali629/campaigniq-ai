"""Release tests; worked outputs are used solely by this isolated test suite."""
from pathlib import Path
import sys, json, csv, pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from campaigniq.data import Corpus,latest,read_requests
from campaigniq.agent import run_case
from campaigniq.planner import passes,cents,parse_shared,unit_terms,allocate
from campaigniq.comparisons import price_test
from campaigniq.semantics import semantic_rank,check_creative
ROOT=Path(__file__).resolve().parents[2]
@pytest.fixture(scope='module')
def corpus():return Corpus(ROOT/'dataset')
def test_cutoff_versions():
    a=[{'reported_on':'2026-01-01','effective_on':'2026-01-01','limit_id':'a'},{'reported_on':'2026-01-02','effective_on':'2026-01-04','limit_id':'b'}]
    assert latest(a,'2026-01-03',True)['limit_id']=='a'
    assert latest(a,'2026-01-04',True)['limit_id']=='b'
@pytest.mark.parametrize('value,op,limit,expected',[(8,'<=',8,True),(94,'>=',94,True),(None,'<=',8,None),(0,'<=',0,True),(9,'<=',8,False),(93,'>=',94,False)])
def test_guardrails(value,op,limit,expected):assert passes(value,op,limit)==expected

def test_cents():assert cents(12.349)==1234

def test_semantic_rank():assert semantic_rank('blue shoe on foot',['red car','blue shoe side view'])[1]>semantic_rank('blue shoe on foot',['red car','blue shoe side view'])[0]

def test_shared_cap_current_only():
    r={'as_of':'2026-01-02','question':'The shared cap covers ad_1 and ad_2 together. The shared cap published and effective on 2026-01-01 was $90. The shared cap published and effective on 2026-01-03 is $100.'}
    assert parse_shared(r)[0]['cap_usd']==90

def test_abbreviated_product_terms():
    q={'question':'The signed contribution terms published and effective on 2026-01-01 are $22 per qualifying unit for ad_09 and $25 for ad_11. These amounts already reflect returns and offer credits.','as_of':'2026-01-02','outcome_value_usd':'','incentive_cost_usd':'2'}
    assert unit_terms(q,{'ad':{'ad_id':'ad_11'}},None)==(25,0)

def test_two_arm_price():
    p=price_test('A useful comparison requires at least $24 of media per arm plus a one-time $12 setup fee.','',59,'2026-01-01');assert p['estimated_cost_usd']==60 and not p['fits_budget']

def test_explicit_review_deadline():
    q='Both arms must report by January 31.';n='The separate New York test slot is January 28. The agreed media floor is $22 for each arm and the experiment readout setup is $6 once. Each arm must book 15 distinct eligible recipients, with 34 available per arm in total and 18 assigned per arm per day. Allow two days after delivery.'
    p=price_test(q,n,50,'2026-01-30');assert p['settles_on']=='2026-01-31' and p['fits_deadline'] and p['fits_budget']

def test_roster_blocks_fast_slot():
    n='Start February 22 and allow two more days after delivery. Standard costs $28 total, needs 24 assigned users per arm, has 30 available per arm in total, and delivers 12 per arm per day. Accelerated costs $22 total, needs 16 per arm, can deliver 16 per arm per day, and has 13 approved unique users per arm in total for the entire slot.'
    p=price_test('Result by February 25.',n,30,'2026-02-25');assert not p['feasible'] and p['alternatives'][0]['settles_on']=='2026-02-26'

def test_media_hash_matches(corpus):
    r=read_requests(ROOT/'dataset/sample_marketing_requests.csv')[0];rows=corpus.query_performance(r);a=next(corpus.inspect_creative(x) for x in rows if x['ad']['media_path']);assert a['media'][0]['sha256'] in corpus.annotations

def test_no_sample_answer_in_agent():
    for p in (ROOT/'code/campaigniq').glob('*.py'):assert 'sample_output.csv' not in p.read_text()

@pytest.mark.parametrize('row',read_requests(ROOT/'dataset/sample_marketing_requests.csv'),ids=lambda x:x['case_id'])
def test_worked_allocations(corpus,row):
    expected={r['case_id']:r for r in read_requests(ROOT/'dataset/sample_output.csv')};out,trace=run_case(corpus,row)
    def normalize(xs):return {(a['ad_variant_id'],a['scope']['scope_id']):a['allocation_usd'] for a in xs}
    assert normalize(out['allocations_json'])==normalize(json.loads(expected[row['case_id']]['allocations_json']))
    assert float(expected[row['case_id']]['unallocated_budget_usd'])==out['unallocated_budget_usd']
    assert all(c['allocation_usd']>=0 for c in out['allocations_json'])
