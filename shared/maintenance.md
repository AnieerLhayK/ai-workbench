# Maintenance contract

## Scope and authority

Ordinary development owns package source, tests and portable docs. Registered
host governance retains task records, catalogs, publication and tool authority.
The application provides configured real local controls and an explicit demo.
Real process control, local deployment, authorization, credential access,
external installation, cleanup and publication require their own authorized task.
A skill or MCP connection does not grant those permissions.

## Design and evidence

For CI discovery, private repair clones and detached monitoring, read
[CI workflow](../docs/ci-workflow.md). CIService owns persistent transitions;
GitHubChecks and NativeRepair provide the variable Seams. UI closure stops only
observation. Test actual patches and independent native verification; discovery,
process exit and an agent's self-report do not establish success. Keep credentials
and default model selection in each native harness. Scope Windows preparation to
new caller-owned (user or token-owner on elevated runners) clone/temp roots,
snapshot their DACLs, and localize PowerShell module-path overrides to that child.
Never patch the provider installation or change global sandbox mode to make an
acceptance test pass.

The lifecycle module owns state transitions and async completion. Its adapters
complete on the controller's thread; a future worker adapter must marshal its
completion to the GUI thread. The UI observes state and sends requests. Each
tool has its own controller. Pending requests reject reentry; failure retains
the last confirmed running state. No speculative plugin framework is needed.

Complete code changes with relevant lifecycle and Qt interaction tests, native
window review for GUI changes, and portable preview verification for export
changes. QtTest exercises native controls. e-Chatter's embedded React interface
additionally requires browser interaction checks before native bridge checks.
Always distinguish simulated evidence from actual service readiness. The native
window groups tools using the portable read-only Catalog Module. ChatGPT owns
Commander, Hermes owns Hermes Bot; Claude and Codex provide project terminal
actions. Catalog holds launcher collections with
explicit service/terminal kinds. Collapse only hides presentation: keep one
Controller per service launcher and continue
observing hidden rows and header summaries. Theme and expansion settings persist externally and must
not issue service commands; do not add a theme keyboard shortcut.

Merge preference changes with the current external document, retaining unrelated
fields. Distinguish an absent/malformed expansion list (default ChatGPT/Hermes)
from an empty list (all collapsed); ignore unknown IDs. Keep this regression
coverage when adding preferences. Package registration must not read private
host platform manifests at runtime or from an independent preview.

For terminal changes load [project terminals](../docs/project-terminals.md).
The TerminalLauncher Module owns dispatch state behind launch/observe; Windows,
demo and controlled Adapters share its Seam. Terminal dispatch is independent
of service lifecycle: do not report Agent readiness or invent a stop control.
Snapshot the selected directory per request, use literal paths and fixed CLI
arguments, and merge selected/recent project preferences externally. Detached
terminal brokers survive window closure. A successful broker exit verifies
handoff only; CLI errors and permissions remain visible in the terminal.

For registered external tools load [external tools](../docs/external-tools.md).
External tools are catalogued non-assets registered in portable `src/ai_workbench/external_tools.json`
with `boundary="external_tool"` and `ownership="external_not_asset"`. Never place
host paths in `src/ai_workbench/external_tools.json` or bundle external repositories into
`projection-contract.json`. `ExternalToolLauncher` uses detached literal-argument
launch/observe semantics; missing host configuration leaves the row disabled
without blocking startup.

Read [local controls](../docs/local-controls.md) for detached workers, process
identity, timeouts, connection semantics and local deployment. Observed process
state is authoritative; never treat a stale PID or installer as a ready device.

## Storage and dependencies

Keep reusable export decoding pure and independent of Sources, Qt and application
state. Applications own role selection, duplicate-import bookkeeping and writes;
research consumers own population selection. Preserve provenance and branch
metadata at the parser interface, and add extracted modules to the portable
projection contract together with their tests.

Personal archive context is data-only and separate from style snapshots.
Maintain its parser, limits and confirmation-version checks in the shared
`personal_archive` Module used by CLI and diary. Real human approval remains a
maintenance authorization obligation; matching content hashes alone do not
authenticate an owner. Keep private paths, owner/style bindings and examples
outside portable source; test using explicitly synthetic records. Preserve
source warnings and provenance when passing confirmed long-term context to a
task. A current self-report can contradict an older approved record.

