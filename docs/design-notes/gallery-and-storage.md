# Design notes — Gallery and storage

[All design notes](../design-notes.md)

## job_id, run_id and _migrate

Every image records the `job_id` that made it - a browser job's id, or one
minted per CLI invocation - **and the `run_id` of the grid it belongs to**
(`grid.run_id`: a hash of the checkpoint, quantization, size, batch and every
cell key of the *full* grid, computed in `backend/api/generate.py` (`expand_grid`) and `generate.py`
before resume prunes anything). A resumed night therefore lands under a second
job id but the same run id, and the gallery's `run:` filter - which is what
the card's ⊞ button sets - shows the whole matrix where `job:` shows one
submission. Rows written before either column existed have NULL, which the
UI tolerates - and `_migrate()` adds the columns to an older database,
because `CREATE TABLE IF NOT EXISTS` leaves an existing table exactly as it
was. `_row_to_record` reads every column **unguarded**: rows only ever come
out of a connection `_connect` opened, and that ran `_migrate` first. A new
column needs a `_migrate` entry, not a `"x" in row.keys()` read guard - the
guard would let the SELECT succeed and every INSERT after it fail.

## Two writers, one INSERT; strict scope; disk estimates

**Two writers, one INSERT.** `save_image` and `storage.index_file` (which `reindex` calls) both go
through `storage._insert_row` over `_COLUMNS`, so the column list exists
once and the FTS trigger fires for both. The reindex reads
the AuraDream PNG metadata, parses `created_at` from the filename prefix
as UTC (mtime failing that), copies a foreign file in `.part`-then-rename
and never over a different file of the same name, records `duration_ms=0`
(so `step_cost_ms`'s `> 0` ignores it) and loses `favorite`, which lives in
SQLite alone, and `binned_at` with it: a binned image comes back live. `search.strict_scope` is the `key:value`-only reading of the search
grammar for the paths where the LIKE fallback is a hazard: `clear --where`
(`delete_matching`, `DELETE ... RETURNING` in one statement, no orphan
sweep on that path), the gallery's Delete unstarred (the same function,
see its section) and `keep_rates`. `/api/status` carries
`disk_free_mb` (one `shutil.disk_usage` syscall; the directory walk in
`summarise()` deliberately does not ride the 3 s poll) and the preview
carries `bytes` (`image_bytes`: median PNG size at this size on this
checkpoint, times the images) under the same no-rows-no-estimate rule.

**A database-backed import keeps the database-only state.** `reindex --from
<outputs> --database <auradream.db>` reads the source database in read-only mode,
copies only readable PNGs, and inserts through the same `_insert_row` seam.
Unlike PNG-only recovery it preserves `favorite`, `binned_at`, `duration_ms`, and every
newer reproduction column the source has. SQLite ids cannot be copied into a
non-empty gallery: source rows are therefore visited in ascending id order and
reference-image ids are translated through the source-to-destination map.
References necessarily point to images which already existed when the
conditioned image was made; a missing or conflicting predecessor is dropped
and counted rather than left pointing at an unrelated destination row. The
copied PNG's AuraDream text chunk is replaced with the remapped metadata by
rewriting PNG chunks, not pixels. Filename uniqueness remains the idempotence
key, and an unindexed destination file of the same name remains a conflict,
never an overwrite.

## Gallery bundles: verify before clearing, stage before merging

**Browsing one saved archive (2026-11-20).** A protected archive can be
the only copy of a gallery. Searching its prompts and viewing its pictures
requires an explicit unlock. Browse verifies the selected archive in one
pass and keeps its catalogue in memory under a reader lease. Thumbnails
come from the original archived PNG, which also supports bundles saved
before thumbnails existed. Keeping the verified file open means a live
gallery image with the same numeric ID cannot appear in its place.

The browser draws a random capability before opening. If Close lands
between server verification and receipt of the JSON reply, the tab can
still release the correct lease. Verification observes socket disconnects
between members. Ten-minute idle expiry covers a tab that disappears
after the reply. The regular Import control remains the action that
merges verified rows and their source links into the working gallery.

**Explicit startup backups (2026-10-26, `GAL#6`).** The initial v1 policy
sidecar deliberately had no lifecycle. Wiring it directly would have activated
hand-edited drafts, so startup accepts only a newly confirmed v2 envelope.
Enabling needs an age, requested count, displayed destination and fresh consent
to unencrypted images/prompts; there is no selected default or OS-secret fallback.
Saving affects the next start and creates no archive. Namespace UUIDs are created
only by that explicit reserved save, with a new destination set after relocation.

The existing verified whole-gallery export and bundle admission own the attempt.
Its startup reservation precedes changing requests, and the tracked supervisor
waits before preload. Shutdown cancels a waiting preload and drains the admitted
writer. Status stays cached during maintenance; explicit Reload reads settings
without journal hashing or another attempt. UI drafts survive polls and stale or
late replies, while manual creation/import passwords and the clear count stay
separate. In that initial v2 slice, automatic cleanup was not implemented: the
disclosure said every copy was kept and N was not enforced. OS credentials,
shared-mode installation and deletion remain separate stages in the
[backup plan](../maintainer/plans/plan-automatic-backups.md).

**Shared download cutover (2026-10-26, `GAL#6`).** Per-gallery maintenance cannot
prove that another process has no archive response, so installing native leases
is a separate offline operation, not a consequence of enabling backups or saving
N. The operator supplies the other-servers-stopped fact; the installer verifies
only local lease quiescence and fixed-local-NTFS eligibility. It pins the directory
and exclusively publishes an immutable, identity-bound destination marker.
Updated downloads choose mode at ASGI entry under the cutover mutex, so a pending
response cannot start with an earlier process-only choice. Uninstalled destinations
keep non-writing downloads; installed errors remain errors. The read-only check
can inspect uncertain outcomes without repeating installation. These Windows
scratch-cohort results do not qualify old/noncooperating processes, Linux or network
filesystems. Deleting archives requires separate explicit consent and a validated
handle-bound mutation path.

**Published archive readers (2026-10-26, `GAL#6`).** Imports now reserve the
destination gallery before acquiring one source reader, and retain that reader
through staging, merge and rollback. Listing, public encrypted helpers and receipt
hashing share the protocol, with native failures outside availability catches.
The verifier borrows an explicit read-owner capability; owned upload/export
partials use private seams without nested claims or a suffix-based exemption.
If a file close leaves liveness uncertain, the original acquired claim and file
object remain held until restart, independent of later name retargeting. Body
errors retain cleanup notes. This closes the cooperating-consumer gap without
adding a full read, key derivation or deletion caller.

**Bound Windows mutation mechanism (2026-10-26, `GAL#6`).** A separate unconnected
helper now combines mandatory installed-mode native exclusion, pinned directory
and marker, and one READ|DELETE/share0 archive handle. It checks receipt identity,
native file conditions and the same descriptor's raw digest immediately before
marking that handle. Uncertain mark/close outcomes retain the original capability
and remaining handles until restart. Accepted disposition and confirmed owned
close are separate from physical removal. A future caller still needs validated
journal membership, gallery reservation, policy eligibility and new deletion
consent; no v2 count, startup path or journal mutation is connected.

