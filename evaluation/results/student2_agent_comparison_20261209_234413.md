# CyberSOC AI — Student 2: Single-Agent vs Multi-Agent

Execution UTC: 20261209_234413

**Pilot benchmark — synthetic scenarios; not expert-reviewed ground truth.**
Single-Agent = one SOC decision module (Hybrid RAG + one Qwen inference).
Multi-Agent = actual LangGraph workflow (Triage, Qwen, Investigation, Response).
Both read from the same RAG service; no actions are executed.

| Case | Architecture | Expected | Predicted | Correct | Latency (ms) | Evidence | Cited | Error |
|---|---|---|---|---|---|---:|---:|---|
| ssh_bruteforce | single_agent | suspected_brute_force | other_suspicious_activity | No | 41717.90 | 5 | 5 | — |
| ssh_bruteforce | multi_agent | suspected_brute_force | suspected_brute_force | Yes | 22794.24 | 5 | 5 | — |
| suspicious_dns | multi_agent | other_suspicious_activity | other_suspicious_activity | Yes | 32278.06 | 5 | 5 | — |
| suspicious_dns | single_agent | other_suspicious_activity | other_suspicious_activity | Yes | 63394.60 | 5 | 5 | — |
| insufficient_detail | single_agent | insufficient_information | suspected_brute_force | No | 57475.29 | 5 | 2 | — |
| insufficient_detail | multi_agent | insufficient_information | insufficient_information | Yes | 26889.21 | 5 | 5 | — |

## Aggregates

- **single_agent**: 3/3 runs without exception; classification match 1/3 successful runs; mean latency 54195.93 ms
- **multi_agent**: 3/3 runs without exception; classification match 3/3 successful runs; mean latency 27320.50 ms

## Interpretation constraints

- Timing includes local model and retrieval latency; cold-start/cache effects are not controlled.
- The single-agent baseline uses a different prompt and decision structure; not an identical workload.
- Reference labels are illustrative. Review/expand the dataset before reporting definitive accuracy.
- RAG relevance scores are **not** model confidence scores.
- This is a read-only planning test, not an active Security Gate rejection test.
- `human_review_required` for the baseline is a fixed safety policy; compare its behavior accordingly.
