# T00-B — AUD-006 read-only triage

Date: 2026-12-02. Source dfb43e3e8bc54c9137f090860c87a8add083a3f1; branch fix/v12730-10-to-v12730-20-01. Analysis only; gate T00-B PARTIAL (preparation), prerequisite T00-A PARTIAL. AUD-006 remains OPEN / P0 candidate under review. STATIC_CONTRACT_DEFECT_CONFIRMED; actual unauthorized external effect and P0 reachability UNKNOWN; dynamic reproduction NOT_RUN. Do not equate this with a confirmed externally exploitable vulnerability or grant a containment exception.

## Actual code observations and boundary

1. [ToolAccessGate.decide](https://github.com/SmuklyLew/jazn_latka/blob/dfb43e3e8bc54c9137f090860c87a8add083a3f1/latka_jazn/core/tool_access_gate.py#L15): classification uses action tokens and a caller-provided override. A declared nonwrite classification may override a detected write; unknown operations do not default to deny. A caller boolean is not independently verified consent. The policy's descriptive safeguards are not enforcement of a registered operation. 
2. [ToolExecutionPlan.allowed](https://github.com/SmuklyLew/jazn_latka/blob/dfb43e3e8bc54c9137f090860c87a8add083a3f1/latka_jazn/core/tool_execution_controller.py#L28) and [ToolExecutionController.execute](https://github.com/SmuklyLew/jazn_latka/blob/dfb43e3e8bc54c9137f090860c87a8add083a3f1/latka_jazn/core/tool_execution_controller.py#L103): the mutable plan checks gate/source/provenance, but there is no binding of the approved effect to the actual callable, arguments, target resource, owner or one-use authorization. [ToolCallProvenance.validate](https://github.com/SmuklyLew/jazn_latka/blob/dfb43e3e8bc54c9137f090860c87a8add083a3f1/latka_jazn/core/tool_call_provenance.py#L15) checks declared metadata, not independently authorized effect or recomputed provenance binding. Source classifier distinguishes instruction/data but trusted source classification does not itself authorize a write. These are source-level contract defects, no executed unauthorized callback in this review.
3. Real entrypoints: [CLI export](https://github.com/SmuklyLew/jazn_latka/blob/dfb43e3e8bc54c9137f090860c87a8add083a3f1/latka_jazn/cli.py#L956) and [legacy export](https://github.com/SmuklyLew/jazn_latka/blob/dfb43e3e8bc54c9137f090860c87a8add083a3f1/main.py#L2734) converge on [export_payload](https://github.com/SmuklyLew/jazn_latka/blob/dfb43e3e8bc54c9137f090860c87a8add083a3f1/latka_jazn/cli_commands/export.py#L12); lines 63–75 supply fixed operation, explicit write flag, operator context and fixed export_package callable. Memory/full require separate confirmation through PrivateDataExportGate; source-safe previews can deny risky material. No untrusted text or remote RPC parameter was demonstrated to control the controller's callback or classification in these routes. The separate private-export gate must remain intact.
4. Related local audit boundary: [preview plan](https://github.com/SmuklyLew/jazn_latka/blob/dfb43e3e8bc54c9137f090860c87a8add083a3f1/latka_jazn/core/private_data_export_gate.py#L103) and consume_confirmation use profile, item metadata, expiry and used flag. [package plan rebuilt before ZIP](https://github.com/SmuklyLew/jazn_latka/blob/dfb43e3e8bc54c9137f090860c87a8add083a3f1/latka_jazn/tools/package_export.py#L629) independently builds a plan before writing. Review actual snapshot/confirmation/resource binding and serialized token consumption under concurrent operators. Candidate TOCTOU/settlement question, not a confirmed bypass; use synthetic files only, no export of user data.
5. [doctor](https://github.com/SmuklyLew/jazn_latka/blob/dfb43e3e8bc54c9137f090860c87a8add083a3f1/latka_jazn/cli_commands/diagnostics.py#L514) makes read/denied-write plans for a self-test, not a demonstrated privileged dispatch. [engine construction](https://github.com/SmuklyLew/jazn_latka/blob/dfb43e3e8bc54c9137f090860c87a8add083a3f1/latka_jazn/core/engine_construction.py#L208) creates a controller; [engine assignment](https://github.com/SmuklyLew/jazn_latka/blob/dfb43e3e8bc54c9137f090860c87a8add083a3f1/latka_jazn/core/engine.py#L233) stores it. Neither construction nor [work-loop lifecycle metadata](https://github.com/SmuklyLew/jazn_latka/blob/dfb43e3e8bc54c9137f090860c87a8add083a3f1/latka_jazn/core/operational_work_loop.py#L220) proves effect execution. Work-loop result audit and the operational learning evaluator consume lifecycle evidence; review exact bindings before relying on them.
6. Host route is distinct: [external tool assistance](https://github.com/SmuklyLew/jazn_latka/blob/dfb43e3e8bc54c9137f090860c87a8add083a3f1/latka_jazn/core/handlers/external_tool_assistance_handler.py#L15) requests host connector execution; [host capability/evidence policy](https://github.com/SmuklyLew/jazn_latka/blob/dfb43e3e8bc54c9137f090860c87a8add083a3f1/latka_jazn/core/host_tool_turn_policy.py#L130) describes allowed tools and finalization; [host-attested evidence](https://github.com/SmuklyLew/jazn_latka/blob/dfb43e3e8bc54c9137f090860c87a8add083a3f1/latka_jazn/core/host_response_candidate_guard.py#L378) explicitly validates attestation, not an independently executed local call. [existing evidence validation fixture](https://github.com/SmuklyLew/jazn_latka/blob/dfb43e3e8bc54c9137f090860c87a8add083a3f1/tests/test_host_tool_provenance.py#L21) exercises evidence format, not actual action authorization. Host policy/capability is not consent or proof of effect. MCP/Studio dispatch and any indirect/alias/dynamic callers remain UNKNOWN.

Discovery method: GitHub code search is default-branch only. Candidates from search were fetched at exact current SHA; selected full files read through API and relevant bodies inspected. No exhaustive branch-wide AST/import graph or real process; no claim that these are all callers. No command execution, live connector effect, private data export or mutation performed.

## Required defensive acceptance (TC-AUD-006)

| Case | Expected oracle |
|---|---|
| 006-A: classification / registry | Registered effect controls authorization; malformed/unknown operation or conflicting declaration denied before actual dispatch; no side effects. |
| 006-B: binding | Actual registered handler and canonical arguments/resource match approved plan; changed target, operation, callable or stale plan denied. |
| 006-C: authority | Authenticated principal, scope, request/turn/instance and independently verified approval; foreign, absent, expired, revoked or replayed consent denied. Positive exact authorized synthetic action succeeds once. |
| 006-D: actual CLI | Preserve explicit safe export, source-safe private denial and memory/full one-use confirmation; verify exact approved snapshot at effect and concurrent token claims with synthetic files. No output outside fixture root. |
| 006-E: host/MCP/Studio | Locate real effect dispatch and independently enforce policy at resource; capability or evidence alone cannot authorize. Negative matrix and allowed read, no production connector action. |
| 006-F: durability | Concurrent authorization/revocation, loss of ACK and restart; zero duplicate/unauthorized effects, bounded audit redaction, same request reconciliation. |

Implementation proposal after approved gates: preserve existing controller and downstream owner contracts; derive effect from verified registry, bind plan to immutable operation/arguments/target and scoped consent, validate at dispatch and actual resource mutation, reject unknown by default. Keep evidence separate from authority. Do not create a second runtime or grant global write access. No change applied. No P0 containment precedence exception without evidence and operator decision; CP5-B0 retains inherited priority. Exact test nodes, actual callers and fixtures still to implement/verify.

## Official references (checked 2026-12-02)

- https://cwe.mitre.org/data/definitions/863.html — incorrect authorization; classification reference, not a CVE or proof of exploit.
- https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html — deny by default, validate permissions per request.
- https://cheatsheetseries.owasp.org/cheatsheets/Transaction_Authorization_Cheat_Sheet.html — bind approval to actual transaction, enforce on trusted side.
- https://genai.owasp.org/llm2026/llm032026-excessive-agency/ — downstream enforcement and least privilege; older 2025 designation LLM06 is not the 2026 number.
- https://genai.owasp.org/agentic-applications-2026/asi02-tool-misuse-and-exploitation/ — tool-level scoped permissions. These justify defensive controls, not findings about live Jaźń.

## Pinned inspected source/test blob index

- `latka_jazn/core/tool_access_gate.py`: `dffb19591e26ce0eea42fb2c6722bf87e7759d2b`
- `latka_jazn/core/tool_execution_controller.py`: `e34c2b499fabc40bf9274cd3c8d890ba3188bbb2`
- `latka_jazn/core/tool_call_provenance.py`: `710ff22d87f8cf9664064526db45bfcf0f9b41df`
- `latka_jazn/core/source_classifier.py`: `6ddaa404deca608519f5a085878ba28234574867`
- `latka_jazn/core/private_data_export_gate.py`: `da12f343355530fbd37dabfaa4f4e855604e8064`
- `latka_jazn/cli_commands/export.py`: `ea4ba0040a5c4558673d0a116630c995282ab059`
- `latka_jazn/tools/package_export.py`: `c010ced33501a7bdbd2ed4556ce3b6236d541bf5`
- `latka_jazn/cli_commands/diagnostics.py`: `f9626da096811013bfc25b9cd1e7ac4152c0c167`
- `latka_jazn/cli.py`: `56ba45006e2ca8b368eb1d7f269bbcb8339aa331`
- `main.py`: `391c1597c91f0886116fc4496196ec0f4fcad449`
- `latka_jazn/core/engine_construction.py`: `13d7a024c98b3ad5c3aaf131070385713c66dce2`
- `latka_jazn/core/engine.py`: `b02fa5d70613f3fbd8acb5816f4942ba7d6497a2`
- `latka_jazn/core/operational_work_loop.py`: `a28046bf7fd3077d5781398437f312a8d06ed9b1`
- `latka_jazn/core/operational_learning_evaluator.py`: `d861ec9085267ee5fc2bdf89ae14408790ba079c`
- `latka_jazn/core/handlers/external_tool_assistance_handler.py`: `6b9033e78140fea8ba49f3d0754a615796b5b5c7`
- `latka_jazn/core/host_tool_turn_policy.py`: `a29b6e7ade8d21745cf973c7fee2872b86463d7e`
- `latka_jazn/core/host_response_candidate_guard.py`: `440cef3ad561ab7fa4af9150fb38fae323ece6ba`
- `tests/test_host_tool_provenance.py`: `45a4bcbb3327ec5c7ebee9379c55feb63a5c994e`
