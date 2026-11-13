# Candidate knowledge intake and private quarantine

This is an offline operator workflow, not a new agent tool or HTTP/API contract.
It does not fetch URLs, approve sources, edit the active corpus/manifest, write
indexes or execute instructions found in candidate text. Existing ingestion gates
remain mandatory. Review notes alone cannot promote knowledge.

## Inspect without persistence

```powershell
.\.venv\Scripts\python.exe -m rag.intake inspect datasets/knowledge_seed.json
```

The known development baseline reports valid_structure=true, known_records and
nine baseline_record_matches. Even then approval_granted and active_corpus_changed
remain false. A subset matching existing records is not permission to replace or
partially ingest the whole corpus.

Inputs must be UTF-8 JSON lists of 1-100 KnowledgeDocument records, at most 100 KB.
The existing strict schema requires a MITRE technique ID, its exact source URL,
project-authored summary and a syntactically valid calendar review date. A supplied
date is only a claim, not proof that review happened. Duplicate JSON keys and
source IDs, unsupported URLs and malformed/oversized inputs are rejected. This
does not import PDFs, raw logs, CVE records or arbitrary text files.

The inspection returns hashes and controlled reason codes, not text, matched
secrets, parser snippets, local filenames or private paths. It can flag some
instruction-like phrases and potential credential/private-key patterns. These
heuristics have false positives and false negatives, including obfuscated input;
absence of a flag is not evidence of safety or public provenance. Cybersecurity
documents legitimately describing attacks may need contextual review.

## Stage a metadata-only packet (default)

```powershell
.\.venv\Scripts\python.exe -m rag.intake stage datasets/knowledge_seed.json
```

The output includes packet_id. Data goes only under the fixed workspace-local,
git-ignored .cache/knowledge_quarantine directory. By default it stores a sanitized
receipt and blank review template, not candidate content or its source-file path.
The input file itself remains untouched in its original location.

Packet identity uses the original input-byte SHA-256 plus retention mode. Repeating
the same input/mode verifies and reuses the packet without overwriting it. JSON
formatting variants have different byte identities; canonical document fingerprints
also support content comparison. Existing receipts remain point-in-time snapshots
and report whether the current active review manifest still matches.

To verify, copy the emitted packet ID:

```powershell
.\.venv\Scripts\python.exe -m rag.intake verify <packet_id>
```

For metadata-only packets content_integrity=not_retained. Verification cannot
prove anything about original bytes that were not retained. Retained packets
compare the normalized candidate's canonical hash with its receipt. Neither mode
is a cryptographic attestation: a user with write access can forge both receipt
and files. Do not interpret consistent=true as approval, authenticity or safety.

## Optional retention of known-public content

```powershell
.\.venv\Scripts\python.exe -m rag.intake stage path/to/public_candidate.json --retain-public-content
```

This option is an explicit operator assertion that retaining the content is
appropriate; the software cannot verify that assertion. Potential-secret matches
still force metadata-only staging and retention_refused=true. No matching value
is echoed. The command exits nonzero for a blocked candidate even if its sanitized
metadata receipt was successfully staged. Invalid candidates create no packet.

Instruction-like but non-secret public text can be retained for human analysis,
with review-required flags. It remains untrusted JSON in quarantine, not executable
instructions or approved context. Retention uses normalized UTF-8 JSON, not the
original bytes/formatting. The original-byte digest and canonical-content digest
therefore have distinct meanings.

Quarantine is not encrypted, sandboxed or immutable. Use OS permissions and a
reviewed retention/access policy. Local staging uses a cross-process lock and
workspace-checked paths, not a database transaction. A failed operation can leave
a .partial-* folder for operator investigation; it is never ingested. There is
no automatic cleanup, deletion, retention timer or upload. Do not wipe all .cache
to clean packets: that directory also contains models and other local data.

## Review and promotion remain separate

1. Verify the original/public source, summary accuracy, provenance, reuse terms,
   private data and any embedded instructions. Inspect content as data; never
   execute embedded commands or follow instructions asking to override safeguards.
2. Record substantive reviewer notes using a pseudonymous reviewer_id and the
   template checks. Reviewer identity/independence is not authenticated here.
3. Decide reject, revise or propose promotion. Editing decision to approved in a
   template deliberately does nothing to the active corpus or approval state.
4. Propose the reviewed corpus/manifest, fixture and version/migration changes
   through a team-reviewed PR. Source hashes establish identity, not truth.
5. Use the existing corpus gates, new index/namespace rules and evaluations before
   adoption. Shrinking/changing data can require migration, not just upsert.

The CLI does not automate promotion, independent sign-off or manifest regeneration.
No staging command is exported by rag.tools or threat_intel.tools. The runtime
loads only its configured active datasets/indexes and never scans quarantine.

## Results and handoff

Verified for this checkpoint: 151 tests passed with live Neo4j and cached-model
integration enabled. Focused intake/report tests also passed after the handoff
updates, including review notes that cannot grant approval. No new source was
promoted and active datasets/manifests/indexes were not changed by intake.

The public baseline smoke staged a metadata-only receipt for nine known records,
verified repeat-call idempotence, retained no content and changed no active data.
The sanitized summary is evaluation/results/intake_smoke.json. Actual packets and
any reviewer notes remain private/ignored. Tests cover instruction flags, potential
secret non-retention, malformed/oversized inputs, duplicate keys, path traversal,
idempotence, retained-content tampering and review notes not granting approval.

Team note: this adds local operator intake only. Shared request/result schemas,
retrieval behavior, graph schema and live-provider settings are unchanged. Review
the staging/access/retention process before using real organizational material.

Suggested commit: `Add private candidate intake and quarantine review packets`.