Git history filenames are untrusted even without a Windows checkout. Reject
drive-bearing/rooted names and require resolved containment inside the registered
project before reading evidence; an absolute-path check alone permits Windows
drive-relative paths. Preserve this regression alongside ordinary nested files.

`codex_isolation` owns generation-only capability restrictions for e-Diary,
the experiment assistant and e-Chatter. Keep policy/catalog/event checks shared,
but preserve the two transports and their domain errors. Empty TOML maps merge
with inherited entries: app-server must disable discovered MCP entries and
verify readback before a model thread. Do not apply generation restrictions to
the generic history/approved-experiment transport. Attachment limits must bound
expanded bytes as well as compressed files, before parsing or registering data.

For e-Diary follow [its storage and generation contract](../docs/e-diary.md).
Treat the entry descriptor as the text commit point. The previous text must
remain readable when saving fails. Diaries retain only current text after a
successful commit; generated summaries retain their revision history. Keep generation work off the
GUI thread and marshal completion through signals; a cancelled or duplicate
completion must not publish or advance cycle coverage. Rebuild search state from
private files; do not make an index the only owner of diary content. Generated
reviews and source-backed charts are read in-app. The generic e-Diary prose
discipline is tracked and shipped as package data; missing/empty prose_path uses
it. An explicit custom prose path is read live for each task; private character
resources use manually synchronized snapshots. Never bundle private styles
with this general-purpose resource.

Cycle scheduling and every cycle display must use the Cycles Module's shared
overview. Schedule the first check and post-completion checks on the Qt event
loop; the recurring timer alone hides successful startup catch-up for seconds.
Retry a failed automatic type from its own coverage, not the last generation
request, which may belong to another successful type. Keep per-opening result
links outside the page stack and preserve unsaved edits when opening them.

For the independent Personal Experiment Box read [experiment-box](../docs/experiment-box.md).
Its normal data starts empty; demo data remains memory-only. Never reuse the
service-control config loader for trial storage. UI, CLI and assistant use
ExperimentService. Critical proposals require native human approval; untrusted
JSON cannot approve, run or invoke the manual terminal. Verify actual native
read/write/network/child restrictions before offline execution. Unsupported
isolation stops without fallback. Malformed records stop without overwrite;
failed writes keep both draft UI values and the previous committed snapshot.
Confirm the complete user command and resolved directory before handing an
immutable snapshot to the terminal Module. Handoff never establishes trial success.

In Workspace use the existing approved Python/Qt runtime. Standalone clones may
install declared dependencies in a dedicated environment under their host rules.
Keep the tested PySide6 version
pinned. Changing dependency storage requires the host storage governor's
audit → plan → verify workflow, not an incidental global pip command.
Source, example configuration and durable docs stay here. Screenshots, test
temporary files and preview output use host staging; remove transients after
successful use. Future runtime state and credentials belong in an approved
external data directory, not a public export.

When closing a trial window, disconnect terminal observers and widget-capturing
callbacks before Qt teardown. Cancel/join generation and retain failed-save results
for an explicit save retry; retrying must reuse the original operation ID. Approved
detached scripts keep their own lifecycle and actual interruption/output receipts.
Block window closure while an assistant save retry remains pending. A process-held
per-request lock identifies live workers; missing workers become interrupted
receipts with unknown output/exit code, never fabricated results or automatic retries.

Application creation selects the loaded Qt runtime's platform plugin directory
through an application argument. Keep plugin selection local to the application;
global Qt/Python configuration repairs belong to a separately authorized task.

## Projection and maintenance lesson

An explicit export contract separates portable code from host registrations.
Tests must run from the exported directory so accidental host dependencies are
detected. Do not add host TASKs, catalogs, credentials or machine paths to the
contract. Keep the host's existing public template exclusion separate from this
local preview. Own public content is MIT and has independent projection history.
Official updates use the registered Workspace publisher; external contributions
return to Workspace for review. A standalone clone can develop and run simulated
tests without host governance. The generated source marker contains only package,
relative source path and Workspace commit; it never carries private host URLs.

Run projection tests in an independent export as well as source. Provenance
preservation means a public clone is a different fixture from an unmarked source
tree; tests must explicitly create null markers when exercising local previews.

