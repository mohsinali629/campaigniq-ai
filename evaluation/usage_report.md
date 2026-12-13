# Final scored run: model usage and cost

- Requests: **500** (all supplied scored requests).
- Output SHA-256: `2de83eed29308415d9ff1fc253f313c9da124a5155b126614f22ec5d90e8808f`.
- Runtime model providers / model names: none; local semantic retrieval and cached visual evidence.
- External model API calls: **0**.
- Billed runtime input tokens: **0**; billed runtime output tokens: **0**; total: **0**.
- Average billed tokens/request: **0**; estimated external inference API cost: **USD 0.00**; estimated per-request API cost: **USD 0.00**.
- The final run completed in 16.08 seconds in the build environment. Wall time varies on other hardware.

Development-time provider and model: OpenAI ChatGPT, GPT-6.2 (product name; exact internal runtime identifier and token accounting not exposed). GPT-6.2 inspected 88 local media paths (60 images, 28 videos), including relevant served windows. Identical media are deduplicated by SHA-256 into 84 content-addressed observations (56 image hashes, 28 video hashes). GPT-6.2 also assisted implementation and debugging. Development-time call counts, input/output tokens and marginal subscription costs are not available, and are **not** estimated or presented as zero. These are distinct from final scored-run API usage. The final scored run uses those visual observations with actual media re-reading, semantic TF-IDF ranking, and deterministic numerical verification. No external model inference is performed per scored request. This report does not claim free development-time compute or a live LLM integration.