**Explicit retention (2026-10-26, `GAL#6`).** V3 now adds separately confirmed,
mode/scope/N-bound deletion permission; v2 remains export-only. After a fresh
managed success the existing worker protects current N/new-success copies and
records one durable intent before native marking. Pending stops cleanup/restart
retries; active/pending/retired proofs preserve bounded idempotency. Only normal
entire-close outcomes can restore/retire evidence. Cleanup warnings and counters
remain separate from verified backup state/time, and pending/unknown state stays
visible when disabled. Save executes no export/deletion, and no installer or OS
provider UI was added. Native lifecycle checks use owned Windows scratch galleries;
no real gallery was activated. The [backup plan](../maintainer/plans/plan-automatic-backups.md#explicit-v3-retention-and-durable-uncertainty)
records the current contract, evidence and remaining qualifications.

**The section hidden by default (2026-11-03, `R-01`).** Matt declined
unattended backups (2026-10-29), so a settings section at the foot of every
Bundles dialog only invited a feature nobody wanted. It is now `hidden` until
the cached status (`GET /api/gallery/automatic-backup`, which reads no file)
shows this gallery has something saved for it: a settings file (any
revision but `missing`, including one turned off again or needing repair),
an offline credential profile, an installed shared mode, retained cleanup
state or a startup outcome. That keeps an already configured or running
backup in sight. The deliberate way in before anything is saved is the page
address `?automatic-backup`, a front-end choice that needs no new
`AURADREAM_*` variable and changes nothing on the server. A hidden section
reads that cached status once per opening and skips the poll's reads; once
shown it stays shown for the page. It sits last in a top-anchored dialog,
so appearing moves no control.

**Password scope and the clear's safety step (2026-10-26, `UI#14`/`UI#15`).**
The browser review reproduced a scope mismatch: a password under Import a
file also controlled Protected saved imports below a separate section. File
and saved imports now share a named Import a bundle region and one Import
password. Protected rows explicitly link back to that field, including
keyboard focus, without per-row passwords or new storage. New password and
Repeat belong only to creation, applying to Back up or Bundle & clear.
Feedback remains near file/saved actions, with the same one live status.

Back up is the primary creation action. Clearing has a separate bordered
safety group explaining that the typed value is the entire gallery's current
record count, including the bin and every model, not a number of files to
export. The label supplies the exact number; the hint explains accidental-clear
prevention, verified-before-removal and enablement. Backup still needs no
typed confirmation. Count checks, verification, encryption and secret
lifetimes did not change. The extended isolated smoke exercises missing/wrong
counts/passwords, retries, cancellation, repeats, keyboard and narrow layouts.

**Archive storage on a separate drive (2026-10-24).**
`AURADREAM_BUNDLES_DIR` selects the saved archives independently of the
database and generated images; unset, it retains `bundles/` beside the
database. A shared storage helper supplies the directory for archive
operations, the browser's location label and stale archive partials. A
junction is still refused, so relocation uses a real configured directory.
Database snapshots and merge copies remain beside the database, and uploads
and unpacked images remain on the images' volume. Free-space checks continue
to account for each volume. Moving existing archives is an offline copy with
SHA-256 comparison before source removal, with backup coverage following the
new location.

Copying PNGs without SQLite loses favourites and timings. **Gallery bundles**
packages both in one portable ZIP, with thumbnails and unindexed PNGs, then
clears the server's gallery. Its scope is every checkpoint and favourite;
the record count typed into the dialog is checked again under the reservation.
SQLite's backup API captures committed WAL contents. A versioned manifest
records each member's size and SHA-256; the archive is closed, flushed and
read back before publication. Tracked PNGs are decoded from the ZIP and their
dimensions and database fields pass the same validation as import; corrupt
tracked images therefore prevent cleanup. Unindexed image files are preserved
as bytes. A second source inventory and hash pass catches
files changed outside the app before cleanup. A published bundle is retained
even if cleanup cannot finish, and the result names the files that remain.

The server names the bundle `auradream-YYYYMMDD-HHMMSS-<8 hex>` from its
own local wall clock (`datetime.now().astimezone()`), since it runs on the
user's machine; the name once used UTC and read hours off. Nothing parses a
time back out of the name: rows keep their own `created_at`, and the list's
newest-first order by name can misplace a bundle only across a clock change
or against older UTC-named files.

Deletion can fail on Windows when another program holds an image open. Rows
for retained PNGs survive; successful deletions retire their job and browser
records. The cleared database is replaced with a compact copy that preserves
its AUTOINCREMENT sequence. Simply deleting the database would reuse ids,
allowing old reference chips and job snapshots to name unrelated new images.
The running app therefore always has an empty usable database after a full
clear, even though the old database file has been replaced.

Cleanup first removed every file and only then deleted the rows, and it
reported `deleted_ids` before that DELETE ran. A database held by another
program ("database is locked" after storage's 15 s wait) or a full disk at
that point left rows pointing at missing PNGs, and the page forgot ids whose
rows survived. Cleanup now takes SQLite's write lock (`BEGIN IMMEDIATE`)
before it removes anything, deletes rows only for files that went, and
reports ids once the DELETE commits. Files still go first, so a retained
file keeps its row. A crash between the unlink and the commit can still
leave rows without files; re-importing the bundle repairs that (below).

Import treats ZIP contents as untrusted. It accepts only the versioned
manifest, database and known image locations; traversal, special files,
duplicate/case-colliding names, checksum failures and conflicting destination
files are refused. A private database copy receives the merge first. New ids,
reference/refine links and the PNG metadata agree before installation. Existing
rows and images win on repeated import; favourites changed since an earlier
import are not reset. Only new image files are installed, with exclusive
creation; a failed installation rolls those files back before the live
database is replaced. Missing source links are counted and cleared rather
than pointed at unrelated destination ids.

What counts as "present" was looser than that rule needs. The decode
fallback compared `content_hash`, the SHA-256 of `tobytes()`, which for a
palette image holds the indices only: a red and a blue palette image, or an
`L` image with the same bytes, passed as the same picture and the bundle's
was dropped. The fallback now compares the full decoded identity (mode,
size, palette, transparency and the untruncated digest); `content_hash` itself
is unchanged, since `hash:` search depends on it. A present image's
thumbnail was held to byte equality, so a cache regenerated by another
Pillow/libwebp build refused the whole re-import; it is now kept as its image
is. And a known row whose PNG was missing (an interrupted clear, a file
deleted by hand) was reported as "another image already uses the filename"
and refused the merge. Re-import now restores that file when the bundle
copy is plain RGB at the row's own size, its pixel hash equals the row's
`content_hash` (raw bytes only: a palette copy with the same index bytes
would match) and the identity metadata matches, rewriting its PNG chunk from the unchanged row; anything else is
refused with an accurate message.

A killed process (power cut, second Ctrl-C) skips every `finally`, and
bundle operations left gallery-sized debris nothing swept: `bundles/*.part`,
export's snapshot directory, import's unpacked copy (decrypted, for a
password bundle) and uploads. These follow the `.png.part` rule: once older
than `PARTIAL_SETTLE_SECONDS` they are removed at startup, before every
bundle operation and by `clear_history`, all under the reservation, which
every bundle operation holds throughout; an upload still arriving keeps its
file fresh. `summarise` counts them.

Staging used to sit beside the database. With `AURADREAM_OUTPUTS_DIR`
on another drive every new image was staged on the database's drive, then
copied again by the install's copy fallback, and the free-space check looked
at the wrong drive. Imports now unpack, and uploads land, in
`.auradream-staging` beside the images directory (inside it when it is
a mount point of its own, where the inventory skips directories), so
installation is a rename. The merged database is still built beside the
live one, which it replaces, and free space is checked for each volume. The
copy fallback, still used without hard links, writes `<name>.part` beside its
target and claims the final name only when complete: a crash mid-copy had
left a truncated PNG under the final name, refused as a conflict by every
later import. A tracked PNG is held in memory to be decoded, so one over
256 MiB (far above any generated image) is refused before it is read: a few
megabytes of deflated zeros could otherwise declare gigabytes. `file_size`
alone is not the bound: `ZipExtFile.read()` fetches the whole
`compress_size` in one call, so a small member padded after its deflate
stream allocated gigabytes before the CRC passed. A member stored larger than
deflate could make it (`file_size` + 0.1% + 1 KiB) is refused up front.

`backend/bundles/manager.py` (`BundleManager`) reserves the idle server synchronously. ASGI
admission counts existing gallery requests through the end of image streams,
and blocks new generation and gallery operations while maintenance runs.
Normal status, job inspection and bundle download continue to answer. The
worker is independent of its initiating request; disconnecting cannot release
its reservation or remove an upload it is still reading. Graceful shutdown
waits for completion. `gallery_lock` extends the reservation to full storage
and reindex operations in other cooperating processes. It first failed every
contended session at once, reads included: a `stats` query or a CLI save in
another process turned the page's gallery requests into 409s and discarded a
job's finished render, where SQLite's busy timeout had absorbed the overlap.
Ordinary sessions and single-record writers now poll for up to
`SESSION_WAIT` (30 s; Windows' blocking `LK_LOCK` gives up after about ten of
its own); bundles, clear, vacuum and reindex still refuse at once rather than
queue behind a long operation. The wait is one deadline over both the
in-process lock and the file lock: a thread polling for another process holds
the in-process lock, and four threads queued behind it without a limit were
refused at 1, 2, 3 and 4 x `wait`, tying up the route thread pool for minutes.
A job's `save_image` that is still refused after one `SESSION_WAIT` is retried
by `jobs._save` until the job is cancelled: the render is in memory and an
operation in another process can outlast 30 s. `generate.py` retries the
same way, saying once that it is waiting, until a second Ctrl-C: its save
sat outside the per-cell `try`, so a `GalleryBusy` reached the outer
handler, discarded the image and ended the night with exit 1 (review
2026-10-12, R35). Its `--resume` lookup, before anything renders, refuses
in one line instead of a traceback. A full disk is held like the busy
gallery, but paused rather than polled (review 2026-11-10, R6): `ENOSPC`
or SQLite's "database or disk is full" was a failed cell, so a disk that
filled overnight cost three renders, each into the same disk, before the
failure rule ended the job. Room is the user's to make, so the job pauses
with the reason and tries that image again at Resume; `save_image` takes
its `.png.part` and thumbnail back on each refusal, so the retries leave
nothing. The pause is inside the unit, which `_hold` otherwise never is,
and frees the card's cache as any pause does. A submit-time space check
was cut: the size of a night's PNGs is not known at submit. `generate.py`
has no Resume button and is often left running unattended, so it holds
the image and tries the save again every five seconds rather than
stopping: stopping would end an overnight grid at its first refused save
though the disk had room a minute later, and a wait is what the same loop
already does for a busy gallery. It says the reason once; the first
Ctrl-C ends the wait and the run as a cancel, and `--resume` renders that
cell again. Before this its save was outside the per-cell `try`, so the
error ended the whole run with exit 1 (`GEN#57`). The reservation is also a per-process RLock
that every read takes, so `save_image` encodes its PNG and WEBP to `.part`
files before reserving: held through a 2048x2048 encode, a 3 ms `get_image`
on another thread took 330 ms. The sweeps do glob `*.part`; only their
`PARTIAL_SETTLE_SECONDS` age cutoff keeps them off an encode still in flight
outside the reservation, so do not shorten it to minutes. An export whose
post-verification inventory finds a `.part` clears nothing. Raw external programs
do not take that lock, so the final inventory/hash check and SQLite checkpoint
refusals remain necessary. No archive operation is run against the user's
gallery as part of tests: core/API tests and browser smokes use scratch data.

**The recycle bin travels with the gallery** (2026-10-11). An export is a
snapshot of what is on disk, and binned images are on disk: they are in the
archive, cleared from the source with the rest (in `deleted_ids`), and
the preview's `records` stays every row, the number typed back, with
`binned` beside it for the dialog's "(N in the recycle bin)". An imported
new row keeps the `binned_at` it left with; a row this gallery already
holds keeps its own state, as it keeps its star, and `binned_at` is no part
of the identity comparison, so binning or restoring an image never turns a
repeat import into a conflict. An old bundle has no column and imports
live; a newer bundle into an older build does the same, which is accepted
(see "Recycle bin: why the per-image confirm went"). The import's result
counts them (`binned`), and the dialog says "N of them are in the recycle
bin, as they were when bundled": "Imported 9" over a gallery that grew by 7
read as two images lost, with only the footer's Bin 2 to explain it. A bin or restore in
another process mid-export changes a row, and the row-equality check
before cleanup refuses it, which is the right answer.

**Finding newly imported images (2026-10-18, `GAL#2`).** The import's
`first_id` and `last_id` bracket only newly inserted rows; a known row whose
file was restored never widens that range, and no new rows gives two nulls.
The result offers **Show new gallery images** for live additions and
**Show new images in bin** for binned additions, both for a mixed import.
Navigation clears search, Starred, the sheet and the checkpoint filter so
an older query cannot hide the additions. A duplicate-only or restored-only
import says no new records were added and offers neither action.

### Restore one image from a saved bundle

Browse already identifies the exact verified archive and keeps its reader
lease open. Restore takes an archived image ID from that view, exposes its
replay inputs and lets the user include archived source or reference images.
The worker borrows the view through completion, so closing the browser or
letting the view expire cannot release the archive early. Both plain and
protected bundles use that same verified reader.

The restore uses the same staging and merge transaction as full import.
It includes the chosen rows and their available masks. A destination ID can
differ from an archive ID, and existing rows retain their local state. The
receipt reports the resulting ID and missing replay inputs from the merged
gallery. Archive IDs alone never identify local source pixels.

### A backup that keeps the gallery, and bundles of the picked or starred (2026-10-12)

The only export cleared the gallery, so a routine backup, or ten starred
images given to someone, meant clearing it or copying PNGs by hand, which
loses stars and timings (review 2026-10-12, F1). Export already did all the
work of a backup; **Back up (keep gallery)** is that export with one step
skipped. It keeps the one verified read-back, every member checked and the
tracked PNGs decoded, and stops before the second inventory and the
cleanup, which exist only to make a clear safe. For the same reason it has
no typed count: the count is the clear's confirmation, and a backup of a
gallery that grew meanwhile is still a correct backup. Its operation is
`backup`, not `export`, so the page words it as a success ("The gallery is
unchanged.") where the old renderer read `cleared: false` as a failure, and
skips the gallery reload a clear needs.

A bundle of the **picked** or the **starred** images takes its ids from
`submission.resolve_selection`, as Re-render, Swap tags, Mass refine and
More seeds do, so "picked" and "starred" mean here what they mean there:
picked ids whatever the filter (one binned or deleted since is reported, not
refused), Starred outside the bin and capped at `max_grid_images`. Starred
is taken over every checkpoint with no search, since the dialog's scope has
always been the whole gallery whatever the filter; a "the current filter"
scope was left out for the same reason. The ids are read before the
reservation (the read takes the gallery lock the worker would hold) and
held to the live rows under it.

The bundle is the whole-gallery format with fewer rows, so import needed no
change: the database member is export's private snapshot with the other
rows deleted. A DELETE alone is not enough for something given away: the
FTS5 index keeps a deleted row's tokens in its segments until they merge,
and SQLite keeps freed pages, so the copy's index is rebuilt and the copy
vacuumed (the test looks for the other prompts in the archived bytes). The
`sqlite_sequence` high-water mark stays; it says only how many images were
ever made. Only the chosen rows' PNGs and thumbnails go in, never the
unindexed images a whole-gallery bundle carries. A chosen bundle is never a
clear: clearing part of a gallery is what the bin and Delete permanently
are for, and a partial clear would need its own inventory and confirmation.

A picked pass without its source leaves a link the bundle cannot honour.
Import already cleared and counted such links (`unresolved_references`)
rather than point them at an unrelated id; export now counts them too
(`links_outside`), and the dialog says both as facts, since for a chosen
bundle they are expected. Carrying the sources along automatically was
considered and left out: it would put images in a bundle that the person
did not choose, which is wrong for a bundle given away.

Every export now checks free space before it writes: the bundle directory's
volume for the files and the database, and the database's for the snapshot.
Without it a full disk stopped an export only partway through a write the size of the gallery.
The database is counted with its write-ahead log, which the snapshot folds
in, and a chosen bundle's snapshot twice, for VACUUM's copy; the archive's
overhead per member and the password layer's are not.

A finished backup still reads the gallery views again, though it changed
nothing in them: while it ran every gallery read was refused, and a search
typed then emptied the grid under the "in progress" refusal, which nothing
else would have repaired. Only the typed count and the forgotten ids are a
clear's.

No CLI export was added: the browser's bundle admission (jobs idle, no model
switch, no reader in flight) and the scope's `resolve_selection` live
in the server, and a CLI would have needed its own copies of both.

### Password bundles and the one-pass read-back

**Why not an encrypted ZIP.** Python's `zipfile` cannot write encrypted
archives, and the only scheme it reads, ZipCrypto, is broken. AES ZIP
(WinZip AE-2, via `pyzipper`) would open in 7-Zip, but it leaves member names
readable and relies on an old fork of `zipfile`. A password bundle is instead
the ordinary bundle ZIP inside one authenticated layer (`backend/bundles/crypto.py`).
The header is magic, version, scrypt parameters, salt, chunk size, nonce
prefix and a password check. It is followed by 1 MiB AES-256-GCM chunks.
Each chunk's associated data binds the header digest, its index and a final
flag, so a flipped bit, a reordered or dropped chunk, truncation and
extension all fail authentication. The final chunk is authenticated before
zipfile ever seeks. scrypt runs at n=2^17, r=8 (128 MiB, about 0.2 s). Header
parameters come from an untrusted file, so they are bounded before any key
is derived. The check value is a hash of the half of the scrypt output that
the key does not use. A wrong password is reported as such, and the browser
can test it against the file's first 64 bytes (`POST .../password`) before
uploading gigabytes. Plain bundles stay plain ZIPs.

A password is checked once for a UTF-8 form in `backend/api/bundles.py` (`_password`).
JSON can carry a lone surrogate (a broken emoji pasted into the field); it
used to reach `_secret`'s `.encode("utf-8")` and answer the password check
with a 500, or put the codec's message, naming the character's position in
the password, into the bundle status. It is now one fixed 422 on every route.

An interrupted upload used to fail as `ClientDisconnect`: the starlette
exception has no message, and `fail` fell back to the class name, which the
dialog showed in red on every later visit. It now fails with a sentence that
says nothing was imported, and the staged `.part` is removed as before. The
dialog's Cancel upload aborts the request's `AbortController` while its body
(or the password check) is still being sent; it is always present and
`aria-disabled` otherwise, so nothing moves under the pointer when an upload
starts or ends. The worker's own refusals are `BundleError`/`CryptoError`
clauses ("the bundle password is incorrect"), which the password check
already capitalised and stopped; Import on a saved bundle skips that check,
so the same refusal reached the dialog in lowercase. `BundleManager.fail`
now makes every stored error a sentence the same way
(`backend/bundles/common.py` `sentence`). The preview and Import's name check refuse over
HTTP through `main.invalid_bundle`, which says its detail the same way, so
opening Bundles with a `.png.part` present and pressing Export show one
sentence, not a lowercase clause and then a sentence.

The server keeps its last result until the next operation, and every new
page's first poll took it for news: a reload hours after an export said
"The gallery is empty" above a preview counting new records, and forgot ids
and reloaded the gallery a second time during start-up. The page now acts on
a result only when it started the operation or saw it running; one that
ended before it loaded is shown as "Last bundle operation:" and nothing else,
and so is a result already read when the dialog is reopened. The progress
counts were part of the polite live region's sentence, so a screen reader
re-read all of it at every 750 ms poll for a whole upload; they now sit in a
non-live line beside it. The unlock password stayed in its field after an
import, unlike export's, which empties at the press; it is now cleared once
an import is done and kept after a failure, so a mistyped one can be fixed.

**No extra pass.** Export points `zipfile` at `EncryptingWriter`. Its seek
fails, so zipfile writes data descriptors (flag bit 3, which `backend/bundles/archive.py` `_verify_archive`
accepts). The archive is therefore written once, already encrypted.
`_verify_archive` reads through the seekable `DecryptingReader`. The single
existing read-back authenticates every chunk with the user's password
*before* anything is cleared, and no plaintext copy ever touches disk. Import
reads the uploaded ciphertext the same way. Opening it authenticates only the
header, the length and the final chunk, so a wrong password, truncation or
extension is refused before anything is staged; any other altered chunk is
refused when unpacking reaches it, after earlier members were staged but
before anything is installed, and the staging directory goes with it.
Authenticating every chunk up front would be the second pass this section
avoids. A writer closed without
`finish()` (an exception mid-archive) never yields a validly terminated file.

**Where export and import time went.** Profiling a 208-image, 495 MB scratch
gallery (synthetic noise PNGs, warm cache, Defender on) gave: export 5.65 s,
import 6.98 s, re-import 7.48 s, and HTTP import 8.93 s, all linear in image
count. About half of export and import, and 81% of re-import, was decoding
every PNG with PIL on a single thread to check its pixels. Import's work-file
copies plus one fsync per installed file took about 30%. The upload wrote
each ASGI chunk with its own thread hop into `%TEMP%`. The fixes keep every
guarantee above:

- Tracked PNGs are decoded from the bytes `_verify_archive` just read, on a
  pool of up to 8 threads. Export no longer reopens the ZIP, and import no
  longer reopens extracted files. Admission is bounded by the decoded size in
  each PNG header, and errors surface in row order.
- On repeat import the bundle copy of an image already present is never
  unpacked. The existing image is compared by its pixel-deciding chunks
  (IHDR, PLTE, tRNS, IDAT) and decoded only when those differ.
- Staged files are fsynced and moved into place: rename on Windows (which
  refuses an existing target), link on POSIX, and a copy across volumes.
  Uploads are staged in 8 MiB writes (now on the images' volume, above).
- The pre-cleanup inventory hash runs on the pool, after a size check.
- The status reports phase and done/total; the dialog shows it.

The same gallery then took 3.19 s to export, 3.63 s to import and 1.67 s to
re-import; with a password, 3.93, 4.23 and 2.35 s. These are CPU and disk
figures from the desktop, not card measurements.

A second round, profiled on 300 noise PNGs at 1024x1024 (791 MB bundle),
found the time in per-file latency on the threads that read and write the
archive. Opening each source file waits for on-access scanning, and so do
creating each staged file and each fsync. Moving that work off those threads
took the medians from 5.2 s to 2.7 s for export, 6.2 to 3.7 with a password,
5.3 to 2.2 for import, 5.6 to 2.4 with a password, and 3.1 to 0.6 for
re-import:

- Export reads its sources whole (up to 16 MiB each, `_ReadAhead`) and
  hashes them on a pool, a few files ahead of the writer. The writer now only
  does the CRC, the write and the encryption.
- Import writes, fsyncs and closes staged files on `backend/bundles/archive.py` (`_Stager`, 16 threads,
  bounded by count and by 256 MiB of waiting bytes), not on the reader. Each
  tracked PNG is read whole and SHA-256 hashed on the decode pool before it
  is inspected. The metadata rewrites, each a full copy plus an fsync, run on
  a pool. They still all finish before the database commit and before
  installation, and on a failure before the staging directory is removed.
- A password export's read-back reuses the writer's key for its
  byte-identical header and skips the second scrypt run. Every chunk is still
  authenticated, and the header digest is still in every chunk's AAD.
  Import, upload and the password check always derive from the password
  they are given.
- On re-import, a present image whose pixel-deciding chunks match is not
  decoded at all. Its bundle row is still validated against the copy's IHDR
  size. A non-PNG member whose destination exists, such as a known image's
  thumbnail, is no longer unpacked; it is compared in place with its verified
  manifest entry. If such a file disappears before installation, the import
  is refused.
- `backend/bundles/images.py` (`_raw_digest`) hashes the same bytes as `tobytes()`, block by block. The
  whole-image copy and join had held the GIL, and with it the decode pool
  managed only about half the throughput it now gets.
- `EncryptingWriter` encrypts whole chunks straight from the caller's buffer,
  and `DecryptingReader.read` joins block slices once rather than going
  through `readinto`.
- The upload keeps one 8 MiB write in flight while the next batch arrives.
  That write is shielded from request cancellation and always drained
  before the file is closed or removed.

What remains is the work the guarantees require: writing the archive with its
CRC and encryption; reading it back with CRC, SHA-256, authentication and a
full decode of each new image; the pre-cleanup hash; one fsync per installed
file; and the metadata rewrite. More threads did not help. The decode pool
and the metadata rewrite gained nothing past 8 threads, and the stager gained
nothing past 16.

Rejected because each would weaken a check: a zlib-only validation instead
of a full decode; size and mtime instead of the pre-cleanup hash (external
tools do not take `gallery_lock`); and trusting the live `content_hash`
instead of the existing file. A whole-file hash fast path for present images
never fires anyway, since import rewrites their metadata chunk.

### A bundle beside a model load (2026-10-22)

Admission also refused while the weights loaded (the load lock or the
`loading` state), so the usual start - a preload, then an import - waited
minutes for a load that never touches the gallery: `backend.load()` reads the
Hugging Face cache, never gallery storage, and its failure only sets
`_load_state`. A load alone now admits a bundle. A load a Generate started
still has its queued job, which `jobs.busy()` refuses; a switch's unload and
`select()` (`_switching`) stay refused, though brief. The other way round is
unchanged: ASGI admission refuses `/api/model/load` and every other model
route while a bundle runs, and only a load already under way goes on. The
two share disk bandwidth, and a FLUX load's RAM spike sits beside the
import's staging threads; neither is measured on the card yet.

A load landing during a bundle had one page-side cost: its ready status
re-reads the adapter list (`lorasLive`) and the previews once, and
`GalleryAdmission` refused those. The bundle's settle re-reads both, as it
already re-read the gallery.

Those re-reads must end before the settle does (2026-10-31). The settle
dropped `bundleSettling` while its unawaited adapter list read and the
Finish run detail read (`GET /api/runs/{id}`) were still in flight, so a
bundle press right after it looked idle on the page and the server refused
it ("Another gallery request is still finishing"), which smoke-bundles hit
under load. Both settle paths now await `bundleRepairReads()` (the adapter
list, `finishRunReads()`, and the open dialog's counts and list) first. A
debounced 250 ms preview (grid, refine, inpaint, outpaint) is only
scheduled at that point, so a press in that window with one of those
panels open can still meet the same refusal.

A refused read used to leave a panel saying nothing (2026-11-12, `UI#53`).
`GalleryAdmission`'s 409 had a sentence and no code, and Models opened with
an empty table and no word on why; the tag finder called it "Danbooru
unreachable". The refusal now carries `gallery_maintenance`. Models shows
`GALLERY_MAINTENANCE_WORDS` in the table's place (desktop and phone sheet)
and holds Switch with "Wait for the gallery bundle operation to finish";
On disk, Check and the tag finder say the same words in their own places
(backup is named too: an automatic backup and a backup-settings save hold
the same admission). The reason keeps the height of a table already shown,
so the On disk fold below never moves under the pointer as the poll brings
the same list back, and a focused row hands its focus to the picker's body
as it hides. A refused read can leave itself with `afterGalleryMaintenance` (the Models
catalogue, an open On disk fold). The bundle status poll, which already
watches every bundle operation, runs them once it sees none running. No
new timer was added, and each of those reads carries the poll header, so
none counts as someone using AuraDream. The catalogue's own ten-second
retry stands down meanwhile. The rest still show the server's sentence or
nothing, and recover on the next press or the settle's re-reads: Finish
run's hold title, Expand, the critic, the tag helper's suggestions and
validation, and the previews.

**Windows credential source (2026-10-26, `GAL#6`).** V4 now stores only an opaque
scoped credential reference and inactive pending/ready state. Explicit hidden-input
setup writes pending metadata before a new generic WinCred target; uncertain
outcomes remain inactive and never retry automatically. Fresh encrypted/recovery
consent separately enables a future startup. Lookup occurs only in the admitted
due/nonempty worker, with no empty-secret/plaintext fallback. User passwords do
not enter settings/receipts/status or process-lifetime quarantine tracebacks;
terminal crypto refs are cleared without promising Python zeroing. Source/stub
and owned encrypted-restore/browser checks pass, but no real vault entry/API/setup
was used. Intended-user store/session and independent recovery qualification
remain. The [backup plan](../maintainer/plans/plan-automatic-backups.md#v4-windows-credential-source-and-recovery)
owns the exact contract, operator commands and limitations.

## date: is a local day

`date:` in the search box is a **local** day (`today`, `yesterday`,
`YYYY-MM-DD`) or an inclusive calendar range (`YYYY-MM-DD..YYYY-MM-DD`). Both
range endpoints are absolute dates in order; the first local midnight and the
midnight after the last date become a half-open range on `created_at`. Convert
each midnight independently to UTC so a clock change does not add or drop an
hour. Format the bounds the way the rows are so the string comparison is the
time comparison. Not a LIKE prefix: that cannot use the index and would need
the UTC date, which is the wrong one for anything made in the evening.

The explicit range covers several nights with one term; two single-day terms
still intersect. It adds no open end, relative range or new date comparator.
Gallery reads, strict scopes and saved-query validation share this parser.
[The range plan](../maintainer/plans/plan-gallery-date-ranges.md) records the rationale and checks.

**Phone day headings and the place pill (2026-11-07).** The phone now names
the newest Today group as well as the older groups. Without that heading,
the first older day's line looked as though it named the images above it.
`syncPhoneGalleryDays` in `phone-gallery.js` owns the extra first heading
and removes it when leaving the phone. When a different-day image prepends,
the old first heading becomes an ordinary boundary for its group; a new
first heading must not move it away. This includes a page left open across
midnight and historical images arriving with their own leading heading.
The bin still groups by creation date, so those headings explicitly say
"Created", beside each card's separate binned age. Neither order nor date
search changes. While scrolling, a day heading crossing the fixed place
pill hides the pill immediately instead of drawing two dates over each
other; the pill returns after the heading passes. `smoke-phone-gallery`
checks these transitions, bin wording and the return to a mouse layout.

## Re-render

**`POST /api/rerender` is the third producer of cells**, beside
`/api/generate` and `/api/grid`: the gallery's own filter (search, the
Starred tick and the checkpoint scope, taken server-side because the
browser holds one page) at another size, one cell per record with the
record's prompt, negative prompt, steps, CFG, true CFG, mu, references,
adapter and weight, refine source and strength, seed and variables, oldest
first. It calls
`check_budget()`, refuses more than `max_grid_images` matches by count
rather than truncating, refuses records from another checkpoint (steps/CFG/mu
are the checkpoint's - only `all_models` lets one into the selection),
prunes with `completed_cells` like a resume and 409s when nothing is left.
Same seed at another shape is a *new sample* - the latents are drawn at the
requested size - which the README says out loud; getting the *same picture*
larger is what the refine pass is for. A refined record is the exception
that proves it: it re-renders as a refine pass of its own source at the new
size, which is the same picture again. Until 2026-09-28 the cells
were built without `variables`: a re-rendered comparison lost its version
labels, which live nowhere else, and its sheet fell back to a flat,
alphabetical Prompt axis; a `{var}` grid lost its axes the same way. A
selection mixing records with variables and records without them lays out
like the same mixed filter over the originals - usually Starred over a
`{var}` grid plus some one-off prompts: the variable axis replaces the Prompt
axis, the plain records sit under `none`, and where two land in one cell the
sheet shows the newest (`axesFor` and `renderSheet` in `web/scripts/sheet.js`).
Keeping the Prompt axis for such a mix is a sheet change, not a re-render
one.

**Its refusal offers only a search that works** (2026-10-05). Refusing
another checkpoint's records, it said "add model:Anima to the search", the
id's tail. `model:` is a substring LIKE, so Animagine stayed in the selection
and following the advice gave the same refusal - the trap the profiles avoid
with exact ids. `backend/api/rerender.py` (`foreign_refusal`) offers `model:<the whole running id>`
only where that id, lowercased, is contained in none of the foreign ids the
selection reached and has no whitespace, which would split the term; then
adding it leaves every one of them out. Otherwise it says only "Untick All
models", which is the exact scope (`_model_scope`). The whole id is not safe
everywhere - `Qwen/Qwen-Image` is contained in `Qwen/Qwen-Image-Edit` - which is
why the check runs against the ids actually selected rather than a rule about
ids. The count agrees with its verb ("1 of the selected images was made").

**The head holds still under the pointer** (2026-10-12). Re-render and
Delete unstarred stand after the search, Starred and All models, and the free
space before the search keeps that run to the row's right, so one of them
going moved every control before it. Ticking Starred hides Delete unstarred
(every match is a keeper) and, with nothing starred, leaves Re-render hidden:
at 1400x900 Starred went 137 px right, 211 px with a search on, and a second
click at the same point focused the search box. Moving the toggles after the
buttons would have put Delete unstarred mid-row, and keeping both always in
place, held, costs a row the head does not have at 1400 px (both shown wrap
Delete unstarred onto a second row already). So, as the Swap tags rows keep a
removed row's slot and a browser's tab strip its tab widths, while the
pointer rests on the head's controls one that goes keeps its box, hidden
(`.kept`), and one that comes waits; the pointer leaving puts both right
(`showInHead`, `releaseHead`). All models' count of the filter's matches
elsewhere is that tick's width, and a search that left none moved the search
box and Starred 24 px, so it waits with them (`showOtherModels`). What is
still written there must not break the row either: with both buttons shown
the controls fill it at 1400, and the gallery's count going "(3)" to "(24)",
or Re-render's label with it, wrapped Delete unstarred onto a row of its own
and slid Starred 130 px. Re-render's label is its confirmation, the count
the press renders, so it is never held back stale; it is written at once in
the width its box had, an ellipsis inside, and on a one-row head the search
loses its basis and floor (`.held`), so it narrows from the left for what
grows before it and the row never breaks. The search's width is the same
until then: on one line it grows to the room either way. Where the pointer is comes from the head's
pointerover and leave, never `:hover`. The footer row under the controls is
not counted: Bin there swaps Delete unstarred for the bin's two buttons as a
whole, at once (`syncBinControls`), and a hold there kept Delete unstarred out
after the bin closed, since the gallery's page lands after the switch.

**It takes the picked cards** (2026-10-12). Swap tags, Mass refine and More
seeds took the picks from the day the selection came, and Re-render, the
oldest action on several images, stayed on the filter: with Starred ticked
and one card picked the head offered "Re-render 3 at 1024×1024" beside
three buttons titled "the selected image", and with picks but no filter it
was hidden. Two keepers picked to render at full size were every match of
a search or nothing. `RerenderRequest` now takes `ids`, through
`resolve_selection` as the others do, and the page's target is
`galleryActionTarget`'s (`rerenderTarget`): the picks where there are any,
"Re-render 2 selected at 1024×1024", whatever the filter. A pick binned or
deleted since is left out and answered in `deleted` with the resolver's
words, as Swap tags lists it `deleted` - there is no preview here to list
it in, so the page says it under the head ("Re-rendering the rest: #7 is
in the recycle bin.") and forgets it. Another checkpoint's picks are still
refused, the whole selection as before rather than per image: Re-render is
one confirmed count, and a job that rendered fewer than its label said
would make the label a lie. The refusal's ways out were a filter's - untick
All models, a `model:` term - and neither reaches a pick, so for picks it
names them to unpick.

**A pick keeps the head's rows** (2026-10-12). Shown for picks, Re-render
comes with no filter at all, beside Delete unstarred, and at 1400 px those
two take two rows where either alone takes one: the first pick wrapped the
row and moved the grid 38 px under the pointer that had just picked, so the
next click picked another card. The head's coming-and-going hold
(`showInHead`) is for a pointer on the head; this one is on a card. Holding
Re-render back until the pointer left the grid was tried in thought and
dropped: the way to it crosses the footer, where the wrap would then land
under the pointer, and a hold reaching the head too would keep it out of
sight wherever the user looks for it. So Delete unstarred gives Re-render
its place while cards are picked - the sweep of a whole filter is the
action least wanted beside picks, and Clear brings it back - but only
where that keeps the rows: on a filter whose own Re-render already shows
beside it, the head was one row or two by the labels' widths, and the
picks' longer label wrapped a one-row head as surely (`smoke-select`
caught it), while at 2560 px both fit on the row and nothing need give
way. What fits is the widths', as `.held`'s one-row test is, so it is
measured (`syncHeadForPicks`): Delete unstarred stays, and where the head's
height changed with it, it gives way - within the one task, so nothing is
painted between. Only a change of the picks does this; typing a filter
while cards are picked lays the head out as typing always has. Clear puts
back the head the first pick found - but a filter typed meanwhile keeps
Delete unstarred given way, and the filter's own Re-render beside it took
two rows at 1400: Clear brought it back and moved Select and the grid
38 px under the pointer still on Clear (review of the branch). So emptying
the picks is measured as well, and where Delete unstarred's return would
change the head's height it stays given way until the pointer leaves the
gallery (#library, head and grid both, as `libraryPointer`; the grid's own
`galleryPointer` is #library-scroll's, which the footer is not in) or the
filter changes - when the head is laid out anew in any case. With the
pointer elsewhere, an Escape from the keyboard, it comes back at once.

*Later update:* `gallery.css` was widened to give the header room for both
Re-render and Delete unstarred at desktop widths, so `syncHeadForPicks` now
simply keeps Delete unstarred visible on pick without `unstarredGivesWay` or
`libraryPointer`.

**A tier instead of one size** (`GEN#33`, 2026-10-30). The head's
Re-render renders every pick at the panel's one width and height, so a
mixed-aspect selection could not go to 2 MP each in its own framing. The
Picked menu's **Re-render picked at N MP…** does: N is the panel's tier,
each pick goes to its own aspect's entry at it (`sizes.nearest_preset`,
against the aspect's named ratio - entry to entry, the 16-grid rounding sent
a 1 MP 9:16 to 4:7), and one job per size, as Swap tags splits. A pick
whose size is no preset's aspect is named and left out, never guessed. The
press asks first: the server's preview is the question ("1 at 1440×1440, 1
at 1776×1184 - 2 jobs, one per size"), and OK sends the ids it showed as
`expected`, so a selection changed meanwhile is refused rather than queued
unseen. It is a menu item, not a head control: the head holds still
([review-2026-10-29-backlog.md](../maintainer/reviews/review-2026-10-29-backlog.md#gen33-re-render-at-a-tier)).

## Swap tags

**"Redo with tags swapped"** (2026-10-10): a night's keepers again with
`red hair, long hair` as `silver hair`, each with its own seed, size and
settings. Reuse, edit, Generate was the way, once per image, and a typo in
the twelfth prompt was found in the morning. `POST /api/swap-tags` is the
fourth producer of cells, beside Generate, Run grid and Re-render.

**What it acts on.** The picked cards where there are any (the gallery
selection, `ids`), else the filter as Re-render takes it, and the button's
title says which. Re-render, Swap tags and Mass refine read
their images through one resolver (`submission.resolve_selection`) and build
their cells through one helper (`grid.cell_from_record`), so what "the
selection" means and what a record carries into its new cell cannot drift
between them; Re-render's behaviour, refusals and tests are unchanged by
the extraction. Picked ids that have gone since are reported per image
rather than refused: the user picked forty, one was deleted in another
tab, and the other thirty-nine are still wanted.

**The server rewrites, the page shows.** The page could split commas, but
the rules - what counts as the same tag, a weight wrapper, prose, lettering,
an XML prompt - are `prompt_text`'s, already written and tested on the
server, and the result is what runs: the preview is the server's own
answer per image (`tag_swap.swap`), with the offsets of what it wrote in
for the page to mark, and the queue recomputes it. Every row matches the
original prompt at the same time, so two rows can swap two tags with each
other and a replacement is never matched again. What was written in is
marked; what was taken out cannot be, since it is no longer in the text, so
the server also names it (`removed`, as the prompt wrote it; a tag an
identity or reorder row puts back is still there, so not named) and the page
strikes it through under the text - an empty replacement, or the other
finds of a many-to-one row, showed nothing at all, and checking a batch
before queueing meant recalling each original prompt (review, 2026-10-12).

**A press waits for the check.** Queue is held until the answer is to what
the rows say, and a press made in the 400 ms before the check (type, then
Enter) used to say "Checking the swaps…" and return; the check then landed
and cleared the line, so the press was lost without a word. It now waits
for that check and queues, as More seeds and Mass refine always did. Only
one press waits: two (a double-click, Enter then Ctrl+Enter) each aborted
the other's check, and an aborted fetch rejects at once, so the two went
round in microtasks and the tab froze - in More seeds and Mass refine too,
which now hold a second press the same way (`msWaiting`, `rbWaiting`).

**Strict, no partial.** An image that lacks any find of any row is left out
as `missing`, listed with what it lacks. A "queue the ones that have some"
tick was planned and dropped (the coordinator's decision, after a
critique): a row applied to half an image is a different swap from the one
typed, and the preview already names the images to pick out.

**Whole items, then phrases.** Tags are compared whole (`_norm`: case,
spacing, `_`, `\(`), never by substring - `hair` is not in `red hair`. A
weight wrapper is looked through only where it wraps the whole item, so
`(red hair) and more` is not `red hair`; the replacement goes back inside
it and takes the item's underscores and escapes, since `silver hair` typed
into a list of `long_hair` tags should read like them. In prose
(`_is_prose`) a one-tag row also matches as a phrase, bounded only on an
edge of the find that is a word character (so `hair` does not hit
`hairstyle`, and a find ending in `)` still matches before a comma); never
inside lettering, which is text to render. Han and kana match as plain
substrings: there are no spaces to bound on. A many-to-one row in prose is
`by_hand` - which phrase keeps the replacement and what becomes of the
other's words is an edit, not a rule. Two one-tag rows whose phrases
overlap (`red hair` and `hair` in "a girl with red hair") cannot both be
written; the earlier phrase wins, and the row that lost every match is
`missing`, since queueing it with that row silently unapplied is the
partial swap strictness rules out. A weight typed round a find (`(red
hair:1.2)`) is looked through in prose as it is for items: it cannot be
the way to aim at weighted occurrences only, and the hint says it is
ignored. XML and JSON prompts are not
rewritten at all. None of this is an analyser rule: it cites nothing and
claims nothing about a checkpoint, and the preview is its safeguard.

**Many to one.** The replacement lands where the first matched item sits
in the prompt (not the first find of the row), and the others go with the
separator before each, so a `,\n` layout keeps its shape. A replacement
already present as an untouched item is not written a second time.

**Per image, never the whole job.** One image whose prompt the swap empties
or pushes past 4000 characters, whose refine source or adapter has gone, or
that another checkpoint made (through All models) is a status of its own;
the rest are queued. Two images that become the same cell at the same size
(`applied()`'s keys) are queued once, "same as #N". A cell the gallery
already holds is "already rendered", which makes the same swap asked twice
a no-op and a cancelled one resumable by asking again - there is no Resume
for it, since the dialog is the definition.

**Pinned to the ids, not the derived set.** The queueing request sends the
ids the preview resolved as `expected`; a selection that changed (a delete,
a filter that now matches more) is a 409 and the dialog checks again. A
cell the gallery holds at the press - the preview's "already rendered" ones
and any rendered since - is left out silently and counted (`pruned`): the
outcome the user agreed to, minus work already done. A refusal stays said
in the dialog's error line until the next edit or press: the check it asks
again for usually frees Queue at once, and clearing the reason then (as a
hold-reason is cleared once the hold ends) left a press that did nothing
visible but change the count (review, 2026-10-10).

**Every listed image carries its text.** The preview sends the swapped
text for an image that changes and the original for one that does not -
"missing: long hair" is read against the prompt that lacks it. The cap on
listed rows (200) is what keeps the answer small, not leaving texts out.

**One job per size.** Every job had one size until now - the snapshot, the
log line, the ETA and `run_id`'s definition read the first request's. A
mixed-size job would have needed each of them taught; one job per distinct
size keeps them all true, at the cost of more than one row in the queue.
The route answers the first job at the top level, as every submission
does, and the rest in `more`, which `startJob` registers as the page's own
and queues behind it. The snapshot's `swap` (the rows, as the server reads
them) names each job, "swap · red hair, long hair → silver hair". Each
job's finish line counts only that job's images, so it says which part of
the press it was ("Job 2 of 2 of this swap, at 1024×1024."): "Finished 1
image" after a press that queued six read as five lost.

**Where the button sits.** The head's control row is full at 1400 px, and a
button that came and went beside Select would move it. Swap tags… sits in
the footer row between Select and Bundles…, styled as they are, and is
always there: held, with the reason as its title and said on a press, when
nothing is picked and no filter narrows the gallery. The dialog's results
list has a fixed height and scrolls inside it, the count keeps two lines
and the error line one (`showError` hides an empty slot; `#swap-error`
keeps its line as `#gallery-error` does), so a check that lists more never
moves Queue under the pointer. The rows box has a fixed height (three
rows) and scrolls too: a row added used to land where + Add row was and
push it, the options and Queue down a row's height. A removed row keeps
its slot, hidden, until the pointer leaves the rows box - as a browser's
tab strip keeps its tab widths while the pointer is on it - so a double
click on a × removes one row, not that row and the next one that slid
under the pointer; the box's fixed height means the slots going moves
nothing outside it. The request's own limits (16 rows, 1000 characters a
box) are held on the page - + Add row aria-disabled with the reason,
`maxLength` on the boxes - rather than met as pydantic's text.

**Adding a tag** (2026-10-30, `GEN#34`). "These keepers again with
`night` added" was Reuse, edit and Generate per image: an empty Find was
refused. A row with an empty Find is now an Add row (`TagSwap.add`, start
or end), placed after the other rows have run as comma items in the
prompt's own style - the separator between its first or last two items, so
a `,\n` layout keeps its line breaks, and the underscores and escapes of
the item it is placed beside (never its weight). Only the start or the end,
as the user chooses: a place "after hair colour" would be an order, and no
checkpoint's documented order is invented for it; Check's Use reordered
stays the way to reorder. A tag already there is not written twice
("already had X"), a prose text is `by_hand` (where a tag goes in a
sentence is an edit), an XML or JSON one `structured`, and an empty
negative takes the tags whole. A tag both added and found is refused, so
every row still reads the original at once. In the dialog the Add row's
at end / at start toggle takes the arrow's slot, one fixed width
(`--narrow-w`), so neither box nor the row's height moves as Find empties
or fills, and Queue keeps its place
([review-2026-10-29-backlog.md](../maintainer/reviews/review-2026-10-29-backlog.md#gen34-swap-tags-add-rows)).

## Mass refine

**A pass of every keeper** (2026-10-10): the night's starred images at
1.5x, each refined from its own pixels, was a card's ⤢, Refine, Enter,
twenty times over. `POST /api/refine/batch` is the fifth producer of
cells: one cell per image, `refine = record.id`, one strength and one
scale for all of them, every other setting the image's own.

**Records to cells, not a loop.** Each record becomes one cell through
`grid.cell_from_record`, the helper Re-render and Swap tags build theirs
with, now taking any other request field by name (`**changes`, validated
with the rest, an unknown name a TypeError rather than a silent drop) and
a `label`, so what carries over cannot drift from theirs. A pass of the
record itself, not a re-run of the record's own pass: Re-render runs a
refined record again as a pass of the same source, which is reproduction;
here a refined record in the selection would be refined again, which is
seldom wanted, so **Skip refine passes** is on by default and an image
that is a pass is listed and left out until it is unticked. One record is
one cell in the resolver's order, oldest first; nothing loops over axes,
so `grid.expand()` stays the one cell loop. References never carry: a
pass's image is its source, and `_refuse_unusable_inputs` would otherwise
refuse an image with references on a checkpoint that takes none.

**Per image, never the whole job** (the coordinator's decision, after a
critique). Re-render refuses a selection over one bad record; a batch of
forty passes left nothing for one image whose pass at 2x is past the
pixel guard, whose few steps the strength leaves no step of, whose file or
adapter has gone, or that is already refined. Each is a status of its
own, decided before any request is built - the scaled size is checked
against `refine_max_side`/`refine_max_pixels` first, since pydantic's
"less than or equal to 4096" names no image - and the rest are queued.
Only a checkpoint with no refine pass refuses the whole of it, as it
refuses a single pass, in the same words.

**Another checkpoint's images only when asked.** Re-render refuses them:
their steps, CFG and mu are another schedule's. A pass starts from pixels,
so the single Refine dialog takes them, substituting this checkpoint's
profile, and Mass refine can too - but a starred Krea 2 image refined on
FLUX.1 under All models is easy to queue without noticing, so they are
listed `foreign` and left out unless **Include other checkpoints** is
ticked, a tick offered only where the answer counts any. Ticked, each
keeps its prompt pair and seed and takes the running profile's steps, CFG
and mu, no true CFG and no LoRA (the adapter was the other checkpoint's),
and its row says so. A same checkpoint's LoRA that has gone is
`lora_missing`, never silently dropped.

**The scale is capped by the largest image.** The single dialog opens
below the remembered scale where the source's pass would pass the guard or
the measured tight line (`openingRefineSize`). A batch has many sources,
and the largest decides: one 1.5 MP image in the selection at 2x spills
the card for every image after it. The server answers `largest` (the page
may not hold every selected record), the dialog opens only once the first
answer is in, at the capped scale, asked again there, and the passed-over
factor's button says why. A smaller factor never refuses anything; a
larger one pressed is the user's, and images it takes past the guard are
`too_big`, listed.

**One strength, refused as a list on the page.** A sweep of strengths is
a contact sheet of one image (the single dialog's Compare 3); over forty
images it is forty sheets. "0.1,0.2" is refused in the dialog without
asking the server ("One strength for a batch. A sweep is one image's
Refine."). The strength and the scale are remembered in the single
dialog's `REFINE_KEY` - what was last run on this checkpoint is the same
number whichever dialog ran it - and a capped opening scale run as it
opened is not remembered as the user's choice, as `rememberRefine` has it.

**Versions count up, one cell each** (2026-10-30, `GEN#36`). Several
tries of one strength over many images were a Mass refine per seed,
typed by hand. `versions` (1, 2 or 4, the single dialog's choices) gives
each image's seed and the seeds counting up from it through `wrap_seed`,
the seeds the single dialog's Versions give. Each version is a cell of
one image, not one cell with `num_images > 1`: `prune_done` keeps a
batch cell until every image of it is in the gallery and then renders it
whole, so a half-made pair would be drawn again in full. One cell per
version makes "with one version already there, only the other queues"
fall out of the existing per-cell answer, and an image is `rendered` only
where every version is. The audit's draft said to step over taken seeds
as More seeds does; that would turn the same press twice into new seeds
instead of the "already rendered" no-op Mass refine promises, so it was
not used. The first version is the cell a press without versions makes,
so `versions=1` keeps every key, run id and status. The price is passes:
more than `max_grid_images` (the images that would queue × versions) is
refused by count, as More seeds refuses a press. Versions is not
remembered: a doubled batch opened by surprise costs a night's time.

**The start sigma is a range.** On a shifted flow schedule one strength
starts a larger pass at more noise (FLUX.1: 0.1 is 47% at 1.5x of 1 MP and
75% at 2x), and a selection of several sizes has several. The preview
reads `start_sigma` once per distinct pass as `applied()` runs it - size,
steps, mu, strength - and says the lowest and highest; any reading None
(before a load, SDXL) or more than eight distinct passes (each reading
builds a scheduler copy) says nothing. Advisory, never a refusal.

**Time, honestly unknown.** The price is summed per size from that size's
refine history (`refine_cost_ms`), and one size without history leaves the
whole estimate out, said as "no estimate: N sizes have no refine history"
rather than a total that silently prices part of the batch.

**One job per size, pinned to the ids** - as Swap tags, for the same
reasons: every reader of a job (snapshot, log, ETA, `run_id`) assumes one
size, and a selection that changed between the check and the press is a
409 rather than a batch queued unseen. The snapshot's `refine_batch` (the
scale) and `strength` name each job, "refine ×1.5 at strength 0.3"; its
`refine` is None, since "refine of #12" named forty passes by the first.
Each cell's label is its source's `#id`, which the progress line and a
failed cell's report show: a source deleted mid-run fails only its own
cell, named.

**Where the button sits.** Beside Swap tags… in the footer row, always
there, and held with the reason where nothing is picked, no filter
narrows the gallery or the checkpoint has no pass - the hedge until a load
answers, `REFINE_NONE` once it has, refreshed with every status. Its
dialog is Swap tags' shape: fixed-height results, a two-line count and a
one-line error, so a check never moves Refine; "Sending…" holds Escape and
Cancel while the POST is out, as the single dialog does.

**A filter that grows under the dialog** (2026-10-10, review). Pinning
`expected` to the answer's ids has a cost on a filter scope: a job that
keeps landing images the filter matches made every press a 409 ("the
selection changed"), since each refusal's fresh check was stale again by
the next press, and the scope line still said the count it opened with.
The modal dialog cannot change the filter, so the gallery's own `total` is
the filter's count; when it changes under an open dialog (the job-landing
`prependFinished`, a reload) the answer is dropped - Refine reads
"Checking the images…" and a press waits - and asked again, and the scope
line takes the latest answer's `total`. A press can still race an image
that lands between the poll and the click, refused once with the reason,
never repeatedly. Swap tags pins the same way and takes the same fix.
Pinning a filter's ids at open instead was rejected: the dialog says "the
images matching …", and an image that matches when Refine is pressed
belongs to it.

**Small holds that went quiet.** Steps is a text box: a number box reports
text it cannot parse ("1e", "-") as an empty value, which here means
"each image's own", so the pass ran with settings the box did not show;
the `^\d+$` test now sees what was typed. `syncSubmitButtons` re-syncs
this dialog's Refine as it does the single dialog's, so a server that
stops answering holds it at once rather than at the press. The 409 that
says every image already has the pass is kept for the case where that is
every image's status; mixed with images left out for a fixable reason
(too big, a LoRA gone) the refusal is the 422 that counts them all, as the
dialog's hold words it.

**Open: versions** (2026-10-29). The single dialog's Versions has no batch
counterpart. `GEN#36` owns `versions` as one cell per version at `seed + i`,
so pruning stays per image and `versions=1` keeps every key
([review-2026-10-29-backlog.md](../maintainer/reviews/review-2026-10-29-backlog.md#gen36-mass-refine-versions)).

## More seeds

**"Do four more of these"** (2026-10-10): a Batch 4 that turned out well
wanted four more like it, which meant Reuse, add 4 to the seed by hand,
Generate - and the seed added wrong rendered an image the gallery already
had, or skipped four. `POST /api/more-seeds` is the sixth producer of
cells: N more images of each selected batch, its seeds following on, every
other setting the batch's own.

**A batch, not an image.** The unit is one run's
images that agree on everything but the seed. Picking one image of a
Batch 4 takes all four, and picking two of them asks for one set more, not
two - the user picks "a grouping", and the grouping is the batch whichever
of its images was clicked. A selection over several batches (a grid's
cells, a few separate Generates) gets N more of each. The key is the
lineage (run, else job for a row from before run ids, else the image
alone), the checkpoint, the quantizer, the size and the resume key's
elements, read off the record as `completed_cells` reads a row, so no
request has to be built to group a thousand records.

**N counts images per batch** (the user's choice, 2026-10-10, over N more
Repeats of the original): "4 more" is four images whatever the batch was
made at. The alternative made "1 more" of a Batch 4 x Repeat 2 eight
images, which is not what the number says.

**Seeds after the batch's highest, never one already made.** Adjacent seeds
are no more alike than random ones; following on is what keeps the batch
readable as one range ("seeds 100–107") and what the user asked for. The
start is the highest seed the gallery holds of the whole batch - picked or
not, earlier extensions included, since they join its run - and every seed
the gallery holds at the batch's settings and size, under any run, is
stepped over: another run that used seed 104 by hand would otherwise be
rendered twice. So are the keys the live jobs will write
(`jobs.planned_keys()`): a second press while the first is still queued
used to compute the same seeds and render the same four images again. The
seeds one batch takes are added to what the next batch of the same settings
steps over, for two runs of one prompt picked together. A deleted image's
seed is not known and can come back if it was the batch's highest; one in
the middle never can.

**The batch's own Batch, recorded.** One generator per image makes the
Batch irrelevant to the pixels but not to the card: the user's Batch 4 at
1 MP is a choice about memory and speed that "keep batch settings from the
original run" asked to keep. Rows never recorded it - a Batch 2 x Repeat 2
and a Batch 4 are the same four rows - so `batch` is now a column and a
chunk key, the image count of the call that made the image. Rows from
before it run at the panel's Batch (the user's choice over Batch 1 or a
guess from equal durations), said per batch; either is held to
`max_batch_pixels` at the batch's size, said too. The batch's Batch is the
largest recorded on its images, not the newest's: each image records its
own call, and 3 more at Batch 2 is a call of two and a call of one, so the
next press read Batch 1 off the image of the second call (smoke, before
release). A run has one Batch - `run_id` hashes it - so the largest is it.

**Joining the run** (the user's choice, over a run of its own). Each job is
stamped with the run its batches extend, as a resumed grid's is, so the
new images and the old are one set to the Runs picker, `run:` and Show
sheet. (The card's batch hover, which grouped by run for it, has since been
removed; the dialog's rows are where a batch shows now.) A run_id is a definition's hash, and
an extension is not in the definition; nothing reads it as one - resume
keys on settings and the Runs line counts what carries the id. One job per
run and size, not per press: a job has one run id (and one size), and
per-cell run ids would have needed `_save`, the snapshot and the finish
line's Show sheet taught that a job spans runs. A press over ten separate
single images is ten jobs, each named and each a part of the press's
finish line ("Job 2 of 10 of these more seeds").

**Another quantizer is said, not refused.** A batch made under fp8 extended
under int8 is new seeds either way - new pictures - but its images were
all made one way, so the row notes it. Another checkpoint's batch is
refused, as Re-render refuses it: its steps, CFG and mu are another
schedule's.

**The button and the dialog** are Mass refine's shape: More seeds… after
Refine… in the footer row, always there and held with the reason; the
dialog opens on the first answer, its list and lines of fixed height, the
count a text box refused in words on the page, Queue held until the
answer is to what the box says, the ids pinned by `expected`. The count
opens at the number last queued, else 4. Not "More…": in a row of
buttons that reads as an overflow menu.

**A count too large opens the dialog anyway** (review, 2026-10-12). A
failed first check is said in the gallery's line and opens nothing - a
dialog with nothing to queue is no help - but the refusal by count (batches
× count past `max_grid_images`) is the one whose remedy is in the dialog:
"ask for fewer" with the count box out of reach left a remembered 64, or
the default 4 over 257 batches, able only to pick fewer batches or clear
site storage. It opens on that refusal as an edit's check would have said
it, the box marked, and the next count that fits lists the batches.

## More seeds where the run ends

**"Continue a run that completes"** (2026-10-18) meant two things the
server already ran: more of a batch, or more seeds of a finished grid
(M1, M2 in `docs/maintainer/plans/plan-continue-run.md`), and finishing a grid a budget
stopped. Both were reachable only from the footer, through a search or
picks, and the footer's Starred and its filter's 1,024-image cap stood
between a night's grid and its next seeds. Of three designs - put the two
continuations where a run ends, one server-classified **Continue** verb,
or the run as a home with Finish, Widen and Load into panel - both judges
took the first now and stored cells later (the plan's phase 2, `GEN#11`),
never the single verb: one label hid "finish 27 cells" and "make 120 new
images", and its holds were known only after a press. Matt took every
recommended answer to the plan's questions the same day.

**Phase 1's Resume details** - the budget stop's Resume and the run bar's
Resume this run - are recorded in
[`plan-continue-run.md`](../maintainer/plans/plan-continue-run.md#phase-1-as-built-superseded-by-phase-2);
phase 2, below, replaced them with Finish run. The More seeds design that
follows is phase 1's and current; the queued-rerun gap at its end was
closed by `GEN#12` below.

**The scope is in the label.** More seeds of this batch… (the menu; the
lightbox's and the result column's More seeds… beside Reuse and Use
seed), More seeds… on a job's finish line for the batches it made, and
More seeds of this run… (a done grid's finish line, the last-run banner,
the sheet's run bar). Nothing is called a bare Continue; Resume keeps its
name until phase 2 makes Finish run independent of the panel (Q7).

**A run scope, not more ids.** `MoreSeedsRequest.run` is a third mode of
`resolve_selection` beside picks and the filter - every rerun's images
still come through that one function - reading the run's rows from
`lineage_images`: every live image of it, Starred ignored (Q9), every
checkpoint's (another's batches come back `foreign`, per batch), and no
image cap, since only batches × count bounds what one press queues. The
picked-ids path is capped at 1,024 ids too, so picking could never reach
a run past that; only `run` is uncapped. Binned images are no batches but
still hold their seeds.

**"4 more" is per cell** (Q2): a grid's More seeds is N more images of
every cell, as the footer's always was, not N more seed values crossed
with the grid - a listed seed axis continues from its highest + 1, not
from a list. Because that may not read as "more seed rows", the server
writes the dialog's first words for a run: "2 more of each of 6 cells = 12
images · seeds 8–9 · Starred ignored" (`run_headline`). The seed span is
the numeric minimum through maximum of every new seed in the queued cells,
including a batch that wraps through zero; different top seeds show the
wider span. [GEN30's review](../maintainer/reviews/review-2026-10-28-more-seeds-headline.md) records
the endpoint-only defect and its source/API qualification.

**The count opens at the batch's own Batch** from a run surface (Q3): the
server answers `count_default`, the Batch every batch that recorded one
agrees on, and the page asks again at it where its first check was at
another number - one more preview, so that Queue always matches an answer
to what the box says. The dialog is kept even for the trivial case (Q4):
opened with Enter ready, two presses. The footer alone keeps the
remembered count. `count_default` is answered for every scope, not only a
run, since the finish line's open is an `{ids}` one.

**Holds are one function, mirrored.** Every new More seeds… is held with
the reason as its title, never hidden, by `moreSeedsToolHold` - the bin,
another checkpoint, offline, the dialog already open, every image of a job
gone - and the menu's item by the same function on a scratch button, so
the lightbox's button keeps Reuse at one width as it steps and a new place
adds no hold of its own. The banner's is the exception for another
checkpoint: the job snapshot it reads (`/api/jobs`) carries no model id,
so its dialog's `foreign` batches say it instead. What only the server knows (a source or LoRA
gone, one batch of several from another checkpoint) stays per batch in the
dialog. A refusal while opening is said where the press was: over the
modal lightbox, the gallery's line is covered, so the lightbox's own line
says it; the dialog opens over the lightbox, which stays, and Escape
closes the dialog first. No lightbox key (Q10).

**The double render** (phase 1a, `GEN#9`). Grid Resume subtracted what the
gallery held (`not_yet_rendered`) but never what a live job planned, so a
Resume pressed while the run's cells were still queued - the grid tick,
the banner's Resume, and now the budget Resume - rendered them twice. More
seeds already stepped past `jobs.planned_keys()`. The fix is a separate
`not_yet_planned`, chained after `not_yet_rendered` on Resume only, not
folded into it: its other callers - the grid preview's "already in the
gallery" note, Re-render's "every selected image is already rendered" -
speak of the gallery, and would have turned into claims about queued
cells. The preview counts those cells apart, "N queued", since `skipped`
is shown as "already done". Re-render, Swap tags and Mass refine share the
latent double render; the follow-up below owns that remaining work.

**Phase 2 built, 2026-10-18 (GEN#11).** Every admitted job first retains
its resolved pre-outpaint-stamp cells and original budget in run_jobs.
Terminal outcomes record completed/failed indices, but gallery keys decide
what still exists. Finish unions definitions in their stored order, subtracts
completed/binned and planned keys, and queues only missing cells under the
original run id and budget. Deleted successful cells are counted as redraws.
A partially saved Batch reruns in full, preserving its call semantics.
Unreadable recovery candidates cannot break the healthy Runs picker.

One page controller uses server availability and a preview pin on finish
lines, the banner and the sheet. Reload and a real owned-fake restart work
with an unrelated composer, including Repeat, comparisons and zero-image
runs. Late responses belong to their run/model/server context; changed
previews refuse before admission. Finish, panel Resume, gallery reruns and
More seeds share admission across persistence/mask/outpaint awaits. The
panel's hand-built Resume remains; legacy/imported runs without retained
cells say why Finish is unavailable. Bundles exclude the private recovery
definitions, and clear removes them. More seeds continues to extend runs;
Widen and Load into panel remain deferred. Tests and bounded browser evidence
are recorded in docs/maintainer/plans/plan-continue-run.md.

### Reruns already in the queue

**Built, 2026-10-18 (`GEN#12`).** Re-render, Swap tags and Mass refine
subtract completed gallery cells and matching live-job cells. A repeated
submission queues only cells neither the gallery nor a live job holds.
This is independent of persisted runs and the proposed workstation layout.

They use `submission.not_yet_planned` after the gallery subtraction in
`backend/api/generate.py`, `backend/api/rerender.py` and `backend/api/runs.py`, and through
`submission.prune_held` in `backend/api/swap.py` and `backend/api/refine_batch.py`. Snapshot
`jobs.planned_keys()` on the event loop **before** the awaited gallery
reads, as grid Resume does: taking it afterwards misses a cell that moved
from the queue into the gallery during the scan. Keep each cell's applied
settings, size, checkpoint and quantizer scope. Do not put this behaviour
inside `not_yet_rendered`, whose other callers describe the gallery alone.

The shared `JobManager.rerun_admission` lock covers each affected submit's
planning through admission, including awaited mask holds and outpaint
stamping. It is opt-in; ordinary Generate and deliberate repeats keep their
semantics. Previews remain advisory and submissions recompute the plan.
`planned` is a separate per-image status and accepted count; `pruned`
continues to count completed gallery cells alone. The dialogs say "already
queued", including their held-action reasons, and Re-render reports skipped
counts separately.

Verified on CPU and disposable fake galleries:

- Repeated requests while matching work is queued or running submit none
  of those cells twice; a partial overlap queues only the remainder.
- Concurrent overlapping submissions must not admit the same missing cells
  twice, including cells awaiting mask/outpaint writes before admission.
  Cover admission coordination across those awaits, independently of the
  completion-during-scan race. Keep this opt-in to the affected rerun paths;
  ordinary Generate and deliberate repeats retain their semantics.
- Previews, per-image results and all-skipped refusals distinguish queued
  work from images already rendered. No queued cell is reported as held
  in the gallery. Preview and submit agree on the same selection.
- Matching still uses `backend.applied()` and the existing cell keys,
  including size, masks and outpaint specs. Unrelated reruns remain eligible.
- HTTP tests cover each route and completion during the gallery scan, using
  the existing grid Resume race test as precedent. Extend `smoke-select`,
  `smoke-swap` and `smoke-refine-batch` for the relevant queued wording and
  held-action reasons. No weights or GPU are needed.

The focused rerun/grid/swap/refine HTTP suite passed 119 tests. The extended
`smoke-select`, `smoke-swap` and `smoke-refine-batch` exercise live queued
work behind a paused job and distinguish its wording from rendered work.

## Delete unstarred

**The gallery's one bulk delete is the inverse of the card's.** A night
makes hundreds of images and a few of them are worth keeping, and deleting
the rest one card at a time - each with its own confirm - is a chore that
was being skipped, leaving galleries of hundreds. The star already existed
as the gesture made while looking (`F` in the lightbox), it is
non-destructive, and it scales with what is kept rather than what was made;
so the page offers `GET`/`DELETE /api/gallery/unstarred?search=` - the
search box read through `strict_scope`, plus `favorite = 0` less what a
starred image was made from, plus the gallery's checkpoint scope unless
`all_models=true` - which is
`clear --where ... --keep-favorites` over HTTP, and shares `delete_matching`
with it. Rows and their files only: no orphan sweep and no vacuum, for the
reason the CLI's `--where` path has none. Since 2026-10-11 it moves the
rows to the recycle bin instead, files untouched, and counts live rows
only; see "Recycle bin: why the per-image confirm went".

**The hazard is inverted with the gesture, and the gate is built for the
inverted one.** A per-card delete goes wrong by taking the wrong image; a
sweep goes wrong by taking the wrong *scope* - a run not yet triaged, or the
whole gallery when one run was meant. So the confirmation is not a yes/no:
`GET` returns the counts and the CLI preview's sample of prompts and jobs,
the dialog shows them, and asks for the number of images to be typed back.
Typing "405" when "12" was meant is the moment the wrong scope is noticed.
The `DELETE` then carries that number as `expected`, and
`gallery_delete.delete_matching` compares it against a `COUNT(*)` in the
write transaction before changing rows. The queue can land more unstarred
images while the dialog is open, so a changed count gets a 409 with both
numbers. A star swap can also leave the count unchanged while replacing
which image would go (`GAL#36`). The preview now returns a SHA-256 of the
ordered IDs in its delete scope, and the browser sends it back as `pin`.
The preview computes the count and pin from the same SQLite snapshot, and
the write transaction checks the pin before moving any rows. `expected`
remains required, and the route still accepts count-only calls from older
clients. `clear --where` checks the preview count and pin for the exact
scope chosen by `--keep-favorites`, through the same write path. Its count
check first landed after a run still being written lost its newest images
while the prompt waited (review 2026-10-12, R34).

**The scope is strict, judged at the click.** The button shows whenever
the filter matches something and the Starred tick is off (with it on,
every match is a keeper). Whether the box is a scope is the
server's call: a refusal is a 422 that says what to do,
rather than the page guessing at the grammar with a second copy of the
key list. Free words were refused too until `GAL#31` (Matt, 2026-11-13):
the button showed under `fox`, the grid listed the foxes and the press was
refused. Since `GAL#25` each word is the grid's own prefix match, so
`search.unstarred_scope` takes positive words through that same MATCH
(`fts_prefix_match`, shared with `list_images`): the count typed back is
of what the grid listed, and the dialog's sample prompts show what the
prefix took. A word with an odd double quote, which the grid matches
through its literal fallback instead, and `-word` stay refused, and
`clear --where` stays `strict_scope`. An empty box is the whole gallery, which is why
`matching_preview` and `delete_matching(keep_favorites=True)` now accept
an empty scope and `clear.py` refuses a blank `--where` itself - the
"whole gallery is `clear` without --where" message is the CLI's manners,
not a storage invariant; the invariant that stayed is that a delete with
*no* predicate at all still raises.

**The grid is brought up to what the sweep reaches** (2026-10-05). A tab that
had not shown another tab's newest images counted and deleted them: the sweep
is the server's whole scope, while the page holds what it last loaded, and the
images it missed were the newest and unstarred - the ones the other tab was
likeliest to star next - so the number typed back was not the grid's. Outside
the sheet the press first awaits `prependFinished(0, { now: true })`, the
finished-job path under the same filters; `now` skips its wait for the pointer
to leave the gallery's column, since the press was on the head's own button or
a key and the modal question follows within one round trip, so no card moves
under a pointer about to press it. A page that does not join up is loaded again
from the top, as before. The preview is then asked with `newer_than`, the
grid's head before the update, and answers `newer`: how many of the images the
delete takes have a higher id, by the delete's own `_UNKEPT` predicate in the
same scope. The dialog says "2 of them were made since this page last loaded;
they are at the top of the grid now" - at the top, because a page scrolled down
keeps its view - or "the newest are at the top of the grid now" where the
reloaded page is all newer and more pages follow (`freshLine`). The page used
to count them itself, leaving out only the six oldest kept sources the preview
names, so a new image that a starred pass was made from was counted as one the
sweep takes; the page never counts these now, since it cannot see which ones a
starred image keeps. A scope with nothing left at all - another tab deleted
it - says "Nothing to delete: no image is left <scope>.", not that every image
is starred, and wherever a reload hides the focused button (that case, a sweep
that took every image, a refusal, a failed preview) the search box takes focus
(`keepUnstarredFocus`) rather than `<body>`. The sheet is left alone, since it
lays one run out whole. The server refuses a sweep if the selection changes
while the dialog is open.

**A star keeps what its image was made from.** Refine a source, star the
pass, sweep the rest: the sweep used to delete the source's PNG, the kept
pass then read "refine of #63 @ 0.1" for good and could never be made again,
and nothing before the click said so. The source is part of the pass's
reproduction set, and a klein render's references are part of its, so
`keep_favorites` keeps them with the stars: one predicate in `gallery_delete`
(`_UNKEPT`: `favorite = 0` and not the `refine` or a `json_each(reference)`
value of any starred row, one level deep, neither arm able to yield the NULL
that would turn `NOT IN` into NULL), shared by `delete_matching`,
`clear_history` and the counts. The count gate moved with it, or every
sweep would have answered 409: `matching_preview` returns `sources_kept`
(and the first few as `sources`), the route's `unstarred` is `records -
favorites - sources_kept`, and the CLI's two "Would delete" lines and
`summarise()` take the same field. Sources stay ids, and the dialog names
them: "keeping 4 starred and #63, which a starred image was made from".
A per-image delete of a source is still the user's to make, but its confirm
first asks `refine:<id>` across every checkpoint and says which pass could
not be made again; a record whose source has gone carries `refine_missing`
(looked up by `list_images` and `GET /api/images/{id}`, not stored), and the
lightbox's facts read "Refined from #63 (deleted) @ 0.1", its comparison
dead, saying "source #63 deleted".

**The dialog describes the scope, not three prompts.** The sample prompts
are the first three alphabetically, and say nothing of how many runs are
about to go or from when, so `matching_preview` also counts the runs the
delete reaches into and the first and last creation times among what it
takes ("From 23 runs, made Oct 4, 04:32 PM to Oct 4, 04:40 PM"). With All
models ticked the scope names every checkpoint it reaches from the server's
own `models` (six at most, "6 or more" at the cap), as the narrow scope
names the one. While a job is queued or running on the server - this page's
or another tab's: the preview's `job_active`, `jobs.busy()` - the dialog says
a landed image refuses the sweep. When one does, the 409 gives both numbers
and, where `jobs.busy()`, adds that a job is still running and may add more:
press again or let it finish. The page then reloads the gallery and the Runs
picker, so the count beside the message is the server's new one. Both used to
follow this page's own `busy`, and so said nothing exactly when the job was
another tab's.

**Everything it says, it says by the gallery.** The outcomes - "Deleted 12
images, keeping 3 starred.", the wrong number, the free-text refusal, the
409 - go to `#gallery-error` under the gallery's head (`showError`'s `slot`),
as do a failed gallery page, Re-render's submit errors and a card's
refusals. At QHD they used to land in the panel's line, 2,400 px from the
button; a sighted user saw a click do nothing. One slot per message, since
both are role=alert; the lightbox mirror is the same. `resetGallery` clears
the slot, so the sweep writes its outcome after the reset it starts.

**The page forgets by id.** The `DELETE` returns the ids it removed and
`forgetImages` - shared by the card's delete, the lightbox's, the sweep and
a viewer tile whose image would not load - drops them from every list and
element on the page in one pass, the panel's references included, then the
sweep's `resetGallery` reloads the (now mostly empty) page from the top for
the server's count and `loadRuns` the picker's. A single delete keeps its
place: the card becomes a tombstone ("Deleted · #N", dashed, no
pointer events, no `data-id`; by id, as the page names images, since the
cells of a sweep share a seed) and a viewer tile one of the tile's frozen
size - removed, the next card slid under the pointer that had pressed ⌦,
its own ⌦ lit, and an emptied viewer shrank the page by 537 px - and focus
on what went moves to the next image in the strip, else the one before.
A viewer whose last image went, with no job to fill it, says what it is for
again ("#9 was deleted. Generated images appear here.") in place of its
tombstones - a frozen box with the placeholder beside it read as two
leftovers - held at the strip's height so the gallery still does not move,
until the next run's first image clears it; the results viewer counts its
live tiles, not its slots, for the 48-tile cap and the "and N earlier" note.
The per-image confirm names
the image by id with the lightbox's settings line (`settingsLine`), since
a sweep's cells share a prompt and a seed. Asking `refine:<id>` for the
passes made the confirm wait on a round trip, and a double-click asked
twice and sent two deletes, both answered 200 since `delete_image` looked
the row up outside the write lock; a delete under way now ignores a second
press of the same image (`deleting`), and `delete_image` looks up and
deletes under the one lock, so a second delete is "unknown image". In the lightbox a delete says
which image went in its line until the next key or press - one listener
pair per note, both taken off by whichever comes first and by the next
note (an AbortController: `{ once: true }` took off only the one that
fired, and a run of deletes left the other behind each time) - and a delete
of the lightbox's only image closes it with focus where the walk came from
(`closeLightboxAfterDelete`: the viewer's held line or tombstone, the
grid's current card, else the search box), where its focused Delete went
with the dialog and left focus on `<body>`. A delete of
the last image loaded, with more on the server, pages the next one in
(`pageInBehind`, "Loading next…" meanwhile) rather than stepping back onto
an image already judged. A delete answered "unknown image" - another tab
took it, or a reattached job had replayed it - forgets it with a note. The
server does its part: the delete routes call `jobs.forget_images`, and a
job's snapshot replays only its live records, with `deleted_count` beside
an unchanged `image_count` (what the night produced), so a reload during
a run no longer brings a deleted image back as a broken tile. Both questions are
the page's own dialog (`#confirm-dialog`, `openAsk`), beside what was pressed
(`placeAsk`) and inside the window's client box -
`documentElement.clientWidth`/`clientHeight`, since `innerWidth` counts the
scrollbar, and a dialog placed for a card in a row's last column, or for the
lightbox's Delete, ran 7 px under it: the browser's confirm and prompt were a light box at the top
of the window, far from the card whose ⌦ asked, and held the whole page -
a headless run waited on one for good. Cancel has focus, or the count's
box, where Enter answers; Escape and a press outside are Cancel, and the
document's own keys are off while it is up, since its Escape also closed
the lightbox under it. The smokes stand in for it through `askConfirm` and
`askCount` (put back as `confirmDialog` and `countDialog`) to drive Delete
unstarred: a wrong number first, then the right one, then the free-text
refusal, checking that nothing went until the right number was typed - and
drive the dialog itself, Escape and Delete, over the lightbox and with a
typed count; `smoke-delete.json` takes the rest to the end,
a starred pass's source and a landed image's 409 included.

**The per-image confirm has gone; the bin is the undo** (2026-10-11). See
"Recycle bin: why the per-image confirm went". What is said above about the
confirm's settings line, its passes and references now holds for the bin
view's Delete permanently, and Delete unstarred moves what it takes to the
recycle bin, keeping its typed count.

## Recycle bin: why the per-image confirm went

**Picked permanent deletion (2026-10-18, `GAL#1`).** The bin's own picks
can be deleted through **Delete picked permanently**, behind the existing
in-page confirmation. The exact confirmed identities are sent twice as
`ids`/`expected_ids` to `/api/images/purge`; the server reserves the gallery
and begins its write transaction before checking every requested row.
Missing, restored-live or changed picks refuse the whole operation, with
per-id details; no first chunk is deleted before a later chunk is checked.
Files and masks use the permanent-delete bookkeeping, and `forgetImages`
drops only the bin's picks while preserving gallery picks set aside outside
it. This is separate from age-based Empty bin.

**Age-scoped Empty bin (2026-10-19, `GAL#5`).** A select before Empty
recycle bin - All, Older than 7 days, Older than 30 days - limits it to
what has sat in the bin that long; this is the use `binned_at` was kept as
a time for. The cutoff is a moment, not a day count: the summary
(`?older_than_days=N`) fixes it once, server side, and answers it as
`before`, with the count, size, sources in use and pin of exactly the rows
binned earlier and `bin_records` for the whole bin, so the question can say
how many binned since stay. The delete sends that `before` back and the
server never recomputes it. A day count recomputed at delete time would
let an image cross the boundary while the dialog was open and be deleted
on a question that never counted it; the pin would catch it, but only as a
puzzling 409. The comparison is done in Python on parsed stamps, not by
SQLite text order, since a bundle can carry a stamp written without
microseconds or a zone. One that does not parse is never "old enough":
an age-scoped empty deletes only what it can date, and the whole Empty
still takes it. The scoped path takes `BEGIN IMMEDIATE` before it looks,
because it deletes by the ids it selected rather than in one statement,
and a Restore must not land between. Everything after the rows - files,
thumbnails, the job snapshots' `forget_images`, `sweep_masks` - is the
whole Empty's. The page keeps the bin's newer cards in place and leaves
tombstones for the deleted ones, as Delete picked permanently does,
rather than reloading the view as an emptied bin does. The choice is not
remembered: a reload, like the bin itself, starts at All.

**The confirm guarded a step that could not be taken back, and so was
asked every time.** Triage is a long run of ⌦ presses - most of a night's
images go - and a question per press is answered without being read: the
dialog that was meant to catch the wrong image trained the hand to press
Delete twice. An undo catches the wrong image after the fact, when it is
seen, at no cost to the presses that were right. So ⌦, the result's
Delete and the lightbox's Delete (and its Del key) move the image to a
recycle bin with no question, and the note they leave - "Moved #12 to the
recycle bin." - carries a Restore; a run of them gathers into one note. The
questions that remain are the ones whose step cannot be undone: Empty
recycle bin, the bin view's Delete permanently, and Delete unstarred's
count. The lightbox's Del, unconfirmed, ignores a held key's repeats, or
holding it would bin a run of images.

**Binned is a column, and files stay where they are.** `binned_at` is ISO
UTC text like `created_at`, NULL while live. Text rather than a 0/1 flag,
so a bundle merged into an older table gains it through the same ALTER
fallback as any unlisted column (anything unlisted becomes TEXT), and so
the time can be shown or one day drive a purge; never NOT NULL, so an
older database or bundle reads None and is live rather than refused. The
PNG and its thumbnail do not move to a bin folder: a bundle's inventory
takes only `images/*` and `images/thumbnails/*`, the orphan sweep and the
reindex would have to learn a second place, and a Restore is then one
UPDATE. Bin state is SQLite's alone, as the star is - never in the PNG
chunk - so a PNG-only reindex, or an older build importing a newer bundle,
brings a binned image back live, as a PNG-only reindex loses a star. That
is accepted: the image is not lost, only out of the bin. A repeat bundle
import keeps this gallery's bin state for a row it already holds, as it
keeps its star.

**Gone for every live read, present for every read about what exists or
was made.** One rule decides each query. Listings, selections, references,
refine sources, stars, runs and stats leave the bin out (`storage._LIVE`);
the orphan sweep, reindex, bundles, Resume's and More seeds' held keys,
lineage, provenance and the cost and size samples read every row. Filtered
to live rows, the orphan sweep would delete binned PNGs as untracked and a
reindex would add them back as new rows; a binned cell left out of
`completed_cells` would be made again by the next Resume, which is the
render the user just rejected. Emptying the bin makes the cell eligible
again, as a delete always has. More seeds follows on past a binned seed,
so a Restore never brings back a duplicate. A binned image is refused as a
reference or a refine source until it is restored (`reference_paths`,
"is in the recycle bin; restore it to use it"), which reaches a
submission, a queued cell and `generate.py` with no other change; a job
queued before the bin fails that cell, as it did when the image was
deleted. A pass whose source is binned reads `refine_missing` as before,
and `refine_binned` beside it says which, so the page can say "(in the
recycle bin)" and offer the Restore rather than "(deleted)". A binned star
keeps `favorite = 1`, so a Restore brings the star back, but while binned
it is unkept and protects nothing: the star is a promise to keep, and the
bin is the user taking it back. It cannot be starred again until it is
restored (404), which also keeps a stale tab from re-starring it there.

**`DELETE /api/images/{id}` stays permanent.** The bin is new routes
(`POST /api/images/bin`, `/restore`, `GET /api/gallery/bin`, its
`/summary`, `DELETE /api/gallery/bin`), so the tests and smokes that delete
an image by a raw `DELETE` keep meaning what they say, and the bin view's
Delete permanently is the old route. `GET /api/images/{id}` and `/thumb`
answer a binned image 404 "unknown image (#N is in the recycle bin)" unless
`?binned=true`: the page's many readers of "unknown image" mean "gone from
the gallery" and stay right, and one that wants to offer a Restore reads
the reason after it.

**No `bin:` search key.** A key would reach `strict_scope`, and through it
Delete unstarred, `clear --where` and `keep_rates`; it would make
`split_search` carry a flag, and the page's key list would have to learn
it. The bin's view is a route of its own, every checkpoint's at once (the
bin is one place, and Empty empties all of it), newest id first, narrowed
by the search box as the gallery is; Starred does not apply. Picked images
are a different matter: an id binned after it was picked is reported per
image by Swap tags, Mass refine and More seeds as `deleted`, "in the
recycle bin", never refused as a whole.

**Delete unstarred bins, and keeps its count.** Every page-side delete is
then reversible. The typed count stays: its preview of what is kept still
catches the wrong scope, which a bin does not make harmless - a whole
gallery restored by hand is not an undo. It counts live rows only, so what
is already in the bin is neither counted nor binned twice; the CLI's
`clear --where` keeps reaching the bin and deleting for good, and a binned
star is not kept there either.

**Empty is fail-fast and pinned to its images.** `empty_bin` is whole
maintenance, refused at once on a busy gallery as `delete_matching` is,
and it compares the count the confirmation showed under its lock, so an
image binned in another tab while the dialog was open is answered 409
rather than deleted on a number confirmed for fewer. The count alone was
not the set: a Restore and a bin of a different image in another tab kept
it equal, and the newly binned image was deleted for good under a
confirmation that never covered it (review 2026-10-12, R6). The summary
also answers `pin`, 16 hex digits of a sha256 over the sorted binned ids,
which the page and `clear --bin` send back and `empty_bin` recomputes under
the same lock: a digest, not the ids, because a bin can hold thousands. Bin and restore are
per-record writes and wait, as a star does. The confirmation says what
cannot be made again: the binned images a live one names as its source or
a reference (`sources_in_use`), and that a running job's cell using one
will fail. It still deletes them - a warning, not a guard - and there is no
automatic purge: nothing leaves the disk unless asked. `clear --bin` is the
same call from the terminal, previewed with the same summary.

## The morning after: runs and finished jobs

**Phase 2 update, 2026-10-18.** The picker also exposes retained runs that
made no image. Banner and sheet recovery use server-backed Finish run,
including comparisons and Repeat, without changing the composer; see
[More seeds where the run ends](#more-seeds-where-the-run-ends). The
panel-driven Resume it replaced is recorded in
[`plan-continue-run.md`](../maintainer/plans/plan-continue-run.md#phase-1-as-built-superseded-by-phase-2).

**The morning after has two sources.** `GET /api/runs` groups the gallery
by `run_id` (`gallery_reports.runs`: images, favourites, distinct prompts, jobs,
first/last timestamp, and the *oldest* image's prompt and seed - the base
seed a resume needs); it outlives the process and answers "how many and
when". `GET /api/jobs?include_finished=true` adds the terminal jobs from
memory (`jobs.finished()`, newest-finished first, `image_count` in every
snapshot) and is the only thing that answers "why" - a cancel, an OOM, the
cell it stopped at - for as long as the server is up. The UI reads the
first into the Runs picker over the gallery (pick one: `run:<id>` search
plus the sheet) and the second into a banner under the panel when nothing
is live, gated to a job finished within 24 h and announced once per job
per browser (`localStorage`, every access in try/catch). A job this page
watched to its end is remembered as announced in the `done` branch - its
finish line said it - and never in `onerror`, so a lost stream is still
announced after a reload; `setBusy(true)` hides the banner without
remembering it, since it described an older job beside a newer one's finish
line and its Show run opened that older run. A stopped job says where it
stopped - "stopped at cell 6 of 12", or "never started" - where "(6/12
cells)" read as six done; a failure stop's error says it already. In the
job's own units (`unitWord`): a plain job stopped "at image 2 of 3", or "(2/3
batches)" - "cell" is a grid's word. A job that
ended at the load is skipped while the status still gives the same detail.
It says what is left of the job, from the snapshot's `deleted_count`: "6
images (6/6 cells), 4 since deleted", or "all since deleted" with Show run
hidden - it had counted and offered deleted images, and Show run opened a
sheet of one.

**The picker is grouped, and follows the search box.** Every plain Generate
is a run of its own (`run_id` comes from the cell keys), so in an afternoon
of single images the picker became a click log: twenty lines that differed
in the minute, and the night's grid pushed off a list of twenty. `loadRuns`
asks for the server's 200 and lays them out in two `<optgroup>`s: "Grids and
batches" - more than one image, or more than one job - labelled with the
image count, the distinct count where it is lower and "N prompts" where
there are several; then "Single images", the newest eight, each by the
second it was made and its seed, which is what tells two of them apart where
the clipped prompt did not. Nothing new is asked of the server: `/api/runs`
returns images, prompts and jobs per run already. The select used to go
back to "Runs…" the moment a run was picked, leaving `run:949bbfa5c2c0` in
the box as the only label of what was on screen; it now names the run the
search box shows (`syncRunList`, from `resetGallery` and the end of
`loadRuns`), however the box got it - a pick, a card's ⊞, Show run, the
sheet's return, typing - and "Runs…", a hidden and disabled first option,
for anything else or a run it does not list. Every line of a session still
read alike - "6 img · A weathered lighthouse…" for a steps × CFG grid, a
batch and a refine sweep - so `/api/runs` now says what varied: each
setting's count of distinct values over the run where it is above one
(`RunSummary.axes`, from `gallery_reports._RUN_AXES`: steps, cfg, mu, true_cfg, the
adapter and its weight, strength, reference, seed and a comparison's
variant label), and the source every image refines with the strengths it
ran at (`refine`, `strengths`). The picker names the run by them ahead of
its prompt (`runAxes`): "steps×CFG 3×2", "steps ×8 · 5 seeds", "strength
0.05-0.15 of #37", "comparison · 3 versions", "4 seeds".

Closed, the picker uses `--runs-w` (190 px, 240–360 px from 1800 px).
In a compact desktop gallery the picker and View share those 190 px.
The picker uses an ellipsis, and the picked run's whole label is the
select's title. A select is as wide as its longest option, and with these
labels every one ran to the old 300 px cap: at 1400 the search box was
squeezed to 175 px and its placeholder cut, and at 2560 a picked run's own
label was cut mid-word. The open list is as wide as its labels need. A
label's prompt is `promptGist`'s, one line with an XML prompt's tags dropped,
before `clip` (The browser's queue).

`GAL#18` gives the Runs list a current-context read owner and deliberate
in-picker retry. New model/revision/All-models/known-server contexts remove
old options and keyboard candidates before waiting; same-context useful
options survive refresh failure. Retry is a marked Option, not a run-id
sentinel. [The scope-recovery review](../maintainer/reviews/review-2026-10-28-runs-scope-recovery.md)
owns the lifecycle contract and separate VM/native qualification.

**Browsing the closed picker opens nothing** (2026-10-05). On Windows the
arrows change a closed select at each press, and each change opened that
run's sheet - a 1024-image gallery fetch and a scroll of the page - so reaching
the tenth run opened nine (WCAG 3.2.2). `runListKey` marks a change made by a
browsing key's own default - the arrows, Home and End, the Page keys, or a
printable type-ahead key, none with Alt, Ctrl or Meta - and the mark is gone by
the next task, so only that key's change is held. The change is noted
(`runPending`, which `syncRunList` keeps across a rebuilt list, the title
following it) and opened on Enter or as the picker loses focus
(`commitRunList`); Escape puts back the run shown. A pointer pick, or Alt+Down
and Enter in the open list, comes with no such key and opens at once
(`runListChange`).

## The gallery is the running checkpoint's

**`GET /api/gallery` is scoped to `current_model_id(settings)` unless `all_models=true`**,
and so are `GET /api/runs`, `GET`/`DELETE /api/gallery/unstarred` and
`POST /api/rerender` - every route that reads "the gallery's filter". The
page's All models tick, beside Starred and unpersisted like it, is the one
switch. Steps, CFG and mu are the checkpoint's, so under a gallery that has
seen three checkpoints the grid was mostly settings that could not be reused,
each under a Reuse button that warned, and the working set - this checkpoint's
images - had to be found with a `model:` term remembered every visit.

The default is the *server's* rather than a `model:` term the page adds for
two reasons. The page learns the checkpoint from `/api/status`, and
`describe()` reads CUDA memory, which behind a cold load answers minutes
late - a client-side scope would paint every checkpoint's images first and
hide them later, or show nothing until the load ended. And `model:` is a
LIKE substring, on purpose (`model:flux` for the family), where the scope
has to be exact: a full id matches every longer id that extends it, and
`krea/Krea-2-Turbo` is one suffix away from a catalogue entry that a
substring scope would show under it. So `storage.list_images` takes
`model_id` as a predicate of its own, kept out of the `where` list the FTS
fallback rewrites, and `AppServices.model_scope` turns the flag into
`current_model_id(settings)` or None.

**`other_models` is on every page.** `list_images` answers a third number:
how many rows the *rest* of the filter matches on other checkpoints, one
more `COUNT(*)` over the same predicates with the scope inverted, taken
after the FTS fallback has settled so it counts under the same text
predicate the page did. The tick reads `All models (+40)` from it, and it
is what tells "this run made nothing" from "this run was made on the other
model": a `run:` typed or picked for a run from another checkpoint shows an
empty grid under the scope, and the tick beside it saying `+96` is the whole
explanation. 0 once the tick is on.

**Delete unstarred takes the scope because the grid does.** Its dialog
counts server-side, and with the scope on the grid and off the count, an
empty box would have confirmed "delete 405 unstarred images in the gallery"
against a screen showing 40 - the wrong-scope hazard the typed-back number
exists to catch, built into the number itself. `matching_preview` and
`delete_matching` take `model_id` as one more exact predicate, and the
dialog names the scope from the server's own `models` list
(`... in the gallery (Krea-2-Turbo only)`). Re-render's refusal of another
checkpoint's records stays, now reachable only with All models on; the
Runs picker follows the tick because a run picked from it opens as a sheet,
and a run the grid would not show is an empty one.

`status.js` re-asks for the gallery and the runs when the selected model or
its revision changes: the scope is server-side, so a runtime switch or a
server restarted under another checkpoint while the page stayed open would
otherwise keep showing the old one's images. The revision also catches
A-to-B-to-A changes between polls. The
`tools/fake_server.py` gallery plants two images under a checkpoint it is
not claiming, one starred, so `tools/smokes/smoke.json` can watch the tick reveal
them, the badge count them, the Runs picker follow and the dialog name the
scope; `.gallery-head`'s search box has a 140px flex basis for the same
change, because a row break is decided from each item's basis before
anything shrinks and the tick otherwise pushed Delete unstarred onto a
second row at laptop width.

## Paging by id

The gallery pages **by id, not by offset**: `GET /api/gallery?before=<id>`
returns rows older than that id and `has_more`, which the server knows
exactly by fetching one row past the page. OFFSET over a table a sweep is
inserting into repeated the tail of one page at the head of the next and
skipped as many older rows for good; `offset` stays for scripts. The
browser's anchor is the last record it holds, so a delete moves nothing.

`GAL#20` bounds live/bin HTTP `offset` and `before` to SQLite's signed
64-bit integer ceiling before storage. Unbounded Python integers had reached
the binding operation as OverflowError rather than the routes' named
validation path. The existing search integer constant supplies the engine
limit; defaults, lower bounds, MAX itself and paging/scope semantics stay
unchanged. [The page-bounds review](../maintainer/reviews/review-2026-10-29-gallery-page-bounds.md)
owns the cold HTTP/SQLite checks; ordinary browser-generated IDs already fit.

The grid pages itself: an `IntersectionObserver` on the "Load more" button
(`moreWatcher`, made by `armMore` from `app.js`, and rooted on the gallery's
own column with Gallery beside - The gallery beside the viewer) calls
`loadGallery` as the button comes within 400 px of the viewport, or of that
column, so scrolling to the end keeps going and the
page is usually there before the button is. The observer reports a *change*
in visibility, and a page that does not push the button past the fold - a
wide grid, the tail of a short run - would leave it in view with nothing left
to fire, so `watchMore` re-observes the button after every page that lands:
observing afresh always reports the current state once. It is not re-armed
after a page that failed - re-arming there would fetch again from the server
that just refused - which is why the button stays: it is the retry, and the
visible sign that older rows exist. Hidden in the sheet and once `has_more`
is false, it never intersects. `armMore` makes the observer again whenever the
gallery's scroller changes (rooted on the window, a button inside the beside
column's box counted only once the box showed it, and the 400 px of warning
were gone); observing afresh reports once, so a button already near the new
root's edge fetches, unless the last page failed (`moreArmed`), as in
`watchMore`.

Where the local day changes between one record and the next, `loadGallery`
puts a line across the grid (`dayBreak`, an `h3` spanning `1 / -1`), judged
from the card already last in the grid - its day is the card's own
`data-made`, which a tombstone keeps - so a page boundary is no day boundary.
It puts one over the first card too where that card's day is not today's:
drawn only between days, a gallery whose newest images were yesterday's had
no heading over them, read as today's, and the first line on the page named
the older day under them. `prependFinished` draws it the same way at the
head - between two new cards, or between the last of them and the old head,
read off the grid's first card, tombstones included (A finished job joins
the gallery at its head) - since a job that ends after midnight under a page
loaded the day before ran the two days together. It carries no `data-id`:
paging, the deletes, the lightbox and `.card` counts never see it. A day whose cards are all deleted keeps its line over
their tombstones, which hold their slots so that nothing moves under the
pointer that pressed ⌦ - taking the line out would move every card after it.

**A gallery with nothing to show says so, and so do new images it hides.**
On a first visit the gallery was a blank screen under a disabled "No runs
yet": nothing said it fills as images are made. A page with total 0 now says,
under the head, what fills it and offers the authors' Examples (the first
run's own button's handler), or under a filter that nothing matches it, and
either way what the All models tick would add (`syncGalleryEmpty`; never
over tombstones, which say it, nor in sheet mode). A search that finds
nothing names a mistyped key too (GAL#23, 2026-10-30): any token the
grammar does not know is prompt text, so `sed:42` searched the prompts for
"sed:42" and the empty line gave no clue that no filter ran. A word near
exactly one key now gets "did you mean seed:42?" and a Search seed:42 button;
the grammar is unchanged, and `masterpiece:1.2`, near no key, says nothing
more. And a comparison's or a
sweep's sheet keeps the gallery scoped to its `job:` after it opens: a plain
Generate afterwards saved its image where the sheet could not show it, the
count unchanged and the search box still reading `job:…`, as though nothing
had been saved. Where a finished job's images fall outside the filter - that
scope, a search, Starred - the gallery's line counts them, across jobs while
the filter stays the same ("5 new images outside this view"), with Show all,
which empties the search, unticks Starred and closes the sheet
(`noteOutsideView`, `showAllImages`).

### Searching while a job appends images (2026-11-20)

A fresh 5,000-image fake gallery exercised prompt search, Starred, a run sheet,
picks across two filters and a real More seeds submission. Edge drove each
action while a separate 64-image Generate job saved outputs. Each version ran
six fresh browser/server pairs with three workflows per pair. Every submission
produced four consecutive seeds on each of its two selected runs.

In three of the 18 original cross-filter searches, a status poll asked for the
newly typed query while the old query's cards were still on screen. Those
unnecessary gallery requests took 26 to 57 ms. A known-head catch-up now yields to
the pending search, whose normal first page includes newly saved images.
The repeated campaign saw zero such requests. One later catch-up saw another
server head after the new query had loaded.

| Time from entering the second prompt filter to a correct paint opportunity | Before p50 / p95 | After p50 / p95 |
|---|---|---|
| First workflow in a fresh session | 384 / 420 ms | 367 / 383 ms |
| Repeated workflow in the same session | 379 / 452 ms | 359 / 366 ms |

The 250 ms input debounce is included. The browser waited for the expected
card IDs, selection count and loaded visible thumbnails, then crossed two
animation frames. Latency also varied on unchanged routes between campaigns.
The [measurement receipt](../measurements/gallery-workflow-5000-2026-11-20.json)
contains every action's browser and API distributions, duplicate request
timings, background write counts and storage query plans. The earlier
[append-all experiment](../measurements/gallery-5000-2026-11-11.json) measures
loading every page and scrolling the resulting 5,000-card DOM.

The workstation retains the original per-action API traces and browser timings
under `work/gallery-workflow-5000-2026-11-20/{before,after}/session-*/raw.json`,
with a `summary.json` beside each set of six sessions.

Run the benchmark from the repository root with a new scratch output directory.
It plants the PNGs and WebPs, runs the fake servers and retains raw results in
each session directory. To repeat against another revision, pass the first
run's `source` directory as `--fixture`.

```powershell
uv run --group dev python -m tools.trials.gallery_workflow_benchmark "$env:TEMP/auradream-gallery-before"
uv run --group dev python -m tools.trials.gallery_workflow_benchmark "$env:TEMP/auradream-gallery-after" --fixture "$env:TEMP/auradream-gallery-before/source"
uv run --group dev python -m tools.trials.gallery_workflow_sql "$env:TEMP/auradream-gallery-before/source"
```

## The gallery's cards

**Each tool names itself, and the row fits.** The tools were six glyphs named
only by a native title, and at QHD the row ran 182 px in a 171 px card, so
Delete was clipped. They are now five - the star left the row (below) - and
shrink before they overflow (`flex: 0 1 auto; min-width: 0`), with Delete
apart at the far end (`margin-left: auto`). Each carries a short name in
`data-tip` that a `::after` shows at once on hover and on keyboard focus,
anchored at the row's left edge: the buttons are not positioned, so the
label's containing block is the row, and the card's `overflow: hidden` never
clips it as it would one centred over Delete. Delete's is anchored at the
right edge instead, over Delete: at the left it put the destructive tool's
name over Reuse, some 200 px away. The glyphs stay the buttons' text - the
smokes find them by it - and the title stays the long name. Delete lights as
the page's other destructive buttons do (`#lb-delete`, `.ghost.danger`): its
glyph and an edge in the danger red on the dark fill, not the accent the
harmless tools take on hover.

**What a card is, on hover** (2026-10-05; the review plan's hover caption,
U79's graft). The title alone came a second late and never on keyboard focus.
On hover and focus-within the tools row's `::before` draws "#N · W×H · seed N"
over the row from the card's `data-n`/`data-size`/`data-seed` (never
`data-id`, which `forgetImages` queries), with empty alt text since the
image's label already says it; no-break spaces break a narrow card's line only
before "seed". A real `aria-hidden` span inside the row broke the smokes'
`nth-child`/`last-child` tool selectors, and one outside the row could not know
the row's height, so the row's children stay its five buttons. The caption is
hidden while a tool's name shows in the same place, and dropped while a card
note is up (`.card:has(> .card-note) .tools::before`), as the names are:
before that rule a pointer moved from a refused tool to the image drew it over
the note.

**Size and fit, initially from 1800 px** (2026-10-05). The review's U96 asked for an
S/M density and was left out the day before ("8 cards a row at QHD is already
judgeable"), and the recommended direction's own risk list named a way back to
`cover` should letterboxed cards prove a change of taste. Both are now built,
opt-in, so the default and every smoke written against it are unchanged: the
gallery head's two pairs (`#card-view`: S/M and Fit/Crop, hidden on a
sheet by `setSheet`), each a group with one tab stop, the
chosen button, `aria-pressed` and the size strips' arrows (`stepPreset`). S is
`clamp(150px, 6.5vw, 180px)` on `#gallery[data-density="s"]` - eleven a row at
QHD and nine at 125%, against eight and seven, and four in Gallery beside's
column at QHD, where M is three (`.stage.beside #gallery[data-density="s"]`,
150 px: the S rule's own 166 px fitted three there, as M did, and S showed
pressed with nothing changed) - and trades U13's 32 px-wide
tool targets for a 24 px minimum width (32 tall), the least a target should
be, Delete still apart. Crop is `#gallery[data-fit="cover"]`. Both belong to
the gallery, not the panel (`cardView`, stored under
`auradream.gallery.v1`, read back at load by `restoreCardView`), so Reset
leaves them. Originally the choices applied only on wide desktop, because
the head was already full at 1400 px. The November 20 review found that
this hid a frequently used control. A compact desktop Gallery view
disclosure now exposes the same choices below 1800 px. A sheet's cells use
their own layout.

**Dead tools are marked, as the lightbox's Refine is.** ⤢ where the
checkpoint has no pass and ❐ where it takes no references are aria-disabled
with the reason as their title (`syncRefineTool`, `syncReferenceTool`),
never disabled, so each keeps its tab stop and a press still says why: in
`#gallery-error`, which stays and is announced, and for two seconds in an
`aria-hidden` note over the row (`refuseInCard`, `cardNote`). The card
decides the ⤢ refusal itself rather than leaving it to `openRefine`, so it
can say it there too; `openRefine` says it only for the lightbox's Refine,
in the panel's line that the lightbox mirrors. Each refusal is one sentence
in one place (`REFINE_NONE`, `REFERENCES_NONE` in gallery.js), which the
card, the lightbox's Refine and Use these references all say. Cards can render before the first status, so the
state is set in `card()` and again where the status flips a capability:
`syncCardTools` from status.js for refine, `syncReferenceMarks` (through
`syncConditioning` and `renderReferences`) for references.

The press must leave the tool where it was. `#gallery-error` sat between
the head and the grid, so its first message pushed the grid down 38 px and
the repeat press a click that did nothing invites landed on the image
below, opening the lightbox. It is now a row of the head's own whose line
is kept while it is empty (`[hidden]` there is `visibility: hidden`). A
message that wrapped still moved the grid, by its second line - rare while
only Bundles… shared the row, common once Select, its count and Clear did:
"This checkpoint can't use reference images; FLUX.2 [klein] can." wrapped
beside "2 selected · 2 not shown" beside the viewer at 2560 and at 600 px,
and the grid dropped 20 px under the pressed ❐. The line is now one line
whatever it says, a long message ending in an ellipsis with its whole text
as the title; the alert still reads all of it. The note
over the row is a gist on one line - "Four is the most", with the sentence
in the gallery's line - and the row's names stay down while it is up: the
two-line note grew up into the pressed tool's name and the two were drawn
over each other.

**❐ is a toggle, and references are marked where they are picked.** A click
on an image already among the references used to re-send the same list and
show nothing, and the only sign of a reference was a chip up to 1,600 px
away. `syncReferenceMarks`, which `renderReferences` calls, rings every card
and sheet cell that is a reference in the accent (an outline: the border
and its shadow are the star's) and numbers it top left as its chip is (a
`.ref-n` span; a pass's badge moves over for it). Its ❐ is pressed and
removes it; at four the other cards' ❐ are aria-disabled. Named "Reference
image" in every state, as the star is "Star" (below): which reference it is
("Reference image 2 - click to remove") or why it is dead is its title and
`aria-description`. A `role=status` note over the row says "Added as
image N" or "Removed" for two seconds, written once it is in the page so it
is announced. `setReferences` stays the one writer.

**The star is a button.** A starred card's amber ring and dark 28 px badge
are what a page of thumbnails is scanned for, but the badge was a
pseudo-element a click went through to the lightbox, while the real toggle
sat in the hover row 4 px from Delete. It is now a `<button class="star
fav-badge">` in the same place, before the tools: always shown on a starred
card, and ☆ on another's hover, focus-within or a coarse pointer, as the
tools are. It took the row's star's place, so a card's tab stops did not
grow. `syncStar` draws any star button from the state - glyph,
`aria-pressed` and title together, where the title followed only an in-page
toggle. Its name is "Star" in both states: it was "Unstar" when pressed,
heard as "Unstar, toggle button, pressed" - the misreading Pause's note
describes - while the lightbox's star named the same state "★ Starred". The title names F only on a button
that declares it in `aria-keyshortcuts`, as the card's does, and on a card
F works from the star and the tools as from the image (`galleryKey`): it
was the image's alone, under a star whose title promised it. `setFavorite`
updates every element showing the record by class and its star button:
cards, sheet cells, a `.result` beside the viewer, and the lightbox when it
shows that record. The lightbox's button is named Star too (its
`aria-label`, and its words, ☆ Star / ★ Star, with the amber of `.active`):
its words had said "★ Starred" when pressed, which a fixed name could not
contain. It takes the card star's title (`starTitle`, the one copy of
those words) and `aria-pressed` in `renderLightbox`, so the two say the same
after a toggle from either, or from the sheet. A sheet cell has the card's
button too (`.sheet-cell .fav-badge`, tabindex -1; The contact sheet), and F
stars a focused cell.

**Overlapping star replies (2026-10-28, `GAL#9`).** A later opposite
favorite can commit before an older successful reply reaches the page; applying
both captured values then showed a starred image whose row was unstarred.
Individual and picked stars now share a synchronous per-id in-flight hold,
through confirmed propagation. Disjoint images and non-star Picked actions
remain available. Hold-only changes do not rebuild the lightbox. The
[dated review](../maintainer/reviews/review-2026-10-28-favorite-write-order.md) records controlled
write/reply evidence, cache/control coverage and the explicit unknown-outcome
and cross-tab limits. A latest-issued response token would not prove server
commit order.

**Runs counts after stars (2026-10-29, `GAL#19`).** Ordinary successful
single and picked stars updated images without refreshing the Runs
summary; only missing/binned outcomes asked again. Each confirmed action
now starts one independent server aggregate read after propagation,
including already/partial bulk results. `markFavorite` stays network-free,
and pending or ordinary failed writes add no read. A slow Runs read does not extend
the favorite hold. The existing Runs context/epoch owner preserves current
choices and rejects obsolete replies; no local count arithmetic or broader
favorite-ordering claim is added. [The count review](../maintainer/reviews/review-2026-10-29-runs-favorite-counts.md)
separates actual-module checks from native owned-fake qualification.

**A card is a group named by its id** (2026-10-05 area review). The card was
an unnamed div, so of its seven controls only the image ("Open #12: …") and
Delete named the image: the star and the Reuse, Refine, Reference and Sheet
tools were heard alone, and focus handed back to ⤢ from the Refine dialog said
which tool but not whose. Each card is `role=group` with `aria-label` "#N",
which a screen reader says as focus enters it, and so is a result beside the
viewer (`resultFigure`). The toggles keep their one name ("Star", "Reference
image"), as the toggle rule asks. Not a list or a grid: the day's lines and the
tombstones are the cards' siblings, and a grid role would want rows and cells
and put a screen reader in focus mode. A tombstone drops the role and the label
with the tools; its text says "Deleted · #N".

**F says what it did.** F stars from the card's image or any of its tools,
from a sheet cell's image, and from anywhere in the lightbox. The one control
whose state changed - the star - is not where focus is, so nothing was heard,
and in the lightbox the polite counter and zoom line were rewritten instead.
The three handlers pass `setFavorite(rec, value, { say: true })`, and where
focus is not on a `.star` or `#lb-fav` (a focused toggle says its own new
state) `sayStar` writes "Starred #N" or "Unstarred #N" into a visually hidden
polite line: `#star-said` in the gallery's head, or `#lb-star-said` inside the
lightbox while it is up, since the page behind a modal dialog is inert, live
regions and all. The line is emptied first and written on the next frame, so
the same words a second time are heard again, and emptied after five seconds,
so browse mode does not come on a stale one. The smokes read what was said
from a record of the two lines' non-empty writes (`__said`, a MutationObserver
installed at setup and cleared before each press), not from the lines, which
empty themselves; a check that nothing was said waits two frames after the
star changed. `aria-keyshortcuts="F"` stays on the images: on the image's stop
it is what says that F does something there.

**A star on an image deleted elsewhere is a delete's note.** Starring an image
another tab had deleted answered "unknown image" in the panel's line, which the
lightbox mirrored and kept under the next image, and the image stayed live
everywhere, where ⌦ in the same case said "#N was already deleted." and
tombstoned it. `setFavorite` now does what `deleteOne` does - `forgetImages`,
then the same sentence through `noteLightboxDelete` while the lightbox is open
(which moves on to the next image), or in `#gallery-error` as a note - and asks
the Runs picker again, which counts images. Its other failures go to
`#gallery-error` too: a star is a gallery control, wherever it is pressed.

**The whole frame, and what it is.** Cards are `object-fit: contain` on
their own grey, the trade the sheet's cells made: `cover` showed 57% of a
16:9 image and could not tell landscape from square. The gallery's Crop
choice returns to `cover` (above). A refine pass is
marked top left with its strength (`.card.refined::before`, the sheet's own
rule), since it keeps its source's picture by design. The image's label and
title name it as the page names images, "#N", with its size, seed and the
source of a pass - "(deleted)" after it where the source has gone, as the
lightbox's facts say it. Reuse on a pass says what it does: "Reuse pass…" in
the lightbox, named "Reuse pass in the Refine dialog" - led by the words shown,
for voice control, which "Reuse this pass in the Refine dialog" did not
contain - and on both the title "Open the Refine dialog on #4 with this
pass's size, strength and seed" (`syncReuseButton` keeps the source in
`data-reuse-pass` for `syncReuseButtons`); where the source has been deleted
(`refine_missing`, kept in `data-reuse-pass-gone`) it is "Reuse settings",
titled with why the pass cannot be made again, since the press fills the
panel instead - it had promised the dialog on an image that was gone. A
delete on this page marks the passes made from what it took the same way
(`forgetImages`: the records' `refine_missing`, the cards' titles, every
Reuse, the lightbox's facts), as a reload's records would be; a ⚠ on another checkpoint's
record adds what the Reuse will leave behind - references the checkpoint
takes none of, an adapter the LoRA box does not offer. Those are the
status's to say, and the card can be older than it, so `syncReuseButtons`
runs again where references or adapters flip and where the adapter list
lands (`refreshLoras`), not only where the checkpoint changes: a card kept
under All models across a restart named the old checkpoint's verdict.

**One tab stop for the grid.** Seven stops a card put the 30th image some
270 Tab presses down the page. One card is current (`galleryCurrent`, an
id, so a gallery reset or queried again keeps it where the record is still
loaded): its image, star and tools are tab stops and every other card's
are -1. Focus arriving any way - a click, the lightbox handing it back -
makes that card current; a page that lands without it makes the first
card current; a delete moves it to the next card along (`forgetImages`). F
stars the card from its image, star or tools; a job's images prepended at
the head take the stop where it was the grid's default (`galleryChosen`,
set by focus arriving and cleared by `resetGallery`) or the old head with
focus elsewhere; on the image the arrows walk the grid, and Home and End go
to the first and last card loaded; Down from
the last row loaded fetches the next page and goes on into it. Up and Down take the nearest card across in the next row, found
from where the cards are rather than from the grid's column count: a day's
line starts a row of its own, so a short row before it put "a row on" by
the count that many cards short. Focus moves with `preventScroll` and the
card is scrolled `nearest`, clear of the topbar by its `scroll-margin-top`.
The image's label ("Open #N: <prompt>"), title (`cardTitle`) and description
are `thumb()`'s, shared by the card, the viewer, the sheet and #recent. The
title had been the image's accessible description as well, so an 81-word
prompt was read twice per image, a 463-character name and a 481-character
description. `titleImage` sets `aria-description` to the title's first line
("#12 · 1024×1024 · seed 7775" and a pass's source) less any fact the name
already says, taking the title's place as the description while the pointer's
title keeps the prompt. The name keeps the prompt because it is what tells two
gallery images apart; a sheet cell is named by its axis values instead, and so
described by its size and source alone (The contact sheet). `forgetImages`
retitles through `titleImage` too. The image's Enter and Space, `thumb()`'s as
well, open the lightbox only without Ctrl, Meta or
Alt: Ctrl+Enter is Generate's on the main workspace, and on a focused image - where
the lightbox's close leaves focus - it opened the lightbox and queued a job
behind it. The rest here is `card()`'s.

**A card in the recycle bin has the tools of an image on its way out**
(2026-10-11). In the bin's view a card has two tools: ↶ Restore, and its ⌦
become Delete permanently, still last and still apart, now asking first;
its picture opens the lightbox. ⤢ goes - it means Refine everywhere else -
and so do the star, ❐, Reuse and ⊞, since a binned image can be none of
starred, a reference, a source or a sweep's base until it is back. A restored card
tombstones "Restored · #N" in the bin and returns into its own box in the
gallery, so nothing moves under the pointer either way; a binned one, in
the gallery, reads "In the recycle bin · #N" where a deleted one reads
"Deleted · #N". The head's controls that act on live images are held with
"Not in the recycle bin — leave it with Bin" rather than hidden, so the
head keeps its shape - except Re-render, which is hidden, since the count it
would show is the bin's and no render's - and Empty recycle bin takes Delete
unstarred's slot.

## The gallery selection

**Pick loaded cards (2026-10-18, `UI#6`).** Ctrl/Cmd+A (in Select mode
until 2026-10-24, everywhere since) from a card or Select adds the current view's loaded cards up to the cap,
retaining picks from other filters. It never fetches another page and says
when unloaded images were not picked. The shortcut leaves text selection
and other focus contexts native, keeps the range anchor, and applies only
to the bin's own picks while the gallery selection is stashed. Its active
tooltip and `aria-keyshortcuts` advertise the same scope.

**Pick this run (2026-10-30, `UI#37`).** A live card's menu has Pick this
run after Show run as sheet; it asks the server, not the loaded cards, for
the run (`pickRun`: one `GET /api/gallery` of `run:`/`job:` as Show run as
sheet scopes it, every checkpoint, limited to the cap) and adds the ids not
yet picked in the server's order, beside picks from other filters, with
Ctrl+A's cap refusal. It says how many of the run's total it added, and
that a run past the cap was only partly picked. The label carries no count:
the menu is built before the server is asked. A reply that lands after the
bin was entered or the selection cleared or replaced by a plain Shift click
(`selectionClears`) is dropped, and an id the page forgot meanwhile is not
picked - left out rather than dropping the whole reply, since the rest of
the run is still live (taken while Matt was away, 2026-10-29; revisit if
wanted).

**Picked cards, for actions on several images** (2026-10-10). Swap tags and
Mass refine act on many images at once, and their only scope was the filter,
as Re-render's and Delete unstarred's is: a search that matched exactly the
images wanted was often not to be had - three cells of a sweep, a few keepers
across two nights. The user chose click-to-select cards over a tick on each
card or a lasso. `gallery-select.js` keeps one selection for every such
action, and the actions read it (`selectedIds()`, `onSelectionChange`) and
say whether they act on it or on the filter.

**Opening and picking are separate gestures** (2026-10-25). Matt reverted
the 2026-10-24 file-manager-style click-to-pick change. A plain card click
opens the large image and leaves the picks and range anchor unchanged.
Ctrl/Cmd+click toggles one pick, moving the anchor only when the toggle
happens; Ctrl/Cmd+Shift+click adds the loaded range from that anchor. The
existing Shift-only range replaces the picks, and falls back to picking one
card where its anchor is absent from the loaded view. A range keeps the
anchor. Space toggles, Shift+Space adds a range, and Enter opens in either
mode. Ctrl/Cmd+A still adds loaded cards.

Select remains the modifier-free touch path: every click toggles there,
including quick consecutive clicks; Shift adds a range. Its image is named
"Select #N" with `aria-pressed`; outside Select it is named "Open #N" with
the card group's name retaining the selection state. The viewer hint,
selection tooltip, Picked/action hold reasons and keyboard help describe the
same gestures. A click between cards clears picks outside Select, and Clear
or Escape remains available. Recent images, viewer images and sheet cells
continue to open on a click.

The restoration's six documentation-map tests and changed-script syntax
checks pass against an isolated copy of HEAD plus this change; independent
static review found no functional issues. After explicit local-browser test
approval, `smoke-select`, `smoke-shortcuts` and `smoke-context-menu` passed
serially on Chrome and scratch fake servers. Selection coverage includes
hidden picks, anchors, both modifier conventions, keyboard activation,
Select mode, focus restoration, caps, paging and bin stashing. No models
were loaded or downloaded.

**Ids that outlive the cards.** The selection is ids, so a new search, a
filter, a sheet or another page keeps it: picking across two searches is the
point. The count beside Select says how many of it the view does not show
("8 selected · 7 not shown"), since an action would reach images the user
cannot see. A deleted image leaves it in `forgetImages`, which stays the one
place the page drops deleted ids; its tombstone drops the mark. Leaving
select mode keeps the selection, marked and counted - turning a mode off is
no request to throw away forty picks - and Clear or Escape empties it; a
second Escape leaves the mode. The recycle bin needs picks of its own for
Restore picked, so it cannot share the gallery's; it sets them aside while
it is shown and puts them back when it is left, less any binned or deleted
meanwhile - here, or in another tab, which the bin's own view then showed
(its records' `binned_at`, read as it is left). It used to clear them, so a look into the bin for one keeper
cost the whole selection without a word (review, 2026-10-12). The cap is the grid ceiling the server holds
the actions' `ids` to (`max_grid_images`, the sheet's page), said when a
pick would pass it rather than at submit. The record kept with each id is
only a fallback: `selectedRecords()` reads the loaded page's copy where
there is one, since a search replaces `galleryRecords` with new objects and
a star made since lands on those; an action sends ids and the server reads
the rows. A page that fails to load re-counts too, as none of the selection
is shown then. A pick refused at the cap leaves the Shift anchor where the
last real toggle put it, so a range never starts from an unpicked card. On a
sheet Select is held, so it does not read as pressed and the count does not
invite picks.

**Confirmed stars reach hidden picks (2026-10-28, `GAL#8`).** A picked
record is still a retained image copy after its card leaves the filter, and
while Bin sets that selection aside. `recordsWithId` now includes both maps,
so a confirmed individual/batch star updates these fallback records as well
as gallery/viewer/session/lightbox copies. Otherwise Compare picked showed an
unstarred keeper even after the server confirmed Star picked. Selection ids,
order and anchors stay unchanged. The [dated review](../maintainer/reviews/review-2026-10-28-picked-favorites.md)
records the actual before/after, isolated fake browser regression and limits.

**Where it sits, and what it must not move.** The head's control rows are
full at 1400 px, so Select, its count and Clear share the footer row with
Bundles…, styled as Bundles… is so the row keeps its 18 px line (a small
button there grew it and moved the grid, as Bundles…'s note says). They are
right-aligned with the count to Select's left, so the count coming and going
never moves Select under the pointer, and Clear hands its focus to Select as
it hides. The count is the one statement of what Swap tags…, Refine… and
More seeds… take, and it was the first thing in the row to shrink: as one
ellipsized text it read "12 selected · 9 …" beside the viewer at QHD (the "not
shown" warning the part lost), "12…" once a message shared the row, and "1 se…"
at 600 px. It now gives way only after the message, and in order
(`countParts`): its number never; " selected", out of sight but still read,
for a ✓ before the number where the footer (a size container) is under 800
px; then the tail's end. It sits closer to a shown Clear than the row's gap,
4 px, with Clear's padding on that side halved, so "✓ 12 · 9 not shown" fits
beside the viewer at QHD and Clear's border, hovered, still clears it; flush
everywhere, the "Click cards" hint touched Select's border once Clear was
hidden. On a sheet the cells are not picked: Select is held there
(aria-disabled with the reason) rather than hidden, and a selection made
before is kept and counted.

**Stars and the bin for the picks, in a menu** (2026-10-12). Swap tags,
Mass refine and More seeds were the selection's only takers; starring the
keepers of a sweep was still F on each, and binning the rejects ⌦ on each.
Star picked, Unstar picked and Bin picked act on the picks alone - never the
filter, whose stars are a card's F and whose bin is Delete unstarred. F
stays the card's in select mode, as above: the keyboard's star is where its
focus is. Starring goes in one request (`POST /api/images/favorite`, `ids`
and `value`) rather than one per image: a hundred picks were a hundred
requests and a hundred chances for one to fail half way, and the server
answers per id as the bin does - changed, already, binned (left with the
flag it was binned with, as a single star's 404 leaves it), missing - so an
image another tab binned is said and forgotten and the rest are starred.
Bin picked asks nothing, as ⌦ does; its note's Restore takes all of them
back. The three went into one menu, Picked ▾, between Clear and Select:
as buttons they were 320 px, and with a card picked the row had 22 px to
spare in a 600 px window and 95 beside the viewer at QHD. Always shown and
held with its reason while nothing is picked (and in the bin, whose picks
are Restore picked's), it never comes or goes beside Select, as Swap
tags… does not. Even the arrow alone cut the count's number at 600 and its
"not shown" beside the viewer with the bin's count in the row, so where the
footer is short Clear's word gives way to a ✕ as " selected" gives way to a
✓ - both still their names - and both sit 4 px from their neighbours. The
menu hangs from the button's left edge, over the grid (from its right edge
it ran off a 600 px window), and opens over the button where the window has
no room below.

**Reviewing the picks.** The earlier review asked for a
wrapped sheet of the picked images in id order. The sheet is a view of the
gallery's query: `drawSheet` lays out `galleryRecords`, the page the search
box and Starred fetched (`sheetPage` at a time), and everything round it
assumes so - its landing, its paging, the search it writes and Sheet off
puts back (`sheetReturn`), its redraw after `forgetImages`, a job's sheet.
Picks are ids from any number of searches. A sheet of them would need
either a search term naming a set of ids (`id:` takes one or a span; a list
of a thousand ids is no search box's text, and the term would reach
`strict_scope`, Delete unstarred and `clear --where`) or a sheet whose
records come from somewhere else, with each of those paths taught about
it. Review picked now opens a separate dialog over the current gallery.
It draws thumbnails in pick order from the retained selections, including
images hidden by the search. Unpick uses the ordinary selection action so
the next bulk action sees the revised set.

**Marks.** The top-left corner holds a pass's strength and a reference's
number and the top-right the star, so the pick's mark is a ring at the top
centre: empty on every card in select mode, a filled check on a picked card,
which also gets an accent ring round the card over a star's or this run's.
The image is a toggle (`aria-pressed`, "Select #N: …") and a picked card's
group is named "#N (selected)". The grid has `user-select: none` in the
mode, so Shift+click picks a range rather than the page's text; out of it
the card image's Shift mousedown, and a double click's second, are
cancelled for the same reason.

## The search grammar

The gallery search box is `key:value` terms plus free text: the terms become
SQL predicates (`seed:42`, `cfg:<=0.5`, `steps:8-12`, `mu:none`, `model:flux`,
`run:ab12cd`, `job:ab12cd`, `id:12`, `date:2026-10-26..2026-10-28`) and only what is left goes to the FTS index, so a prompt that
happens to contain a colon still searches for itself. `mu:none` is `IS NULL` -
no shift at all is a different image from `mu:0`, and SQL matches NULL with
neither. `model:` is a substring by design, for the family; the running
checkpoint's scope over the gallery is a separate, exact predicate (above),
not a term the page writes into the box. `id:` is the image the page names
"#12" - in "refine of #4", the Refine dialog's title, a card's label - which
no search could find before; a range is a span of them, and like any other
term it is a strict scope for Delete unstarred and `clear --where`.
`lora:none` is the images made without an adapter (IS NULL, as `mu:none`);
it was a substring match on "none" that found nothing, though the comment
over `FILTERS` said otherwise. `quant:none` stays a substring: an
unquantised load stores the mode `none`. An integer past SQLite's 64 bits
(`seed:99999999999999999999`) is refused as "out of range" with the other
bad values: sqlite3 raised OverflowError at the query, which no route
caught, and the gallery said "Internal Server Error".

`GAL#16` reads a whole floating scalar before dash-range parsing, so a
Sampling facts term such as `cfg:1e-7` or `mu:1e-7` keeps its exponent sign.
Integer, NULL, comparison and existing range/error behavior stay unchanged.
[The scalar-search review](../maintainer/reviews/review-2026-10-28-numeric-search-scalars.md) owns
the source evidence and CPU/storage/HTTP qualification.

`GAL#15` adds `size:portrait`, `size:landscape` and `size:square` across
resolution tiers through direct stored width/height comparisons. The existing
`size:` key keeps frontend classification and facts merging unchanged; facts
still supply exact dimensions, and saved queries retain their raw spelling.
[The orientation plan](../maintainer/plans/plan-gallery-orientation.md) records the use evidence,
official comparison source, shared strict-scope contract and qualification.

`GAL#17` adds comparison-only actual-area queries such as `size:>=1.5mp`.
The unit follows the existing Size calculation: 1,000,000 pixels per MP,
independent of nominal preset tiers and rounded labels. Exact Decimal
boundaries and integer division preserve inclusive/exclusive pixel limits
without overflowing stored width/height products. [The area-search plan](../maintainer/plans/plan-gallery-area-search.md)
owns the contract, context isolation, guarded legacy types and qualification.

`GAL#21` (2026-10-30) adds exclusion. Before it, `-blonde` reached FTS as the
phrase "blonde" (the tokenizer drops the `-`) and returned exactly the images
meant to go, and `-seed:1` was a phrase that matched nothing. Now a token
with one leading `-` excludes its operand: `-key:value` is the complement of
the same `filter_clause`, `COALESCE((clause), 0) = 0`, so a row whose clause
is NULL (no LoRA, no mu, no true CFG) stays in and `X` plus `-X` count every
row once; any other `-word` is `id NOT IN` the index's matches, and the LIKE
fallback swaps both text predicates together. Strict scopes take
`-key:value`, exact SQL, and refuse `-word` (Matt's option A, 2026-10-29).
A saved query read back from its sidecar skips the grammar check, so one
saved before exclusions (`-seed:abc`) does not lock out the rest; its Apply
answers the gallery's 422. [The exclusion plan](../maintainer/plans/plan-search-exclusion.md)
owns the contract and its tests.

## Named gallery searches

`GAL#7`'s [plan](../maintainer/plans/plan-saved-searches.md) keeps saved filters separate from
gallery rows: each definition has a name, the exact query text, Starred and
All models, plus a server id and optimistic revision. The database filename
is part of its new AuraDream sidecar name so two galleries in one directory
do not share definitions. Bounded strict reads, an independent cross-process
lock and atomic replacement protect the file. Unknown or unreadable files
are refused without overwriting them. CRUD works cold and during bundle
maintenance; it never reserves the gallery or loads a model.

**Saved searches…** opens from the gallery footer. Opening is the first
list read; choosing an entry only fills the editor. Use current filter copies
the live query and ticks without saving, and is held with a reason in the
bin. Save/Delete change definitions only. A duplicate normalized name offers
an explicit revisioned update; stale writes preserve the unsaved editor.
List reads and writes carry dialog/edit epochs so an answer after Close or a
new edit cannot replace newer work.

Apply to gallery leaves the bin and sheet, clears the sheet's return filter
and pending search debounce, writes all three controls and reloads gallery
and Runs once. Gallery epochs reject old pages. Picks retain their ordinary
selection semantics and outside-view count, and the apply status says they
remain selected. The operation does not submit generation or mutate images.
All models off means the checkpoint selected at apply time; relative dates
also keep the existing grammar's local-day meaning. An explicit `model:=`
term remains as written even when that makes the current scope empty.

## Content hashes and duplicate counts

**Every image records a hash of its pixels** (`storage.content_hash`: 16
hex of the sha256 of `image.tobytes()`; column, metadata key `hash`,
`ImageRecord.content_hash`, `hash:` filter, and the reindex recomputes it
from the decoded file). It is what lets "did this axis do anything" be a
count: `Job.snapshot()` carries `distinct_count`, `RunSummary.distinct` is
`COUNT(DISTINCT content_hash)` only when every image of the run is hashed,
and the UI and the CLI say "only N distinct" when it is fewer than made.
The premise - bit-determinism through torchao's fp8 kernels with model
offload moving components mid-forward - was measured on 2026-09-08 rather
than assumed: the same request twice on FLUX.1 Krea dev is the same hash,
as is a negative prompt the pipeline dropped against none. The companion is
`grid.duplicate_count`: `GridPreview.duplicates` and the CLI's dry run
count the cells whose *applied* key repeats an earlier one (a
negative-prompt-only variable on klein, a CFG axis under the threshold),
compared through `backend.applied()` so the capability flags decide. Refine
cells compare their integer schedule start, not the raw strength, only in
this advisory; resume and run ids keep the requested strength. The
cells are still rendered as spelled - dropping them would leave a `{avoid}`
axis with one cell of three and a sheet unable to say why.

## Query indexes and `top_runs` CTE

`backend/storage.py` defines `_QUERY_INDEXES`, adding 13 partial and composite
SQLite indexes (`idx_images_live_model_id`, `idx_images_live_fav_id`,
`idx_images_binned_id`, `idx_images_binned_cover`, `idx_images_seed`,
`idx_images_content_hash`, `idx_images_refine`, `idx_images_live_refine`,
`idx_images_ref_sparse`, `idx_images_edit_sparse`, `idx_images_detailer_sparse`,
`idx_images_tiled_sparse`, and `idx_images_spatial_sparse`) alongside the 6
base `idx_images_*` indexes in `_SCHEMA` (19 total). Both `_SCHEMA` and
`_migrate` apply them so existing databases gain them on open. In
`backend/gallery_reports.py`, the runs listing uses a `WITH top_runs AS ...`
CTE to select the newest runs before aggregating per-run statistics and
joining the first row. `tests/storage/test_query_plans.py` locks those SQLite
query plans against accidental full-table scans.

## Image lineage graph

`backend/lineage.py` traverses ancestors, descendants, and capped same-run
siblings of one gallery row (live or binned) in a single `storage._session()`
snapshot across `refine`, `inpaint`, `outpaint`, `tiled_refine`, `edit`,
`detailer`, `reference`, and `controlnet` edges, bounded by
`MAX_LINEAGE_NODES = 120` and `MAX_LINEAGE_SIBLINGS = 24`.
`GET /api/images/{image_id}/lineage` in `backend/api/gallery.py` returns
`LineageResponse` (from `backend/schemas/gallery.py`). The page renders it in
the Lineage tree dialog via `web/scripts/lineage.js` and
`web/styles/lineage.css` (covered by `tools/smokes/smoke-lineage.json`).

