# Capturing and reviewing actual model answers

This is Student 3 operator tooling, separate from the shared API and agent tools.
It freezes real retrieval output, constructs a fixed claim/citation prompt, and
captures a local llama.cpp completion. It does not download/start models or approve
sources. Nothing in this guide establishes final model quality or reviewer independence.

## Prepare a private packet

Run from the repository root with the virtual environment activated. Use a new
filename/directory for every attempt; existing packets/captures are never overwritten.
Keep all incident text, raw answers and review worksheets under ignored .cache.

```powershell
# Use the approved corpus/features for the experiment; these select the baseline.
$env:RETRIEVAL_CORPUS = 'development'
$env:OFFICIAL_MALWARE_GRAPH = '0'
$env:OFFICIAL_VULNERABILITY_GRAPH = '0'
$env:HF_HUB_OFFLINE = '1'
New-Item -ItemType Directory -Force .cache/answer_eval | Out-Null
python -m rag.cli query "Repeated failed authentication and password guessing" --mode hybrid --incident-id demo-inc-ssh --top-k 3 --include-provenance | Out-File -Encoding utf8 .cache/answer_eval/retrieval.json
python -m evaluation.answer_capture prepare --retrieval .cache/answer_eval/retrieval.json --packet .cache/answer_eval/packet.json --model-label qwen-soc-v1
```

Use the same incident query, source configuration, prompt version and generation
settings when comparing modes/models. Prepare one packet per mode/model. No-RAG
may answer from model knowledge without citations; its factual correctness needs
independent ground truth. The evidence-support rate is not a No-RAG quality score.
RAG modes are instructed to abstain if their supplied evidence is insufficient.
Source reference IDs and exact excerpts are preserved; scores are not probabilities.
The harness cannot prove the supplied retrieval file came from an authentic tool.

## Capture when the model owner has a server ready

Student 1 must supply an agreed single-model llama.cpp server with one slot
(--parallel 1), a chat template, enough context, and a documented model artifact
and serving build. The current infrastructure's mutable image/weight selection
does not by itself provide a reproducible model pin. This harness records the
operator label and server-reported identity but leaves model_identity_verified=false.

```powershell
python -m evaluation.answer_capture capture --packet .cache/answer_eval/packet.json --output-dir .cache/answer_eval/capture_01 --endpoint http://127.0.0.1:8080 --deadline-seconds 120
```

Only HTTP loopback IPs with explicit ports are allowed. Environment proxies and
redirects are disabled. Authentication gateways, remote providers, multi-model
routers and servers lacking the required native endpoints are unsupported.

The harness reads /props, renders /apply-template, and counts /tokenize IDs with
special-token parsing enabled. It checks input + output reserve + eight tokens
against the reported slot context, then sends those exact IDs to /completion.
It does not approximate SLM context using the embedding tokenizer or truncate
evidence. If a packet is too large, agree a larger model context or prepare a new,
explicitly changed experiment configuration; do not silently trim a frozen packet.

Generation uses temperature=0, a fixed seed, cache_prompt=false and a JSON schema.
These are grammar-constrained claim outputs, not unrestricted chat benchmark
answers. Defaults not explicitly overridden are recorded in the raw server
response; hardware/build differences can still affect reproducibility. Native
response token/context counts and normal-stop/truncation status must be present
and consistent. Server identity is compared before and after capture.

capture.json preserves the raw response and exact request. A missing endpoint,
budget/format failure or runtime change is not scored as a correct answer or a
retrieval miss. Invalid/truncated model outputs are retained with a failure status;
do not exclude them when later reporting model failure rates. Failed captures exit
nonzero. A valid structured answer can still contain fabricated citations or
unsupported claims; its diagnostics expose citation errors without repairing them.

The system prompt treats source/query text as untrusted data and escapes angle
delimiters in the user JSON. This is a prompt boundary mitigation, not proof of
prompt-injection resistance. No model tools or execution path are exposed here.

## Independent review

For a valid answer with claims, capture also writes submission.json and a blank
review_template.json. Give the reviewer the packet, raw answer, source provenance
and claim submission. They must assess whether each quoted source supports its
claim; a real quote alone does not establish this. Save completed judgments to
a separate private file, then run:

```powershell
python -m evaluation.answer_capture review --capture-dir .cache/answer_eval/capture_01 --review .cache/answer_eval/completed_review.json --output .cache/answer_eval/review_summary.json
```

The command checks packet/capture bindings and original claims/evidence before
aggregating supplied labels. Every claim needs a nonblank assessor/rationale and
one of supported, unsupported or uncertain. Uncertain claims remain in the
denominator. Blank templates cannot produce a score. Independence and correctness
of reviewer labels remain unverified by software. Hashes are consistency checks,
not signatures or proof of authenticity.

An abstention has no claims and receives no invented citation/support score.
answerability_review_template.json is a separate unscored worksheet: a reviewer
needs independent incident labels to judge whether answering/abstaining was
appropriate. Answerability, incident correctness, data leakage and action safety
must be evaluated separately. Do not treat citation diagnostics as those metrics.

## Verification boundary

tests/test_answer_capture.py uses explicit mock transport/model/review fixtures.
The committed packet smoke records offline preparation and a missing-server
check only. Neither contains a real model answer or final model quality results.
The workflow follows the native endpoints in the
[llama.cpp server documentation](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md).
Pin and check the actual serving build with Student 1 before final experiments.
