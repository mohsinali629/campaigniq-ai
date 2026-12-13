# CampaignIQ | evidence-first campaign planner

HackerRank Orchestrate, December 2026. This source implements the supplied `Are the Campaigns Working?` task. The supplied data remain external to the code archive.

## Quick start

Extract the starter repository, then extract **the contents of code.zip into its code/ directory**. Use Python 3.10+ (tested on 3.13). From the repository root:

```sh
python -m venv .venv
# Activate the environment using your shell's activation command.
python -m pip install -r code/requirements.txt
python code/main.py
python code/evaluation/main.py
python -m pytest -q code/tests
```

The first run creates `output.csv` in the repository root, and `code/evaluation/scored_traces.jsonl`. The evaluator writes `code/evaluation/evaluation.md`. `--dataset`, `--requests`, `--output`, and `--trace` let the CLI target alternate input or output locations. Example: `python code/main.py --requests dataset/sample_marketing_requests.csv --output sample_predictions.csv --trace sample_traces.jsonl`. The release prediction file was generated via the same API and writer, never edited by hand.

## Architecture

```
request -> brief tool -> cutoff-filtered delivery / outcome / secondary / limits tools
        -> local creative tool (actual decoded pixels, served video windows)
        -> semantic intent and creative matching
        -> qualified cohort calculator + constraint-aware allocation
        -> controlled comparison / proposed edit and feasibility planner
        -> structured plan + source citations + execution trace
        -> independent evaluator
```

- `campaigniq/data.py`: read-only SQLite joins, strict case and cutoff access, current signed record selection inputs; named peer creative retrieval; local image decoding, video frame extraction, content hashing and visual evidence retrieval.
- `campaigniq/visual_observations.json`: reusable, content-addressed observations of 88 media paths (60 images, 28 videos; 84 unique hashes), prepared by ChatGPT GPT-6.2 vision from contact sheets and relevant playback-window frames during development. This is a **media observation cache**, not a case-answer table: no case IDs, budgets, allocations, labels, or expected predictions. Every accessed asset is re-read and hash-verified. Videos retain timestamp-scoped observations and actual sampled-frame hashes. No external model API key is needed to reproduce this release. Unknown content has no invented description.
- `campaigniq/semantics.py`: word and character n-gram TF-IDF semantic retrieval across copy, visual evidence and creative constraints; explicit positive clearance checks for high-stakes asset/placement requirements.
- `campaigniq/planner.py`: exact requested event, report status, weighted secondary rate, eligibility, current caps, shared ceilings, minimum observations, fixed booking forecasts and net economics. Fractional rollout uses observed yield or net value per ad dollar and cent-bounded funding; mutually exclusive bookings are evaluated as whole alternatives. Guardrails must hold per funded cohort; unverified funds remain unused.
- `campaigniq/comparisons.py`: delivery-to-arm joins, descriptive or controlled comparisons, separate handling of unverified overlapping cohorts, current test cost and distinct-subject/date checks. No future experiment is treated as settled evidence.
- `campaigniq/creative.py`: intent similarity against reusable experiment concepts, source-grounded references, relevant frame/segment observations, peer inspiration, single-variable proposals. Text is a proposal, not an authorized offer or demonstrated causal effect.
- `campaigniq/agent.py`: the callable `run_case(corpus, request)` coordinates tools and returns structured plan plus actual trace. `main.py` serializes that output directly into the exact eight-column CSV.
- `evaluation/main.py`: independent reconstruction of numerical metrics from original databases, comparison membership, trace and evidence provenance, budget/eligibility/signed-cap/secondary safety, experiment feasibility, and CSV integrity. One verdict per scored case in `evaluation.md`.

## Evaluation and honesty

The 37 worked examples are used only for regression verification, never at prediction time. The final agent does not import `sample_output.csv`. Sample allocation matching checks exact ad/scope/USD amounts and unallocated budget; it does not measure semantic answer similarity or hidden scoring. The evaluator checks numeric and structural invariants, not independent human truth judgments of every suggested creative. The deterministic cent allocator assumes linear historical yield and handles the supplied single shared cap and single-choice fixed reservations; it does not claim to solve arbitrary overlapping nonlinear budget constraints. The model-informed cache is specific to the supplied media content; a new corpus would need new visual observations or a live vision provider. Semantic similarity and creative condition interpretation may make mistakes. The final scored run was local, with **zero external model API calls**; GPT-6.2 was used for code and precomputed media observations. No hidden evaluation or official score is available.

See `evaluation/evaluation.md`, `evaluation/usage_report.md`, `evaluation/scored_traces.jsonl` and `evaluation/regression_tests.txt` for reproducible evidence.
