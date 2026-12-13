"""CampaignIQ command-line entrypoint. Generated output is never patched after writing."""
import argparse,csv,json,time
from pathlib import Path
from campaigniq.data import Corpus,read_requests
from campaigniq.agent import run_case
FIELDS=['case_id','allocations_json','unallocated_budget_usd','decision_metrics_json','creative_recommendations_json','comparisons_json','evidence_refs_json','rationale']
def compact(x):return json.dumps(x,ensure_ascii=False,separators=(',',':'),allow_nan=False)
def main():
    p=argparse.ArgumentParser();root=Path(__file__).resolve().parent.parent;p.add_argument('--dataset',type=Path,default=root/'dataset');p.add_argument('--requests',type=Path);p.add_argument('--output',type=Path,default=root/'output.csv');p.add_argument('--trace',type=Path,default=Path(__file__).parent/'evaluation'/'scored_traces.jsonl');args=p.parse_args();start=time.monotonic();c=Corpus(args.dataset);requests=read_requests(args.requests or args.dataset/'marketing_requests.csv');args.output.parent.mkdir(parents=True,exist_ok=True);args.trace.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open('w',encoding='utf-8',newline='') as f,args.trace.open('w',encoding='utf-8',newline='\n') as tr:
        w=csv.DictWriter(f,fieldnames=FIELDS,lineterminator='\n');w.writeheader()
        for n,r in enumerate(requests,1):
            out,trace=run_case(c,r);w.writerow({k:compact(v) if k.endswith('_json') else v for k,v in out.items()});tr.write(compact(trace)+'\n')
            if n%25==0 or n==len(requests):print(f'Generated {n}/{len(requests)} records',flush=True)
    print(f'Completed {len(requests)} cases in {time.monotonic()-start:.2f} seconds. Output: {args.output}',flush=True)
if __name__=='__main__':main()
