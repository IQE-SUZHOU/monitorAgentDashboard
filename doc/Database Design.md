# Database Design

This document merges the Jenkins field dictionary, the Jenkins storage proposal, and the Analyzer design into a single schema that carries the chain automated test result → AI analysis → manual review → Dashboard display\.

**Association center:** **jenkins\_case\_executions\.case\_execution\_id**\. Automated test results are stored **only** in this table; the legacy **case\_results** table is **not retained**\. The fetcher writes only the Jenkins fact layer; analysis and review write their own side tables; the Dashboard only reads joins\.

# Tables and Relationships

## ER Diagram

Legend: **\|\|** exactly one; **o\|** zero or one; **o\{** zero to many\.

## Table Overview

|**Table**|**Granularity / primary key and unique constraints**|**Main content**|**Owner**|
|---|---|---|---|
|jenkins\_instances|instance\_id; canonical\_base\_url unique|HTTP\(S\) instance including context path, credentials excluded|fetcher/writer|
|jenkins\_jobs|job\_id; \(instance\_id, job\_full\_name\) and source\_id unique|Full folder/job name; source\_id keeps the original monitor hash|fetcher/writer|
|jenkins\_builds|build\_id; \(job\_id, build\_number\) unique|result/building, UTC start, millisecond duration, builtOn, parameters, metadata|fetcher/writer|
|jenkins\_build\_causes|build\_cause\_id; \(build\_id, cause\_index\) unique|Raw causes plus a nullable upstream FK|fetcher/writer|
|jenkins\_fetch\_runs|fetch\_run\_id; request\_key unique|Version, request hash, start/end, partial/failed/coverage|fetcher/writer|
|jenkins\_source\_snapshots|source\_snapshot\_id; \(fetch\_run\_id, source\_kind, source\_path\) unique|Source observation and digest, truncation, HTTP status, blob URI|fetcher/writer|
|jenkins\_case\_executions|case\_execution\_id; \(source\_snapshot\_id, suite\_index, case\_index\) unique|All execution states, plan matching, errors, bounded stdout/stderr; **the join key for analysis and review**|fetcher/writer|
|jenkins\_environment\_snapshots|environment\_snapshot\_id; fetch\_run\_id unique|Raw hardware/software keys, query projections, Docker declarations|fetcher/writer|
|jenkins\_resource\_observations|resource\_observation\_id; append\-only observations|Reachability history for job/build/path|fetcher/writer|
|agent\_analysis\_results|agent\_analysis\_id; unique constraints in section 11|Analysis versions and conclusions produced by the Agent for a JOB or a TESTCASE|analyzer|
|manual\_review\_results|review\_id; append\-only events|IQE manual review; may be attached to one analysis|review UI|
|issue\_categories|category\_id; category\_name unique|Issue category dictionary|configuration/shared|
|v\_dashboard\_case\_results \(VIEW\)|One row per case\_execution\_id|Automated execution ⊕ latest TESTCASE analysis ⊕ latest manual review; read\-only, see section 14|Dashboard|

**Logical associations do not masquerade as FKs:** resource\_observations\.build\_number is allowed to observe unregistered or deleted builds, so it deliberately carries no build\_id FK; upstream\_build\_id is nullable but, when populated, must point precisely to an upstream build in the same instance; the snapshot and path references inside environment\.provenance\_json and evidence\_refs are validated by the writer, not enforced as DDL hard FKs\.

# jenkins\_instances — Instance Registry \(4 fields\)

|**Field**|**SQLite type / nullability / default**|**Constraints, meaning, and source**|
|---|---|---|
|instance\_id|INTEGER, PK|Internal instance surrogate key; not an IP address and not a Jenkins business ID|
|canonical\_base\_url|TEXT, required, none|UNIQUE; canonicalized HTTP\(S\) instance from trusted configuration, preserving the context path and any non\-default port; credentials, query, and fragment are forbidden|
|display\_name|TEXT, nullable, none|Human\-readable display name; never used as an identity or join key|
|created\_at|TEXT, required, none|Local registration time in UTC, produced by the writer; not the Jenkins creation time|

# jenkins\_jobs — Job Source Registry \(5 fields\)

|**Field**|**Type / nullability / default**|**Constraints, meaning, and source**|
|---|---|---|
|job\_id|INTEGER, PK|Internal job surrogate key|
|instance\_id|INTEGER, required, none|FK → instances\.instance\_id; jobs with the same name are isolated per instance|
|job\_full\_name|TEXT, required, none|Full folder/job name, case preserved, e\.g\. folder/test; forms UNIQUE together with instance\_id|
|source\_id|TEXT, required, none|UNIQUE; sha256\(JSON\[canonical instance, job\]\), following the compatible monitor algorithm; a business task\_id must not be substituted|
|first\_seen\_at|TEXT, required, none|UTC time when the writer first observed the job; never rewritten after registration|

# jenkins\_builds — Current Build Projection \(12 fields\)

|**Field**|**Type / nullability / default**|**Constraints, meaning, and source**|
|---|---|---|
|build\_id|INTEGER, PK|Internal build surrogate key; JOB\-level agent\_analysis\_results may reference it|
|job\_id|INTEGER, required, none|FK → jobs\.job\_id; forms UNIQUE together with build\_number|
|build\_number|INTEGER, required, none|CHECK \> 0; the Jenkins number, not a software version|
|build\_result|TEXT, nullable, none|Raw Jenkins result value, e\.g\. SUCCESS/FAILURE/ABORTED/UNSTABLE/NOT\_BUILT; deliberately not a closed enum so plug\-ins can extend it; NULL while running or when unknown|
|is\_building|INTEGER, nullable, none|CHECK 0/1; Jenkins building flag; NULL means the source is missing, which is not the same as 0|
|started\_at|TEXT, nullable, none|Jenkins timestamp converted from milliseconds to UTC; first\_seen\_at must not be substituted|
|duration\_ms|INTEGER, nullable, none|CHECK ≥ 0; Jenkins duration, the build duration, not the collection duration|
|node\_name|TEXT, nullable, none|Verbatim projection of the Jenkins builtOn value; not a hardware serial number or a global node identity|
|parameters\_json|TEXT, nullable, none|json\_valid; object derived from actions\.parameters, while the original actions stay in the metadata snapshot; the duplicate\-parameter\-name policy follows the collection layer and must be disclosed|
|metadata\_json|TEXT, nullable, none|json\_valid; convenience projection of the latest trusted build metadata; audits rely on immutable snapshots|
|first\_seen\_at|TEXT, required, none|Local first\-observation time in UTC; fixed|
|last\_observed\_at|TEXT, required, none|Local latest valid observation in UTC; updates must be monotonic, so a late\-arriving older value never overwrites a newer projection|

# jenkins\_build\_causes — Current Build Cause Projection \(7 fields\)

|**Field**|**Type / nullability / default**|**Constraints, meaning, and source**|
|---|---|---|
|build\_cause\_id|INTEGER, PK|Internal cause surrogate key|
|build\_id|INTEGER, required, none|FK → builds\.build\_id; the downstream build being explained|
|cause\_index|INTEGER, required, none|CHECK ≥ 0; position in the current actions\.causes expansion; \(build\_id, cause\_index\) UNIQUE, and not a permanent source ID|
|upstream\_job\_full\_name|TEXT, nullable, none|cause\.upstreamProject; NULL when the cause is not an upstream cause|
|upstream\_build\_number|INTEGER, nullable, none|CHECK \> 0; cause\.upstreamBuild, never inferred from a nearby number|
|upstream\_build\_id|INTEGER, nullable, none|FK → builds\.build\_id; set only when the same instance, the complete upstream job name, and the build number match exactly and the build is registered; otherwise left NULL until collected|
|raw\_json|TEXT, required, none|json\_valid; the complete raw cause object including \_class, description, and similar fields|

This table is the latest projection\. When the cause order changes, the projection for that build is rebuilt in the same transaction; the immutable historical actions remain in the metadata source snapshot, and cause\_index is not claimed to be stable across collection runs\.

# jenkins\_fetch\_runs — Collection Batches \(11 fields\)

|**Field**|**Type / nullability / default**|**Constraints, meaning, and source**|
|---|---|---|
|fetch\_run\_id|TEXT, required PK, none|Host\-generated UUID text; PG UUID; not a Jenkins execution ID|
|build\_id|INTEGER, required, none|FK → builds\.build\_id; one batch binds to exactly one explicit build|
|request\_key|TEXT, required, none|UNIQUE; host\-trusted idempotency key, recommended ≤ 255 characters; unique across the database, so the caller namespace belongs inside the key|
|request\_sha256|TEXT, required, none|CHECK length 64; digest of the trusted canonical request; a different hash under the same key is rejected by the writer rather than compared by UNIQUE|
|collector\_version|TEXT, required, none|Actual collection software version, e\.g\. 0\.1\.0; not the database schema version|
|started\_at|TEXT, required, none|Local collection start in UTC|
|finished\_at|TEXT, nullable, none|Local collection end in UTC; NULL while running; required in a terminal state and must be ≥ started\_at, validated by the writer|
|fetch\_state|TEXT, required, none|CHECK running/complete/partial/failed/cancelled; complete covers only the current request scope and does not guarantee the full history|
|coverage\_json|TEXT, nullable, none|json\_valid; source availability/errors plus scope, truncation, and missing\-data notes; a partial run must state a clear reason|
|error\_code|TEXT, nullable, none|Stable machine\-readable error code; raw HTTP numbers and business conclusions must not be mixed into it|
|error\_message|TEXT, nullable, none|Bounded diagnostic text, redacted before writing; NULL when no error occurred|

# jenkins\_source\_snapshots — Immutable Source Observations \(15 fields\)

|**Field**|**Type / nullability / default**|**Constraints, meaning, and source**|
|---|---|---|
|source\_snapshot\_id|INTEGER, PK|Internal source snapshot surrogate key|
|fetch\_run\_id|TEXT, required, none|FK → fetch\_runs\.fetch\_run\_id|
|source\_kind|TEXT, required, none|CHECK metadata/junit/plan/summary/hw\_info/sw\_info/console/artifact; denotes an explicit source, not an analysis result|
|source\_path|TEXT, required, none|Requested REST or artifact\-relative path; \(fetch\_run\_id, source\_kind, source\_path\) UNIQUE; path normalization is validated by the writer|
|captured\_at|TEXT, required, none|Actual source capture time in UTC; not the database insert time and not the JUnit execution time|
|http\_status\_code|INTEGER, nullable, none|CHECK 100–599; NULL when there was no HTTP response, and a 200 must never be fabricated|
|availability\_state|TEXT, required, none|CHECK available/missing/forbidden/error/unknown; independent of build\_result|
|original\_sha256|TEXT, nullable, none|CHECK length 64; hash of the actual complete source bytes, filled only when fully obtained; cannot be reconstructed from an excerpt|
|retained\_sha256|TEXT, nullable, none|CHECK length 64; hash of the bytes actually retained; when serialized JSON differs from the HTTP bytes, provenance must say so|
|original\_bytes|INTEGER, nullable, none|CHECK ≥ 0; filled only when the complete source byte count is known; never estimated|
|retained\_bytes|INTEGER, nullable, none|CHECK ≥ 0; bytes actually retained; when both are known CHECK retained ≤ original; comparable only when both describe the same bytes|
|is\_truncated|INTEGER, required, 0|CHECK 0/1; whether the retained content is truncated; missing content for unknown/error states must not masquerade as complete through this boolean|
|payload\_json|TEXT, nullable, none|json\_valid; source JSON or derived JSON \(the representation layer must be stated\); CSV and logs must not be forced into JSON as raw text|
|blob\_uri|TEXT, nullable, none|URI of the immutable object actually committed; not a Jenkins live URL or download command; NULL when not archived|
|error\_code|TEXT, nullable, none|Error code for source retrieval or validation|

Original bytes and derived representations must never share hash or byte\-count fields\. The current fetcher does not yet provide the raw HTTP response, so a future writer must not guess those values\.

# jenkins\_case\_executions — Executions Within One Snapshot \(22 fields\)

|**Field**|**Type / nullability / default**|**Constraints, meaning, and source**|
|---|---|---|
|case\_execution\_id|INTEGER, PK|Internal execution surrogate key; **agent\_analysis\_results \(TESTCASE\) and manual\_review\_results must reference this key**|
|source\_snapshot\_id|INTEGER, required, none|FK → source\_snapshots\.source\_snapshot\_id; the writer must confirm source\_kind = junit, a cross\-table semantic that an ordinary FK cannot enforce|
|suite\_index|INTEGER, required, none|CHECK ≥ 0; position in JUnit suites\[\]|
|case\_index|INTEGER, required, none|CHECK ≥ 0; position in that suite's cases\[\]; the triple \(snapshot, si, ci\) is UNIQUE and duplicate names are not collapsed|
|source\_execution\_id|TEXT, required, none|Collection\-layer source:build:junit:si:ci, stable only within the snapshot; deliberately no global UNIQUE|
|suite\_name|TEXT, nullable, none|Full case\.className or suite\.name, keeping the SUT prefix; NULL when missing|
|case\_name|TEXT, nullable, none|JUnit case\.name verbatim; not a plan index|
|case\_status|TEXT, nullable, none|Raw JUnit status such as PASSED/FAILED/REGRESSION/SKIPPED, extensible by plug\-ins; NULL never means PASS; unless a manual review overrides it, this is the original automated status|
|duration\_seconds|REAL, nullable, none|CHECK ≥ 0; JUnit duration in seconds, not build milliseconds|
|execution\_started\_at|TEXT, nullable, none|Converted to UTC after a unique match against the trusted summary startAt; NULL when the time is missing or ambiguous|
|execution\_finished\_at|TEXT, nullable, none|Same for endAt; the writer validates ordering and never fabricates times from duration|
|plan\_index|INTEGER, nullable, none|CHECK ≥ 0; index in plan\.tests\[\] for a unique match; NULL when ambiguous|
|plan\_match\_state|TEXT, nullable, none|CHECK unique\_plan/ambiguous\_plan/unmatched\_plan; NULL when no matching was attempted|
|plan\_candidates\_json|TEXT, nullable, none|json\_valid; array of candidate indices, where an empty array differs from NULL \(not checked\)|
|execution\_parameters\_json|TEXT, nullable, none|json\_valid; the JUnit execution params object; NULL when not provided|
|plan\_parameters\_json|TEXT, nullable, none|json\_valid; params of the uniquely matched plan; the first entry must not be taken when the match is ambiguous|
|error\_details|TEXT, nullable, none|Raw JUnit errorDetails, with no root\-cause analysis|
|error\_stack\_trace|TEXT, nullable, none|Raw JUnit errorStackTrace|
|stdout\_excerpt|TEXT, nullable, none|Bounded head and tail excerpt of stdout as UTF\-8, currently ≤ 16 KiB per string; not a contiguous complete log|
|stderr\_excerpt|TEXT, nullable, none|Same for stderr; an empty string means originally empty, which is not the same as NULL \(source missing\)|
|output\_capture\_json|TEXT, nullable, none|json\_valid; original length/retained length/omitted/hash/truncated/strategy, following the monitor\_output\_capture structure|
|raw\_case\_json|TEXT, required, none|json\_valid; the case object retained by the collection layer, possibly with stdout/stderr already truncated; the raw name does not guarantee the complete original HTTP bytes|

# jenkins\_environment\_snapshots — Environment Projection per Batch \(11 fields\)

|**Field**|**Type / nullability / default**|**Constraints, meaning, and source**|
|---|---|---|
|environment\_snapshot\_id|INTEGER, PK|Internal environment snapshot key|
|fetch\_run\_id|TEXT, required, none|UNIQUE FK → fetch\_runs\.fetch\_run\_id; zero or one record per batch|
|hardware\_json|TEXT, nullable, none|json\_valid; key\-value content of hw\_info\.csv for the same build, original key names preserved|
|software\_json|TEXT, nullable, none|json\_valid; sw\_info\.csv; the Firmware literal br → LF behavior must be disclosed|
|declared\_docker\_image|TEXT, nullable, none|The single declaration in plan\.tests\.params\.DOCKER\_IMAGE; NULL when multiple images exist or a variable is unresolved; not proof of what actually ran|
|docker\_sources\_json|TEXT, nullable, none|json\_valid; per\-plan\-case array of suite/name/image/artifact sources; distinct images are never merged|
|provenance\_json|TEXT, required, none|json\_valid; hw/sw/plan paths, snapshot references, mapping version/missing/errors; internal JSON references must be checked by the writer; not a DDL FK|
|asic\_name|TEXT, nullable, none|Hardware ASIC name projection confirmed by the team; field mapping is never guessed|
|os\_name|TEXT, nullable, none|Confirmed OS name projection; never inferred from the Jenkins node name|
|sku\_name|TEXT, nullable, none|Confirmed SKU; cross\-history comparison requires a trusted source|
|device\_name|TEXT, nullable, none|Confirmed device name; not a generated serial number or a global device ID|

# jenkins\_resource\_observations — Append\-Only Reachability Observations \(9 fields\)

|**Field**|**Type / nullability / default**|**Constraints, meaning, and source**|
|---|---|---|
|resource\_observation\_id|INTEGER, PK|Observation event surrogate key; appended, never overwritten|
|job\_id|INTEGER, required, none|FK → jobs\.job\_id; establishes the instance origin|
|build\_number|INTEGER, nullable, none|CHECK \> 0; NULL means a job\-level observation; unregistered or deleted build numbers are retained, so this is deliberately not a build FK|
|source\_path|TEXT, required, none|The REST or artifact path that was checked|
|checked\_at|TEXT, required, none|Actual check time in UTC; a historical snapshot time must not stand in for a live check|
|http\_status\_code|INTEGER, nullable, none|CHECK 100–599; NULL on transport failure|
|availability\_state|TEXT, required, none|CHECK available/missing/forbidden/error/unknown; 404 is missing, 401/403 is forbidden, transport and 5xx are error|
|error\_code|TEXT, nullable, none|Stable diagnostic code|
|fetch\_run\_id|TEXT, nullable, none|FK → fetch\_runs\.fetch\_run\_id; NULL when the standalone probe does not belong to a collection batch|

When fetch\_run\_id is not NULL, the writer must verify that the job of that run's build equals job\_id and that any build\-level observation number matches; an ordinary FK only proves that each reference exists, not that they agree on instance and build\.

# agent\_analysis\_results — Agent Analysis Results

The table is named **agent\_analysis\_results** \(renamed from analysis\_results\)\. A TESTCASE analysis hangs off case\_execution\_id; a JOB analysis hangs off build\_id, where case\_execution\_id must be NULL\.

|**Field**|**Type / nullability / default**|**Constraints, meaning, and source**|
|---|---|---|
|agent\_analysis\_id|INTEGER, PK|Primary key \(previously BIGINT\)|
|agent\_analysis\_scope|TEXT, required, none|CHECK JOB / TESTCASE\. The MonitorAgent sets this field to JOB for a Jenkins job failure or to TESTCASE for a test case failure when it creates the record\.|
|case\_execution\_id|INTEGER, nullable, none|FK → jenkins\_case\_executions\.case\_execution\_id\. **Required for TESTCASE**; must be NULL for JOB\.|
|build\_id|INTEGER, nullable, none|FK → jenkins\_builds\.build\_id\. **Required for JOB**; optional for TESTCASE \(derivable from the execution\) or filled redundantly for easier filtering\. Writer validation: case\_execution\_id must be NULL for JOB; for TESTCASE it must be non\-NULL, and if build\_id is also filled it must match the build that owns that execution\.|
|analysis\_version|INTEGER, required, none|Starts at 1 and increments with each new analysis of the same job or test case run\. Unique per run: \(case\_execution\_id, analysis\_version\) UNIQUE for TESTCASE; \(build\_id, analysis\_version\) UNIQUE for JOB\.|
|analysis\_status|TEXT, required, none|CHECK pending / running / completed / failed\. Use agent\_analysis\_id to look up error details in the task record\.|
|created\_at|TEXT, required, none|Creation time in UTC \(previously TIMESTAMP; stored as UTC text to match the Jenkins layer, TIMESTAMPTZ available in PG\)|
|finished\_at|TEXT, nullable, none|End time in UTC\. When finished it should be filled and must be ≥ created\_at\.|
|analyzer\_version|TEXT, required, none|Versions of the rules, prompt, and model used for this analysis\.|
|category\_id|INTEGER, nullable, none|FK → issue\_categories\.category\_id\. When completed: use the Unknown category if the cause cannot be classified\. Leave NULL if the analysis failed\.|
|summary|TEXT, nullable, none|When completed: brief description of the observed failure\.|
|failure\_stage|TEXT, nullable, none|Stage at which the failure occurred \(optional\)\.|
|reasoning\_basis|TEXT, nullable, none|When completed: evidence supporting the classification and possible causes\. Distinguish observations from hypotheses\.|
|next\_action|TEXT, nullable, none|When completed: recommended troubleshooting step\.|
|evidence\_refs|TEXT, required, none|json\_valid; JSON array of evidence sources, locations, excerpts, and access statuses\. Use \[\] if no evidence is available\. Prefer referencing already\-stored source\_snapshot\_id / case\_execution\_id / blob\_uri; a live URL is a display convenience, not a long\-term identity\.|
|missing\_evidence|TEXT, nullable, none|When evidence is missing or the conclusion is uncertain: the missing information or the reasons for uncertainty\.|

## Example

```json
[
  {
    "agent_analysis_id": 802,
    "agent_analysis_scope": "JOB",
    "case_execution_id": null,
    "build_id": 7934,
    "analysis_version": 1,
    "analysis_status": "completed",
    "created_at": "2026-12-17T01:30:00Z",
    "finished_at": "2026-12-17T01:30:12Z",
    "analyzer_version": "rules-1.0/prompt-3/mock-model-v1",
    "category_id": 2,
    "summary": "The job timed out while downloading dependencies during setup. No tests ran.",
    "failure_stage": "Dependency download",
    "reasoning_basis": "Three consecutive connection attempts timed out before testing began. The node may have a connectivity issue reaching the package repository.",
    "next_action": "Check the node's proxy settings and test connectivity to the package repository.",
    "evidence_refs": [
      {
        "type": "console_log",
        "url": "https://jenkins.example/job/rocm/7934/console",
        "line_start": 1250,
        "line_end": 1255,
        "excerpt": "Attempt 3/3: connection timed out",
        "availability": "available"
      }
    ],
    "missing_evidence": "The test node's proxy settings at the time of failure are unavailable."
  },
  {
    "agent_analysis_id": 801,
    "agent_analysis_scope": "TESTCASE",
    "case_execution_id": 501,
    "build_id": null,
    "analysis_version": 1,
    "analysis_status": "completed",
    "created_at": "2026-12-17T01:30:00Z",
    "finished_at": "2026-12-17T01:30:12Z",
    "analyzer_version": "rules-1.0/prompt-3/mock-model-v1",
    "category_id": 2,
    "summary": "A request to the test service timed out during the test run.",
    "failure_stage": "Test execution",
    "reasoning_basis": "Three consecutive requests to the test service timed out, suggesting a possible network issue.",
    "next_action": "Check the node's proxy settings and test connectivity to the test service.",
    "evidence_refs": [
      {
        "type": "case_log",
        "url": "https://jenkins.example/job/rocm/7940/artifact/test.log",
        "line_start": 1250,
        "line_end": 1255,
        "excerpt": "Attempt 3/3: connection timed out",
        "availability": "available"
      }
    ],
    "missing_evidence": "The test node's proxy settings at the time of failure are unavailable."
  }
]
```

# manual\_review\_results — IQE Manual Reviews

A manual review is appended per jenkins\_case\_executions row; historical rows are never overwritten\.

|**Field**|**Type / nullability / default**|**Constraints, meaning, and source**|
|---|---|---|
|review\_id|INTEGER, PK|Primary key \(previously BIGINT\)|
|case\_execution\_id|INTEGER, required, none|FK → jenkins\_case\_executions\.case\_execution\_id|
|reviewed\_agent\_analysis\_id|INTEGER, nullable, NULL|Reserved foreign key\. Defaults to NULL\. When enabled, it references agent\_analysis\_results\.agent\_analysis\_id for the same test case run\. Writer validation: when non\-NULL, that analysis must have the same case\_execution\_id as this row and agent\_analysis\_scope = TESTCASE\.|
|category\_id|INTEGER, nullable, none|When confirming or changing a category: FK → issue\_categories\.category\_id|
|review\_comment|TEXT, nullable, none|Unless the initial review accepts the Agent's classification unchanged: the reason for the review decision or for the change|
|reviewer\_id|TEXT, required, none|Reviewer's account ID \(previously VARCHAR\)|
|reviewed\_at|TEXT, required, none|Review time in UTC\. Append a record for each change\. Order by reviewed\_at, then review\_id\.|
|blocking\_decision|TEXT, nullable, none|CHECK Blocking / Non\-blocking / Needs Review, or an extended enum\. NULL indicates no decision\.|
|reviewed\_result|TEXT, nullable, none|CHECK PASS / FAIL\. NULL preserves the original status from jenkins\_case\_executions\.case\_status\. If the effective result is PASS, blocking\_decision must be NULL\.|

## Example

```json
{
  "review_id": 901,
  "case_execution_id": 501,
  "reviewed_agent_analysis_id": null,
  "category_id": 3,
  "review_comment": "The node was using a retired proxy address. The same request succeeded after the proxy settings were corrected, so I classified the failure as Environment.",
  "reviewer_id": "iqe-example",
  "reviewed_at": "2026-12-17T02:00:00Z",
  "blocking_decision": null,
  "reviewed_result": null
}
```

# issue\_categories — Issue Category Dictionary

|**Field**|**Type / nullability / default**|**Constraints, meaning, and source**|
|---|---|---|
|category\_id|INTEGER, PK|Primary key \(previously BIGINT\)|
|category\_name|TEXT, required, none|English category name\. Must be unique across the table \(previously VARCHAR UNIQUE\)\.|
|description|TEXT, required, none|English definition of the category and when to use it\.|
|is\_active|INTEGER, required, 1|CHECK 0/1; defaults to true/1\. Deactivating a category preserves historical references \(previously BOOLEAN\)\.|

## Example

```json
[
  {
    "category_id": 1,
    "category_name": "Infrastructure",
    "description": "Covers failures in shared CI services, such as unavailable build agents or scheduler outages.",
    "is_active": true
  },
  {
    "category_id": 2,
    "category_name": "Network",
    "description": "Covers connection timeouts, link outages, and other network failures. Use Environment when the cause is a confirmed node configuration error.",
    "is_active": true
  },
  {
    "category_id": 3,
    "category_name": "Environment",
    "description": "Covers failures caused by incorrect proxy settings, environment variables, or dependency configuration on a test node.",
    "is_active": true
  },
  {
    "category_id": 4,
    "category_name": "Unknown",
    "description": "Analysis is complete, but the available evidence is insufficient to determine the technical category.",
    "is_active": true
  }
]
```

# v\_dashboard\_case\_results — Dashboard Read\-Only View

|**Column**|**Source**|**Notes**|
|---|---|---|
|case\_execution\_id|e|Join key|
|suite\_name / case\_name / case\_status|e|Automated result|
|duration\_seconds|e||
|error\_details|e|Raw error text, root cause not analyzed|
|build\_id / build\_number / build\_result|b||
|job\_id / job\_full\_name|j||
|instance\_id / canonical\_base\_url|i||
|asic\_name / os\_name / sku\_name / device\_name|env|Nullable|
|agent\_analysis\_id|a|Latest completed TESTCASE analysis; NULL when none|
|analysis\_version / analysis\_status|a||
|agent\_category\_id|a\.category\_id||
|summary / failure\_stage / next\_action|a||
|review\_id|r|Latest review; NULL when none|
|reviewed\_agent\_analysis\_id|r|Nullable|
|review\_category\_id|r\.category\_id||
|review\_comment / reviewer\_id / reviewed\_at|r||
|blocking\_decision / reviewed\_result|r||
|effective\_category\_id|COALESCE\(r\.category\_id, a\.category\_id\)|Dashboard category|
|effective\_result|COALESCE\(r\.reviewed\_result, e\.case\_status\)|Dashboard result; reviewed\_result is PASS/FAIL text, so the display layer normalizes it against the case\_status enum|