Maintain documentation against final behavior: a controller failure is not a
stopped service; a simulated start is not device authorization. These two
distinctions must survive future adapter changes.

When a provider exits, preserve a safe error category and exit code before
finishing the request. Drain its final output so process polling does not race
the reader. Keep classification tests that include private data, and assert
that raw provider output never reaches state files or logs.

Validate every distinct provider dependency in a connection diagnosis. A working
public entry endpoint does not prove its session/database backend is reachable.
Test inherited proxy behavior through the actual child launch boundary, keep
network changes local to that child, and preserve explicit user overrides.

For e-Chatter, configuration map overrides may merge with the user's Codex
configuration. An empty MCP map does not prove isolation. Before any model thread,
read effective settings, disable each discovered MCP entry, restart and verify
all entries disabled along with execution features. Keep provider diagnostics
limited to safe categories, never raw account/configuration dumps.

## e-Chatter provider seam

The Provider Module is the sole generation/connection Interface for e-Chatter.
Keep Codex and DeepSeek transport, authentication, capability discovery and
cancellation in their Adapters. Settings selects the global Agent; model/effort
preferences belong to a conversation and Agent, while engineering tasks snapshot
execution configuration. No Adapter may widen the application's file authority.
DeepSeek's fresh runtime composition and tool guard must pass before admitting
materials; the reviewed minimal SDK roster contract is the compatibility boundary,
and any roster id or package-name mismatch is a blocker, never an automatic
fallback. Account/Key changes are control-plane actions, never model tools. Keep
secrets and local disclosure confirmations out of migrations. Qualify both real
authentication modes separately from demo/fixture tests and retain rejected-roster
evidence.

The account adapter is outside the minimal SDK roster: verify its exact official
package metadata as well as the roster. The 0.2.2-rc.5 rename otherwise leaves
the preflight waiting for a plugin that cannot load. Check real startup and
authorization reuse across a restart without reading credential contents.

e-Chatter's character-system copy is a managed immutable snapshot, not a second
development tree. Follow docs/e-chatter-promotion.md: export committed blobs,
test independently, stage before activation and retain one artifact/hash for
both release channels. Never promote an unverified candidate as stable or
modify source while freezing a version. Keep native fixtures independent of
the workbench application's imports. A source build does not update an installed
shortcut: verify its actual target and packaged source/resources at delivery.

## Private e-Diary style snapshots

Keep user-style updates explicit and atomic. Generation loads a private
snapshot rather than its upstream skill; check reference closure and
failed commits through StyleResources. Shared references require explicitly
configured roots. A modified mirror warns and remains usable; retain actual content
fingerprints and keep malformed, missing or unsafe resources as errors. Preserve
original resource identity,
keep private payloads outside source/export, and fingerprint exact decoded
text without newline normalization. Legacy zf_root selects only the sync source.

## Retrospective evidence

Keep Sources responsible for registration baselines, content fingerprints,
delayed evidence and successful acknowledgements. File modification/discovery
time is never proof of activity time. Reserve laboratory evidence before generic
session budgets; unadopted files must remain pending with visible coverage limits.
Comparison generation saves a new report and consumes neither directory nor cycle
coverage. Historical generated reports are auxiliary context, not independent
factual evidence. Validate prose quality with actual user comparison after tests.
The saved descriptor is the generation commit point. Keep failed coverage
bookkeeping as a durable pending acknowledgement on that entry; recover it
idempotently on reopening or submission, without calling the model again.

Personal reviews own a separate humane writing contract. Prioritize current
self-reports, then bounded prior diaries/reviews, then generated/assistant
background. Select historical descriptors through DiaryLibrary's locked metadata
snapshot before reading bodies, preserving concurrent editor saves; disclose
omissions and truncation. Earlier feelings and generated interpretations are
not independent evidence of the present. Preserve ambiguity, optional advice
and the reader's ability to disagree; style cannot override these requirements.
Use synthetic evidence and controlled generation for automated validation.
When the user defers real acceptance to the next due cycle, do not generate
an acceptance report, advance coverage or change scheduling for verification.

Provider control commands and post-command verification have distinct deadlines.
Allow the provider's documented graceful shutdown budget before verifying exit;
a fixed short CLI timeout must not prevent the provider from reaching shutdown.
Recheck process identity after command errors and expose only safe categories,
never raw command lines, profile paths or captured provider output.
