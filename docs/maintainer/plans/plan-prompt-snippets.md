# Personal prompt snippets

**Status: done 2026-10-26** (`UI#11`).

`UI#11`, from [G6 of the 2026-10-24 review](../reviews/review-2026-10-24.md#g6-own-prompt-snippets).

## Scope and behavior

**Examples > Personal snippets…** adds no line, width or height to the
settings caption. It follows the authors' examples and remains available when
there are none. Its native dialog manages named pieces
of text. Each snippet names its destination, Prompt or Negative prompt. The
dialog offers Append (the default) and Prepend; it never replaces the box.
Insertion joins nonempty text with one newline and preserves the saved text
verbatim. It writes through `writeBox`, so one Ctrl+Z restores the box, and
notifies the existing preview, prompt analysis, tags and panel persistence.
A greyed or unsupported negative box refuses insertion with its reason.

Snippets are shared by tabs and checkpoint selections, stored server-side in
`auradream.snippets.json` beside the database and saved loader choices.
They are independent of gallery rows, bundles, model loading and the GPU gate.
The browser reads them on opening the dialog, not at page startup. Nothing is
saved to localStorage. The file is ignored by Git because it holds own prompts.

## Persistence and API

- `GET /api/snippets` returns the collection and its limits.
- `POST /api/snippets` creates one item; `PUT /api/snippets/{id}` updates it;
  `DELETE /api/snippets/{id}?revision=N` removes it. Each item has a random
  server-owned id, name, exact text, target and positive revision.
- An update or delete supplies the last read revision. A stale version is a
  409, leaving the newer item intact; the page asks to reload the list before
  discarding its unsaved editor. Atomic read/modify/write runs under a lock
  independent of the gallery, including across processes.
- Cap the collection at 100 items, names at 80 characters, text at 16,000
  characters and the serialized file at 8 MiB. Refuse unknown fields, targets,
  duplicate ids and malformed/newer files. Never replace an unreadable file
  with an empty collection. Report storage errors in the dialog.
- Writes use a same-directory temporary file, flush/fsync and atomic replace;
  failed writes leave the previous collection and clean their temporary file.

## Dialog and integration

Keep declarations in `web/prompt-snippets.js`, event wiring called explicitly
from `app.js` through `initSnippets()`. Use textContent for saved text and list
labels. The named native dialog contains a list, Name/Text/Target editor,
New/Save/Delete controls and Append/Prepend insertion. It stays open on a
failed request, retaining the editor. Close and native Escape restore the
connected opener without scrolling. The global dispatcher does not generate
under the dialog. Close the dialog before `rewriteBox`, which focuses without
scrolling before `writeBox` performs the browser's undo-aware insertion. The
native modal's inert page must not defeat that write.

## Verification

Unit/API checks cover CRUD, persistence isolation, limits, Unicode and exact
multiline text, malformed-file preservation, atomic failure, stale edits and
deletes, concurrent updates and cross-origin refusal. No model is loaded.
The browser smoke uses a scratch fake server to create/edit/select/delete,
reload the page, append/prepend with Ctrl+Z, refuse a greyed negative, preserve
panel height and contain the dialog at a narrow viewport. Run checks in the
root agent's serial verification window.

## Status

Implemented 2026-10-25 and checked 2026-10-26. The full integrated CPU suite
passes (3,721 passed, 5 skipped), and the isolated snippet/docs-map/smoke-runner
group passes all 35 checks. Ruff and changed-script syntax checks pass.

`smoke-snippets`, `smoke-animagine`, `smoke-ernie` and `smoke-inpaint` pass
serially on Chrome and scratch fake servers. Snippet coverage includes CRUD,
server persistence, concurrent stale edits, no-author-examples access, native
Undo for Append and Prepend, held negative insertion, modal keys and focus,
caption geometry beside ordinary/Tags/Expand controls at both 1400x900 and
400x650, and insertion into an offscreen prompt without page scroll.

A separate caption button added a row on Tags/Expand at 1400 px, so the final
entry is **Examples > Personal snippets…**, after the authors' prompts.
Author-example assertions identify those items explicitly. The native Undo
check also exposed a harness gap: Ctrl+Z now carries its physical Z key code.
Insertion uses the existing `rewriteBox` wrapper after closing the modal;
the shared write helpers are unchanged. No real model was loaded or downloaded.

## Addendum 2026-11-10: a third target, the grid's variables

`GEN#54`, from [R8 of the 2026-11-10 review](../reviews/review-2026-11-10-peers.md#r8-a-snippet-target-for-grid-variables).
A `name = a | b` block was kept only inside a saved setup, which restores
the whole composer with it. A snippet may now name a third destination,
**Grid variables** (`target: "variables"`), beside Prompt and Negative
prompt.

Behaviour:

- Insert writes the saved text into Grid search's Prompt variables box as it
  writes a prompt: Append (the default) or Prepend, one newline between
  nonempty pieces, the saved text verbatim, never a replacement. A variable
  is one line, so the newline join is what keeps two blocks apart.
- The dialog closes first, the Grid search fold is opened (a shut fold's box
  takes no focus, and a block written into a shut fold would not be seen),
  and the write goes through `rewriteBox`, so one Ctrl+Z restores the box.
  On the phone the box lives in More options, so that sheet opens first.
  The grid preview, the comparison preview, the variable chips and the
  remembered panel are told as typing tells them.
- The text is not parsed, by the page or the server. The grid's own preview
  reads the box afterwards and refuses what it always refused (a malformed
  line, an unused variable, more than its 2,000 characters), in its own
  words. Expansion, `CellKey`, run ids and saved records are untouched: a
  snippet is text typed for you.
- The placeholder still has to be in the prompt. A variables snippet does
  not write `{name}` anywhere.

Storage and portability:

- The sidecar and the portable document keep version 1; `target` gains one
  value. Names collide per target as before, so a Prompt and a Grid
  variables snippet may share a name, and an import's Replace only offers
  snippets of the same target.
- A build from before this addendum refuses a sidecar or an export file
  holding a variables snippet whole, in its usual words, and leaves the
  file unchanged. Nothing is dropped or retargeted on either side. Files
  without one read as they did, with the same digests.

Cut, as the review records: resolving a bare `{name}` on the server from the
saved snippets, and style templates with a `{prompt}` slot. No variable
library, no per-line picker, and no insertion into a saved setup.

Verification: `tests/test_snippets.py`, `tests/test_snippet_portability.py`
and `tests/test_api_snippet_portability.py` gain the third target (CRUD,
export, round trip, per-target collisions, an unknown target still
refused); `smoke-snippets` appends and prepends a block into a shut fold
with Ctrl+Z, and checks the grid preview read it; `smoke-phone-dialogs`
checks that the phone's More options opens for the box on one history entry.

Built 2026-11-10 as written. The three test files pass (170 tests), and
`smoke-snippets`, `smoke-phone-dialogs` and `smoke-snippet-portability` pass
on Windows against scratch fake servers. No model was loaded.
