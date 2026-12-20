# Auto-SRE Evaluation Benchmarks

This file is automatically updated by `evals/run_benchmark.py`.

> **Status:** Awaiting live benchmark run against a running Docker stack with a configured LLM provider.
> No synthetic or fabricated metrics are recorded here.

## How to Run

```bash
cp .env.example .env
# Add OPENAI_API_KEY (or ANTHROPIC_API_KEY / OPENAI_BASE_URL)
make up
make benchmark
```

## Metrics Tracked

| Metric | Definition |
| :--- | :--- |
| **Pass@1 (%)** | Percentage of bugs resolved and verified in the sandbox on attempt 1 |
| **Pass@3 (%)** | Percentage of bugs resolved and verified within `MAX_RETRIES=3` attempts |
| **MTTR (s)** | Mean Time to Resolution from incident ingestion to verified PR/branch creation |
| **Avg Tokens / Fix** | Mean LLM tokens consumed across resolved incidents |
| **Est. Cost / Fix ($)** | Estimated API cost computed from configured model pricing rates |

## Bug Suite (`evals/bug_catalog.json`)

| Bug ID | Module | Exception | Description |
| :--- | :--- | :--- | :--- |
| `bug-01-order-avg-price` | `app/orders.py` | `ZeroDivisionError` | Zero quantity in average unit price calculation |
| `bug-02-order-shipping-tier` | `app/orders.py` | `KeyError` | Missing optional `shipping_tier` key in order metadata |
| `bug-03-inventory-empty-batch` | `app/inventory.py` | `IndexError` | Selecting earliest batch from empty warehouse batch list |
| `bug-04-inventory-threshold-type` | `app/inventory.py` | `TypeError` | Comparing string restock threshold with integer stock level |
| `bug-05-billing-null-promo` | `app/billing.py` | `AttributeError` | Calling `.lower()` on nullable `promo_code` |
| `bug-06-billing-tax-override` | `app/billing.py` | `ValueError` | Invalid decimal conversion for non-numeric tax override string |
