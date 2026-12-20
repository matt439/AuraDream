# Plan: automatic whole-gallery backups

**Status: done 2026-10-29** (built default-off; unattended backups declined, `GAL#22` and `GAL#6` closed).

**Status, 2026-10-26: explicit default-off plaintext startup backups,
configuration/status UI and owned preload/shutdown sequencing are implemented.
Managed receipts, capacity budgets, Windows shared mode, archive reader leases
and separately consented v3 retention are built. V4 adds Windows credential
source/setup/recovery with stub qualification. On 2026-10-29 Matt declined
unattended backups ([below](#matts-choices-for-unattended-backups)), so the
code stays default-off and the OS-store/user recovery qualification
(`GAL#6`) left TODO with `GAL#22`.** This expands
[R8](../reviews/review-2026-10-25.md#r8-automatic-whole-gallery-backup). Tests export and
restore scratch galleries only; no real gallery or credential store was touched.
Automatic backups and deletion default off. No real gallery was activated. The implemented
plaintext option needs explicit consent, age and count at its displayed
destination; no values or protection mode are selected for Matt. Older v2
settings remain export-only and N is not enforced. V3 below requires new separate
deletion consent. Earlier stage descriptions record implementation history.

## Existing path to reuse

`bundles.export_bundle(keep_gallery=True, ids=None)` already exports every
checkpoint and the recycle bin, preserving stars, lineage, masks and the
whole-gallery file inventory, including unindexed image files. It snapshots
SQLite through the backup API, folding in WAL, writes an archive partial,
fsyncs it, performs the existing full verifying read-back, publishes it and
returns `kept=True`, `cleared=False`, `deleted_ids=[]`. It has no typed-count
gate and performs no source cleanup. Automatic backups must call this path,
not copy the database/PNGs independently or call the clearing export.

The HTTP side's `BundleManager.reserve/start/finish` already prevents
conflicting jobs, model switches and complete gallery/image response
streams, retains admission until its file-writing worker ends and waits
for that worker during shutdown. The worker's `gallery_lock.hold` covers
other processes and precedes SQLite's write lock. Reuse those two layers;
do not invent a second maintenance flag or acquire locks in reverse order.

These facts were checked in `api_bundles.py`, `bundles.py`,
`gallery_lock.py`, `storage.bundle_directory`, the app lifespan and
`tests/test_bundles_backup.py`, against the rules' Gallery bundles contract
and design notes' [bundle section](../../design-notes/gallery-and-storage.md#gallery-bundles-verify-before-clearing-stage-before-merging).

## Explicit startup/configuration slice

`backup_settings.py` adds a strict v2 activation envelope at the existing
database-specific policy path. Missing settings create nothing; every v1 draft,
even `enabled: true`, stays inactive and requires new confirmation. Reads are
bounded to 64 KiB and writes fit the same limit. Explicit saves use the gallery
reservation, revision comparison and an atomic same-directory temporary. A
failed or uncertain save rereads the policy before another attempt. No raw
payload or exception is returned by the configuration route.

Enabling requires fresh acknowledgement of unencrypted images/prompts, positive
whole-hour age and count, and the exact displayed destination. Only that save
creates stable gallery/destination UUIDs; a destination change rotates its managed
set without adopting old archives. An existing journal for another or damaged
namespace refuses. Disabling remains possible when the destination is unavailable.
Unknown credentials/protection fields are rejected with a fixed validation error;
no OS provider or plaintext fallback is installed.

`BackupService` reads settings off-loop after normal startup settlement, reserves
the existing bundle manager synchronously before serving changing requests and
invokes one due/export attempt. Its tracked supervisor waits for that attempt
before optional preload; shutdown cancels pending preload and drains admitted
file-writing work through the existing manager. Disabled/missing settings create
no IDs, directories, companions or archives. Startup still makes no retry loop.

`GET /api/gallery/automatic-backup` is a cached, model-free status even during
maintenance. An explicit POST to its `/reload` reads bounded settings off-loop,
without journal hashes or an export, and retains its read guard through request
cancellation. PUT configures the next server start; Save itself creates no backup.
The collapsed Bundles section keeps drafts/revisions separate from polls, handles
external changes and late replies, and leaves manual password/count fields alone.
Automatic outcomes use their own response shape; verified publication is required
before success wording. Age counts only currently matching managed copies,
skips an empty gallery and warns about backward clocks. UI copy states that all
existing copies are kept and the requested N is not yet enforced.

The new activation/settings/API batch has **43 tests**; the combined
manager/admission/docs/classic-scope batch passed **137 tests**. Seven affected
production modules passed the pinned type check, and independent source review
accepted the final fixes. Scratch acceptance covers two server starts, verified
restore of two checkpoints, stars, bin, refine lineage and mask data, preservation
of a manual archive, preload ordering and shutdown while a writer is admitted.
These are synthetic storage/lifecycle checks, not real gallery, OS credential,
device or deletion acceptance.

Before the final receipt/configuration overlap fix, the complete offline CPU gate passed **4,896 tests, eight skips and 75 existing
warnings** in **223.93 seconds**, with two workers. The pinned whole-source type
gate checked **120 files with zero errors/warnings**, and repository Ruff passed.
The final fix snapshots cache state under a short lock, reads receipts off-loop
against a captured attempt and publishes its timestamp only if that same attempt
and scope still own the service. The affected integration group then passed all
**106 tests**; the final barrier at the actual receipt-read boundary passed its
isolated check too. Narrow types and Ruff stayed clean. The regression disables
settings after worker admission releases but before the receipt read finishes,
and proves preload still completes without an old timestamp or supervisor error.
The automatic-settings browser smoke passed on an isolated Edge fake, including
1400/600 px containment and stationary Save under a synthetic long warning.
The four retained screenshots were inspected. Browser configuration itself
creates no archive and performs no server restart; scratch lifecycle/restore
acceptance is covered by the CPU integration cases above.

The existing full manual Bundles smoke passed all **133 original assertions** in
32 browser seconds. Its first full run failed two expectations at a duplicate
saved-import step; a bounded diagnostic and then the fresh full run did not
reproduce them. No product code or assertion was loosened; the initial cause is
unproven. Reads of that first run's result/fake-log artifacts were denied and
stopped; its separate stdout receipt supplied diagnostics. No further read in
that artifact tree or permission workaround was attempted.

The intended duplicate saved-import step now also waits for no UI action hold
and an enabled saved-import button, in addition to dialog/count readiness. Its
result and identity assertions are unchanged. The revised stock smoke passed
all 133 expectations in 32 browser seconds (35 seconds total). This strengthens
the setup condition; it does not establish the cause of the earlier failure.

After the subsequent loader-ownership integration, the final complete offline
gate passed **4,920 tests with eight skips** in **225.12 seconds**, covering the
receipt/configuration overlap fix too. All **120** production/tool sources pass
the pinned type gate, and repository Ruff passes. No additional backup behavior
was activated by that validation.

## Explicit Windows shared-download installation

`bundle_mode.py` and `tools/install_bundle_mode.py` implement a separate, explicit
destination cutover on Windows fixed local NTFS volumes. Nothing installs from
backup enabled state, age or N. The installer requires the operator to stop every
other server using the destination and supply `--other-servers-stopped`; the marker
records that attestation and `machine_verified: false`. This process checks its
own complete lease table, refusing active readers, exclusive claims or uncertain
release state, and blocks new local claims through publication. It cannot discover
foreign default/old-version responses or establish host-wide quiescence.

The existing destination must have stable identity and no direct link/reparse
point. A native directory handle denies rename/delete during installation. The
bounded, strict `local-diffusion.bundle-leases.json` marker (its name frozen
from the app's old name) binds a version,
installation UUID, canonical path and directory device/inode. An owned fsynced
temporary is published without replacement; expected ID, file identity and digest
are checked before the mode is observed. A collision, bad or foreign marker is
kept. Ownership transfers at rename, so a recreated old temporary name is never
cleaned. Cleanup errors retain the primary failure and notes; uncertain native
handles poison another attempt instead of being silently retried.

The default download registry now chooses mode at ASGI entry, under the same
process mutex as reader registration. A response created before cutover therefore
cannot start later with a stale default registry. No marker retains ordinary
non-writing downloads, without Windows API queries or companion creation.
Installed-mode errors propagate before archive headers/bytes; none falls back to
an unlocked response. Sticky named/canonical observations reject marker loss,
replacement or destination retargeting. Shared locks cover the established full
response lifetime, including HEAD, ranges and exceptional exits.

The CLI's `--check` reads the outcome without writing or making a quiescence
claim. Use it to inspect an uncertain publication before deciding another action.
These commands illustrate an existing, operator-chosen destination; no real
destination was installed during development:

```powershell
uv run python tools/install_bundle_mode.py "C:\path\to\bundles" --check
# Only after every other participating server is stopped:
uv run python tools/install_bundle_mode.py "C:\path\to\bundles" --other-servers-stopped
```

Focused mode/lease/response integration passed **123 checks**. The new-feature
batch passed **45 checks**, followed by four final CLI/API checks. Actual owned
Windows/NTFS processes exercise installation, restart discovery and complete-response
reader/exclusive handshakes. Fault cases cover pending responses at cutover,
publication substitution/collision, fsync, owned cleanup and native close failures;
injected denials are labelled, with no actual native access denial observed.
Independent source review accepted the final ownership and cutover changes; narrow
pinned types and Ruff pass. No process inventory, WSL, network filesystem, model,
GPU or real-gallery operation is used.

The complete offline gate passed **4,965 tests, eight platform skips and 75
existing warnings** in **222.29 seconds** with two workers. The pinned checker
analyzed **122 production/tool sources with zero errors/warnings**, and repository
Ruff passes. The verification job was reconciled after a transport disconnect;
the same owned process completed successfully and no duplicate run was started.

This is not retention readiness. The unconnected Windows mutation mechanism below
does not establish policy eligibility, journal membership or deletion consent.
The v2 count explicitly described as not enforced remains inert. Linux/fork,
network/removable filesystems and mixed old/noncooperating servers are unqualified.

## Shared leases for published archive consumers

Saved imports now acquire their destination gallery reservation first, then one
mode-aware source reader held through verification, staging, merge and rollback.
This also protects imports between databases sharing an archive destination.
Listing holds one reader through header inspection and metadata reads; public
encrypted header/decryption helpers and managed-receipt raw hashing hold the same
protocol. Native acquisition/release failures remain outside availability catches
and cannot become a hidden row, false receipt result or unlocked fallback.
An unrelated receipt scope is rejected before creating any destination companion.

The import passes an explicit read-owner capability to private verification/file
primitives rather than reacquiring a nested lease. API-owned unpublished uploads
and export read-back use separate private entry points: a filename suffix never
grants an exemption. The ordinary one verifying read and key-derivation behavior
are retained, and owned partials create no lease companions.

File-close failures preserve the original body exception with cleanup notes. If
the file may still be live, its original reader claim and file object are retained
until process restart, including initialization failures and borrowed plain or
encrypted imports. Quarantine uses the already acquired key, independent of later
path retargeting. There is no implicit retry of an uncertain close. This exclusion
is deliberately conservative and is not proof that a future deletion succeeded.

The focused consumer/bundle integration passed **137 tests**. Regressions exercise
actual owned Windows child-process exclusion during cross-database merge, plain
and encrypted imports, public helper lifetime, installed-mode errors, wrong-scope
receipts and uncertain closes with path retargeting. Injected failures are labelled;
no actual native denial, real-gallery operation or retention deletion was used.
Narrow pinned types and Ruff pass; independent review covers resource ownership.

The complete offline regression gate then passed **4,995 tests, eight platform
skips and 75 existing warnings** in **224.41 seconds** with two workers. All
**122 production/tool sources** pass the pinned type gate with zero errors or
warnings, and repository Ruff passes. Both independent reviews accepted the
final resource-ownership changes. No deletion caller was enabled.

## Unconnected Windows mutation mechanism

`bundle_delete.bind_managed_archive` accepts one exact managed receipt, intended
gallery/destination/operation identity and expected installed `SharedMode`. Its
future caller must first validate journal membership and select an eligible
candidate under gallery reservation with explicit deletion consent. The helper
chooses no N, changes no settings or journal and has no production caller.

A separate mandatory-mode capability compares the complete installation and
acquires native exclusive ownership without process-only fallback. The owner
pins the directory and opens the marker read-only with sharing that prevents
writes/replacement. One archive handle uses READ|DELETE access, share0 and
OPEN_REPARSE_POINT, never DELETE_ON_CLOSE. Receipt, descriptor/path identity,
regular-file status, link count, reparse attributes and delete-pending state must
agree. The sole full SHA-256 pass reads that descriptor at `mark_for_deletion`,
then scope and identity are checked again immediately before marking that same
handle with `FileDispositionInfo`. Its native BOOLEAN is one byte. No pathname
unlink, reopen or nested public receipt reader is used.

The owner marks once. A rejected mark reports the native error without retry.
An uncertain mark or any uncertain resource close retains the original native
claim and remaining handles until restart, preserving primary errors and cleanup
notes without resolving a possibly changed name. Outcomes distinguish accepted
disposition and confirmed owned archive close; even both together do not claim
physical namespace removal or power-loss durability. No real destination was
activated, and the v2 count still does not authorize deletion.

This mechanism follows the native [CreateFileW sharing contract](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-createfilew),
[file-disposition contract](https://learn.microsoft.com/en-us/windows/win32/api/winbase/ns-winbase-file_disposition_info)
and [CRT handle-ownership transfer](https://learn.microsoft.com/en-us/cpp/c-runtime-library/reference/open-osfhandle).

All **131 focused integration checks** passed, including **36 new mechanism
cases** on owned Windows scratch files and child processes. They cover exact
native flags/BOOLEAN layout, absent/wrong mode and identity, digest/replaced-file/
hardlink refusals, marker pinning, the single hash at mark time and native
cross-process exclusion. Injected unknown marks and archive/marker/directory
close failures retain the original capability; a barrier checks that close
cannot recycle the descriptor while a mark runs. Per-owner reentrant locking
serializes those operations. Both changed production modules pass pinned types
with zero errors/warnings, Ruff passes and independent review is clear. Every
owned job/child has ended. These results qualify the bounded mechanism on this
scratch cohort, not automatic pruning, physical deletion durability or host-wide
quiescence. There was no actual native access denial.

The subsequent complete offline suite passed **5,060 tests, eight platform skips
and 75 existing warnings** in **223.40 seconds** with two workers. All **123**
production/tool sources pass pinned types with zero errors/warnings; repository
Ruff passes. This combined gate also includes the private regional loader/call
wiring and enables no automatic retention.

## Explicit v3 retention and durable uncertainty

V3 adds optional deletion permission through the existing reserved/CAS save.
It needs fresh separate acknowledgement, explicit N/protection and exact gallery/
destination/path bound to the complete installed `SharedMode` identity/digest.
A stale mode revision refuses. V2 still exports and keeps every copy; missing/
default-off settings create nothing. Disable clears permission without destination
or native access and preserves pending/unknown local-journal warnings. Cached GET
does no I/O; preparation/reload reads bounded facts off-loop. Save/reload never
export or prune. Fresh acknowledgements, dirty mode/destination bases and dynamic
feedback below Save remain separate from the manual bundle controls.

Only a fresh exact durable nonempty managed success enters `backup_retention`
inside the existing worker/gallery reservation. Shared claims protect new success
and newest N current same-scope/protection copies; older protected copies are
requalified without fully rereading the new export. Manual/foreign/unknown/busy
copies remain, with known leased excess counted. Candidates bind before recording
intent, so ordinary busy refusal creates no pending state. There is no pre-delete,
cleanup-only retry or pruning after failed/empty/skipped/unmanaged exports.

Journal v2 starts only on an authorized intent: active receipts, at most one exact
pending intent and retired full proofs. Every append preserves history; operation/
name uniqueness and retry lookup cover all three sets. Pending/retired copies
cover neither age nor N. The existing **20,000-record/16-MiB** caps cover all
records, fail closed and never evict/compact authority. A later export whose
receipt cannot be saved remains unmanaged with a warning, as before.

Intent is durable before marking. Known pre-mark/refused outcomes may restore
only after normal entire bound close. Accepted mark plus normal exit retires;
physical removal remains unconfirmed. Unknown mark, cleanup or final-write failure
leaves pending and stops. Restart cannot retry that intent or adopt a surviving
name. Repair is deliberate; unresolved cleanup can remain blocked while backups
continue. Actual fresh receipt time is captured before cleanup so cleanup errors
preserve successful backup state/time.

All **140 focused tests** pass; seven production modules pass pinned types with
zero errors/warnings, Ruff passes and independent review is clear. Actual owned
Windows lifecycle acceptance starts a scratch server, exports, marks/closes and
retires copies, proves unchanged gallery bytes and refuses retired-operation
retry. Cases cover current N, manual/foreign/leased copies, no extra new-archive
read, old formats, stale consent/mode, pending while off, unknown state, caps and
injected intent/cleanup/final-write faults. All author/child jobs ended.

The new synthetic browser smoke passed **27/27**, and the unchanged v2 backup
smoke **35/35**. The UI author inspected eight 1400/600 screenshots before later
`Get-ChildItem` inventories were denied (Access denied, exit 1) for the two exact
artifact trees reported in the thread. Those trees are now off limits: no further
read/view/copy/escalation or alternate access was attempted. Filenames came only
from prior successful tool history; separate stdout receipts remain readable.
The new smoke intercepts every backup API/save; the compatibility smoke writes
scratch v2 settings but does no startup/export/deletion. Native acceptance comes
from the Windows CPU fixtures, not those browser simulations.

No real gallery/destination/mode/retention was activated. This qualifies updated
cooperating Windows fixed-local-NTFS scratch processes only. Linux, old/unrelated
servers, network/removable filesystems, actual OS credentials and physical deletion
durability remain unqualified.

The complete offline run passed **5,162 tests with eight skips**, with one
documentation-map failure: this new smoke lacked its Tests description. That
entry was added and all **six focused documentation-map checks** passed. No
production change was needed. Whole-source pinned types checked **124 files
with zero errors/warnings**, and repository Ruff passed. These results are
reported separately rather than claiming that the original full run was green.

## V4 Windows credential source and recovery

`backup_credentials.py` implements lazy Windows Credential Manager generic
credentials through stdlib `ctypes`, with no new dependency, enumeration, deletion,
prompting or fallback provider. `CRED_PERSIST_LOCAL_MACHINE` means the same Windows
user and PC across logons, not every user or a portable recovery key. Exact app/
gallery/destination UUID references, expected metadata and a scoped blob marker
prevent accidental adoption. NFC/UTF-8 and the native 2,560-byte blob ceiling are
validated, including scope overhead. Returned buffers are freed once and errors
have fixed secret-free reason classes.

The dedicated setup CLI accepts passwords only through two hidden prompts and
refuses echoed-input fallback. Explicit storage and independent-recovery
acknowledgements are required. A new random generation/target and inactive pending
v4 profile are durable before any write. Existing pending/unreadable evidence
blocks another attempt or ordinary enable/protection change. Known completion is
still inactive; the UI separately requires fresh encrypted/recovery consent,
explicit age/N and the matching scope before a future start. Disable preserves
pending/reference metadata without vault access. No values/password/recovery
location were selected for Matt.

Every setup/rotation uses a new managed destination generation even at the same
directory and clears retention permission. Old credentials/sets are kept. WinCred
writes replace existing targets and have no atomic create-only flag: exact-target
preflight plus the gallery reservation protect cooperating app writers, while
noncooperating writers can still race. An uncertain write/profile outcome remains
pending, is never automatically retried, overwritten or deleted, and needs explicit
inspection/repair. `inspect` reads local profile metadata only, never the vault.

`SecretSource` stays opaque during validation/status/configuration/reload. Lookup
occurs only inside the admitted worker after due/nonempty checks, immediately
before the existing encrypted export. Missing/session/access/invalid/empty secrets
refuse before export or pruning; none can select plaintext through truthiness.
The worker releases its local reference afterward without caching. Settings,
receipts, status, arguments, URLs and logs contain no password. Memory cleanup is
best effort, with no deterministic Python-string zeroing claim.

Long-lived file/lease/mutation quarantine now retains fixed failure snapshots
without caller exceptions, traceback/cause/context/notes or secret text. Terminal
crypto readers drop key/AEAD/plaintext cache references while keeping uncertain
files/claims and prohibiting retry. The export cipher is explicitly closed after
its one derived-key verifying read on success and failure. Original caller errors
still receive cleanup diagnostics. Archive encryption does not protect the live
plaintext SQLite/images, established snapshot/decrypted staging volumes, or a
compromised logged-in account.

These examples describe future operator actions, not commands run during this
session. Setup never enables backups or retention:

```powershell
uv run python tools/backup_credential.py inspect --database "C:\path\gallery.sqlite3"
uv run python tools/backup_credential.py setup --database "C:\path\gallery.sqlite3" --destination "D:\path\bundles" --allow-os-storage --confirm-independent-recovery
uv run python tools/backup_credential.py verify-recovery --archive "D:\path\saved.ldbundle"
```

`--new-generation` is an additional explicit setup choice when rotating a ready
profile. Recovery verification uses the user's independently retained password
and the ordinary full archive verifier under a reader claim; it performs no vault
lookup/import. Losing this Windows profile/PC without that password can lose
access to encrypted copies. Setup's recovery acknowledgement is a user attestation,
not a machine-verified independent copy.

The source contract follows Microsoft's [CredReadW](https://learn.microsoft.com/en-us/windows/win32/api/wincred/nf-wincred-credreadw),
[CredWriteW](https://learn.microsoft.com/en-us/windows/win32/api/wincred/nf-wincred-credwritew),
[CREDENTIALW](https://learn.microsoft.com/en-us/windows/win32/api/wincred/ns-wincred-credentialw)
and [CredFree](https://learn.microsoft.com/en-us/windows/win32/api/wincred/nf-wincred-credfree)
documentation. **No real CredRead/Write/Free/Enumerate/Delete, setup, credential
entry or real-gallery activation occurred.** Every pytest blocks the real factory;
explicit API stubs/fake providers supply all test lookups. Actual Windows ABI/store/
session behavior and production user recovery remain unqualified.

The focused backend batch passed **253 tests**, followed by **60 targeted checks**
for final local cleanup; 11-source types and the last affected-source types report
zero errors/warnings, with Ruff clean. A fake provider performs actual owned
encrypted export and independent-password restore with one existing verifying pass.
The new intercepted UI smoke passed **34/34**, compatibility **35/35**; eight final
1400/600 screenshots were inspected. A real 17-pixel dialog-scroll clamp was fixed
by reserving the metadata slot, with the original Save tolerance retained across
all three narrow states; the new select uses the existing 41-pixel field tokens.
UI fixtures enter no passwords, perform no vault operation and claim no native
credential acceptance. All author/child jobs ended and independent review is clear.

The complete offline suite passed **5,272 tests, eight skips and 75 existing
warnings** in **228.09 seconds** with two workers; whole-source pinned types checked
**127 files with zero errors/warnings**, and Ruff passed. Two final CLI defenses
then passed **71 focused checks**, two-source types and three-file Ruff: unsupported
platforms refuse before input/profile mutation, and password locals clear on every
reviewed failure/cancellation path. These results are separate from the earlier
full run. All jobs ended and the final delta passed independent review; no real
vault was consulted.

## Activation, age and saved state

Use gallery-scoped, atomically saved backup preferences, independent of
the four model/startup choices. An explicit checkpoint override must not
disable the gallery's protection or accidentally enable it. A dedicated
versioned sidecar beside the database is suitable; reuse the existing
atomic-write discipline without putting unrelated fields in
`StartupPreferences`. The implemented v1 sidecar is
`auradream.backup-policy-<database filename>.json` (a pre-rename
`local-diffusion.` one is taken over once), isolating databases
even when they share a parent. Its complete schema is `version`, `enabled`,
nullable `minimum_age_us`, `keep_last` and `protection`. Integer microseconds
preserve every timedelta exactly without floating-point age rounding.
Retention has a shared engineering ceiling of 10,000 copies, with no count
selected by default. An enabled policy requires explicit positive age,
retention and protection. Missing settings read disabled; malformed,
duplicate/unknown-field, nonfinite, oversized or newer data returns a fixed
repairable warning and disabled policy, without changing its file. Saves
validate first, fsync an owned temporary and atomically replace this
database's sidecar. This v1 draft contract has no credential field and does not
activate; the lifecycle uses only the explicit v2 envelope described above.

Keep operational receipts separate from user preferences: gallery/owner
identifier, operation UUID, archive basename, successful verification time
in UTC, protection mode, and publication/retention outcome. Persist success
only after the ordinary export's read-back and final publication succeed.
A write-start timestamp, file mtime, parseable filename or `.part` never
counts as a backup. Retain the newest successful receipt across a failed
attempt. A missing archive invalidates that receipt for age purposes; an
unreadable or uncertain archive is reported and never assumed safe.

At each server start, make one due decision, with no recurring timer in
this slice. Proposed due rule: no successful managed copy, or elapsed UTC
time since the newest available successful managed copy at least the saved
age. Clamp backward-clock elapsed time to zero and surface a clock warning;
future timestamps must not cause destructive catch-up work. Recheck
receipts and age inside the cross-process reservation immediately before
export, so simultaneous server starts do not create duplicate backups.
Decide explicitly whether a later manual whole-gallery backup may also
satisfy age; selected/starred bundles never establish whole-gallery cover.

An empty gallery is a separate outcome, not a successful replacement of a
previous nonempty backup. Proposed first slice skips it without retention
or success-age advancement, since a missing/restored database might be the
reason it is empty. Include the decision in the eventual activation UI.

## Startup, preload and shutdown

After the existing database initialization and partial settlement, inspect
backup preferences/receipts off the event loop. If disabled or not due,
retain today's startup and preload behavior. If due, reserve the existing
`BundleManager` synchronously before accepting gallery-changing requests,
then start one owned worker. Serve status and permitted bundle downloads
while it runs. Display its origin as automatic startup backup, its scope
as all models including the recycle bin, and its chosen protection mode.

Proposed sequencing is backup before optional model preload, avoiding two
memory-heavy startup operations together. Schedule preload after this
attempt finishes, whether it succeeds or fails; a failed backup must not
prevent the user from opening the app and repairing the problem. There is
no generation warm-up or model load initiated by the backup itself. The
existing admission check still governs a manual Load or other early API
request; do not hold a generation gate while awaiting the load lock.

If another process holds the gallery reservation, report a deferred startup
attempt and leave the success receipt unchanged. Do not poll forever or
preempt the other process. A bounded later retry or "Run backup now" is an
explicit follow-up policy; the first slice may offer a manual retry through
the existing bundle manager. No failed attempt starts an automatic loop.

On graceful shutdown, cancel only a due check which has not admitted a
worker. Once admitted, call the existing `BundleManager.finish` and keep
its reservation until the thread actually ends. Cancellation of an asyncio
supervisor cannot cancel a file-writing thread. Do not delete its partial
or release admission early. After a hard termination, the next start uses
the established stale-partial settlement under reservation; unfinished
work never resets age or starts retention.

## Password policy: Matt's decision

| Activation choice | Required behavior |
|---|---|
| Leave automatic backup disabled | Current manual password-backed bundles remain available |
| Explicitly allow unencrypted automatic backups | Say plainly that archive contents and prompts are unencrypted, show the destination, write ordinary ZIPs |
| Use a named OS credential-store entry | Retrieve only for the owned worker; stream the existing encrypted `.ldbundle` format and verify it with that secret |

An OS-backed option needs a separately designed credential setup/recovery
flow and dependency review; this plan neither installs `keyring` nor
assumes a working Windows or WSL backend. Require a positively identified,
approved OS backend. Refuse plaintext/null-backend fallbacks, interactive
unlock prompts in the startup worker, missing credentials, locked stores
and unsupported headless environments. Keep the old backup copies and
report the specific repair action. Never silently change protection mode.

Preferences, receipts, command arguments, URLs, logs, status and errors
carry no password. Do not reuse the browser's transient export/import
field or persist its value. Store only an opaque credential reference in
settings, scope that entry to this app/gallery and pass the retrieved
secret directly to the current export. Release the reference after work;
do not promise deterministic memory zeroing of a Python string. Rotation
must leave old copies restorable and explain which credential they need.
An OS-stored secret is not itself a recovery plan for losing this PC:
activation must cover how Matt retains access to encrypted archives.

## Managed archives and retention

Keep all archives under the existing `storage.bundle_directory()` policy,
including its configured external destination, link/junction refusals and
separation from outputs. Introduce explicit automation ownership metadata
and an atomic receipt journal before implementing deletion. Use unique
operation ids and exact archive basenames. Filename prefixes, suffixes,
creation times or "oldest file in bundles" alone never confer ownership.
Manual backups, clearing bundles, imports, unknown files, another gallery's
archives and copies without a validated ownership receipt are ineligible
for automatic deletion.

The implementation stage must choose a durable identity binding between
receipt and verified archive, with tests for a replaced same-name file.
An optional ownership marker in the verified manifest plus its receipt is
one proposal; verify backward-compatible import handling before adopting
it. Do not add a redundant full read-back of a newly created archive just
to establish that marker. Uncertain ownership always retains the file.

Retention runs only after a new successful archive and its durable receipt
exist, under the same whole operation's cross-process reservation. Keep
at least the requested N most recent confirmed automation-owned successes
for this gallery/destination. Never pre-delete a good archive to create
space, prune after a failed/empty/skipped export, or count a failed
publication toward N. Determine candidates before deleting and validate
ownership, regular-file status, containment and current identity at each
unlink; no recursive directory removal. Do not touch a file with a live
download lease; downloads are admitted separately today, so this needs an
explicit short-lived lease/retention exclusion rather than an assumption
that maintenance blocks them.

Retention failures do not erase a successful backup. Record success and
the retained excess copies, explain that cleanup failed and continue
serving the gallery. Crash recovery reconciles pending receipts
conservatively: a published file without a completed receipt is kept
unmanaged until a deliberate verification recovers ownership. It is never
deleted merely because journal publication was interrupted. A damaged or
missing journal disables pruning until repaired; do not reconstruct
deletion authority from names. Destination changes start another managed
set and never prune the old location implicitly.

## Space checks, scope and presentation

Retain export's per-volume `_check_space` for the archive plus database
snapshot/WAL and any retained-job snapshot compaction. Managed exports now
also budget ZIP member overhead, encryption framing and an atomic receipt
temporary, using the actual compacted snapshot before archive creation.
These are logical-byte preflights, not an allocation or disk-fit guarantee;
filesystem overhead, SQLite growth/temp placement and other writers remain
limits. Ordinary manual exports retain their existing estimate.
A full or unavailable destination refuses before
writing where possible. Disk races and write/verify/fsync failures still
remove only the worker's own partials and leave prior good copies intact.
An automatic backup on the same physical disk offers rollback, not proof
of protection against loss of that disk; destination choice remains visible.

Status distinguishes disabled, not due, deferred, running, succeeded,
failed and retention warning, with verification time, destination and
records/bytes where known. Do not say "backed up" until verified publish.
Reuse bundle progress phases and the existing non-repeated live status;
automatic origin must not make another tab forget images or show a clear
result. Preserve the current recovery behavior for gallery reads refused
while maintenance ran. Settings and status are gallery-scoped and contain
no prompts, passwords or per-model scope confusion.

## Bounded implementation and checks

**Completed CPU contract slice, 2026-10-26.** `backend/backup_policy.py`
adds a default-off policy requiring explicit positive age, retention and
protection before it can be enabled, plus pure `backup_due` and
`retention_plan` functions. Inputs are supplied verification/ownership
facts and an aware clock, not filenames or a new receipt format. Only
currently verified managed copies for the exact gallery, destination and
protection set cover age or enter retention; the new success, newest N and
download leases are protected. Untrusted ownership, unsuccessful attempts
and backward clocks produce no pruning candidates. Manual/unknown/missing/
replaced copies confer no deletion authority. No filesystem, app lifecycle,
export, credential, settings write or activation is connected.

All 27 focused tests passed with `--noconftest` (no app fixtures/imports),
covering age boundaries/offsets, false trust, missing/changed copies,
empty/skipped/failed attempts, protection/destination changes, retained
counts, leases and clock corrections. Verification times are normalized
to UTC so a repeated wall hour's `fold` cannot reverse chronological
order; contradictory same-scope archive identities are rejected before
filtering copy states. Focused ruff passed and the pinned
Pyright check reports zero errors/warnings. The subsequent preference slice
and shared retention-ceiling tests passed 112 pure scratch checks covering
strict bounded reads, database isolation, exact durations and injected
write/fsync/replace failures that preserve previous bytes. Ruff and pinned
Pyright pass. No real gallery or archive was touched by these
policy/preference checks.

**Managed-export evidence slice.** The internal optional `managed` argument
accepts canonical nonzero gallery/destination/operation UUIDs only for a
whole-gallery export that keeps its source. A reserved `managed_backup`
manifest marker is checked against that identity during the existing one
verifying read. A forward-only outer writer computes SHA-256 and byte count
over the actual ZIP or ciphertext, with no second archive read. Ordinary
exports retain their writer/manifest and create no receipt journal.

After closing the writer, its partial's identity must still match before
verification. Publication claims a fresh name without overwrite; success
and failure cleanup remove only a partial whose device/inode still belongs
to that worker. Under the existing gallery reservation, a database-specific
bounded atomic journal then records scope, exact basename, UTC verification,
protection, raw digest/count and file identity. Failed journal publication
keeps prior bytes and the new archive, reports a fixed warning and leaves
that archive unmanaged. Malformed/missing ownership is never reconstructed
from a name or marker. Current-file checks require resolved destination,
regular-file identity and a full raw digest, including for encrypted files
without obtaining their password. They return a snapshot, never deletion
authority. Portable basenames reject Windows device names.

Focused validation passed 139 bundle/receipt/backup/password/merge/staging
checks before review hardening, then all 62 managed/receipt cases after the
final fixes. Ruff and narrow pinned Pyright pass. Independent review caught
pre-verification partial replacement, successful cleanup of a recreated
unowned partial and reserved Windows names; regressions cover each. Plain
and encrypted scratch copies restore through the ordinary importer with
bin, stars and lineage intact, and verify exactly once. Windows path/handle
timestamp differences are handled without substituting metadata for the
digest. Linux publication and actual OS credential delivery remain untested.

There are no automatic-backup startup/API/UI callers, credential lookup
or retention deletion. Shared-lock installation, activation/recovery decisions
and end-to-end startup acceptance below remain
unimplemented. The inactive coordinator described below derives age from
currently matching receipts rather than maintaining a separate success clock.

**Per-process download lease slice.** Saved bundle downloads now use
`bundle_leases.LeasedFileResponse`. It acquires a resolved-path reader
lease when the ASGI response starts, then releases in finally across normal
body, ranges, HEAD, errors, cancellation and background completion. It
disables pathsend handoff rather than release before the server finishes
transferring a path. A mutex-protected registry supplies reader/exclusive
exclusion and idempotent cross-thread release; ordinary bundle maintenance
still permits downloads. All 13 pure focused tests passed, and the combined
lease/existing bundle HTTP suite passed 41 tests, with Ruff and narrow
Pyright clean. Independent review found no actionable gaps.

Default downloads cover cooperating threads in this process. Shared-lock
installation across all cooperating processes remains mandatory before
retention deletion can be enabled. The exclusive claim primitive has no
mutation caller. Startup, activation and retention stages remain unconnected.

**Opt-in shared-lock slice.** An explicitly constructed
`LeaseRegistry(cross_process=True)` adds native nonblocking shared/exclusive
locks on persistent `<archive basename>.lease.lock` companions. Windows
uses `LockFileEx`; the CRT's similarly named read lock is exclusive
([Microsoft's locking reference](https://learn.microsoft.com/en-us/cpp/c-runtime-library/reference/locking?view=msvc-170)).
The companion is never truncated, initialized, replaced or deleted. Opened
handle, current path and parent identities are checked; linked, reparse,
nonregular and hardlinked companions refuse. Windows handles deny delete
sharing while held. Only lock contention becomes a busy response; access,
identity and cleanup failures remain errors without an unlocked fallback.

Registries share process-wide reader/exclusive exclusion and reader hints.
An acquired native shared handle remains held until every local reader,
including a default-mode reader, releases. Cross-thread release is
idempotent; uncertain close retains local exclusion without an implicit
retry. Original body failures retain release diagnostics. Defaults retain
non-writing downloads, so a readable recovery destination need not become
writable by default. The explicit installer above supplies the separate cutover
for updated cooperating download servers; all other archive consumers still need
integration before future retention.

All 51 focused scratch checks pass, including actual Windows shared readers,
exclusive contention, process exit and mixed-mode lifetime handshakes through
owned subprocesses. No native access denial occurred. Injected open/lock/
unlock/close and identity failures exercise fail-closed paths. Ruff and
narrow pinned Pyright pass; independent review accepted ownership and the
final process-wide reader hints. Linux/fork, network filesystems and mixed
old/default/noncooperating processes remain unqualified. No deletion caller
exists; a lease never substitutes for receipt, destination
and archive identity checks at a future mutation boundary.
The combined lease/coordinator/bundle HTTP integration check passed all 114
tests; this ordinary fixture run includes its existing CUDA-availability guard,
with no model loads, tensor execution or generation.

**Managed capacity slice.** `bundle_capacity.managed_capacity` uses current
member stat sizes, the actual post-compaction SQLite snapshot and a manifest
skeleton with real names/sizes/ownership marker and fixed-length SHA-256
placeholders. Its ZIP_STORED bound includes local/central headers, UTF-8
filename lengths, maximal ZIP64 extras, forward-only descriptors and end
records. Encrypted output adds the current header and exact chunk framing;
it does not reserve or write a second plaintext archive. The receipt budget
reserves the journal's validated 16 MiB cap for its atomic temporary beside
the database. Existing volume grouping sums shared-volume needs.

Managed export checks these final budgets before opening its archive
partial, with no extra content read, verification pass or key derivation.
Its early DB+WAL check remains a heuristic; when retained cells require
VACUUM it allows three snapshot-size equivalents, since SQLite documents
up to two additional copies while the snapshot already exists
([SQLite VACUUM](https://www.sqlite.org/lang_vacuum.html)). Actual filesystem
allocation, SQLite growth and external changes still prevent a fit promise.
The ordinary manual export check and writer remain unchanged.

All 110 focused math/managed-export/backup/password/receipt checks passed,
including 35 new cases. They compare actual plain/encrypted output against
bounds, force ZIP64 branches on small buffers, cover chunk boundaries and
virtual large integer sizes, and inject shortages before archive creation.
Previous archives, journal and live scratch gallery survive refusal; successful
copies still verify once. Two initial enlarged-snapshot fixtures left their
SQLite connection open and hit Windows sharing refusals at temporary cleanup;
their published archive/receipt outcomes were checked before fixing the
fixture with explicit close and rerunning in fresh scratch. The original
cleanup targets were not retried. Ruff and narrow pinned Pyright pass;
no real gallery, password store or GPU work was used.

**Inactive one-attempt coordinator.** `backup_coordinator.BackupCoordinator`
accepts an explicit policy, gallery/destination/operation identities, aware
clock, transient password and ownership-trust fact. Disabled policies do
no I/O or admission. Enabled calls reserve the existing `BundleManager`
synchronously and run the due check and ordinary verified whole-gallery
export in one worker under the existing cross-process gallery reservation.
Untrusted ownership, mismatched sources/destinations, unusable journals and
protection failures produce fixed outcomes without plaintext fallback.
Both indexed records and unindexed gallery images count as nonempty.

Recorded operation IDs skip before hashing or export, including retries
through a new coordinator. Age uses only currently matching nonempty
managed receipts for this destination and protection. A published archive
without a saved receipt reports unmanaged; no second read-back or independent
success timestamp is added. Refused calls preserve the latest admitted
outcome, including the interval between worker completion and admission
release. Lease tokens reject repeat entry and entry after release.

Shutdown drains the admitted worker. Cancellation before its supervisor's
first turn releases admission, reports a fixed terminal outcome and cleans
its owned upload once; caller cancellation still propagates. Tests and
independent review cover these lifetime boundaries. Executor submission can
queue a callable before raising; a short submission guard permits it only
after the supervisor receives its Future, preventing an abandoned writer.
Submission failure releases admission and records a fixed terminal reason.
All 77 focused coordinator/lease/bundle HTTP checks pass, with Ruff and narrow
pinned Pyright clean. No startup/preload,
credential provider, recurring retry, UI or pruning is connected.

1. **Policy and journal contracts, CPU only.** Implement validated default-off
   preferences and a pure due/retention
   planner with fake clocks and temporary paths. Cover old/malformed
   settings, UTC age boundary, backward clock, missing files, empty gallery,
   ownership/replaced-file rejection, N retention and destination changes.
   No deletion is enabled before durable ownership is established.
2. **Startup coordinator and verified export, scratch galleries only.**
   Reuse `BundleManager`, its shutdown drain and `gallery_lock` in one
   worker. Cover simultaneous starts, manual backup/import/clear, a live
   image stream, queued generation, switch and preload ordering. Inject
   failures at disk-space, write, verify, publish, receipt publication and
   each retention unlink. Assert the live gallery is byte-for-byte
   unchanged, old good archives survive, success age is honest, locks are
   held until thread exit and downloads cannot race deletion.
3. **Protection and UI.** Require explicit choices before activation; never
   select a mode or values for Matt. For the OS option, unit tests use a fake credential provider and integration
   checks require the intended OS backend separately. Verify missing/locked
   credentials produce no plaintext archive or secret output. Extend the
   scratch-fake Bundles smoke for activation, status, held actions, retry,
   reload/other-tab outcomes and retained excess copies. Run focused bundle,
   lock, lifecycle, preferences and docs-map tests plus ruff and the normal
   CPU gate. No model, real gallery or GPU is required.
4. **Acceptance.** Demonstrate two server starts over one synthetic gallery,
   restore the resulting automatic archive into a second scratch gallery
   through normal verified import, and prove all checkpoints, bin, stars,
   lineage and masks survived. Check an existing manual archive stays
   untouched and a deliberate failed successor preserves the previous
   successful copy. Actual OS credential delivery remains unverified until
   exercised on that OS; no fake-provider result closes it.

## Decisions before activation

**Status:** decided 2026-10-29: no unattended backups
([below](#matts-choices-for-unattended-backups)); `GAL#22` closed. Recorded
as a decision the same day; nothing below selects a value for Matt.

Matt chooses unattended protection, age and N, destination/recovery policy,
whether manual whole-gallery backups satisfy age, empty-gallery handling
and whether deferred startup work should retry later. Implementation may
prepare the default-off CPU contracts independently. It must not invent
these choices or enable automatic exports/retention to demonstrate progress.

### Matt's choices for unattended backups

**Decided 2026-10-29: Matt does not want unattended backups.** Automatic
backup stays disabled, its built default, and `GAL#22` and `GAL#6` (the
credential qualification that only this feature uses) left TODO. The code
stays default-off; the eight choices below are kept for reference, and none
is open. Manual whole-gallery and password-protected bundles are unchanged.

Each choice names what is built today, so an answer changes only that
input. Choices 1 to 5 are entered in Bundles' automatic startup backup
settings (`web/index.html`, `#automatic-backup-settings`) when Matt
activates; the encrypted option first needs the offline
`tools/backup_credential.py setup`, and cleanup the offline shared-mode
installer, neither of which the page runs. Choices 6 to 8 are fixed by the
built slice; changing one needs a source change of its own.

1. **Protection.** Leave automatic backup disabled (today's default;
   manual password-backed bundles stay available), explicitly allow
   unencrypted ZIPs with the plaintext acknowledgement, or use the v4
   Windows credential-store entry (encrypted `.ldbundle`). The credential
   option is not qualified on a real vault until `GAL#6`
   ([Password policy](#password-policy-matts-decision),
   [V4](#v4-windows-credential-source-and-recovery)).
2. **Recovery for encrypted copies.** An OS-stored secret is not a recovery
   plan for losing this PC: if choice 1 is the credential store, how Matt
   keeps an independent copy of the password. The page's recovery
   checkbox and setup's `--confirm-independent-recovery` are his
   attestation, not a machine check
   ([V4](#v4-windows-credential-source-and-recovery)).
3. **Minimum age.** How old the newest verified automatic copy must be
   before a server start makes another: a whole number of hours from 1 to
   876,000, no default
   ([Activation, age and saved state](#activation-age-and-saved-state)).
4. **Destination and N.** The destination is not picked in the page: it is
   `AURADREAM_BUNDLES_DIR`, or `bundles` beside the database, shown for
   Matt to confirm. N (1 to 10,000, required, no default) is the minimum
   number of automatic copies cleanup keeps; without choice 5 it is not
   enforced. A destination change starts a new managed set and never prunes
   the old one ([Managed archives and retention](#managed-archives-and-retention)).
5. **Automatic deletion.** Whether older verified automatic copies beyond N
   may be deleted after a new success (v3: its own irreversible-deletion
   acknowledgement and an installed Windows shared archive mode), or every
   copy is kept, the default
   ([Explicit v3 retention](#explicit-v3-retention-and-durable-uncertainty),
   [shared-mode installation](#explicit-windows-shared-download-installation)).
6. **Manual backups and age.** Whether a manual whole-gallery bundle may
   count toward the age. Built today: no, only currently matching managed
   copies count (`backup_coordinator.py`); selected or starred bundles never
   count either way.
7. **Empty gallery.** Built today: skipped (`backup_policy.backup_due`'s
   `empty` reason), with no retention and no age advance, since a missing
   or restored database may be why it is empty. Keep, or choose another
   outcome.
8. **Deferred start.** When other work or another process holds the
   gallery, the attempt is reported deferred. Built today: no automatic
   retry until the next server start. Keep, or ask for a bounded later
   retry or a "Run backup now" control
   ([Startup, preload and shutdown](#startup-preload-and-shutdown)).

The row closes when Matt has answered all eight; answers 1 to 5 are then
his own activation in the browser (and his own offline credential or
shared-mode setup), never done by an agent on his gallery, and any changed
6 to 8 becomes its own backlog item with CPU tests and a scratch-fake
`smoke-automatic-backup` run.

This is an activation boundary, not a block on writing configurable software.
Age, count and destination can remain required inputs with no selected values;
plaintext needs informed explicit consent and encrypted activation needs an
actual supported credential provider. Existing conservative empty-gallery,
manual-age and no-retry semantics are versioned first-slice behavior, not
inferred personal preferences. Source work and synthetic lifecycle checks may
continue without activating any real gallery or credential store.
