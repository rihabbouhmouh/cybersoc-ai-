
# Intelligent Cybersecurity SOC Assistant

## Project Overview

This project aims to design and implement an intelligent Security Operations Center (SOC) assistant using:

- Small Language Models (SLMs)
- Hybrid RAG
- Knowledge Graphs
- Agentic AI
- LLMOps
- Cybersecurity automation
- Human-in-the-loop response approval

## Main Technologies

- Python
- FastAPI
- React / TypeScript
- LangGraph
- Neo4j
- Qwen / Phi
- Ollama / vLLM
- Vector Database
- MITRE ATT&CK
- CVE / CWE
- Docker

## Project Architecture

Alert
→ Detection
→ RAG / Knowledge Graph Investigation
→ Agentic Analysis
→ Explanation
→ Risk Assessment
→ Recommended Action
→ Human Approval
→ Controlled Execution
→ Monitoring / Audit

## Team Modules

### Member 1
SLM Benchmark and Inference Optimization

### Member 2
Vector RAG and Cybersecurity Knowledge Base

### Member 3
Knowledge Graph and Graph-RAG

### Member 4
Agentic AI, LLM Security and Response

### Member 5
FastAPI, React Dashboard, LLMOps and Integration

## Project Status

Student 3's retrieval/enrichment baseline is implemented and independently testable.
Team integration for model serving, agents, incident APIs/UI and controlled response
remains pending; this repository does not yet demonstrate the complete SOC flow.

Start here for Student 3: [current implementation/acceptance report](docs/Aya_student3_current_status.md)
and [review order and owner handoff](docs/Aya_student3_handoff.md).
The [authored-corpus baseline report](docs/Aya_student3_report.md) and
[baseline demo](docs/Aya_integration_demo.md) remain historical references.

Student 3: see [environment setup and integration review notes](docs/Aya_stu3_setup.md).
Vector retrieval: [ingestion, queries and smoke evaluation](docs/Aya_vector_rag.md).
Graph retrieval: [proposed schema, ingestion and verification](docs/Aya_graph_rag.md).
Hybrid retrieval: [rank fusion, failure behavior and comparison](docs/Aya_hybrid_rag.md).
Student 3 handoff: [RAG/KG tool contracts](docs/Aya_tools_handoff.md) and
[progress and remaining work](docs/Aya_progress.md).
Ingestion safety: [review manifest and index consistency](docs/Aya_ingestion_review.md).
Threat intelligence: [offline/live CVE enrichment tool](docs/Aya_threat_intelligence.md).
Contract proposal: [optional source filters and provenance](docs/Aya_filter_provenance_contract.md).
Evaluation: [negative/adversarial retrieval cases and grounding review](docs/Aya_robustness_grounding.md).
Reproducibility: [pinned embedding artifacts and runtime](docs/Aya_embedding_lock.md).
Operations: [Student 3 status checks and local tool telemetry](docs/Aya_tool_operations.md).
Experiment: [vector abstention calibration/validation study](docs/Aya_abstention_study.md).
Knowledge intake: [private candidate staging and review workflow](docs/Aya_candidate_intake.md).
Automated checks: [Student 3 offline CI and schema drift checks](docs/Aya_ci_checks.md).
Integration diagnostics: [synthetic evidence, status and agent handoff checks](docs/Aya_integration_checks.md).
Tool performance: [repeated retrieval boundary timing](docs/Aya_tool_latency.md).
Evaluation data: [candidate checks and independent review](docs/Aya_evaluation_data_review.md).
Official knowledge: [pinned MITRE ATT&CK import and migration notes](docs/Aya_official_attack_import.md).
Team integration: [Student 1 infrastructure review](docs/Aya_student1_integration_review.md).
Official retrieval: [opt-in preview and provenance contract notice](docs/Aya_official_retrieval_preview.md).
Graph matching: [official-source lexical anchors and limits](docs/Aya_official_graph_matching.md).
Malware knowledge: [official ATT&CK USES relationships](docs/Aya_official_malware_graph.md).
Malware retrieval: [opt-in graph/hybrid integration and contract notice](docs/Aya_malware_aware_retrieval.md).
Embedding safety: [query/document token limits](docs/Aya_embedding_token_limits.md).
Weakness knowledge: [official CWE subset and graph](docs/Aya_official_cwe_import.md).
Vulnerability knowledge: [official CVE records and attributed CWE links](docs/Aya_official_cve_cwe_links.md).
Incident visualization: [proposed graph view adapter for Student 4](docs/Aya_incident_graph_view.md).
Vulnerability retrieval: [explicit CVE/CWE graph preview and contract notice](docs/Aya_vulnerability_graph_retrieval.md).
Final evaluation preparation: [frozen-dataset runner and review boundary](docs/Aya_reviewed_evaluation_runner.md).
Model-answer evaluation: [private capture and claim review](docs/Aya_model_answer_evaluation.md).
Student 3 status (7 December): [completed scope, validation and remaining team inputs](docs/Aya_independent_work_complete.md).
Historical integration status (3 December): [real-service checks, results and team handoff](docs/Aya_final_integration.md).
Canonical incident graph: [authorized ingestion and Student 4 wiring](docs/Aya_canonical_incidents.md).

The role list above predates the supplied team agreement; confirm ownership with
the team before changing shared modules.

## Deadline

01/01/2027
