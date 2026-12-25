# Design notes — UI layout and viewer

[All design notes](../design-notes.md)

## Per-control defaults and Reuse

`mu` is part of the reproduction set, so `ImageRecord` carries it and the UI's
Reuse restores it. `/api/status` defaults are applied **per control**: each
of steps/CFG/mu follows the profile until the user touches *that* box
(`owned` in `web/scripts/state.js`) — `describe()` reads CUDA memory and can answer
minutes late from behind a load, and one flag for all three, wired to Seed
as well, used to freeze the panel at the fallback's 28 / 3.5 on a Turbo
server because the user pasted a seed in the first two seconds. Reuse owns
all three. Its button warns before the click, and the panel keeps an explanatory
note after the click, when the record's checkpoint is not the one the server is
running: steps, CFG and mu are checkpoint-specific. An empty
Steps or CFG box is sent as *absent*, which the schema fills from the
profile; `+''` is 0, and 0 is a valid CFG that generates unguided. Reuse
does not carry a record's variables: it fills an editable panel, and what
Generate then makes is a new image from `/api/generate`, which records none.
A comparison version's name rides the two reproductions, Re-render and the
CLI's `--from-image`, not Reuse. A refine pass is the Refine dialog's, not
the panel's (see "The refine pass"): Reuse on a refined record asks
`GET /api/images/{id}` for its source and opens the dialog on it with the
pass as it ran, and only when the source has gone does it fill the panel -
its prompt and sampling, at the panel's own size, with a note saying the
pass cannot be made again. The dialog fills its own boxes; nothing of the
panel's `fillPanel` is shared with it.

Reuse of another checkpoint's record writes its Mu only where Mu applies, as
it writes True CFG only where that is a knob (2026-10-05). On Anima the
greyed Mu box had shown the record's 0.8, `collect()` sent it, and the panel
remembered it; a Mu on the row then claimed a shift the schedule never took.
Now neither `collect()` nor `gridPayload` sends a greyed Mu box or axis, as
with the LoRA weight, and the note asks to check "the steps and CFG boxes"
there, not a Mu that is not on offer.

**A pass's Reuse lookup owns its opening (2026-10-28).** Looking up a pass's
source can answer after another Refine dialog was opened or the composer was
edited. The lookup keeps one page-local request owner, its raw composer and
model/server/view context, and an abort signal. A newer Reuse, direct Refine open or
Reset retires it; meaningful composer edits retire it through the existing Undo
sync. Obsolete success, missing-source fallback and errors do not overwrite the
newer work. A still-current missing source retains the existing panel fallback,
including its Undo and unchanged size. The request releases its own token before
the deliberate open/fallback, so normal actions do not cancel themselves.
[The dated review](../maintainer/reviews/review-2026-10-28-reuse-pass-opening.md) owns qualification.

**Reuse can be taken back.** It replaces the prompt, the negative, the seed,
the size, steps/CFG/mu and the references and adapter in one click, and it
used to do so over a half-written prompt with no word: the boxes were
assigned `.value`, which empties a textarea's undo history (and in Chromium
a later Ctrl+Z could splice the old text into the new, which `persistPanel`
then remembered). `fillPanel` now writes both boxes through `replaceBoxText`,
as Use and Apply do, so Ctrl+Z walks back through them, and still
synchronously - the references are in place when Reuse returns. Before it,
`reuseIntoPanel` keeps `panelState()` - the object the panel persists - with
the raw steps/CFG/mu/true-CFG values and the `owned` flags beside it, and its
note opens with "Settings from #N loaded - your prompt was replaced." (the
last clause only when there was other text) and an **Undo** right after that
first sentence, which puts all of that back, the boxes again through
`replaceBoxText`. The note stays in the panel's line, where Reuse sends the
user; whatever else it has to say - the checkpoint-mismatch sentence, kept,
and the rest below - follows the Undo, so the action is on the note's first
lines, the ones in sight where the window shows the prompt and only the
start of the note. The note also says what `fillPanel`
could not carry, since a dropped reference renders a plain text-to-image
that looks like a success: references on a checkpoint that takes none,
and - found by asking, after the synchronous fill - an adapter the LoRA box
does not offer (the reason is `/api/loras`' own: a misfit's `detail`, an
installation that cannot load adapters, or a file no longer in the
directory) and a restored reference the server answers "unknown image" for,
which is then dropped. Only that answer drops one: a passing failure must
not take a live reference out. A reference deleted from the gallery while
the Undo is still on offer leaves the Undo's copy of the panel too
(`forgetImages`), or the Undo would bring back a chip the submit refuses.
The Undo is on offer only while the panel holds what the Reuse left there
(`reuseNote.after`, compared by `syncReuseUndo` on every `persistPanel`):
the first change - typing, Ctrl+Z, a seed, a preset, an Example - takes the
button and leaves the note's sentences. It used to stay through anything, and
the integration review pressed it after typing, a new seed and an Example
pick: all three were thrown away, the seed beyond Ctrl+Z's reach, and the
note said the panel was as it was - while the Example's own Undo, which
goes once its box changes, showed beside it with the opposite meaning. So
the page has the Examples' rule for both and one Undo on offer at a time: an
Example retires a Reuse's, and a Reuse an Example's (`dropPromptUndo`). A
reference dropped from what the Reuse left - deleted, or answered "unknown
image" - is no change of the user's, and comes out of `after` as well. A
Reset takes the note's words too, Undo or none, while they are still what
the line says (`clearReuseNote`, from `resetPanel`; `reuseSaid` is the note's
first sentence): once Reset's own note moved to the prompt box, "Settings
from #N loaded - your prompt was replaced" had stood over the emptied panel
(2026-10-05).
Both boxes are written through tags.js's `writeBox`, the page's one
whole-box write (`rewriteBox` focuses the box without a scroll first).

**Where Reuse leaves the page** is `revealReused`'s: the prompt's field,
label and all, in sight under the topbar, and the user's place in the
gallery kept wherever that allows. It used to scroll to the top of the page,
which beside the gallery threw that place away for nothing; then to the
prompt with `scrollIntoView({ block: 'nearest' })` when the prompt was out
of sight, which left it under the sticky topbar on one column and, beside
the gallery, scrolled a page whose stuck panel does not follow a page
scroll - 600 to 750 px of gallery lost at 1400x900, the prompt still out of
sight. The browser's own scroll to the focused box was no better:
`replaceBoxText` focuses the box, and the browser scrolled the page as
though a stuck panel moved with it (half a screen at the page's end), or
not at all for a prompt focused already. So `fillPanel` and the Undo focus
each box with `preventScroll` first (`rewriteBox`), and once the note is
written - the panel at its final height, placed at once rather than after
the frame - the panel is moved, not the page (`revealInPanel`, see "The
settings panel's sticky top"). Only where it cannot be - a one-column page,
or a panel at the page's end, which a sticky top cannot push down - does the
page move, as far as puts the panel where it rests, smoothly unless reduced
motion is asked for. Then, if the Undo is below the window, a stuck panel
goes up to bring it into sight, but only as far as the prompt's field stays
clear of the topbar (`showUndo`, after the smooth scroll ends): at QHD and
at 125% both fit; at 1400x900, a four-line mismatch note included, they do
not, and the prompt is what Reuse is about - Ctrl+Z in it still gives the
text back. `smoke-delete.json` holds all four: the page unmoved
mid-gallery with the prompt focused already, the page's end, one column,
and the Undo in sight at 2048x1040 at 125%. The lightbox's Reuse closes the
lightbox first: a modal dialog keeps focus to itself, and `replaceBoxText`
needs the prompt focused.

## Load settings from PNG

The Windows and WSL galleries are separate, a backup is a folder of PNGs,
and every other tool's PNG carries an A1111 'parameters' line - yet the
page refused any file dropped on it (dropEffect `none`), and only the CLI's
`--from-image` could read a PNG, and only this app's (2026-10-12 review,
F4). Now a dropped or picked PNG fills the panel.

**The image never leaves the browser.** The page walks the chunk headers
itself (`pngTextChunks`: tEXt, zTXt through `DecompressionStream`, iTXt)
and posts only `{name, chunks}`. Uploading the file would have been less
page code, but it is megabytes the server would hold for nothing, an
upload path that is not the gallery's, and the first step towards
"import a photo as a reference" - U61 B, deferred at the time and built as
the separate Gallery import action in `GEN#8`. In Load settings from PNG the
picture is never stored, never in the gallery and never a reference, and
the route's body is capped at 1 MiB of text (a settings record is a few
kilobytes; a ComfyUI graph, read only to name it in the refusal, rarely
past a few hundred).

**The server decides, through what already decides.** `--from-image`'s
reading moved into `png_settings.py` (pure, like `metadata.py`, so the CLI
still imports it before `apply_env`), and `backend/api/png.py` builds a
`GenerateRequest` from it and answers it after `backend.applied()` on the
running checkpoint: the profile fills what the PNG does not say, a size a
direct render does not take is left with its reason rather than refused
whole, and what `applied()` drops - references, an adapter - is said in a
note. The page adds nothing of its own beyond the file's name, the
panel's seed where none carries, and the panel's steps, CFG, true CFG and
Mu: for another tool's PNG those stay the panel's, so the request is built
with them and `applied()` judges what Generate will run. Built with the
profile's instead, a Turbo panel at CFG 4 was told its A1111 negative
"does not run here" while the box, judged at 4, ran it (fixed in review).
It sends the text of the keywords the server reads and only the names of
the rest: an XMP packet or a long comment beside a settings block had
taken the body past the 1 MiB cap and refused a PNG whose settings were
a few hundred bytes.

**It is a Reuse.** The answer is filled in through `reuseIntoPanel`, with a
name ("Settings from lighthouse.png loaded") and, for another tool's PNG,
`sampling` off, so everything Reuse learned applies unchanged: `writeBox`
and Ctrl+Z, the note's Undo and its retirement on the first change, where
the page goes, the other-checkpoint sentence (only where the record names a
checkpoint of this app's), the LoRA box's `/api/loras` reason. One
difference is the negative prompt: `applied()` drops one that would not
run - an A1111 negative on Turbo at CFG 0, say - and the gallery's records
never hold one, but a file's text is all the user has of it. So the
answer carries the PNG's own `negative_prompt` beside `settings`, the box
keeps it greyed as it keeps a typed one, and a note says it does not run
at these settings.

**Ids from a file are another gallery's.** A record's references and
refine source are gallery ids, and a PNG from WSL's gallery or a backup
names ids that here are other pictures. A reference carries only where
this gallery's live row under that id has the decoded-pixel hash and size
the record's `reference_sources` gives (`storage.image_provenance`, written
for PNG recovery); otherwise it is left out with a note. A refine pass is
the Refine dialog's, made from its source in a gallery, so a file's pass
fills the panel as a direct render at the panel's own size - what Reuse
does when a pass's source has gone.

**An A1111 block gives the prompt, the negative and the size, nothing
mapped.** It is parsed as A1111 parses it (`parse_parameters`, its own
regex and line rule), and Steps, Sampler, Schedule type, CFG scale, Seed and
Model are read only to be named: another sampler on another checkpoint
does not make the same picture from the same numbers, and a table from
"DPM++ 2M Karras" to a scheduler here, or CFG 7 on SDXL to a Krea 2 CFG,
would be one this app invented. The panel keeps its own steps, CFG and
seed (`sampling` false), and the note lists the rest as "Not read". This
app's own PNGs carry a 'parameters' line too; the `auradream` record
wins over it.

**Where the button is.** The drop is the main way in; the keyboard needs a
control. The prompt's caption, beside Reset, was the first choice - both
act on the whole panel - but at the 330 px panel it wrapped Reset onto a
second line wherever Tags or Expand is shown (Animagine, ERNIE), moving
the prompt box once the status arrived. A line above Generate would push
it below a 900 px window, which the Output caption was hidden to prevent.
The panel's last line, after LoRA, came next, and review found the note
moved it: Reuse writes into `#error`, above it, so a picked load pushed
the button 206 px down, past the foot of a 2560x1305 window that does not
scroll, and a second pick needed a scroll to find it. So "Load settings
from PNG…", with "or drop a PNG on the page" beside it, sits under
Generate directly over `#error`: the note grows the panel under the
button. Only a job moves it, as it moves the run hint, and Reuse's own lift
of a stuck panel to show the note's Undo (20 px at 1400x900). Not between
Generate and `#progress`, where the run hint would part from Generate and
a job's bars come lower. The drag outline is a pseudo-element over the
window that takes no pointer, so nothing moves under it.

**A drag from the page is not a file.** Chromium lists 'Files' among the
types of an `<img>` dragged from the page itself, so a gallery card
dragged onto the panel - perhaps in the hope of a Reuse - outlined the
window and was then refused as "a .webp is not a PNG". The page notes a
drag that starts on it (`dragstart`) and treats it as before the feature:
no outline, no drop. `draggable=false` on every card would have done for
the gallery but not the sheet, the strip or a link; the flag covers them
all. It clears at `dragend`, at the drop, and at the next mouse move,
since a card the gallery re-renders mid-drag sends its `dragend` nowhere
the document hears.

## Prompt labels on the sheet

Mixed-size grids and crop anchors are specified in the
[size/crop plan](../maintainer/plans/plan-size-axis-crop-anchor.md). Sizes are explicit pairs
crossed inside each seed and prompt, with per-size Resume and history. One
shape key extension carries size and crop together; the legacy hash path
remains for uniform centered runs. An anchor is a setting of an ordinary
Refine, carried with its source and dropped with it. Center's old rounding
and pixels remain the reference. A sheet can lay out Size or Crop, and a
spanning source thumbnail appears only when every displayed pass keeps the
same rectangle; otherwise the sheet says to open an image for its exact
source comparison. CPU tests, synthetic browser geometry and export-pixel
checks are recorded in the plan; model quality and GPU measurements remain
the card's to establish.

The contact sheet's axes gained **Prompt**, whose labels are only the words
that vary across the run (`promptLabels` in `web/scripts/sheet.js`): a column header
repeating the forty words every cell shares is unreadable. Equal word counts
let the differing positions be picked out exactly; a `none` makes one prompt
shorter than its neighbours, and then the shared head and tail come off
instead. Pins address their values by position, because a shortened label is
not something that round-trips back to the prompt it came from.

Successive edits of one prompt defeat both: different word counts, and a word
added at the front keeps every head and tail, so six iterations of a portrait
labelled themselves with three clipped openings, five of six columns alike.
Where the two paths leave labels repeated or longer than `LABEL_CHARS`,
each prompt is labelled by its edit against the oldest (`promptEdit`, over
`promptChanges`, the critic's exact diff): `+, film grain`, `−golden +blue`,
runs of edits joined by `…`; the oldest keeps its own words. That needs the
prompt axis in the order the prompts were written, so `sheetValues` orders it
by oldest image as it does a variable (alphabetical put `35mm photo, …`, the
newest, first). On screen a label is whole - a heading wraps to three lines
and its title is the full prompt - where a 540 px column used to show 44
characters; `clip` stays for a line of fixed width: a pin's option, the note,
the export's canvas. Each edit is a diff, quadratic in the prompt's length, so
the edits stop at `EDIT_LABELS_MAX` (64) prompts - past that the labels are the
varying words, as before - and the labels of the last prompt list are kept
(`promptLabelMemo`) for the redraws a pin, an axis, a star or a delete asks
for: a typed search over a thousand 250-word prompts took 600 ms a redraw.

A comparison's `var:variant` axis reads as the prompt check names its
versions (`VERSION_NAMES`: Original, Reordered, Rewrite, Your version) under
the axis label Version, on the sheet and in its export, where it read `variant
yours`. The stored labels are untouched - they are what `stats --by variant`
groups by - and a label the map does not know reads as written. Where each
label names one prompt (`versionPrompts`; where one names several, Prompt is
kept as an axis instead), a version's row head carries the whole prompt as its
title and, under the name, its edit against the original, up to 80
characters: four 400-character versions open with the same words. A version
that keeps the original's words and only moves some - the critic's Reordered -
says `same words, moved: soft light` (`versionEdit`), each moved run once from
the added side: as an edit it read `+soft light, … −, soft light`, every moved
run twice.

**An XML version is read by its blocks** (2026-10-05). A NewBie version that
moved a whole block read as the words of every tag in it ("same words, moved:
character_2 … kasane_teto … pink_hair …"), and as an edit label the oldest
prompt was the whole XML clamped to its opening tags. `blockMove` finds each
prompt's top-level blocks as the critic does (`xmlBlocks`); its `XML_BLOCK` is
`backend/critic/reorder.py` `_XML_BLOCK` with Python's Unicode `\w` written out as `[\p{L}\p{N}_]`
under the `u` flag, since JavaScript's `\w` is ASCII alone, and
`tests/prompt/test_critic_reorder.py` reads sheet.js and holds the two equal. Where a version
is the original's blocks in another order, nothing in them changed and the text
between them the same gap by gap, it names the move by tag - concatenating
that text had let loose text moved past a block pass as a block move. One
block taken out and put back elsewhere reads "`<general_tags>` first",
"`<character_1>` last" or "`<character_2>` before `<character_1>`", naming the
block that went earlier where either of two could be named; anything else
reads as the new order, cut between two tags within the row head's 80
characters (`tagLine`), where four blocks' order had been cut at its 80th
character, inside a tag. `versionEdit` says "same blocks, moved: …" (or "same
blocks, in the order …"), `promptLabels`' edit fallback labels such a prompt by
its move, and the oldest by its blocks' order where every other prompt is a
move. Any other edit reads as words, as before.

**Iterations on random seeds share no seed**, so the sheet can show them only
as a diagonal, or with the seed pinned to one image ("1 of 6 loaded"). Where
the Prompt axis varies and every image has a seed of its own (`ownSeeds`), the
note says so and points to Check's Compare on the same seeds (`OWN_SEEDS`,
ahead of a `sheetNotice`). Variable and variant grids share seeds by
construction and never get the clause (U72's recommendation item 5, which the
2026-10-04 record had called out of scope; built 2026-10-05).

## The lightbox zooms

**Review actions, 2026-10-18 (`UI#5`, `UI#10`).** R dispatches the
current image's Refine button, with the same typing, modifier and overlay
guards as the other image keys. It takes the key's default action before
opening Refine, otherwise Chromium types R into the newly focused Strength
box. Download sits beside the zoom controls so the narrow action row keeps
its height. It fetches the existing full-size PNG unchanged, captures the
record at the press, and names it `<id>-<short-model>-<seed>.png`. A failed
fetch stays in the lightbox, a retry clears its own error, and walking while
it is pending never downloads another image under the captured name.

**Copy feedback belongs to the inspection, 2026-10-29 (`UI#30`).** Copy prompt
and Copy seed are reported Often (J1). Their captured payload was already
correct, but a clipboard promise could finish after a walk or reopen and
write into the shared lightbox stage's new message area. Even a completed
copy note survived a walk. A copy now owns only its original host and the
inspect session at the actual press; same-record background redraws retain
it, while an image change, close or fresh open retires it. The latest copy
press per host owns completion feedback. A saved text-node identity lets
retirement clear its own note while preserving a newer unrelated message
with even identical words. Card refusals remain local without mirroring
into another modal image. Writes still start once in the original click,
without retry, preflight await, payload changes or altered PNG promise
handoff. The dated copy-feedback review separates synthetic ports/fake UI
qualification from real clipboard permissions and integration.

**The lightbox zooms, and the view carries across cells.** `lbView` in
`web/scripts/lightbox.js` is a scale relative to fit plus a pan, never below fit or
1:1, whichever is smaller, kept across records whose shape agrees, so the
arrows compare the identical crop at the identical magnification down a
steps or mu axis - and, since 2026-10-04, between a pass and the source it
was scaled up from, which share a shape and not a size. "Agrees" is a ratio
within 1% (`lbView.aspect`), not a key: the 16-pixel grid puts 2048x1152
and 1360x768 apart in the third decimal, where both rounded keys tried for
it broke; a carried scale is clamped to the new record's own floor and
ceiling. The floor used to be fit: on a 2560x1305 screen every preset up to
about 2 MP fits larger than 1:1 (a 1 MP square at 124%), so the 1 key, the
1:1 button and the double-click all did nothing on a default-size image,
and a sharpening sweep was judged through a 1.1-1.65x upscale. The zoom
line tests 1:1 first, then fit, then a plain percentage - a wheel stop
between the two is neither - and a double-click goes back to fit from any
other scale, a 1:1 below fit included. The image is laid out with explicit
width/height/left/top inside a `flex: 1 1 auto; min-height: 0` stage - not a
CSS transform, which can composite a fit-size texture and scale it - and
1:1 divides by `devicePixelRatio`, or Windows scaling makes it a 1.25x
resample, exactly the smoothing a sharpening sweep is judging. The wheel
listener is non-passive; the zoom keys sit below the `input, textarea`
guard, and below one for modifiers, so Ctrl+F and Ctrl+plus stay the
browser's. A click on the stage beside the image closes the lightbox only
at or below fit: zoomed, the stage is a pan surface and only Escape or the
cross close it. Below fit that close waits out a double-click
(`lbCloseTimer`): the picture is smaller there, and the double-click that
gives fit back can start on the backdrop. Where a press landed is read on
`pointerdown` and kept in `lbDrag`, and the double-click handler is the
stage's and hit-tests the picture (`elementFromPoint`, which honours the
comparison's clip-paths): the stage takes pointer capture on press, and from
then on every event of that pointer - `pointerup`, the `click` and the
`dblclick` made from it - targets the stage whether the mouse is over the
image or not. Testing `e.target` on the way up closed the lightbox on a
single click of the image, and a `dblclick` listener on the image never
heard one; `tools/smokes/smoke.json` clicks and double-clicks the image for both.

**A pass is compared with its source in place.** The only question a pass
asks is whether it improved its source, on detail, at a strength of 0.1,
and no route showed the two at one crop: the source was seldom next to its
pass in a strip, a step between them reset the zoom, and the viewer had
replaced it with the pass. On a record with `refine`, S (or Compare with
source, with its two mode buttons) lays the source under the pass and shows
it left of a divider (swipe), or beside it (side by side: each half fitted,
showing the same crop, the halves inside the arrows - `lbNavRoom`, measured
off the circle as drawn, once per `layoutLightbox` and before its writes,
since the wide tier's circle is 52 px and a constant written for the 40 px one
put the halves under it - whose circles had sat over the source's left edge
and the pass's right one), on the one `lbView`, through the same explicit
geometry. The source is fetched by id once a session (`lbSources`; a strip
that holds it already is looked in first) and drawn as `refine.fitted`
cropped it - `refineKept`'s arithmetic places its whole picture so the kept
part lands on the pass's box, and a clip-path cuts it to that box, its half
and the divider - so a reshaped pass is compared with what it kept.
Switching between the one view and the halves keeps the magnification and
the centre (fit stays fit), so a 1:1 stays a 1:1. A step to another image
ends it, its mode kept; a re-render of the same image (a star, a status)
does not. Where the source has gone (`refine_missing`, or the fetch's
"unknown image") the controls stay, `aria-disabled`, saying so. The divider
is dragged (a press on it is not a pan) or moved by its arrow keys, which it
takes before the lightbox's walk does; hidden with the focus in it - S
pressed there - it hands the focus to the toggle, not to the top of the
dialog.

**Comparing several passes, the arrows swap passes.** A Compare 3 run makes
three passes of one source, and the question is which of them improved it
most. The arrows moved the divider (the drag had left the focus on it) or
walked to the next image and ended the comparison, so each pass took a walk,
an S and the divider set again. Now, comparing, ← → go to the next pass of
the same source in the strip (`stepPass`), wrapping round and skipping the
source, with the comparison, its mode, the divider's place and the focus
carried, so the three are flipped at one crop. The divider keeps keys of its
own: Shift+← → from anywhere (`nudgeSplit`), and on the focused slider
Shift+← →, PageUp/PageDown, Home and End, its `aria-keyshortcuts` and title
naming them, since a screen reader user on a `role=slider` expects the
arrows there and is told otherwise. With one pass in the strip nothing
changed: the arrows on the divider move it and elsewhere walk. Shift+← → is
2% wherever it is pressed: it was first 10% on the focused divider with one
pass and 2% off it, so the same keys moved it by five times as much after a
drag as after a click elsewhere. PageUp/PageDown is the bigger step.

The keys line named S on a pass, and only there (`lbKeysLine`; on every
image since the comparison across CFG, below), and the toggle
carries S by the shortcut hint's own rule (the `::after` Generate's
Ctrl+Enter uses): with S only in its title and `aria-keyshortcuts`, and the
always-visible keys line not mentioning it, it was found only by hovering
(U3's letter). Each key is bound to its action - no-break spaces, a word
joiner in +/− - so the line breaks only after a ·: the pass's longer line had
split "+/" from "−" at 1400 px. The Refine dialog's passes strip and a pass's
Compare with source in the result column (The results viewer) open the
lightbox with the comparison on (`toggleCompare` after the open), since
judging the pass against its source is what both are opened for.

**Any image is compared across CFG** (2026-10-10). The swipe was built for
one question, whether a pass improved its source, and only that: the
controls existed on a pass alone, the partner was always `rec.refine`, the
labels said source and pass, and a step to any other image ended it. A CFG
sweep asks the other question the swipe is good at - what did CFG change,
at one crop - and its cells were walked one image at a time, the zoom kept
but the eye left to remember the last picture. Now `lbCompare.kind` is
`'source'` or `'cfg'`, and an image is compared with another that differs
from it in CFG alone (`web/scripts/lightbox-cfg.js`): the sheet's own test of "same
settings" with CFG and True CFG skipped (`sameExcept`, so the two cannot
drift), split by True CFG where it is a number of its own, one image a CFG
value, sorted. That ladder is presentation over records the server already
decided, so there is no route: the page's own strips first, then a
gallery search 200 ms after the image lands, as the passes' count is asked,
read on by its id cursor for up to five pages.
The search is narrowed to the seed, size, steps, refine source, mu and
LoRA, in the checkpoint's exact scope: a seed reused for hundreds of
prompts would otherwise fill the page with images the filter throws away,
and a full page says the ladder "may be incomplete". A seed past 2**53 (a
grid's `seed + i` at the top of the range) cannot be written exactly from a
JavaScript number, so the run is asked for instead; separate Generates are
reached through the seed, which is why the run is not asked for always.

The lower CFG is always on the left. The comparison first kept the image in
view under the partner, and stepping up the ladder put the higher value on
the right while the lowest image, its partner the one above, put the
higher value on the left: a reader had to check the tags to know which
side was which. The layers trade places instead (`lbSwapped`): the image in
view goes in the first port, and the partner's layer is cut to the right of
the divider. The tags, the divider's name and its value say the CFG.

The arrows step only within what they walk. Images the gallery's answer
brought are partners - Against offers them, the default neighbour may be
one - but never a step, and `lbList` is never replaced or added to: a
splice into the strip, or a copy of it, changed what ← → walked after the
comparison ended and what the counter said. At an end the press stays and
says why rather than walking off and ending it: the ladder is ordered, and
passes wrap only because they are not. Where the strip holds no other value
either way the arrows walk, as with a lone pass. The sheet's Swipe CFG
therefore opens the lightbox on the cell's own ladder as its strip, so its
whole row (or column) is a step away; it is drawn only where CFG is laid
out, as the axis pickers list only what varies.

The box is on every image from 901 px, its controls held with the reason
while the gallery is asked ("Looking for other CFG values of #N…") and
where there is nothing ("No other CFG value of #N at this seed, size and
settings"), and S is on the keys line everywhere, since it does something
everywhere - compares, or says why not. A box that appeared when the answer
came would have grown the column under the pointer; with the box always
there, its note first and the column pinned to the bottom, an answer, a
note or a press moves no button. Under 901 px the box is a row under the
stage, paid for by the picture and the facts' letterbox: a square picture
at 600x900 kept 77 px of letterbox where it had 126, and lost its last
facts. There the box is drawn only where the page's own records give the
image a neighbour, decided when the image is drawn and kept until another
is, never on the answer.

A review after it landed found four things the first version said or kept
wrongly (2026-10-10). Swipe and Side by side, now shown on every image, were
held on a plain Generate with no CFG neighbour with no reason in their
titles - Swipe had none, Side by side kept a description of a comparison
that could not start - so they take the held reason as their title and get
their own back when pressable. The ladder was one page of 200, and
"No other CFG value" was said outright where that page was full: a seed
kept fixed across a few hundred prompts at one size filled it with the
other prompts, and an image whose CFG neighbour was older was told it had
none. The page now reads on by the id cursor for up to five pages, and
where even that is cut short the held reason says how far it looked ("in
the newest K at this seed and size: more may be in the gallery"); the
search was not narrowed by prompt words, which the grammar matches by FTS
and would not match exactly. An answer on its way was dropped when a job
landed a value it would have held only if it was still the latest asked;
walking on to another seed let it be cached for the session, so every
query on its way is tracked and marked stale (`lbLadderFlights`). And the
sheet's Swipe CFG was held by a grouping that left True CFG out where the
press's ladder keeps it: a CFG x True CFG grid with cells missing showed a
pressable button whose press said its own pressable title as the error.
The hold now asks the press's question within each group.

The plan had a second group, images with the same seed whose CFG differs
and which also differ in steps or mu, offered under Against. It was left
out: the narrowed search does not bring them, so the group would have
depended on what the page happened to hold, and a pair that differs in two
settings is not a CFG comparison.

Against was the one control in the column left to the browser (2026-10-12):
19 px of 13.3 px type beside 30 px buttons at the label's size, so it is
drawn as they are. And ← → on it were the lightbox's: on Windows a closed
select changes on them as on ↑ ↓, and the press walked to another image
under the focus and rewrote the select instead. The keydown leaves them to
a select. Under 901 px the head shrinks to its content, and the counter met
Close with no gap - Close has the focus on open, so its ring covered the
counter's last digit; the head has a gap of its own now.

**Steps are compared the same way** (2026-10-22). A steps grid is the other
sweep the comparison was wanted for, so the ladder became an axis
(`LADDER_AXES`): CFG's skips CFG and True CFG and keeps its echo filter,
steps' skips Steps alone, and each is its own `lbCompare.kind`, with its
own Compare button, step buttons and words; the frozen ladder, partner,
divider, Against, deletion and catch-up handling are the one code path.
The two Compare buttons share a row, so the column grew by the step row
alone (34 px at 1400x900, where 180 px were free above the box). The
first version asked the gallery once for both ladders, dropping `steps:`
from the query, to save a request per image; a review found that a seed
kept across a steps sweep then filled the five pages and pushed an older
CFG neighbour out of them, where the steps-narrowed query had found it.
Each axis asks its own query again - CFG's with `steps:`, steps' with
`cfg:` - both after the one 200 ms wait. Against lists one axis at a time,
so a held step's "pick it under Against" says to turn the other
comparison on first where Against lists the other axis, and under 901 px
Against is drawn only with its own axis's part. S stays the pass's or CFG's:
one key cannot toggle two kinds, and CFG's was there first. Swipe steps on
the sheet mirrors Swipe CFG, drawn where Steps is laid out.

**The zoom is said once, the readouts only when they change** (2026-10-05).
`#lb-zoom` and `#lb-count` were polite live regions rewritten on every layout
and render: ten wheel notches 60-120 ms apart queued ten announcements
("151%" … "800%"), and F rewrote "fit · 124%" and "10/19 · #12" with
themselves, which a screen reader says again. Both are written only when
their words change (`writeZoom`). The readout on screen is `aria-hidden`;
what is said is its visually hidden copy `#lb-zoom-said`, written 400 ms after
the last change - a wheel's burst, a resize, a step to an image of another
size - so a burst ends in one announcement, or at once for a zoom asked for
by a key, the Fit or 1:1 button or a double-click (`sayZoom`), one per press.
`closeLightbox` empties all three, so a fresh open still says its position
and zoom.

**Side by side stacks where that shows the picture clearly larger.** On a
portrait window under 901 px, left and right halves gave a 1024x1024 pass and
its source 213 px each of a 549x626 stage ("fit · 21%"), and a 1344x768 pass
213x121; one above the other gives them 309 and 433x247. A first version
stacked wherever the stage was taller than wide, which shrank a portrait pass
from 213x372 to 177x309, and decided on the stage the facts had left, so a
landscape pass's facts were given the room of stacked halves, the stage left
was wider than tall, and the halves were drawn left and right at 213 px over a
blank band. `lbStacked(rec)` decides once per layout, on the stage with the
facts at six lines (`lbBaseStage`), before `lbFactsRoom` takes the letterbox,
and both use the answer. It stacks only where the window is under 901 px or
the stage is taller than wide, and only where stacked halves fit the picture
at least an eighth larger than left and right (`LB_STACK_GAIN`). The gain is
asked because stacked halves take the stage's height, which is the facts'
letterbox: with "larger wins", a square pass at 800x900 stacked to gain 15 px
a side (313 to 328) and lost every fact under Size (room 351 to 0), and a 7:4
pass at 900x700 gained 36 px for the same loss. A landscape stage from 901 px
is always left and right: a 16:9 pass at 1400x900 would fit 749x428 stacked
against 464x265, but that would change the QHD layout side by side was
designed for. The split can therefore differ between the records of one walk
(at 600x900 a square or landscape pass stacks, a portrait one does not). Each
half is the stage's width less the arrows' room and half its height less the
gap, and every reader of the ports takes a port's `y` as well as its `x`: the
picture's box, the clip to its half, the names (the pass's at its own half's
top), and the wheel's point (`stagePoint` takes the half whose centre is
nearer). The mode keeps its name, and its title says which way a press puts
the halves, before the press as well as after it (`lbStacked`, decided for
any pass, compared or not): before the press it said "left of the pass"
where the press stacked them (2026-10-05).

The layout also runs again on the stage's own resize (a ResizeObserver in
app.js), not only the window's. Under 901 px a line in `#lb-error` (Use
seed's, a delete's) is a row of its own that took 30 px from the stage, and
the picture laid out before kept its height, its foot cut off under a readout
still saying "fit". The observer cannot loop: the layout writes the facts'
room only when it changes (`lbFactsRoom`), from the stage as it would be with
the facts at six lines.

**The controls are beside the stage, not under it.** The dialog is a row:
`.lb-main` (the stage and its arrows) and a `.lb-side` column (280px;
340-400px from 1800 px, `--lb-side-w` with the wide tier's other widths) with
the cross and the counter, the prompt and the facts, the error slot, the
comparison, the keys line, the zoom row and the buttons. They used to sit
under the stage as a meta line and a row of buttons, which cost it around
150px of height on a 900px screen - and the screen is wider than it is
tall while most images are not, so height was the axis nearly every fit was
bound by; a square or portrait picture is still bound by the height, so the
wider column costs it nothing, and a 16:9 one about 3%. In the column the
prompt and facts scroll (`flex: 1 1 auto; min-height: 0`) and the controls
are pinned to the bottom, so Star and Delete are where the mouse left them
from one image to the next however long the prompt is; `#lb-close` carries
`autofocus`, or `showModal()` would focus the first control in the tree,
which is now an arrow. The facts are a list (`factsList`, a `dl.facts` any
view of one image can use): a row a fact, where a 12 px line of commas
buried the seed and left out the negative prompt its True CFG applied to,
the date and the run. The source, each reference (numbered as the panel's
chips are, with "Use these references") and the run are buttons: the first
two open that image with this one after it, so → comes back; the run opens
as the card's ⊞ does. In the lightbox the Seed row also has Use seed
(`factsList(rec, { useSeed: true })`, 2026-10-05): the lightbox is where
older images' seeds are browsed, and keeping one had meant a full Reuse or a
copy by hand. It is said in the lightbox's own line, not the panel's `#error`,
which is under the dialog and may hold a job's outcome, and taken back once
another image is drawn (`lbSeedNote`): stepping on had left it naming a seed
the picture did not have. The result column's facts leave it out, its row
having one. Use these references asks for every id again, as
Reuse does, and leaves out and names any the gallery no longer has: put in
the panel, a deleted one was an empty chip and a refused Generate. It is
`aria-disabled` with the reason where the checkpoint takes no references or
every one has gone, and a render of the same facts brings that up to date
(`syncUseReferences`), since a status after a load can change the first. A source's passes are linked as the gallery's
`refine:` search once the gallery says there are any. Each fact the search
grammar can say ends in a ⌕ that adds it to the gallery search, and the
prompt has "Search for this prompt" (2026-10-08): finding the rest of a seed
or a prompt had been a copy into the box by hand. They add to the box rather
than replace it, so prompt then seed narrows twice; a second value for a key
replaces the first, since two seeds AND to nothing. The prompt is one value
the same way: its press replaces the box's free text and keeps the filters,
since adding a second prompt's words to the first's ANDed both prompts and
found nothing (review, 2026-10-08). The prompt goes in as its
words - the grammar has no phrase, and FTS matches every word in any order,
which for a whole prompt is near enough to the same prompt - leaving out a
word that would read as a filter. The negative prompt, references and
variables have no key and no button. `size:` was added to the grammar for
the Size row. The press closes the lightbox, as the passes link does: the
results are the gallery's. The one-line
`settingsLine` stays as the dialog's description (`#lb-desc`, hidden) and
the delete confirm's. The counter names the image ("3/144 · #57") and
counts the gallery by the server's total, not the pages loaded. A picture
that will not load says why in the lightbox's own line, the record asked
for to tell an outage from a deletion.

**Under 901 px the facts take the letterbox.** The column drops under the
stage as a wrapping row, and `#lb-meta` was a six-line scroller (84 px): it
showed Model and Size and hid the seed, the date and the run, while a square
picture at 600 px wide left 126 px of letterbox above and below it. Fixed
sizes (`min-height: 50vh` on the stage, a `100vh - 100vw` cap on the facts)
changed nothing at 800x900 or 900x700 and too little at 600. The letterbox is
what is free, so it is measured: `lbFactsRoom`, first in `layoutLightbox`
after the split is decided, sets `--lb-room` to the stage's height less the
height the picture (or the stacked halves and their gap) is fitted to, both as
they would be with the facts at six lines. A tall picture therefore keeps the
whole stage, and nothing carries over from the image before. `.lb-meta`'s
`max-height` is `calc(6em + var(--lb-room))`, and `lbFactsRoom` writes only
when the room changes, so a wheel step still lays the page out once. The
prompt there is four lines, inside a box at least six tall, so the facts follow
it in view.

**The arrows are strips, and a close returns to the walk.** The arrows are
positioned in `.lb-main`, over the stage's edges but *not* inside the
stage: the stage takes pointer capture on press, so a press on a child of
it would have been a pan, and at fit a close, rather than the button's
click. A 40 px circle there left 560 px of backdrop each side of a portrait
picture at QHD, and a press 10 px off it closed the lightbox; so at fit,
with backdrop beside the picture, each arrow is a strip as wide as that
backdrop less a margin (`--lb-gutter`: from the circle's reach less 2 px - 48
for the 40 px circle, 60 for the wide tier's 52 - to 160 px, so a strip's
circle never reaches onto the picture) over the middle 60% of the height, its
circle where it always was. The circle is `--lb-nav`, 40 px, and 52 from
1800 px (the review plan's step 14, built 2026-10-05). The corners stay backdrop,
which `tools/smokes/smoke.json`'s close at [30, 30] relies on. Anywhere else the
arrows are their circles again: zoomed in, a strip would take the pan
surface's drags, and below fit the double-click that gives fit back - a
strip there stepped on its first click instead. So is a disabled arrow (the
first image's ‹, the last's ›): a disabled button takes the press, and as a
strip it left that side's backdrop closing nothing. The wheel is the
stage's parent's, so it zooms over a strip as over the stage rather than
scrolling the page behind the dialog. A press on the stage within half a
second of one on an arrow is the second half of a double-click on the
arrow (`lbAfterArrow`), neither a close nor a 1:1: the step can take the
strip from under the pointer when the next picture fills the width. The
arrows' own clicks are not filtered by click count: the guard a later round
of the 2026-10-04 review suggested (U108, ignoring `e.detail > 1`) was not
built, since it would have cost a quick walk every other press, and
`lbAfterArrow` already handles the double-click it was for. In use
(2026-10-10 testing notes) the strips themselves showed: a 5% white tint on
hover and the focus ring drawn round the whole strip painted the hit area
as a box over the backdrop beside the picture. Now nothing of a strip is
painted; hover lights the circle and keyboard focus rings the circle. The
stage's own title ("Scroll to zoom, drag to pan, double-click for 1:1")
went the same way - a tooltip over the picture being judged - and is the
zoom readout's title instead; the keys line already names the keys. The
same notes asked for megapixels after the size, so the lightbox's Size
row reads "1536×1024 (1.6 MP)", spaced as the size hints write MP; the
viewer's column, which shares `factsList`, keeps the bare size (`megapixels` is the lightbox's
option alone). The backdrop shows the default cursor, the
picture the zoom one. A close of
the user's own - Escape, the cross, a click on the backdrop or beside the
picture (`dismissLightbox`) - focuses the image the walk ended on, its card,
tile or sheet cell, which scrolls it into view - and where no strip holds it
any more (the server came back under another checkpoint and the gallery is
another scope, or it was deleted elsewhere, and the opener went with it),
the grid's current card, else its first, else the search box - each only
where it is shown (`isShown`, state.js: `checkVisibility` with
`visibilityProperty`, since a column hidden by `visibility` still reports its
cards as shown without it; The gallery beside the viewer) - else the viewer's
first image, else Generate, never `<body>`. Its Escape is the lightbox's
before the Examples and Tags menus' (app.js's keydown): the Tags helper stays
open when focus leaves it by keyboard, and its branch took the Escape of a
lightbox opened over it - the dialog's own cancel closed the lightbox without
`dismissLightbox`, and focus went back to the opener. The menu stays open
under the page until the next Escape. The dialog's `close` event is queued,
not fired by `close()`, so its listener resets only a lightbox still closed:
in smoke-delete's lightbox of one, reopened to delete from, a close followed
at once by an open had the late event shut the new lightbox under the delete
in flight, and the smoke read its count before the DELETE answered - its
intermittent pair of total checks. A close that hands the page to something else - Refine's dialog,
Reuse's panel, a delete, Show this run - is `closeLightbox` alone, since a
focused card would scroll the page back from where those took it. The Refine dialog closes the lightbox for itself;
closed without running, it gives the lightbox back on the same image of the
same strip, at the same view and comparison (`refineReturn`, resolved by
id, since a job landing meanwhile reloads the gallery into a new array; the
comparison put back before the view, whose scale is relative to the fit of
half the stage side by side - on the whole of it a 1:1 came back at 166%),
unless its passes row has opened the lightbox on a pass already. Run, it
puts the focus on the source's card where that is shown (`isShown`), else
Generate, without moving the page
(`refineClosed`): the dialog hands focus back to the lightbox's Refine,
closed with the lightbox, which left it on `<body>`. A run from a dialog a
script opened - Reuse of a pass - had nothing to hand focus back to, nor
one whose opener the pass took away: on the next frame, focus still on
`<body>` goes to Generate, or to New image where the strip is out of
sight. And a job's first frame, clearing the strip, puts focus that was in
it - a result's Refine… the dialog handed it back to - on Generate
(`clearResults`). Where the page itself moves focus off the control that
started a job this way - the dialog closing on its run, the strip a first
frame empties - it hands that control on (`handJobFocus`), so the sweep's
sheet can still land focus where the press was (The contact sheet). While the pass's POST
is out the dialog holds (`refineSending`): its button reads "Sending…", and
Escape (the dialog's `cancel`, prevented), Cancel and the cross wait for the
answer. Since the dialog closes only once the server has the pass (Refine
closes on acceptance), an Escape in that window had closed it, given the
lightbox back as though nothing ran, and saved the boxes as unsent, while
the pass rendered behind it. A close the browser will not hold - a second
Escape with no other press between - counts as the run it most likely is,
and a refusal arriving after it is said in the panel's line. The lightbox's
event wiring is app.js's, as every file's is: lightbox.js holds the named
handlers (`lbImageFailed`, `lbWheel`, `lbPointerDown`...; `lbSplitKey` is
lightbox-compare.js's since 2026-10-11),
and nothing in it runs at load. Below 900px wide the column
drops under the stage as a wrapping row, without the keys line. The
`tools/smokes/smoke.json` grid is 1152x896 for the same reason the layout changed:
at the driver's 1400x900 a 1024x768 image fits at 104%, and its 1:1 is
below fit; `tools/smokes/smoke-lightbox.json` has the rest.

### Comparing two picked images, 2026-10-18

The picked menu opens an explicit frozen pair, rather than widening a CFG
ladder or changing a pass's source. Exactly two matching-aspect images are
required; the hold names their differing dimensions. The first picked image
stays left while arrows choose which member is current. Existing swipe,
side-by-side, zoom and divider geometry are shared, with labels derived from
recorded differences and prompt/negative text diffs. The existing CFG toggle
becomes Compare picked only in this session, avoiding another control row.
Source comparison remains available for a picked pass. Closing or ordinary
opening ends the pair. Refine cancellation keeps the view but never revives
a deleted/binned member; a missing partner is forgotten centrally. F9 in the
2026-10-12 review records the complete browser evidence and review fixes.

## The sheet exports client-side

**The sheet exports client-side.** `renderSheet` leaves its matrix in
`sheetLayout`; `buildSheetCanvas` draws the same axes, pins and labels onto
a canvas from the *thumbnails* on a fitted sheet (cells shrink so the longer
edge stays under 8000 px) - a filled one (Fill width, The contact sheet) at
the larger of its cells' device pixels on screen and the thumbnail's width,
from the PNG where that is wider than the thumbnail, as the sheet's `srcset`
does (at its CSS width a 1400 px window's filled export came out at 1092 px
against the fitted 1716, and at 125% it lost a fifth of what the screen
showed) - with a caption naming the search, the pins, the checkpoint, the
run and the time, and `exportSheet` downloads it. Not a server route: that
would duplicate a layout contract the client already holds, the
non-round-trippable prompt labels especially.

The caption is what the image has to say on its own later: the prompt (the
run's one prompt, else the first image's, with a variable run's values as
declared - `size = big | small; ground = grass | dirt` - since a template is
not a prompt any cell ran), the Fixed line, and the time the run was made,
the oldest image's, where it used to print the moment of the export. The file
is named by the run and the pins (`sheet-<run>-cfg-2_seed-42.png`), since
every slice of a run used to download under one name; a pin's value ending in
a mark ("none (1.79)", a clipped label's "…") had left a hyphen before the next
pin or the extension, which `sheetFileName` drops
(`sheet-<run>-mu-none-1.79.png`).

Export PNG is the slice on screen. **Export all**, beside it wherever
something is pinned (2026-10-05; the review's U102, called optional and left
out the day before), takes every pinned slice that has images (`sliceCells`,
the one cell loop `renderSheet` uses too) and stacks them in one image, each
under a title naming its pins, at the cell width one slice would take or less,
down to the 96 px floor, so the stack stays within 8,000 px (`stackedCellWidth`,
`EXPORT_MAX_EDGE`); named `sheet-<run>-every-<axes>.png`. Past that it saves one
image per slice, each named as Export PNG names it, with -2 where sanitising
made two names alike ('red sky' and 'red-sky'); that fallback stops at 24
downloads (`EXPORT_FILES_MAX`), since the browser asks before several, and the
line under the gallery head says what happened. Both buttons are held,
aria-disabled with the reason, while an export draws: the slices are drawn one
after another, and a second press drew them again. Every export reads a
snapshot (`exportLayout`): the layout, its axes and the words its labels are
made of (`sheetWords`: the prompts' short labels and the adapter). Read live,
a sheet redrawn on another run halfway through the per-slice files threw on
the next slice's caption, unsaid. A failed export is now said under the
gallery head ("The sheet could not be exported: …"); the smokes stand in for
`saveCanvas`. A
wrapped single row (see "The contact sheet") wraps here too, `ceil(√n)`
across with each cell captioned under it - drawn as one row, the 96 px floor
beat the edge limit and a 120-seed run came out 12,254 px wide - and a refine
sweep's source is drawn as the first column, headed `Source #<id>`.

## Panel persistence

**The panel persists to `localStorage`** (`auradream.panel.v1`) in two phases:
the model-independent fields synchronously at start-up, *before* the sync
functions that light the presets and hints up from them, and steps/CFG/mu
from `refreshStatus` once the checkpoint is known - only the ones the user
owned, and only when the stored `model` is the loaded one. Writes come from
a delegated `input`/`change` listener on the panel plus explicit calls
after the programmatic assignments that fire no event (`choose`, `reuse`,
the dice, the seed written back after Run grid). Resume is never stored.
Every access is in try/catch; a blocked store is a page that works without
memory. **Reset** (`resetPanel`, the button at the end of the Prompt caption)
is the one thing that empties it: the store is removed, every `owned` flag
dropped, and the boxes put back to what a first visit shows - the last
status's profile for steps/CFG/mu, the 1 MP square, a random seed, no
conditioning, an empty folded grid. It exists because `backend.clear` is a
server-side deletion that never reaches `localStorage`, so after clearing a
gallery the old prompt came back on every open, and the only other way out
was wiping the site's data. It sits away from Generate on purpose: it costs
the prompt, and a slip next to the button pressed all day would cost it
unasked. It is red under the pointer (`.ghost.danger`), as the page's other
destructive buttons are, where it had looked like Check beside it. And one
press took the prompt and a grid spec that must be retyped exactly for
Resume to match, with nothing to bring them back - Ctrl+Z restored nothing,
and a reload kept the reset - so the panel as Reset found it is kept in
memory (`panelState()`, the raw sampling values and `owned`, the size's
preset, the Refine dialog's remembered settings and its unsent draft), read
off the page rather than the store, which is 300 ms behind and absent in a
private window. "Panel reset.", in the top right of the prompt box Reset has
just emptied, carries an Undo while the panel is as the Reset left it - the
first change takes the button, as a Reuse's does (`syncResetUndo` from
`persistPanel`) - and for 20 seconds at most. The Undo writes the boxes
through `rewriteBox`, puts the rest back (the English translation too, where
the prompt is the one it translates), runs the sync functions, remembers the
panel again and says "Reset undone: the panel is as it was." in the same
place for 6 seconds (`RESET_UNDONE_MS`); Resume is never put back ticked, and
nothing of it survives a reload.

**Reset's Undo is in the prompt box** (2026-10-05; `#prompt-note`, kind
`reset`), where Reset was pressed. In the panel's line under Generate it was
below the window at 1400x900 and in one column, and was retired unseen after
20 s. Reset empties the boxes through `rewriteBox`, so Ctrl+Z in the prompt,
which it focuses, gives the text back after the Undo has gone too: `.value =
''` had emptied the box's undo history. The store is forgotten after those
writes, whose `input` and `change` events would otherwise persist it 300 ms
on, and stays forgotten until the panel changes (`resetLeft`): the prompt's
later blur fires `change`, and a write of the panel as Reset left it is
skipped, so another tab's next write still takes the whole panel.

In the panel's flow (one column, or a greyed negative: FLUX.1, ERNIE and Turbo
by default) the note moved Generate down a line, 31 px, and when its 20 s ran
out, Generate moved back up under whatever pointer rested there. smoke-narrow
had to take the note back by hand so its fixed press on Generate landed
(66bcf14). Over the next field's caption, as an Example's note lies on two
columns, it would have covered the greyed negative's Set CFG button. So it
lies in the top right of the prompt box it has just emptied, under Reset, at
every width (`showPromptNote`'s `at: 'box'`, `data-at="box"`, which the two
flow rules leave out). The box stays empty for as long as the note shows,
since the panel's first change takes it. The placeholder, whose first line ran
under the note at 1400 px, is transparent meanwhile. "Reset undone", which the
Undo leaves over the text it put back, lies there too for 6 s, an 'info' note
that holds no button, lets the pointer through (`pointer-events: none`) and
goes as soon as the box is typed in. Nothing either note does moves Generate.

**Two tabs, one store** (2026-10-05). Each tab wrote its whole panel on every
change, so a second tab opened earlier that changed only its Seed wrote its
own empty prompt, grid spec and steps over the first tab's, and they were gone
at that tab's next load. A write now merges (`writePanel`): only the keys this
page changed since it last read or wrote the store go onto what the store
holds now - each field, the fold, the references, the translation, and each
sampling value on its own. The comparison base is `panelBase`: the stored
object `restorePanel` read, or the page as it opened where nothing was stored.
It is never the page at start-up where something was stored, because the
sampling half is applied only once the checkpoint is known and would have
looked changed. An empty store - a first visit, another tab's Reset - takes
the whole panel: written key by key into nothing, the sampling values lost
the checkpoint they belong to. Nothing listens to `storage`, so what another
tab wrote stays the store's until this page changes the same key.

What is not the panel's is not Reset's either: the gallery's card size and
fit (`auradream.gallery.v1`), Gallery beside
(`auradream.gallery-beside`) and the sheet's Fill width
(`auradream.sheet.v1`) are view settings, like Starred, kept per browser
through the same try/catch helpers, and Reset leaves them.

The contact sheet's cells take the commonest aspect ratio on the
sheet (`--cell-aspect`, `object-fit: contain`) and carry `.fav`, toggled by
class from `setFavorite` - never by re-rendering, which rebuilds up to a
thousand `<img>` nodes per keypress.

## The contact sheet

**Keyboard navigation, 2026-10-18 (`UI#4`).** One current image and its
star replace a Tab stop for every cell. Matrix arrows skip empty cells
within their row or column and stop at edges; Home/End use the populated
row ends, Ctrl+Home/End the corners. Wrapped sheets follow reading order
horizontally and use `rowNeighbour` vertically, with visual-row ends.
A spanning source remembers the row it was entered from. Redraw, pin, axis
and deletion changes keep the current cell or its nearest fallback without
moving the page; explicit navigation reveals only inside the sheet's own
scroll box. Enter, Space and F retain their image actions.

The contact sheet (`web/scripts/sheet.js`, `renderSheet`) lays one run out as the grid
that made it: the two widest-varying axes become columns and rows, any third
becomes a pinned selector rather than a third dimension nobody can read. The
exception is a comparison's `var:variant` axis, which takes the rows whenever
another axis varies, however few of its images are loaded (a star each under
Starred) - including a variable a user's own prompt grid happens to name
`variant` (see "The variable assignment is recorded"). It asks for the whole
run in one page (`sheetPage`, the status's `max_grid_images`) because a
matrix with a page boundary through it is a puzzle.

**Every sheet the page opens comes through `showSheetScope`** - a comparison,
a refine sweep, the Runs picker, a card's ⊞, both branches of Show run - which
asks `setSheet(true, { land })`: once the sheet is drawn, and only if it is
still the one shown, the page scrolls the gallery head under the topbar
(`landOnSheet`; its `scroll-margin-top`; smooth unless reduced motion is asked
for). A finished
comparison's sheet used to open at y = 1650 on a 1305 px screen, under the
prompt check and the viewer, with nothing in view changed but a line in the
panel. The landing is the gallery head rather than the sheet so the search,
Starred and Sheet - the sheet's own filters - stay in view; the viewer is
not hidden (a running job lands there) nor the check folded, both a scroll
up. The Sheet button does not scroll: it is pressed at the gallery head -
except where the sheet takes the page out of Gallery beside, whose column is
no width for a sheet; the page is then one column again and `setSheet` lands
on the sheet, which would otherwise open out of sight of the press (The
gallery beside the viewer). A short sheet under a tall viewer - a refine
sweep's three passes at QHD - ended the page before the head could reach
the topbar, and the scroll stopped 43 px down with the sheet's cells at the
window's foot: the scroll first reserves the room it needs under the sheet
(`reserveSheetRoom`, a margin outside the sheet's box, which `fitSheet`
measures; `setSheet` takes it off). The room is counted from where `main`
ends: counted from the document's scroll height, which is never less than
the window, a page shorter than the window got a margin short by the
difference, and the scroll stopped 85 px down with the viewer's tools row
cut in half under the topbar above the head.

**The landing takes focus along where it left it behind** (2026-10-05).
Scrolling moved no focus, a choice whose keyboard cost had not been weighed:
Run comparison, and the finish line's Show sheet in one column, were left a
screen above the sheet they opened (at 800x900 Run comparison sat at top
-1380), and the next Tab scrolled the page back to the control after them.
`showSheetScope` now takes the control that asked (`asker`, the focused element
at the call); a comparison's or a refine sweep's sheet opens when its job
ends, so `startJob` keeps the element pressed in `submissions` and `finishJob`
hands it on. Once the landing's scroll has settled (`scrollSettled`: three
frames at one scrollY, 1.5 s at most), `focusSheet` moves focus with
`preventScroll` to the sheet's first cell, or to the search box over an empty
sheet, in two cases. One is where focus is still on that control and the
control is not wholly in sight - inside the window under the topbar and inside
every ancestor that clips its overflow (`wholeInSight`). The window alone was
not enough: at 2560x1305 the docked check scrolls inside itself, and after the
landing Run comparison lay under the topbar but below the check's own box,
unseen, and Tab scrolled the page 640 px back to it. The other is where focus
has fallen out of the page: `<body>`, or an element the sheet hid (a card's ⊞,
or a card the lightbox handed focus back to). Where the page itself moves focus
off a job's asker - the Refine dialog closing on its run, the strip a job's
first frame empties - it hands the asker on (`handJobFocus`); without that a
sweep run from the viewer's ⤢ left focus on Generate 566 px above its sheet.
Focus anywhere else is never moved, because a comparison's job can end while
the prompt is being typed in; the Runs picker, at the gallery head, stays in
view and keeps its focus.

**Laid out again, the sheet keeps the keyboard where it was** (2026-10-05).
`renderSheet` - a gallery page landing, a delete, a pin or an axis picked, a
resize whose wrap flips - rebuilds every cell and control, and a keyboard's
focus on one fell to `<body>`: F on a cell another tab had deleted (the
star's refusal forgets the image, and its cell goes), an ArrowDown on the
Columns select, the end of
another tab's job. `sheetFocusPlace` records the place before anything is
removed - `forgetImages` takes it before it drops the cells - and
`restoreSheetFocus` returns to it with `preventScroll`, unless focus was kept
or moved on purpose meanwhile: the same cell's image, or its star, by id; else
the image now at its place in reading order, else the last; a control by its
name (a select by its label's words, a button by its own), else the control
at its index; the search box where no cell is left. Another tab's job ending
no longer reaches an open sheet at all (Two tabs on one server).

**A table to a screen reader, and said as it opens.** The sheet exposed
nothing of its structure: heads and cells were generic, and every cell was
named "Open #16: <the prompt>", the one thing a run's cells share, with the
steps it was there to show nowhere in it. A matrix is now `role="table"`, named
by `sheetSummary` ("Sheet: Steps × Seed"). Each row is a `.sheet-row` with
`role="row"` and `display: contents`, so the heads and cells are still the CSS
grid's items, the source still spans the rows (with `aria-rowspan` too) and the
heads still stick to the scroll box - measured layout-neutral, every cell's
rect unchanged. The heads are `columnheader` and `rowheader`, the corner a
`cell`, the cells `cell`; a wrapped row has no heads and is a `list` of
`listitem`s. Each cell's image is named by what the sheet lays out ("Open #16 ·
Steps 2 · Seed 7601…": the column's head, then the row's, a version by its name,
the source "· Source"), and described only by what the name leaves out, its
size and a pass's source (`titleImage`): "#16 · 512×512 · seed 7601…" read the
id and the seed a second time. A pin's value is every cell's, and the controls
say it. Every sheet `setSheet(true)` opens, from the page or the Sheet button,
is said in `#sheet-said`, a polite line outside `#sheet` (which is hidden until
then) - "Sheet: 6 images, Steps × Seed", "Sheet: 28 images, by Seed", or the
note where nothing is laid out (`saySheet`) - written a frame after an empty
line, so the same sheet opened again is said again.

**The cells fit the screen's height as well as its width.** Columns are
`minmax(96px, var(--cell-w))`, `--cell-w` being `--cell-max` (`1fr` under
Fill width, below), and `--cell-max` is the window less what
sits round the grid at that landing - topbar, gallery head, controls, the
Fixed line, the note - less the column heads, shared between the rows and
times the aspect. `fitSheet` measures that chrome rather than guessing it, so
a tier that scales the controls needs nothing, and `100vh` follows the window
from there. A 4 x 3 at QHD went from 524 px cells in a 1,607 px sheet to
339 px cells on one screen. The grid scrolls in a box of its own, no taller
than the same space, and the heads stick to its top and left edges on the
page's background, over their whole row or column, so a matrix still past
the 96 px floor keeps its labels beside the rows being read; the page itself
never scrolls sideways. Heads are at the body-small size in `--text` - 11 px
grey over 500 px cells read as an afterthought - each label clamped to three
lines with the whole value as the heading's title. A long number in a label
goes to a line of its own whole and breaks only where it alone is too wide
(2026-10-05). With `overflow-wrap: break-word` alone, a 16-digit seed in a
column under about 112 px broke anywhere: an 8-seed comparison at 1400x900
(111 px cells) read "Seed 760152042044950" over "9", one number taken for
another when read off to type back. A `<wbr>` between groups of four digits
alone moved the break between groups, but the line-breaker then filled the
first line after "Seed", so in 122-133 px columns (1500 and 1600 px windows)
seeds that had stood whole on a line of their own became "Seed 760152042044"
over "9509". `numberLabel` now wraps a number of five digits or more in an
inline-block `.number` with the `<wbr>`s inside it, counted from the number's
end so a tail is never one to three digits, and `text-wrap: balance` evens the
broken lines: one line from 144 px; "Seed" over the whole number at 122-133 px;
"Seed" / "76015204" / "20449509" at 96-111 px, within the three-line clamp. The
text is still the whole number for a copy. `overflow-wrap: normal` alone kept
one line but was 112 px in a 111 px label and clipped, and type sized by
container width rendered 7.8 px text. The heads' row and the row
heads' column, plus the gap, are the box's `scroll-padding` (`fitSheet`
measures both into `--sheet-head` and `--sheet-rowhead` on `.sheet`): a cell
the keyboard focused while the box was scrolled was lined up with the box's
edge, under the stuck heads, its top and its focus ring hidden. A cell drawn
wider than its 384 px thumbnail asks for the PNG (`srcset`, with `sizes` the
measured cell width; lazy loading still fetches only what is on screen): the
upscaled WEBP was soft exactly where a CFG or steps sweep differs. All of it
is measured, so it is measured again when the window is resized
(`refitSheet`, debounced, from app.js), and a row that now fits or no longer
does is laid out again: once per render, a QHD sheet resized to 1400 px kept
the `sizes` of 339 px cells drawn at 204 and its note under the window's edge.

**Fill width trades the height for the width** (2026-10-05; the review's U16
toggle, left out the day before). The template's `--cell-w` is `--cell-max`
fitted and `1fr` filled (`.sheet.fill-width`; `.fill` is the progress bar's
class, and reusing it zeroed the sheet). The box keeps its window-high cap, so
a filled matrix scrolls inside it under its heads, and `sizes` follows the
cells. The toggle keeps one name, its state in `aria-pressed` and its title, and
is aria-disabled with its reason on a wrapped row, which fills the width
already. It is a per-browser preference (`auradream.sheet.v1`, through
`remembered`/`remember`, working with storage throwing): a view setting like
Starred, not panel state, so Reset leaves it. Its export is the filled sheet's
(The sheet exports client-side).

**Zoom and pan, past Fill width** (2026-10-22). Fill width gives a matrix
the width and no more; reading a CFG or steps sweep's detail wanted the
cells larger still, and the only way to see an image larger was its
lightbox, one image at a time. The sheet zooms: Ctrl+wheel (a touchpad's
pinch arrives as one) about the pointer, `+`/`−`/`0`/`1` on a focused cell
as in the lightbox, and the `−` `+` `1:1` buttons with a readout after Fill
width, the readout pressed going back to the sheet's own size. A plain
wheel still scrolls, because the sheet is part of a page that scrolls. The
zoom is a factor on the cells' width at zoom 1 (`sheetZoomBase`). `fitSheet`
measures it with the zoom taken off, Fit's `--cell-max` and Fill's `1fr`
alike, and the zoomed width goes on the grid as both the column's minimum
and its maximum (`--cell-min`/`--cell-w`), with the box's scroll put back.
The grid does not scale about one point, because the heads keep their size
as the cells grow, so the anchor is the cell under the pointer (the nearest
cell over a gap or a head) and the point's place in it. The range runs from
1 to four screen pixels per image pixel (400%), and the readout says the image's
pixels to the screen's as the lightbox does (`fit · 33%`, `1:1`, `250%`).
**A zoomed cell shows its PNG outright** (`sizeSheetImages` drops the
`srcset` for `data-full`), not whatever `srcset` picks: the thumbnail is a
lossy 384 px WEBP, and detail is the reason to zoom. Lazy loading still
fetches only the cells in view. A drag pans the box wherever it overflows,
zoomed or filled past the window. A press that moves less than 4 px is
still a click and opens the cell's lightbox; a drag's release is not a
click (a capturing listener on the box). Buttons, selects and touch, which
scrolls by itself, are left alone, and the image's native drag is
cancelled while the box can pan. Every sheet opens at zoom 1 (`setSheet`),
and a redraw of the same sheet keeps the zoom and the pan:
`drawSheet` reads the box's scroll before emptying the grid, because the
layout of an empty grid clamped it to the first cell at every job's image.
A new base, Fill width's or a resized window's, keeps the cells' drawn
width rather than the factor, so the picture does not jump in scale. A wrapped row is not zoomed:
the buttons are held with the reason, as Fill width is. The export draws
the unzoomed cells.

**A long single row wraps.** With no row axis and more columns than fit at
96 px - a seeds-only run, which every Batch or Repeat over 1 is - the cells lay
out like the gallery (`minmax(var(--thumb-min), 1fr)`), each captioned with
its value, rather than a ribbon several screens wide; one that fits stays a
row under its heads. Only a sheet with no row axis wraps, so a matrix and the
variant rows are never reshaped.

**Around the matrix.** A Fixed line names the settings every image shares -
under Starred, what the keepers have in common, which the tick otherwise
takes off every axis - in an element of its own, since the note is read back
exactly. A starred cell carries the card's ring and 28 px badge (a 12 px
glyph in a 690 px cell was not seen) - the card's own rules, which name
`.sheet-cell.fav` and `.sheet-cell .fav-badge` beside the card's so the two
cannot drift - and F on a focused cell stars it, one listener on the grid.
Every cell also has the card's star button (2026-10-05; U48's optional hover
star), shown where the pointer or the focus is, and always when starred.
Only the current cell's image and star are in Tab's path; other images and
stars have tabindex -1. The button and F both star
through `starCell` → `setFavorite`. Cells are isolated stacking contexts
(`isolation: isolate`): a badge sharing the heads' z-index drew over the stuck
heads once the box scrolled. The lightbox still walks the sheet in reading
order. A refine pass says so (`⤢ 0.1`, top left) unless
the strength is already an axis or a pin. Where every image is a pass of one
source, the source leads as a column of its own, headed `Source #<id>`,
spanning the rows and first in what the lightbox walks, framed as the
passes are - their cells' shape, centre-cropped as `refine.fitted` kept it,
captioned "cropped as the passes were" where the shapes differ (a whole 1:1
source letterboxed beside 3:2 passes cut from it set two framings side by
side, which the eye compared as one; the lightbox it opens has the whole
picture): it is fetched by id
(`sheetSources`, alongside `learnSheetOrder`) and never a sheet record - no
axis value, no cell of `cellOf`, no count - so a strength of null still means
a direct render; a deleted source is said in the note. The axes gained
References (`#8 + #10`) and Adapter, null where none applied as the LoRA
weight is, so with and without a reference at one seed is three cells, not
one; with one adapter the LoRA heads name it. Images that pass the pins but
find their cell taken are counted, where "1 of 3 loaded" read as images still
on their way, and in two kinds. One that has the cell's image's settings
throughout (`sameSettings`: every axis there is, the size, the checkpoint and
its quantization, the refined source) is a repeat - "2 of 4 shown · 2 repeat a
shown image's settings": the same grid run again without Resume keeps its run
id, and a repeat-seed check is exactly what a sheet is read for. The rest
"share a cell with another image and differ in something the sheet does not
lay out" - the size, mostly. Size stays off the axes.

**The way back, and on.** Sheet off restores the search a page-opened sheet
replaced (`sheetReturn`) while the box still holds what the page wrote, so a
sweep's three images do not look like a gallery whose rest had gone; back to
back sheets keep the search from before the first, and a search typed since
stays. Over an empty search the Sheet button opens the newest run, saying so
in the note, where a gallery of several runs gave a wall of `none` pins; a
typed search is laid out as typed. A new pin takes the value most images
carry under the pins already held (`reconcileAxes`): the first value is
`none` for every variable of a mixed gallery and no image was `none` on all
of them, so not one cell filled. Over a full run the counts tie and the first
value still wins.

**Historical sheet recovery, before phase 2.** The sheet's Resume this run,
which filled the panel, is recorded in
[`plan-continue-run.md`](../maintainer/plans/plan-continue-run.md#phase-1-as-built-superseded-by-phase-2);
Finish run on the run bar replaced it - see [More seeds where the run ends](gallery-and-storage.md#more-seeds-where-the-run-ends).

## The results viewer

**One job at a time, laid out for the whole job.** The strip (`#viewer`,
panel.js) holds the newest job's images and is cleared when its first frame
or image lands (`clearResults(job)`), so the previous result stays up through
the queue wait and the load. If a new attempt fails before saving an image,
the viewer identifies any prior result still shown there. A partial batch
keeps its own saved images and reports the failure beside them. Its tier comes from the job's own count -
`planned_images`, from its status frame - not from the images so far: one
image at 68vh, two to four laid out to fit, more as small tiles. By the
running count a sweep was laid out three times in its first five images, and
the gallery under it jumped each time. Every tile - a result, the live
preview, a pass's stand-in - is the one box (`viewerTile`: the picture at
`--w`/`--h` and the tier's `--tile-h`, no wider than the strip, and under it
the tools row or a line of the same height), so whichever replaces another
leaves the gallery where it was. The 2026-10-04 review measured the preview
at a fixed 320 px after a 917 px result: the gallery head went from 1,046 to
509 and back at every Generate, about 540 px twice. It now stays put from the
first frame to the image (smoke-results).

**No empty result frame after cancellation on the phone (2026-11-07).**
The first preview clears the previous job's strip. If that job then ends
without an image, removing the preview leaves the viewer's normal minimum
height behind: about 370 px of empty frame on Create. The phone hides that
results host in `styles/phone.css` while its viewer is empty. The action
bar's picture still opens the newest earlier result from the session.
The cancellation outcome stays above the action bar. The rule keys on an
empty DOM container, so a
live preview, a pending pass, a failed-load card, a lost-run card and a
deleted-image placeholder keep their own presentations. Desktop and tablet
geometry are unchanged. `smoke-phone-create` cancels through the API after
the first preview both before and after a completed result, checks the
outcome and the retained earlier image, and saves screenshots. It also
cancels two- and six-image jobs to cover the fitted grid and long strip.

**Live previews open across the phone (2026-11-07).** The action bar's
picture opens a full-screen black preview canvas, without scrolling Create.
The preview has no saved-image metadata or actions. It follows the job opened
by that press; a later job cannot replace it. When an image finishes it
replaces the frame and offers Open finished image, which hands it to the
ordinary lightbox on a press. If the job ends without a saved image, the
last frame stays labelled Preview ended; a partly completed batch keeps its
latest finished image. Back, Escape and the close return focus to the dock;
the finished-image handoff keeps one history entry. Leaving the phone closes
the preview. Its frame source is released on close. Removing its finished
image clears the pixels and action, with explicit bin/deleted wording; it
retains the latest image's identity, so an older sibling cannot silently
replace it. Restore recovers the cached image even after its strip is gone.
The Create smoke covers
both orientations, advancing frames, cancellation, completion, the handoff
and a later job starting while the earlier image stays open.

**Two to four, best fit.** `fitViewer` tries each column count and keeps the
one with the largest tile within the strip's width and the single image's
height - 68vh and a tools row - the rows' gaps and tools rows counted, and
writes `--cols` and `--tile-h`: two squares side by side at 887 px at QHD,
four in a row at 491, four 16:9 images two by two. A fixed 34vh had used 42%
of the strip for a batch of two. The review plan's equal 2x2 (552 px cells at
QHD, from its Studio direction) was not built: best fit gives larger tiles
than that in every case U47 measured, and lays two to four out as their shape
asks. It writes `--rows` too, and every row the
job will fill is a track from the first frame (a tile's picture, its gap and
its row): the strip had only the rows that were filled, so a 2x2 was one row
while the preview denoised and grew by the second as the images landed - the
gallery head went from 484 to 950 at QHD at the end of every landscape batch
of three or four. So is every column (2026-10-05): the columns were `auto`,
the empty ones no width, so a lone preview - or a pass's stand-in - sat
centred, the first image landed there, and the row moved left by half a tile
as each of the others landed (1248 to 512 px at QHD within 0.25 s, on Anima
Turbo). `fitViewer` writes the tile's width as `--col-w` and the grid
reserves every column at it, so the preview holds the first image's slot.
The strip is also fitted as if the page's scrollbar were there, whether
or not it is (`pageScrollbarWidth()`, measured once on a probe, 0 for
overlay scrollbars, taken off the width while the page has none): a gallery
too short to scroll the page took a scrollbar while the progress block was
up and gave it back as the job ended, widening the strip by it, and the
tiles refitted 491 to 494 px and moved the gallery head 3 px at the end of
a batch of four. A stable gutter on the root was tried first and reverted:
in Chrome it shrinks the viewport units by its width, so every vw size on
every page narrowed - the panel's 18vw read 458.1 px for 460.8 at QHD, the
type ramp 15.47 px for 15.5, the lightbox's fit and strips moved - for a
3 px refit in one case. What is left is the strip's content moving sideways
by half a scrollbar as it goes, with the rest of the page. smoke-results
follows a batch of four from its first frame to its end and fits the strip
with the page's scrollbar forced on and off. A ResizeObserver refits on the next frame
when the strip's width moves (refitted in the observer's own callback, the
new height was a resize the frame could not deliver), and the window's resize
for its height. A strip whose images are not all the job's shape wraps as
before; no job here makes one.

**The result's tools.** A result is a `figure.result[data-id]` - never a
`.card`, whose counts and keyboard are the gallery's - holding the `thumb()`
image and under it a row of the card's own tools: Reuse (`reuseButton`),
Refine (the card's handler: on a checkpoint without a pass it says so in
`#gallery-error` and over the tile, and opens nothing), Star (`setFavorite`,
which updates `.result[data-id]` and its stars), ❐ where the checkpoint
takes references (`toggleReference`; on klein a reference had to come from a
card, the image just made a screen away from its own) and Delete
(`deleteImage`; `forgetImages` leaves a tombstone). Not ⊞, which is for
browsing. From 1800 px the row is `--h-tool`, 32 px - its buttons were 29 x
30 at QHD, a card's 25 x 26 - as are a card's tools and a long run's tiles'
there (a token rather than `--h-sm`, which every small button shares). The
row is always shown under one to four images and over the picture on hover
or focus in a long run's small tiles, as a card's - where they are no tab
stops, only the pictures are, as before: four more a tile put a 48-image
strip 240 presses deep, and the lightbox a picture opens has every action.
The image just made had none: starring or refining it took the lightbox, or
the same image found among the cards.

**The column beside one image (from 1800 px).** While the strip holds one
result its figure carries a column (`resultSide`): which image a pass refines
("⤢ Refine pass of #5 at strength 0.1", the source a press away), Star,
Refine…, Reuse, ❐ Reference (where the checkpoint takes references), on a
pass Compare with source (`compareButton`: the lightbox on the pass, as its
picture opens it, with the comparison already on - the question a pass that
has just landed asks, a press and an S away before; aria-disabled, saying why,
once the source has gone, `syncCompareResult`, and refused over the tile
through `refuseInCard`), Use seed and Delete in words - Delete red under the
pointer at the row's end, where it had been a lone ⌦ stranded under the
picture's corner, the one tool the column did not have - the prompt, and the
lightbox's own `factsList` - one facts renderer for both, without the
lightbox's Use seed, since the row has one. A square result at QHD had left
1,270 px of the strip empty. The column is as tall as the picture and its
row (`contain: size`, stretched) and scrolls inside itself, so it never sets
the strip's height; the live preview and the stand-in keep its room
(`figure:not(.result)::after`), so the picture does not move when it comes,
and the row under the picture stays, empty, at its height. The star's word
is drawn after its glyph (`data-word`), since `syncStar` writes the glyph.
Under 1800 px there is no column. While the prompt check is docked beside
the strip the check takes that width - with the column there the picture
shrank as the check opened and the gallery moved under it - so the column's
actions become the row under the picture, in the tools row's place and at
its height, with a line of the facts (`.result-brief`: seed, size, steps,
CFG, the whole settings line in its title) before Delete. The image just
made had fallen back to 26 px glyphs there, its words and facts gone while
"Earlier this session" stayed beside it; now it has one set of words for
its tools whether or not the check is open. With Gallery beside the check
takes the gallery's column instead, so the column stays (The gallery beside
the viewer).

The row leaves out a pass's Compare with source: as wide as the picture, a
portrait pass's row (405 px at 2048x1040 at 125%) had every word in it cut to
an ellipsis, and in a row as wide as its buttons the button would take another
150 px from a docked `#recent`; the picture opens the lightbox, where S
compares, and the column has the button again once the check closes. The row
is the picture's width, or its buttons' `max-content` where that is more,
centred under the picture and never wider than the strip (2026-10-05). When it
was only as wide as the picture, a 5:12 image at 2048x1040 at 125% (295 px)
had every word cut to an ellipsis, a direct image and a pass alike; 4:7's
405 px was the narrowest that held them. The 5:12 row is now 385.8 px at
2560x1305, 364.8 at 2048x1040 at 125%, 359.8 at 1920x947 and 355.3 at
1800x900, every word whole, and the 4:7 row at 1800x900, cut before, is whole
too. The brief is left out of the measure (`contain: inline-size`) and takes
what is left: under a 5:12 picture that is 0 px at all four sizes, so the row
is its actions alone, the seed in Use seed's title and the image's; at some
sizes between it is a few pixels, 8 px under a 4:7 picture at 1920x947, a lone
ellipsis as before, with the settings line in its title. Wrapping the row onto
two lines would have moved the gallery as the check opened, and glyphs alone
would have taken back the words the row exists to keep. `fitRecent` measures
the row with the picture, so a docked `#recent` leaves it its room.

**A prompt keeps its lines, and stops at twelve** (2026-10-05). The result
column (`.result-prompt`) and the lightbox (`.lb-prompt`) set the prompt in
`white-space: normal`, so a NewBie XML prompt's 29 lines ran into one paragraph
(`<character_1> <n>hatsune_miku</n> <gender>1girl</gender>…`): which
attributes were whose could not be read, and at 2048x1040 at 125% it was 800 px
that put the facts below the column's fold (the negative's `dd.text` was
already `pre-wrap`). Both are now `pre-line` and capped at `--prompt-cap`
(`12lh`), scrolling inside themselves past it; `pre-line` alone made the
lightbox's prompt 25% taller, since every line takes at least a line. An
85-word prose prompt is 8-11 lines there and is not cut, where the 8 lines
first tried cut it at every width. A scroller with nothing focusable in it is a
Tab stop of its own in Chromium, so the rest of a long prompt is reachable from
the keyboard. The column's prompt is `flex: none`, so the column's flex layout
cannot shrink it below the cap. The Refine dialog's three-line `.rf-prompt`
reminder is left as it was; under 901 px the lightbox's prompt is four lines
(The lightbox zooms).

**Under the strip.** `#viewer-note` names a pass's source - "Refined from #10
at 0.5 · 1344×1728", the source opening in the lightbox with the pass after
it - except where the column says it already; it was empty, and the image
said nothing of where it came from. For a long run it says how many images
there are and that the strip scrolls, or how many it no longer holds. A
source deleted while its pass is in the strip (`forgetImages`, then
`viewerSourcesGone`) turns the note's and the column's "#N" into "#N
(deleted)" and redraws the column's facts; every image of the pass on the
page - card, strip, #recent, sheet - is retitled with it (`cardTitle`). The
note and the column had kept a live "#N" whose press said only, in the
panel's line a screen away, that #N had gone.

Below 1800 px, where there is no column, the note names a single direct
result as the card's caption does - "#N · W×H · seed N · Use seed"
(`.seed-line`, 2026-10-05; U45's third bullet) - so the seed of the image just
made is a press from the strip; from 1800 px the column or the docked row says
both, and the line is hidden. The note keeps one line's height while empty,
and a delete from the strip writes it again (`forgetImages` → `noteViewer`): a
hint's 15 px min-height against a 16.5 px line had moved the gallery 1.5 px
when a delete swapped the result for the held placeholder, which
smoke-delete caught.

**Earlier results, from 2000 px.** Beside a single image the stage takes a
second column, `#recent`, with up to six of this page's earlier results:
`sessionRecords`, a list of its own that `clearResults` fills from what the
strip held, newest first - never `viewerRecords` or `galleryRecords`, so the
strip's records and its `#viewer img` are the newest job's as before. Each
opens the lightbox on the image in the strip and those. Iterating on a prompt
showed one picture at a time in a strip 2,000 px wide, the earlier ones a
screen down among the cards and below the fold whenever the prompt check was
open. It is a grid on `.stage` (`grid-auto-flow: dense`, in the viewer's row
alone, `contain: size`), hidden in the batch tiers. It spanned the note's
row as well, and ended 35 px below the viewer beside it. With Gallery beside
it is a row under the viewer's note instead, check open or not, its 88 px
thumbnails beside its heading, since beside both it and the gallery's column
the image was 440 px at QHD (The gallery beside the viewer).

With the prompt check docked it stays, between the image and the check: the
check is part of iterating on a prompt, and with it open the gallery's first
row - the only other place the earlier results were - is under the fold.
It takes only the width the image leaves at its own size (`fitRecent`,
measured with #recent out of the docked grid: the viewer's content width
less the tile's, into `--recent-room` and `.recent-docked`), and none where
that is under `--recent-min` (280 px), so neither the image nor the gallery
under it moves as the check opens. At QHD a square result leaves 316 px; at
125% it leaves 192 and #recent goes, while a portrait one leaves room for it
there. A landscape image, already narrowed by the dock, leaves none; the row
under the picture counts where it is wider than the picture. A tag
checkpoint's chips above keep the width they had, across all three columns,
as in the dock's own rules (The prompt analyser). It is
measured again on the strip's ResizeObserver - the check opening or closing,
the window - and at each tile, and its own coming leaves the image as it was,
so the refit it causes ends there.

The strip's image, alone, opens the lightbox on the gallery from it -
else on this page's earlier results - so → walks back through what came
before: it had opened a lightbox of one, both arrows dead. A close gives the
focus back to the image or the earlier result it was opened from
(`openLightbox`'s `origin`), not to its card a screen down. A delete from the
strip's own ⌦ that leaves nothing beside it gives the focus to the line that
takes the strip's place (`forgetImages`), not to `<body>`.

**Idle is one line.** Before the session's first image the viewer is one line
naming Ctrl+Enter and the gallery: a 380 px box saying "Generated images
appear here" was 29% of a QHD window, 37% at 125%, above the gallery after
every reload. The state is keyed on the placeholder (`:has(> .placeholder)`),
never on the records, since a frame clears the strip before any record has
landed; the delete's held placeholder keeps the height it holds. A gallery
with nothing in it at all - unfiltered, no image on any checkpoint
(`syncEmptyInstall`, from each unfiltered page) - keeps the tall box, with the
checkpoint's examples a press away. A failed load's card sits in the idle
viewer with room of its own. The gallery's cards of the strip's run are
edged in teal (`.card.this-run`, set in `card()` and `appendResult`, cleared
by `clearResults`), so its first rows read as the run above them rather than
a second copy.

## The running batch on wide screens

At 2000 CSS pixels and wider, the results viewer's `many` tier (more than
four images) is as many tiles across as fit - `auto-fill` at
`--strip-min`, 160 px: eleven at QHD, eight at 125% - under a height of its
own, `min(560px, 45vh)`, that scrolls; a strip at its end stays at its end as
tiles come, and the note under it says that it scrolls. Eight equal columns
had kept QHD at more than seven a row, where sizing by `20vh` fit seven, but a
28-image run was four rows, 1,090 px, and 48 six rows, 1,625 px, with the
gallery under it a screen down repeating the same images newest first. The
live preview takes a cell like any tile. Smaller windows keep the 20vh
wrapping row; the single and two-to-four tiers are "The results viewer"'s.

Three details keep the strip honest. Its scrollbar's room is kept whether it
scrolls or not (`scrollbar-gutter: stable both-edges`): taken only once the
tiles overflowed, the scrollbar made each row one tile shorter, so 18 tiles
at 125% were two rows that fitted or three that scrolled depending on what
had come before - and once the live preview's tile had tipped it into three,
dropping the tile left it there, scrolled to its top, and every image after
found the strip "not at its end" and left the newest row out of view for the
rest of the run. Every tile appended asks whether the strip is at its end,
the preview's and a pass's stand-in's too (`stripAppend`), so the preview
starting a row is followed into view. And a strip that overflows by no more
than its own bottom padding is let grow by that rather than scroll
(`settleStrip`): 28 images at QHD came to 3 px past the cap, drawing a
scrollbar for those 3 px while the note said to scroll the strip.

**The strip's height is the run's from its first frame.** The tier and the
tile size were the job's from the start, but the height was not: in the
strip's cap of its own the rows still came one at a time as the images
landed, and the gallery head moved mid-job (691 px from 512 for a batch of 4
x Repeat 7 at QHD; 509 to 530 at 125%). At the first tile `reserveStrip`
gives the strip a min-height of every row the planned count fills at the
column count the strip has - measured on that tile - up to the cap, never
under the least the stylesheet gives it (beside a docked check that is the
check's room), again when the strip's width moves, and `clearResults` lets it
go; the strip has no 380 px floor there either, which left a 6-image run's
one row of tiles at the top of an empty band. The live preview stays the
size of the cell its image will take: the finished layout of five or more
is a strip of small tiles, and a larger preview cell would move the tiles
as each image replaced it, which is what this layout exists to stop. That is
why U12's larger live preview for a run of five or more was not built: it
would bring back the reflow U26 removed.

**The wheel over the strip reaches the page.** The strip had
`overscroll-behavior: contain`, as the scrolling columns do, and with the
pointer over it the page could not be scrolled at all: a strip at its end,
which a running batch always is, took the wheel and moved nothing, and at
QHD a 28-image strip with nothing to scroll did the same (testing notes,
2026-10-10). The strip is part of the page's flow, not a column of its own,
so it keeps the browser's own chaining: the wheel scrolls the strip while
it can go that way and the page once it is at its end. Chrome latches a
gesture to the box it began in, so a flick that runs the strip to its end
does not carry on into the page; the next one does. The strip scrolls only
vertically; no wheel is translated sideways.

`#recent`, the earlier results docked beside a single image from 2000 px,
had kept `contain` as a column that scrolls on its own, and swallowed the
wheel the same way: at QHD, after four Generates, it had nothing to scroll
(951 px of content in 951) and a wheel over it moved neither it nor the
page. It sits in the page's flow level with the viewer, as the strip does,
so it chains as well.

## The gallery beside the viewer

**An opt-in second column, from 2000 px** (2026-10-05). Stacked under the
viewer, the gallery was one row of cards or none in view beside the image just
made: the 2026-10-04 review measured twelve cards in view beside one 1024²
image at QHD, and none beside a 28-image run (U12). Its optional part 4, a
two-column stage, was left out then - the result column (U28) and `#recent`
(U34) were to use the width - and is built now as an opt-in, so no earlier
layout and none of the smokes written against them changes: a "Gallery beside"
tick in the gallery head (`#gallery-beside` in `label.check#beside-label`,
after Sheet - placed before it, it broke smoke-wide's Tab sequence - and before
Delete unstarred, which stays last; hidden under 2000 px, with no ? badge).
It is off by default and remembered per browser
(`auradream.gallery-beside`, through `remember`/`forget`), not the
panel's, so Reset leaves it. It applies (`besideOn`, `.stage.beside`,
`syncBeside`) only while the tick is on, the window is 2000 px or wider
(`BESIDE_MEDIA`, with a `change` listener) and no sheet is open; while a sheet
is open the tick stays live, and its title says it takes effect when the sheet
closes (`syncBesideTitle`).

The gallery's blocks sit in `#library` - the head, then `#library-scroll`,
which holds the empty line, the grid, the sheet and Load more. Unticked, both
are `display: contents` and pass their `grid-column` on (`grid-column:
inherit`), so the docked check's and `#recent`'s grids reach the blocks as
before. Ticked, `#library` is `position: fixed` under the topbar at the
window's right, `--library-w` wide (`clamp(440px, 27vw, 720px)`: 691 px at QHD,
553 at 125%), and the stage's `margin-right` is that width plus a gutter. It is
fixed, not sticky: a sticky column is held only within the stage's height,
and the page scrolls by the panel's excess (the grid fold open, QHD at 125%),
which took the column's head under the topbar. `#library-scroll` scrolls by
itself (`overscroll-behavior: contain`, `overflow-anchor: none`, its
scrollbar's room kept), and the page keeps its own scrollbar's room
(`html:has(.stage.beside)`), so the panel growing past the window does not
narrow both columns under the pointer. In the column the cards are at least
`--thumb-min-beside` wide (200 px, the room their five `--h-tool` tools take),
three across at QHD and two at 125% - the wide tier's own 230 px made two
across at QHD. That is M; at the head's S they are at least 150 px
(`.stage.beside #gallery[data-density="s"]`), four across at QHD and three at
125%. The S rule's own 166 px fitted three in the column, as M does, and S
showed pressed with nothing changed (2026-10-05). The search has a row of its own, since after the heading and
Runs it had 146 px and its placeholder cut at "Search prompts, or", and its tip
hangs left, over the stage, since a fixed column does not scroll to a tip past
the window's edge. A card brought into view there has no topbar margin.

The stage keeps its own layouts in the width left of the column - the result
column, the strip - and `#recent` is a row under the viewer's note (The results
viewer), since beside both it and the column the image was 440 px at QHD. The
long-run strip keeps its `min(560px, 45vh)` cap on purpose: a cap at the
window's height would put the strip's bottom under the fold wherever chips sit
above it, where a wheel over the strip at its end goes on to the page
(The running batch on wide screens).

**The prompt check takes the column's place.** Docked in the stage's remaining
width, as the stage docks it without the tick, it took that width from the
image just made: 862 to 520 px at QHD and 620 to 354 at 125%, its top moved from
91 to 169 and its actions cut to "St…", "Refin…" and so on. In the column's box
instead, the image, the result column, `#recent` and the chips keep identical
boxes as it opens and closes (509,94,862,862 at QHD and 451,91,620,620 at 125%,
before and after). Leaving beside mode for the check, as a sheet does, was
rejected: the picture and the gallery would both move. The column is
`visibility: hidden` under it until Close, which keeps its scroll and lets
nothing in it take focus or the pointer. `checkVisibility()` without
`visibilityProperty` still reports such elements as shown, hence `isShown`
(state.js) and the new last resorts of `dismissLightbox` and the Refine pass's
focus. What it costs is that the gallery and its head - the search, the tick,
`#gallery-error` - are out of sight until Close. Its box is the column's
whatever the viewer holds: at first two of the dock's rules had no
`:not(.beside)` and outranked the beside rule - the idle rule (`align-self:
start; contain: none`, there so the check is as tall as what it holds beside a
one-line viewer) and its no-chips cap - so on a page with nothing made yet the
fixed box took its content's height, and with the critic's answer ran past the
window, its head and Close under the topbar (1839.9,0,687.1,1627.1 at QHD;
1466.1,0,548.9,1604.4 at 125%). Every dock rule that places or sizes the check -
its grid row, `contain`, `align-self` and cap, idle or not - now carries
`:not(.beside)` (its negations written `:is(.beside, :not(:has(...)))`), and
the beside section gives the check its whole box: the column's insets,
`overflow-y: auto`, `overscroll-behavior: contain`, `max-height: none`. Only the
sections' single column (`.analysis-body`) and the sticky head
(`.tag-validation-wide .analysis-head`) are the check's in both places. It was
audited with and without chips, idle, with one result and its column,
`#recent`, a pass, four images and a 5:12 image, at 2560x1305 and
2048x1040@1.25; `fitRecent`'s `!besideOn` already matched. Tab reaches the
check after the image, its tools, the note and `#recent`, as it is drawn
(`reading-flow: flex-visual` on the stage while it is open: a fixed box comes
after the flow's items).

**A job's cards wait for the pointer.** A prepend moves every card a place
along the rows, and a card about to be pressed was another by the press. So
`joinFinished`, and only where some cards are new, first waits until the pointer
is off the gallery's scrolling column - its cards, gaps, scrollbar and Load
more (`galleryPointerGone`) - released by `galleryPointerLeft` or by
`syncBeside` changing columns, then checks again that the page joins up.
It does not wait while the column is hidden under the check. Under the viewer,
in one column, it waits the same way (2026-10-12): the page's scroll anchoring
keeps the rows where they were, not which card is in each place along them,
and with 1,600 images loaded at 1400x900 one image from another tab put #1477's
⌦ - which bins without asking - where #1476's had been, under a still pointer.
`#library-scroll` is `display: contents` there, but its pointerenter and
pointerleave still fire as the pointer enters and leaves its children's boxes,
and `#gallery` is what is checked for being shown. Where the pointer
is comes from `#library-scroll`'s `pointerenter`/`pointerleave`
(`galleryPointer`), as the panel's does (`panelPos.pointer`), never from
`:hover`: after a tap Chrome keeps `:hover` while the touch pointer's
`pointerleave` has fired, so a job ending after a tap waited for the next tap in
the column. Only the cards wait: the head's numbers and the outside-view line
were held too, and a keyboard user with the mouse parked on the column saw
nothing change. A column scrolled down keeps its view (`holdGalleryView`: the
first child in its view, measured across the insert), as the page's anchoring
keeps a gallery it is scrolled into; at its top the new cards come in at the top,
in view.

A sheet always opens with the page in one column, across the stage's width:
`setSheet` calls `syncBeside` first, and lands on the sheet even from the Sheet
button (The contact sheet); Sheet off puts the column back. A sheet in the
column, or in the viewer's place, was not built, because `fitSheet` measures the
sheet's chrome from the head above it. Paging is rooted on the column
(`armMore`, Paging by id). The gallery's keyboard is unchanged: `moveCard`'s
`scrollIntoView` and a focused card scroll the column, not the window, and
`isShown` keeps focus out of the hidden column. Measured: the result column's
Delete wraps to a second row at 2048x1040 at 125% with or without Gallery beside
(348 against 346 px of column) - the column's own, not this layout's.
`smoke-stage.json` checks all of it at 2560x1305 and 2048x1040 at 125%.

## Named generation and grid setups

`GEN#27`'s [plan](../maintainer/plans/plan-generation-presets.md) has cold storage/API and explicit
composer integration built and locally browser-qualified (2026-10-28).
A setup is a raw checkpoint-scoped draft, kept in a bounded atomic
sidecar beside the database, outside gallery rows and bundles. Sampling nulls
retain profile ownership and raw prompt/grid text is never replaced with an
applied request. Validation uses the ordinary schemas, grid helpers and backend
`applied()` without describing/loading the model, reserving the gallery or
entering the generation gate. Temporary random-grid examples never become a
saved seed. Item/model revisions protect capture and validation; invalid or
held performance intent refuses.

**Examples > Saved setups…** sits before Personal snippets in the existing
menu, keeping the prompt caption's size and first author example's position.
`generation-presets.js` declares the dialog behavior and `app.js` wires it;
opening is the first sidecar read. The library starts with the selected
checkpoint and can reveal the others. New/Save current creates an item,
Update from current replaces its payload, Rename keeps it, and Delete touches
only the saved item. Errors and Reload list retain the unsaved name; choosing
an item again is the deliberate adoption of its newest revision.

Reading or selecting never changes the composer. Selection checks the saved
settings for an inspectable raw/effective summary, but Restore always validates
again. The answer must match its item and model revisions, the captured whole
draft/performance state and edit epoch. A late answer asks for another press;
it never writes over newer work. A checkpoint mismatch names it and offers the
existing Models surface without selecting or loading anything. Unsupported
active axes and held performance choices remain visible refusals.

Restore closes the native modal before writing both boxes through `rewriteBox`.
It keeps raw negative text even while inactive, restores sampling ownership,
clears references through `setReferences` and clears LoRA and its grid axis.
`GEN#75` adds a portable second stage to Generate setups, with scale,
strength, and inherited or explicit steps. Restore uses the ordinary
Then refine controls and the summary shows both stages. Setups saved
without a second stage restore with Then refine off.
Grid restores its unexpanded variable/axis text and mode, leaves Resume off,
and lets the ordinary preview/submission apply request Repeat=1. No seed is
drawn and no work is queued by Restore.

The previous whole draft is held only in memory for Undo, including displayed
sampling values and ownership, size, conditioning, grid, translation and Then
refine settings. Its note uses the prompt box's stable overlay rather than
adding panel height. The first later edit retires it, as Reset/Reuse do; Then
refine and performance controls participate too. Deleted or binned references
are pruned from the snapshot so Undo cannot reintroduce them. Restore and Undo
keep page scroll, and native Ctrl+Z still walks prompt history. No saved setup
contains that broad Undo snapshot, performance intent, sources or gallery ids.

The scratch Windows smoke passed saving/reload, Restore/Undo, native Ctrl+Z,
conditioning and Then refine, held execution, stale replies/revisions, a fake
checkpoint switch, grid preview/submission, modal focus and narrow geometry.
Five existing grid/Reuse/snippet regressions passed too. This is local browser
acceptance against the fake, with no card fit, image-quality or speed claim.

## Personal prompt snippets

The [snippet plan](../maintainer/plans/plan-prompt-snippets.md) implements `UI#11`. **Examples >
Personal snippets…** follows the authors' prompts, and is available when no
author examples exist. A separate caption button grew the Tags and Expand
captions from 20 to 39 px at 1400x900; the menu entry adds no width or height
and preserves the first author example's keyboard position. The native
dialog stores named exact text
for Prompt or Negative prompt and inserts it through `writeBox` with one
newline between nonempty pieces. Append and Prepend preserve the surrounding
text and native Undo. A greyed negative is held with its reason.

The sidecar lives beside loader settings, outside gallery rows and bundles.
An independent lock and atomic replace protect concurrent processes; item
revisions refuse stale edits or deletes, and malformed/newer files stay
untouched. The API bypasses gallery maintenance admission, so bundling does
not take away prompt snippets. A write waits `SESSION_WAIT` for another
process's write to the same sidecar, as the gallery's single-record writes do
(setups and saved searches too): with only maintenance's 0.25 s grace, two
processes saving at once refused the second as busy whenever the first's
fsync and replace ran long under load. Only opening the dialog reads the list.
Pending writes hold Close; a queued close event cannot invalidate a reopened
dialog. Chrome lets a repeated Escape close a held dialog anyway, so a close
retires reads but keeps a pending write's hold. Only the write's own reply
clears it, so a reopened dialog cannot send the write a second time (`UI#35`,
which applies the same rule to Saved setups). Insertion uses `rewriteBox` to preserve page scroll and native Undo;
the browser harness sends Ctrl+Z's physical key code to exercise that native
history rather than an application key handler.

A third target, Grid variables, came from the 2026-11-10 review (`GEN#54`,
[R8](../maintainer/reviews/review-2026-11-10-peers.md#r8-a-snippet-target-for-grid-variables)): a
`name = a | b` block was kept only inside a saved setup, whose Restore
replaces the whole composer. The snippet is text typed for you and nothing
more. It is stored verbatim, never parsed, and joined to the box with the
same newline, which is also what separates two variables. The grid's
preview stays the only reader of the box, so expansion, `CellKey` and run
ids did not move, and a block the grid would refuse is refused there in its
usual words. The fold is opened before the write because a shut fold's box
cannot take the focus `execCommand` needs: the write would fall back to
`.value`, lose Ctrl+Z and raise no `input`. The file formats keep version
1, since an older build refuses an unknown target whole either way and a
second version would only add a second refusal. Resolving a bare `{name}`
from the saved snippets on the server was cut: it would make a prompt's
meaning depend on a sidecar no record or bundle carries.

Portable snippet files extend that separate sidecar, through explicit
Export/Import inside the existing dialog (`snippet-import.js`). Files omit
local identity and settings. The client retains raw JSON so duplicate keys
reach the bounded server parser. A preview pins the whole saved collection,
and commit recomputes the selected file-index choices under the existing
snippet lock before one atomic write. Imports keep prompt boxes and dirty
editor drafts intact; changed editor revisions need explicit reselection.
Uncertain responses reload for a new preview and require renewed Copy intent
instead of silently resending. The [portability owner](../maintainer/plans/plan-snippet-portability.md#stage-3-implementation-and-browser-evidence-2026-10-28)
records passing CPU/browser checks and the final screenshot-read limitation.

## Keyboard shortcut help

**Getting started is reachable in the page (2026-11-10, `UI#45`).** The
topbar's `?` now names Help and keyboard shortcuts. Its dialog starts with
Models, Prompt, Generate, automatic Gallery saving and Cancel before the
existing context-sensitive key inventory. The modal now links to the full
guide. Tab and Shift+Tab reach both the link and Close, and Escape returns
to the opener.

**Small fast routes and compact setup (2026-10-26).** The same approved follow-up
adds `/` to gallery search and M to the focused image's More seeds preview. M
uses one image id, independent of picks, and requires a separate Queue action.
Fields, menus, composition, unsupported modifiers, repeats and other modals keep
their keys. Literal slash permits Shift for keyboard layouts that require it.
Current dimensions and size warnings remain visible while custom W/H/Orientation
move into a native disclosure; LoRA/reference setup has its own active summary.
Restore/Reuse/error navigation reveal relevant fields, while background status
never reopens a collapsed group. No values or disclosure persistence are invented.
A delayed catalogue also exposed a stale pending LoRA after Reset; clearing that
pending choice and retaining it in Undo snapshots restores documented behavior.
Comparison grouping and C were left out of this bounded slice; existing S and
visible comparison controls remain.

**The Sampling fold (2026-11-12, `UI#51`).** UX#21's last candidate, built on
Matt's answer to the 2026-11-12 audit: Steps, CFG, Mu and True CFG in one
native fold, since the self-report rates them Sometimes (A6-A8) and True CFG
and Mu sweeps Never, while the panel at 1400x900 has no room. Shut, the fold
is one summary line where the caption and row were two, so Generate sits about
60 px higher; open, it is no taller than the caption and row were (its own
padding dropped, its rule 4 px into the panel's gap). Three choices differ from Custom dimensions. First, the summary
is the effective request, not the boxes: a blank box is sent absent and the
server fills it from the profile, so the summary says the profile's number; a
blank Mu says "auto" or the fixed shift as the box's placeholder does. A
value hidden behind a fold must not read as something else. Second, it is
remembered per browser (`auradream.sampling-open`): someone who tunes steps
every session keeps it open, which the requirement's "reversible" asks for,
while Custom dimensions keeps its no-persistence decision. Third, nothing
reveals it on Reuse or restore. Its summary already shows the restored values,
and opening it there would push Seed and Generate down under a pointer. Only
a press that needs a box inside opens it. Set CFG sits above the fold, so
nothing under it moves. The refusal of an incomplete number (by Generate, Run
grid or Run comparison, all below the fold) is the one exception, as it is for
Custom dimensions: it can happen only after someone typed the bad number and
then shut the fold, and the refusal moves focus to the box anyway. Such a
reveal is not remembered: only a press on the summary is stored, so one Set
True CFG does not leave the fold open on every later visit. True CFG's value
is marked "(unused)" while no negative prompt is sent, since `applied()`
then records none.
True CFG went inside rather than staying direct: alone it would cost a row,
and its summary names it once set. The `DEV#1` trials may still judge the
placement.

**Ownership review (2026-10-26).** The [approved follow-up](../maintainer/plans/plan-shortcut-workflow.md)
fixes actual browser conflicts: Ctrl+Enter generated behind Then refine settings,
Picked activated and generated in one event, lightbox Alt+Arrow intercepted
browser history, and F in its Against select starred an image. Shared event
guards now respect prior handling/composition, exact modifiers, fields and
modal context; unknown dialogs block background commands. Repeated discrete
activation is held, including native button Enter, while navigation/zoom and
numeric stepping retain repeat. Pending More seeds opening leaves Escape to
help above it. These are synthetic-browser guarantees, not physical-device
or IME acceptance.

The [shortcut overlay plan](../maintainer/plans/plan-shortcuts.md) implements `UI#12` from the
2026-10-24 review. `?` and the named top-bar button open native modal help,
with no extra line in the settings panel. The grouped list covers the
existing handlers as well as the controls' `aria-keyshortcuts`: reading only
currently rendered attributes would omit gallery navigation on an empty
gallery and comparison keys before a comparison was opened.

Typing, composition, key repeats and Ctrl/Meta/Alt chords never open help.
Help can sit above a lightbox or pass dialog. The document's dispatcher
returns while help is open, before its Ctrl+Enter and Escape branches: without
that guard, reading help could submit an image or close the lightbox below.
Native Escape closes only help; Close and a real backdrop press do the same.
Its visible usable origin receives focus without scrolling; a menu closed by
opening help returns to the menu's opener instead of a hidden item. Help takes
a context snapshot before focus changes, places that context's groups first and
retains the full inventory. Queue and Bundles name native navigation and their
absence of dedicated accelerators. Context-menu hints describe image shortcuts
after returning to the image, while the menu's own keys stay Enter/Space and
arrows; no new accelerators are invented for that menu. The dialog scrolls
inside the window, with Close kept in view, and the narrow layout stacks
keys above their explanations.

## The ? badges are named

Every `?` badge (`.help`, role `note`, a tab stop) is named for what it
explains - "Steps help", the grid's "Steps axis help", the Refine dialog's
"Refine size help" - and described by its own tip (`aria-describedby`), in
`index.html`. All 22 were named "Help": seven "Help, note" between the prompt
and Generate, and nothing said which. The badge stays outside its label, as
the comment over the sampling row says, and Resume's now is too: inside its
`<label>`, a press on the badge ticked Resume and took the focus, closing the
tip it had opened.

## Headings and landmarks

An idle page's only heading was "Gallery (N)", and its landmarks were an
unnamed banner, main and complementary. The word mark was a div and the
settings panel an `<aside>` with no heading, so heading and landmark navigation
could reach neither the settings that drive every job nor the viewer
(2026-10-05 area review). The word mark is now the page's one h1, drawn as
before (`.brand`, margin 0). Under the old name its two words met with no
visible space, and a space of no width between them (`.brand-gap`, font-size
0) made it read "Local Diffusion", not "LocalDiffusion"; "AuraDream" is one
word ("Aura" and an accent "Dream"), so the spacer went with the rename
(2026-10-27). The panel is a `<section>` named by its first
child, an h2 "Settings" that is read and not seen (`.sr-only`,
`aria-labelledby="panel-head"`), so it is a region landmark; as complementary
it was announced as secondary to the controls the page is for. The results
viewer is a region named Results (`role="region"`, `aria-label`), not a heading
before it. Idle, the viewer is one line, which a seen heading would double. An
unseen heading is out of the flow, and the docked stage's reading flow read it
after the gallery (The prompt analyser); a heading inside `#viewer` would not do
either, since panel.js removes the strip's first children past `VIEWER_MAX`.
`.sr-only` is out of the flow - an absolutely positioned child is no flex item
and takes no grid cell - so it is how a heading joins the panel without moving
it, and it is never a child of `.stage`. The cards a failed load or a lost
stream put in the viewer keep their own h2s. Every suggestion list - the prompt
box's, a chip editor's, the Refine dialog's - is a listbox named "Tag
suggestions" whose options have ids, the box's `aria-activedescendant` naming
the selected one and dropped when none is; the Examples menu is named by its
button (`aria-labelledby`); and the chips' spoken summary counts with `plural`
("1 prompt tag", never "1 prompt tags").

## The settings panel's sticky top

**Frequent secondary targets (2026-10-26, `UI#16`).** The actual browser
review measured 19 px/10 px prompt-caption tools and about 20 px gallery footer
targets, versus a clear 43 px Generate primary. Common prompt/result tasks,
supported by Matt's recorded self-report rather than telemetry, justify a
small target adjustment: 24 px/11 px prompt tools below the wide tier,
`--h-sm` footer targets, and 24 px collapsed Picked/Clear widths. Wide-caption
scaling, primary buttons, fixed-seed width and section order remain. The
responsive smoke measures fit, focus, hit testing and stable state geometry;
this is a bounded polish slice, not acceptance of the separate layout proposal.

**An unfinished number is not an intentional blank (2026-10-26, `GEN#24`).**
In the actual-browser review, typing `1e` into Steps left that text visible
but the native number input exposed an empty DOM value. Generate silently
used Kohaku's default 28 steps. Submission now checks native `badInput`, names
the unfinished field and focuses it before any POST. Deliberately empty
Steps/CFG still use profile defaults, and an empty Seed remains random.
Run grid and comparison check only applicable controls; saved reruns and
More seeds keep using their own saved settings. Real typing in the isolated
browser smoke checks the native state, keyboard paths and axis overrides.

The settings panel is `position: sticky`, and its top is kept by
`web/scripts/panel.js` (`panelPos`) and written inline over the stylesheet's
`--sticky-top`. While the whole panel fits the window it rests under the
topbar at `--sticky-top` (68 px), as it always has. While it does not - the
grid fold open, the last-run banner, a short window, QHD at 125% scaling
(2048 x 1040 CSS px, where even the idle panel runs past the window) - its
top lies anywhere from resting down to the window's height less the panel's
and a gutter, a negative number at which the panel's bottom holds a gutter
above the window's (the gutter is read off `main`'s padding, the one the page
ends with, and the resting top off the stylesheet with the inline top
cleared, so a tier that changes either needs nothing in the script). Within
that range it moves four ways.

- **With the user's scrolling** (`followScroll`), by as much as the page
  moves: down the gallery it goes up until its bottom - Generate, Pause and
  Cancel, the error line, Run grid - is in view and holds there; back up, it
  comes down until its top, the prompt, is in view. The first version held the
  bottom and nothing else (4cb5a76), and the prompt came back only within
  about 180 px of the top of the page (580 px with the fold open), however
  far up the user scrolled; the review of that commit found it, along with
  the hidden focus and the moving Generate below. Only a scroll of the
  user's moves the panel: the wheel, a touch, the scroll keys from outside any
  control, a press on the page's scrollbar (Chrome dispatches it to the root
  element) or the middle button open a window that each scroll event of the
  movement keeps open and `scrollend` or a quiet 400 ms closes. The browser
  scrolls on its own too, and following those slid the panel for nothing the
  user did: scroll anchoring holds the gallery still when the viewer above it
  empties at a run's start or fills as images land, so a lifted panel crept
  up the page as images arrived and slid down at a run's start - Generate
  from under the pointer that pressed it - and the page shortening under a
  reloaded gallery did the same. Space on a button starts a run rather than
  scrolling, which is why the keys count only from outside a control. The
  panel moves a frame behind the page, since it follows scroll events on the
  main thread; that was preferred to a lag-free scheme, which a sticky box
  cannot give: holding its top at rest while the page scrolls up needs room
  above its place in its containing block, and a margin there is taken out
  of that room.
- **With its height or the window's** (`placePanel`, from a ResizeObserver
  and `resize`), keeping the bottom where it was while the bottom was in view
  (held, or resting with room to spare), else the top. While the pointer is
  over the panel a change of its height moves nothing (`panelResized`) and
  the placement waits for the pointer to leave. A held panel otherwise grows
  upwards: the progress row, the queue note and the error line appear below
  Generate, Generate rose 40 px under the pointer that pressed it, and Pause
  and Cancel took its place - with Generate still live as "Generate (queue)",
  a second press meant to queue a run paused or cancelled the first. While
  the placement waits, the panel grows downwards instead: what appears under
  Generate is in view (Pause and Cancel at 2048 x 1040), and what goes below
  the window is the fold's summary - with the fold open, Run grid - until the
  pointer leaves or the user scrolls.
- **With focus** (`revealInPanel`, on `focusin`): a control focused from the
  keyboard or by the page - Shift+Tab, a finding clicked in the prompt check,
  Use and Apply, an example picked - out of sight above the window, under the
  topbar or below the window, has its block (its field, row or button)
  brought between where the first block sits while the panel rests and where
  the last sits while it is held, by moving the panel and not the page. The
  browser scrolls the page to a focused control before it dispatches the
  focus events, measuring a stuck panel as if it moved with the page, so that
  scroll moved the page and left the control hidden (WCAG 2.4.11). Its scroll
  event comes at the next frame, so the last position the panel saw is the
  one before the focus: the scroll is taken back, and made again only if
  moving the panel could not show the control - a panel still in the page's
  flow near its top, or pinned by its containing block at the end of the
  page. A press in the panel moves nothing, through to the click, where a
  label hands its control focus: what was pointed at is in view already, and
  moving the panel between press and release would move it from under the
  pointer.
- **With the grid fold opened by hand** (`revealGridRun`, below).

A help's tip opens under its badge, and over it (`placeTip`, `.help.up`)
where under would run past the window's bottom and over has more room: the
fold's last rows - Resume, Budget, the seed list - sit at the window's
bottom while the panel is held there, and their tips ran off the window,
which scrolling could not fix since the held panel does not move with it.
Sideways, a tip moves in by as much as it would run past either edge of the
window, 8 px short of it (`placeTip`: an inline `translate` cleared at each
placement, 2026-10-05). The shift is rounded away from the edge it clears:
rounded to nearest, the LoRA weight tip's 17.4 px shift at 2560 left it 7.6 px
from the edge. The Search tip had opened rightward past a 600 px window and
widened the page, and the grid fold's LoRA weight tip, hung leftward by the
markup's `.help.end`, ran 9 px past the left edge at 2560. It is a shift of its
own, not the `end` class toggled, since badges set that class statically to
hang left inside the panel; a tip that fits is not moved.

A badge inside a box that clips its overflow (`tipClipper`, the nearest
ancestor whose overflow is not visible: the prompt check's scroller, above the
results and docked, and the Refine dialog) hangs its tip from the window
instead (`floatTip`, `.tip.floating`, position fixed; 2026-10-05). Placed
inside the check, the comparison's Batch tip was cut off by the check's edge
and lay under its sticky head; the `.compare-seeds .tip` rule that opened it
upwards is gone. The tip goes under the badge where it fits, else over it -
neither past the topbar nor the window's foot - moved in from the window's
sides, and is placed again on any scroll, the box's own included, while its
badge holds the pointer or the focus (`followFloatingTip`, a capturing scroll
listener in app.js). It is hidden while the badge is scrolled out of the box
(`.help.clipped`).

In one column `main` is `minmax(0, 1fr)`. A bare `1fr` is `minmax(auto, 1fr)`,
whose least width is the panel's min-content, and a running job's Now line -
one unbroken line - set it, so under about 680 px the page scrolled sideways
for as long as the job ran, with Cancel past the window, rather than letting
the line's ellipsis take the prompt (2026-10-05 area review).

It replaces `@media (max-height: 900px) { .panel { position: static } }`
(496bfb1), written because everything past the fold - Generate, Cancel, the
error line, Run grid - was unreachable until the very end of the gallery
released the panel. That rule never applied: it and the `max-width: 900px`
query sat above the equally specific `.panel` rule, which came later and so
won, and the panel stayed sticky at 1400 x 900 and in one column below 901
px alike. 900 px was a guess besides: the 2026-10-04 UI review (U1) measured
the panel at 1489 px with the grid open in a 1305 px QHD window and at 1089
px idle in 1040 px, both past it, while the gallery's paging moves the end of
the page away as it is reached. The `max-width` query now sits below `.panel`
and really unpins the one-column page. No height query is kept as a fallback
for a page without scripts, which cannot generate anyway, and one below the
rule would override the measurement on every window under its height.
`overflow-y: auto` on the panel was rejected: the Examples menu, Animagine's
tag menu and the right-hand tips hang out past the panel's edge, and a scroll
box clips them. The panel stays sticky at z-index 10, so its tips still paint
over the cards.

Opening the grid fold by hand - a click on its summary, as Enter and Space
on it are - brings Run grid into view (`revealGridRun`): the panel is placed
for its new height first, since the ResizeObserver reports only after the
frame (and then under the pointer that opened it), Run grid is revealed as a
focused control would be, and where the panel is still in the page's flow
the page scrolls to it (`block: 'nearest'`, smooth unless reduced motion is
asked for). It listens for the click rather than the toggle event, which
`restorePanel` and `resetPanel` set off as well: a fold restored at load
scrolls nothing. `#btn-grid`'s `scroll-margin-bottom` is the gutter, the
panel's bottom padding and its border, so the page's scroll leaves Run grid
where a panel held by its bottom keeps it, with room for the preview's reply
to add a line. `tools/smokes/smoke-wide.json` checks all of it at 2560 x 1305,
2048 x 1040 at 125% and 1400 x 900, and the page's scale at each (the wide
tier's, below). The wide tier makes the panel taller and lets the prompt box
grow with its text, by as much as seven lines: that is a change of the
panel's height like any other, placed as above. On the FLUX fake with a
one-image last-run banner, at 2560 x 1305 the idle panel was 1,132 px of the
1,216 it can rest in, and still rested; at 2048 x 1040 it was already held by
its bottom (1,071 px), and the short-window tier keeps it a little shorter
than it was (1,034 px) while 70 px wider. By 2026-10-20 Load settings from
PNG, Notify when done and the banner's second line (More seeds, Finish run)
had made it 1,221.5 px with the banner, so at 2560 x 1305 it holds by its
bottom 5.5 px above its resting top (65.5 against 71) until the banner is
dismissed (1,131 px, resting). Held is the rule working, not a fault: at
scroll 0 the panel is in the page's flow either way, and scrolled, its top
stays under the topbar. smoke-wide holds both; it had expected the panel to
rest with the banner up and failed there since those additions.

The banner's Finish run counts (EXP-01, 2026-11-03) were only in the
button's tooltip, where the sheet's run line already said them as text. They
are a line of their own, `#last-run-finish`, between the banner's words and
its buttons: the preview answers after the banner is up, and words before
the buttons that grew when it landed would move them under the pointer. So
the line is there from the first display ("Checking Finish run…"), one line
high whatever the answer (`nowrap` and an ellipsis, the whole text as its
title). Appending the counts to the banner's text instead would rewrap it
and shift the buttons. The line costs the banner 26 px (18 px of text and the
gap) when Finish run is shown: at 1400 x 900 a cancelled grid's banner ran
851-965 px rather than 851-939, already below the fold either way, with
Generate (bottom 797) unmoved, since the banner sits under it.

## Design tokens

`web/style.css` opens with tokens on `:root` - seven type sizes, the four
greys between `--text` and `--muted`, the spacing ladder, control heights,
radii and the layout's widths - under a table saying what each is for. They
came in on 2026-10-04 (step 5 of that day's UI review plan, U92) at the
values the page already had, checked pixel for pixel against the commit
before them at 1400 x 900, 2560 x 1305, 2048 x 1040 at 125% and 800 x 900,
and by every element's computed style in thirteen states. Those shots are
of freshly loaded pages, compared viewport by viewport. Rows of the panel
sit on half pixels (the size presets are 26.5 px tall), so after a scroll or
a change of the panel's top the browser can raster them a device pixel off
from a fresh page's, with every box where it was; and a full-page or element
capture lays the page out at a passing 1 x 1 viewport, where the one-column
rule now applies and the panel goes static, so such captures of the panel
are not comparable across the move of that rule below `.panel`. The point is
the steps after it: a wide tier or a short-window tier is one media query
overriding `:root`, not a restyle of every rule (the panel stays unpinned by
measurement, never by a window-height query; see the sticky top above). So
the type scale keeps the page's seven steps (10 to 16 px) rather than the
review prototype's five: the prototype's size names where a size has one use
(`--fs-xs` to `--fs-xl`), and role names, `--fs-label` and `--fs-body-sm`,
for the two steps it does not have. A value one rule alone uses - a hairline, a
pill's padding, a chip's state colours - stays a literal, and a glyph sized
to a box of its own (the ? badge, a finding's mark, the stars, the close and
arrow buttons) keeps its size, since scaling the type should not grow an
icon inside a fixed circle. A control's height is its token: the vertical
padding is worked out from it, `(height - line - border) / 2`, which is
exactly the 7 px a ghost button always had, so a tier that raises a height
or a type token gets that height without restating a padding. `--warn` and
`--star` are the same amber with different meanings; `--accent-strong`, the
primary buttons' fill, came in as the accent itself and `--line-strong`, the
controls' borders (inputs, selects, ghost buttons, presets, the ? badges), as
`--line`, so that the step after could change them alone for contrast (below),
leaving `--line` on the panel, cards, viewer and folds. `--topbar-h` is the topbar's
set height rather than a floor under its content, so the sticky top and the
check heading's scroll margin, which read it, read the real height whatever
a tier does to the buttons in it.

**The wide tier** (step 6 of the plan; U14, U15, U84, U96, U103, U90) is
`@media (min-width: 1800px)` overriding `:root`, and a second query for a
window under 1150 px tall inside it. At 2560 x 1305 the page had been the
1400 px page stretched: a 330 px panel (12.9% of the width) of 10-12 px text
and 19 px caption buttons, a five-line prompt box showing half of a
guide-length prompt, twelve 171 px cards a row - smaller than at 1400. The
type grows with the window: `--ramp` is `(100vw - 1800px) / 760`, a length
from 0 at 1800 px to 1 px at 2560, and each size is today's plus its steps
times it, capped at 2560's - body 14 to 15.5 px, captions 12 to 13.5, sub-labels,
hints and tips 11 to 13, badges 10 to 12. So nothing jumps at 1800, and QHD at
125% (2048 CSS px) gets a third of the increase: Windows already draws its
11 px as 13.75 device px, and the review measured that panel past its window
before any change (U15's verifier would have gated the type at 2200 px for
that reason; the ramp is the plan's answer instead). The layout steps at
1800: the panel `clamp(400px, 18vw, 480px)` (461 px at 2560, 400 at 2048),
the cards `clamp(200px, 9vw, 260px)` (eight a row at 2560, seven at 2048) or,
with the gallery head's S, `clamp(150px, 6.5vw, 180px)` (eleven and nine),
the search box to 480 px, tips to 320/380 px, small counters to 72 px, the
controls taller (fields 44 px, the primary 48) and the topbar with them. In
the wide tier the prompt box grows with what is typed, `field-sizing:
content` from five lines to twelve (eight under 1150 px), capped in lines
rather than in the window's height: a box 40% of the window tall would add
400 px to a panel already past the fold at 125% (U14's rule tension). The cap
is the growth's, not the user's: dragging the grip writes the box's height
inline, and the rule applies only to a box without one
(`#prompt:not([style*="height"])`), so a dragged box keeps the height it was
dragged to, as under 1800 px. The drag was the way round a long prompt before
the tier, and a grip that stopped at eight lines took it away at 125%.
`field-sizing: content` is Chromium-only - a risk the review's recommended
direction named - so in Firefox the box stays at five lines and scrolls; the
page is driven in Edge and Chrome, and the drag still works there. The
short-window tier keeps the type and the widths with compact controls of its
own - about today's heights rather than the wide tier's (a field 40 px, the
primary 44, the small buttons 28, two pixels over today's for the larger
type in them, and the tiny ones 26), today's panel padding and topbar, and a
12 px gap where today's is 14 - so at 2048 x 1040 the panel is about as tall
as before while 70 px wider. The secondary controls followed the fields in
a later pass: the tiny buttons - the Prompt caption's Examples, Check and
Reset, the check's Apply and Use rewrite - were 24 px tall with 12 px type
at QHD, about 2 mm on a 27-inch screen, and are 30 px at a caption's type -
except a finding's Show, which sits inline in the finding's sentence: at 30 px
it stretched its line by 8 to 10 px, so there it is the line's height (no
block padding, a 1.2 line height), an inline target (2026-10-05); tick boxes
18 px; a tag chip's × a 24 px target taken from the chip's
padding, so the chip keeps its size; reference chips up to 96 px, four to a
row, badged "image N" as the prompt names them, their × 24 px; and the tools
a card, a long run's tile or a result's row show `--h-tool`, 32 px. Under 1800 px every token is today's, which is where the
smokes run and why their computed-style checks hold. The widths the review's
later work added are tokens on the same table, each with its wide-tier value
beside it: the Runs picker's `--runs-w`, the lightbox's column `--lb-side-w`,
the docked prompt check's `--dock-w`, the result's column `--result-w`,
`#recent`'s `--recent-w` and `--recent-min`, a long run's least tile
`--strip-min`, the lightbox's arrow circles `--lb-nav` (40 px; 52 from 1800 px),
the most of a prompt shown above its facts, `--prompt-cap` (twelve lines,
`12lh`, at every width), and Gallery beside's column `--library-w`
(`clamp(440px, 27vw, 720px)`) with its least card `--thumb-min-beside` (200 px).

Some of the same change is not scale but contrast and focus, and applies at
every width: `--line-strong` is `#666680`, 3.33:1 on the
panel and 3.11:1 on the fields where `--line` was 1.24 and 1.15 (U24; the
review plan's `#62627a` is 2.92:1 on a field), `--accent-strong` is `#6a4cf0`,
white on it 5.4:1 where the accent gave 4.35 (U89, U92), `--danger-strong`,
the delete dialog's Delete fill, is `#b4233a`, white on it 6.5:1 where
`--danger` - the red of text and edges - gives 3.0, placeholders are
`--muted` (5.16:1, U89), and a disabled box in one of the panel's field rows
(`.panel .sub > input`, `select`) is dimmed like a greyed one (U94) - not
every disabled input in the panel, since under 901 px the prompt check sits
there and its comparison's "original" box is disabled because it always
runs. `color-scheme: dark` on `:root` turns the scrollbars,
checkboxes, spinners and select lists dark and `accent-color` ticks the boxes
in the accent (U21); it also turns Chromium's `outline: auto` focus ring near
black on this background, so the same change gives every control the page's
own ring, `:focus-visible` at the lowest specificity (2 px of `--accent-2`,
10.4:1), which any control with a focus style of its own outranks. Checkboxes
had none at all: the text boxes' `outline: none` caught them and their border
does not render (U54). A text box's focus is two pixels of the accent, since
one pixel of it beside the stronger border was a 1.3:1 change. The LoRA select
is drawn as the text boxes are, by its id alone: a rule for every select would
restyle the comparison's selects in the panel under 901 px (U21). Danger red
on hover is a `.danger` class on Cancel, a queue row's ×, Cancel queued and
Delete unstarred, not every small ghost button (U91) - and on Reset since it took the panel
with no way back (U68; "Panel persistence") - and a tip lets clicks through
(`pointer-events: none`, U139): one pinned open by a click lay over the Refine
dialog's scale buttons and swallowed the clicks meant for them. A tip's line
breaks are kept only where its text has them (`.tip.pre`, set by the code
that writes it), not on every wide tip, which broke a tip written in the
markup wherever its source lines fell.

## The panel's Sampling and Output rows

The review plan's step 13 gave the panel Sampling and Output headings, a
Conditioning fold for the LoRA and references, the dead negative box collapsed
to one line, and neutral size presets with an underline for the recommended
ones. Of those, the Sampling caption came in with U92 (it groups the sampler
boxes), and the rest was superseded by fixes with a measured reason behind
them. The Conditioning fold was not built: U95's own recommendation replaced
it with two CSS cuts - a greyed reference field's empty chips row hidden, and
an empty `#run-hint` taking no line - which took 57 px off the panel, and the
review's risk list said the fold would hide the LoRA select from anyone who
uses adapters every time. The negative's collapse went for the readability of
a carried-over negative (True CFG is its own field), and the presets keep
U81's mark rather than an underline (The prompting guide: the selection reads
first). The Output caption, which U95 had called optional, came with U45.

**The Output group** (2026-10-05). U45 found the seed box 107 px wide at 1400,
showing eleven of a seed's sixteen digits: the 41 px dice square and its gap
in the row took the room of six. Its advice was not to add to the 296 px row,
and this takes from it. Seed, Batch and Repeat form a group (`#output-caption`,
the Sampling caption's twin, role=group), one line at every width, with
`#run-hint` under the row inside the group. The dice (`#btn-dice`) sits in the
Seed name's line, as the ? badges do, the line's height, its target reaching
past its frame (`::after`: 6 px up - to the caption where it shows - and 4 px
down to the box, 25 px or more in all), so the seed box has the row less the
two counters: 156 px at 1400, for a 16-digit seed's 121 px. The Seed field is a
div with `<label for="seed">`, since a button inside a label becomes the
label's control; the tab order is the dice, Seed, Batch's ?, Batch, Repeat. The
first fix wrapped Batch and Repeat under the seed, which with the caption put
Generate wholly below the 900 px window at scroll 0 (top 977.5 against 884), and
the review sent it back. With the row one line, the caption's line and gap
(24 px) were the only height the group added, and that still put Generate below
the window at 1400x900 (top 908, against 884 with 16 px showing before), so the
recheck sent that back too. Shown from 1800 px whatever the window's height, it
did the same on short wide windows: Generate's top at 901.5 at 1800x900, and
5 px cut off its bottom (951.9) on a maximized 1080p browser at 1920x947. The
caption now shows only in one column and in the wide tier on a window taller
than 1150 px, where the Output group is exactly as tall as the Sampling one
(Generate 1000-1048 of 1305 at 2560). Elsewhere it is the group's name alone,
visually hidden (absolute, 1 px, clipped) - the row's own names say what it is,
as LoRA's and Weight's do - under `(900px < width < 1800px),
(min-width: 1800px) and (max-height: 1150px)`, the complement of the one-column
query and the wide tier, fractional widths included. There the group is its
row's height, and Generate's top at scroll 0 is 884 at 1400x900, 877.5 at
1800x900, 883.6 at 1920x947 and 890.9 at 2048x1040 at 125%. It is hidden at
2048x1040 at 125% too, where with it Generate fit (915.6-959.6): the caption
follows the compact controls' one breakpoint rather than a height bound of its
own measured against today's panel. Tightening the panel's gaps on short
windows was the alternative; it would have moved every field under 1800 px,
where the smokes are written, for 24 px. smoke-wide holds 1400x900, 1920x947 and
2048x1040 at 125%.

**References and LoRA under the grid fold** (2026-10-10). Testing found the
panel short of height: on QHD at 125% (2048x1040) a running batch's bar sat
at the window's foot (1038 of 1040 on the FLUX.1 fake, a two-line run hint)
and the elapsed line under it (`#cell-note`, 1098) past it. At scroll 0 the
panel is in the page's flow, and a sticky top - however negative - never
lifts a box above its place in the flow, so nothing in `panelPos` could show
them without the page scrolling, which it never does by itself. What sat
between Sampling and Output was the reference field and the LoRA row, both
rarely used and greyed on most checkpoints; they now sit last in the panel,
under the grid fold's summary, and everything from Output down moved up by
their 105-107 px: Generate's top at scroll 0 is 776.5 at 1400x900, 775 at
1800x900, 780.3 at 1920x947, 786.4 at 2048x1040 at 125% and 884.3 at
2560x1305, and a batch's bar and elapsed line end at 934 and 993.5 at
2048x1040 (1044.6 and 1108 of 1305 at 2560). At 1400x900 and 1920x947 the
elapsed line still runs past the window at scroll 0 (978.5, 985.3; the bar
920.8 and 926.6) and comes into view as the page is scrolled, as before; the
topbar's mirror shows the job at every size. No gap or control height was
tightened for it, which would have moved every field under 1800 px. The
grid's LoRA weight axis, which used to point up at the adapter, says LoRA
below; opening the fold at 1400x900 now brings Run grid into view with
References and LoRA still under the window rather than holding the panel by
its bottom, Run grid no longer being its last block. Tab from the panel's
last stop reaches the stage as before; that stop is now the LoRA row's.

**The Step cache row under the grid fold** (2026-10-27). The Step cache
select (`.execution-cache-row`) first went in between Sampling and Output,
and its 26 px and the panel's gap moved Generate and everything under it
down 40 px: a running batch's progress ran past the foot of a 1400x900
window (smoke-narrow), a Reuse's Undo fell out of sight at 2048x1040 at 125%
(smoke-delete), and with Custom size open Generate's middle sat at 899.5 of
900 (smoke-numeric-inputs). It now sits after the grid fold and before the
LoRA & references disclosure: below everything a job adds under Generate and
below the grid's summary, with References and LoRA still last, so the
panel's last Tab stop is unchanged.

**The run hint under Generate, the counters on the time's line**
(2026-10-10). The review of the move above sent it back: at 1400x900, the
size the smokes are written at, a running batch still showed only its Now
line, and at 1920x947 the step bar and the time ran past the foot. Two things
stood between Generate and the time that a job's own lines could do without.
The run hint ("12 images: 3 batches of 4, one after another, seed +4 each,
from a random start.") sat in the Output group above Generate, two lines
that came the moment Batch or Repeat passed 1 - exactly when a batch runs -
and pushed Generate down 41 px as they did. It now sits under Generate,
after `#progress`: Generate no longer moves as Batch and Repeat change, and
while a job runs its progress comes between, so the hint, not a control,
moves (Batch and Repeat are described by it, since it left their group).
And the progress block gave each bar a 20 px row for its counter beside it
and the time a line of its own: 78 px under the Now line. The bars are now
two full-width lines and the counters share one line under them with the
time ("batch 1/3 · 13/20  4s elapsed · ~14s left"), 42 px: the rows are
`display: contents` in a wrapping flex line, so a long grid cell line wraps
whole to a line of its own under the counters rather than in a column. On
the FLUX.1 fake (a two-line negative caption) a 4 x 3 batch's progress ends
at 895.1 at 1400x900, 901.2 at 1920x947 and 906.6 at 2048x1040 at 125%, all
at scroll 0; before, 978.5, 985.3 and 993.5. At 1536x864 (1080p at 125%
with no browser frame) the Now line, Pause and Cancel are in view and the
bars (864.5-875.5) and time (895.1) are not; fitting them too would mean
tightening the gaps or the box heights of every field under 1800 px, and a
real browser at that scaling is shorter still. The alternatives looked at:
a sticky-bottom `#progress` would sit over Generate on any window shorter
than the panel down to it, putting Cancel under the pointer that pressed
Generate; hiding the run hint during a job would lift Generate under it.
smoke-narrow ran that batch at all three sizes; 1536x864 was fitted later,
with the panel's tokens alone (next).

**A short two-column window** (2026-10-20, TODO UI#8). Matt chose to fit
1536x864 itself - 1080p at 125% full-screen - rather than a maximized
browser there (about 1536x758, which would need some 140 px: a shorter
prompt box, a one-line negative and tighter presets) or leaving it to the
topbar's mirror. 31 px were wanted. Under 900 px tall, between the one-column
query and the wide tier, the panel sets `--panel-gap` 10 px (14) and
`--h-field` 37 px (41) on itself: its gaps and the prompt's, the sampler
boxes' and Output's heights give 44 px, so the batch's progress ends
at 851 of 864 (Generate 737-780; before, 777-820 and 895). The tokens are set
on `.panel`, not `:root`, so the dialogs, the gallery and the stage keep
today's heights on short windows; 1400x900, where the smokes are written, is
not short, and nothing changes there or at 1920x947. smoke-narrow holds the
batch at 1536x864@1.25 and the 14 px gap back at 1400x900.

## The live preview

**The live preview is a linear map from the latents, keyed on the VAE.**
`_step_end` hands `cb_kwargs["latents"]` to `latent_preview`: unpacked
through the pipeline's own `_unpack_latents` (FLUX's 4-arg staticmethod,
Krea 2's 3-arg method returning 5-D; klein has none and gets no preview),
multiplied by a 16x3 matrix fitted by least squares on the card from
pipeline-normalised latents (`(z - shift) * scale` for FLUX's
`AutoencoderKL`, `(z - mean) / std` for Krea 2's `AutoencoderKLQwenImage`;
R² 0.96 / 0.95 on real images), with a gain of `1/(1 - sigma)` because the
callback's latents are x_t not x_0, a 3-tap blur against the leftover
noise, nothing at all above sigma 0.9, and never on the last step. At most
one frame per 0.4 s, a ~5 KB JPEG at twice latent resolution as a data URL
in a `preview` SSE event. The whole thing sits in a try/except that logs
once and switches itself off: an exception out of that callback is how
`Cancelled` ends a job. `jobs.on_preview` checks `job.subscribers` **per
frame**, not once per cell - the browser opens its stream after the POST
returns, by which time an idle server is inside the first cell, and the
once-per-cell check skipped every first cell (found on the card, fixed).
The matrices cannot be validated in CI; the fit script and its date are
in the module docstring, and the frames were looked at.

**SDXL's map and the non-flow rule (2026-11-12, `GEN#6`'s SDXL half).**
Animagine became the open checkpoint a fresh visit suggests (`GEN#59`), and
every SDXL render showed a bar with no picture: the catalogue maps SDXL to
`AutoencoderKL/4` and no map existed. The first two maps' recipe was in the
docstring but its script had not been kept, so it was written down as
`tools/fit_latent_preview.py` and run on the CPU from the Hugging Face cache
(no download, no card): the posterior's mean, normalised as the pipeline
normalises (`(z - shift) * scale`; SDXL has no shift, scale 0.13025), against
the image area-averaged to latent resolution, every fifth image held out. Its
images are Windows 11's stock wallpapers and lock-screen photos (26, two
512 px crops each): installed everywhere, nobody's own pictures, and nothing
to download. Before trusting it on SDXL, the script refitted FLUX.1 Krea
[dev]'s VAE on the same images and reached 0.966 held out, against the
original fit's 0.964 on its own images (the shipped FLUX matrix scores 0.898
on these; it stays as it is, looked at on the card). SDXL's fit, from
Animagine's VAE (`sdxl-vae-fp16-fix`), scores 0.909 held out and 0.905 on
Kohaku's and NoobAI's VAEs (the original SDXL VAE's weights), so one map
serves the family. Four channels hold less colour than sixteen, hence the
lower figure and a softer picture.

SDXL's schedulers (Euler, Euler Ancestral; NoobAI's zero-terminal-SNR
Euler) are not flow matching: their latent after a step is
`x_0 + sigma * eps` with sigma from about 14.6 (4096 for NoobAI) down to 0,
where `render`'s gain, threshold and blur were written for
`(1 - s) x_0 + s eps`. `latent_preview.flow_view` is the one translation:
divide by `1 + sigma` and read `s = sigma / (1 + sigma)`, which is that form
exactly, so the rule stays one rule (flow's 0.9 is sigma 9; the gain cap at
s 0.75 is sigma 3). A DDIM-style scheduler (DPM-Solver, UniPC:
`init_noise_sigma` 1) carries the latent divided by `sqrt(1 + sigma^2)` and
is multiplied back first. A `FlowMatch*` scheduler, and anything without an
`init_noise_sigma` (no flow scheduler has one), passes unchanged. The tests
judge the translation by each scheduler's own `add_noise`. Not done here:
FLUX.2's map (`AutoencoderKLFlux2/32`, klein, ERNIE and FLUX 3) stays
deferred, and SDXL's frames have not been looked at on the card.

A refine pass has a stand-in until its first frame: SDXL sent none then (it
has a map since 2026-11-12, above; FLUX.2's family still sends none), and the
viewer showed whatever image was there before for the whole pass, with nothing
naming the source. `runRefine` hands `startJob` a `placeholder` (the source's
full image - the thumbnail was a fourfold upscale at QHD - the result's size,
"Refining #N → W×H · strength s"), and at the job's first progress event with
no frame (for a pass a listing between jobs adopted before its POST answered,
the first after that answer: One watch per job) `streamJob` clears the strip
and shows the source dimmed and softened
at the result's aspect, captioned with the step and the time left. It is sized
as the result will be - a tile of the strip (`viewerTile`, "The results
viewer"), the picture at the result's aspect and its tier's height, the caption
where the result's tools will be - where a fixed 68vh height with the width
clamped cropped the source and stood taller than the result, which jumped the
viewer when it landed. A frame or the result replaces it, as either replaces
the other; it is never a record. The live preview is such a tile too
(`previewTile`), its frames in place of the picture and the step under it,
where it was a fixed 320 px image a third the size of the result it gave way
to. Both go in at the strip's end through `stripAppend`, which a long run's
scrolling strip follows ("The running batch on wide screens").

## The page scripts share one classic scope

`web/scripts/app.js` reached 3,200 lines - every section of the page in one
file - and was split on 2026-09-10 along its own section comments into
ten scripts `index.html` loads in order: `state` (the element table, every
`let` the page shares, the fetch helper), `sizes`, `status`, `generation`,
`panel`, `gallery`, `sheet`, `lightbox`, `tags` and last `app`, the wiring
and the boot; the prompt analyser added an eleventh, `analysis` (the check,
the critic and the comparison), between `tags` and `app` on 2026-09-27, and
the Refine dialog a twelfth, `refine`, between `lightbox` and `tags` on
2026-10-04. They stay *classic* scripts rather than ES modules on purpose.
Classic scripts share one global scope: a top-level `let`, `const` or
function in any of them is visible to all the others, so nothing needed an
export or an import, and - the reason that matters - a smoke step's `eval`
(`tools/browser.mjs`) still reaches `els`, `galleryRecords`, `startJob`,
`analysisResult` and the rest by name, which a module's scope would hide. The
contract that makes the order safe is that every script except `app.js` only *declares*:
a function in `sizes.js` may call one from `analysis.js` because every call
happens after all scripts have loaded, from a handler or from `app.js`'s
boot. A file that ran something at load would have to sit after everything
it touches; keep the wiring in `app.js`. The lightbox's pointer handlers
were once the exception, wired beside the code they belong to; the
2026-10-04 review's lightbox work (its comparison, strips and image
failures) grew them past "touching nothing outside it", and they are now
named functions in `lightbox.js` (`lbImageFailed`, `lbWheel`,
`lbPointerDown` and the rest) that `app.js` wires with every other handler.
`viewer.js` now holds the results viewer, and `lightbox.js` the shared
facts list (`factsList`) the viewer's column uses too. (2026-10-11: the
facts list and settings line moved to `facts.js`, and the comparison's
controls, divider keys and pass stepping to `lightbox-compare.js`;
`lightbox.js` keeps the view, layout, walk and gestures. The same day the
Examples menu moved out of `app.js` into `prompt-examples.js` and ERNIE's
Expand into `prompt-expand.js`, both declarations only, loaded after
`tag-chips.js`; their handlers stay wired in `app.js`, which is again only
the wiring and the boot, the last of 41 scripts.)

The same pass moved `tests/api/test_api.py` (1,300 lines) into `tests/fakes.py`,
the fixtures in `conftest.py`, `tests/helpers/api_helpers.py` and one `test_api*.py`
per area, and pulled `backend/search.py`, `backend/guides.py`,
`backend/backends/loading.py` and `backend/backends/schedule.py` out of the
three largest backend modules. `loading` takes `settings` as a parameter
rather than importing it: the tests replace the backend's `settings`, and a
second module-level copy would have gone on reading the real one.

The 2026-10-07 source audit split the larger feature files again, bringing
that list to 26 scripts. Submission, grid preview, streaming and job results
are separate; so are panel/history/viewer, gallery/actions/reuse, sheet
modelling/rendering/export, tag suggestions/token counts/chips, prompt
check/critic/comparison and the Refine dialog's prompt controls. Each original
group stays contiguous in `index.html`, with its executable declarations unchanged,
and the shared bindings and `app.js` boot contract remain the same. The eight
stylesheet links are consecutive sections of the old `style.css`, in its
original order, preserving the cascade exactly. Tokens and base layout remain
in `style.css`; the component rules live under `web/styles/`.

The same audit split the critic into runtime installation, process ownership,
context construction, pure reordering checks, answer validation and the coordinator; deterministic
prompt checks now share `prompt_text.py` and `prompt_order.py`. Public callers
still use `critic.py` and `prompt_rules.py`; tests patch the module that owns
the implementation, rather than an imported alias. Gallery and job routes
moved from `main.py` into router factories in `backend/api/gallery.py` and
`backend/api/jobs.py`. They receive callbacks for the app-owned worker and checkpoint
scope so they read current dependencies rather than capturing a second copy.
The generated OpenAPI contract is unchanged. Test modules were split by
responsibility too, retaining their test bodies and parameter cases. The full
inventory, reasons for keeping other long files together and verification are
in [the source audit](../maintainer/source-audit.md).

## First-time polish and cold operational feedback (2026-11-11)

The lightbox now keeps the current thumbnail under a pending PNG and only
reveals a full image whose request still owns the current record. Native
load/error events and asynchronous probes both carry that ownership, so a
quick walk cannot resurrect an old image or clear the next one's feedback.
One previous/next preload begins after the current image settles and clears
on close. The fake-gallery [5,000-row receipt](../measurements/gallery-5000-2026-11-11.json)
shows a fast first page and 16.7 ms median / 16.8 ms max nearby scrolling
after visible thumbnails decoded; append-all and huge-jump stress is
reported separately. It supplies no evidence for changing containment.

The broad verification also exposed a diagnostic-only browser startup
error: Edge's launcher can exit 0 after handing off to a child, before its
DevTools endpoint answers. A scratch proof observed that exit followed by
a live endpoint and a passing assertion. `browser.mjs` now keeps its
existing bounded readiness wait after successful handoff; nonzero exits
and signals still fail early. Cold handoff/timeout/signal regressions and
real Edge profile/a11y checks passed. This is an observation correction,
not a retry or browser restart.

The broad phone Create run also captured a separate tier-notification race:
both live media predicates had left phone mode, but `pageTier` and all
moved controls still belonged to the phone. Focus was a consequence, not
the missing transition. `initTouchLayout` now reconciles the same predicate
on a native resize as well as the two MQL notifications; a same-tier resize
does no DOM work. The regression withholds only the MQL listeners across
the actual emulated resize and retains the preview-close/history/focus/src
assertion, then restores normal listeners. No longer wait or synthetic
focus correction is used.

PR #67's first CI run then exposed the sheet landing's own settling race.
Three stationary root-scroll frames can precede a native smooth scroll's
start, so the submit button looked visible when focus was decided and was
later hidden under the topbar. A controlled 250 ms delayed native start
reproduced that exact geometry and failure. The requested sheet-head
alignment (clamped to the page end) now gates the three quiet frames, with
the same 1.5-second cap, gallery epoch and no-focus-stealing checks. The
original geometry, visible first-cell focus and next-Tab assertions remain;
the smoke now retains a landing screenshot for CI diagnostics.

The other CI failure was the late-neighbour fixture's isolation. A pending
gallery refresh could legitimately repopulate manually cleared local rows,
discover a neighbour and expand Compare before the fixture focused its
opener. A deliberately timed background read reproduced that exact failed
conjunction. A normal excluding gallery filter now keeps those reads in the
fixture's intended scope, with completed jobs/streams and explicit held
ladder replies. Product disclosure stays unchanged. The corrected comparison
and comparison-CFG smokes passed together under the exact CI Linux browser,
Node and private font metrics, with no rerun.

The remaining unblocked first-time and peer-review work is collected on
`todo/overnight-first-run`; individual findings own their Built notes.

PR #69's first hosted run exposed a separate Check-sheet focus race. A
second opening from the retained Check chip could leave focus on the hidden
✕ after closing: `closeAnalysis` tried to focus Check while its sheet was
still modal, before the hidden-state observer called `close()`. A controlled
250 ms tail around the native focus call retained that exact failed state.
`closeAnalysis` now calls the existing `syncPhoneCheck` synchronously after
hiding the answer, so the sheet closes before its existing focus handoff.
The same control passes with native closing/focusing preserved. Finding
Show still uses its separate dismiss-and-select path. The phone review's
[focus-order receipt](../maintainer/reviews/review-2026-11-05-phone.md#11-check-sheet-close-focus-order-2026-11-11)
owns the bounded browser evidence.

The installer's existing-token question distinguishes having a token from
having a model licence or enough memory. Saved choices still govern the
next start. Windows wording and ZIP/uv recovery, WSL's driver/CUDA/doctor
stops, service passcode warnings and commit-specific update receipts use
stubbed operations; none establishes a clean-machine or real-card install.
Shellcheck's correctness findings were fixed. The reviewed PowerShell
style diagnostics remain visible in the audit rather than suppressed.
Hosted installer CI still needs the deliberate ruleset change.

The page's first choice now reveals only its Models row and names that
checkpoint on Switch & load. Purely unavailable default performance choices
stay hidden, while invalid/nondefault intent remains repairable. Image-only
gallery actions preserve their row height when empty; Import and saved
searches remain reachable. Check's Findings lead a closed native Details
fold, tooltip leads describe the visible effect, and author context is a
hint rather than a warning. Instruction Edit remains visible for an evident
editor intent; a failed load offers no Finish for work that never started.
These are presentation changes, never new model/execution admission.

`/guide` renders the checkout's one usage file using MarkdownIt, already
locked transitively and now an explicit runtime dependency. Escaping raw
HTML, stable heading ids, repository-link rewriting and a separate style
sheet avoid an arbitrary file reader and avoid changing the app cascade.
Help opens it separately so reading cannot replace the composer. Anchor
tests validate links into the repository's other Markdown documents.

`/api/models/storage` is the deliberately slow, explicit inventory:
`scan_cache_dir` on a daemon thread, one reservation owned by the worker,
logical file bytes, shared catalogue ownership, converted trees and unknown
references reported honestly. Unreferenced does not mean unused or safe to
delete. No cache delete is designed into this slice. A catalogue repository
cached only at commits no retained reference records (a download from
before the recorded commit, or after a later upstream one) is that
checkpoint's other revision (`GEN#71`, 2026-11-13): its bytes are the
checkpoint's `other_revision_bytes` and its `cached_bytes` is null, the
Unknown Models' cache column already says (`model_info._hub_source_state`,
"main is mutable"). It was counted as 0 bytes and listed among other apps'
repositories, the classification a guarded delete would have been designed
on. An old revision beside a recorded one stays unreferenced.

Models > On disk (`GEN#68`, 2026-11-12, `web/scripts/model-storage.js`) shows that
inventory read-only: a fold collapsed by default, last in the picker's body
so opening it moves nothing above it, read on its first opening in a page
and on Refresh only, never on a timer or as the picker opens (a scan reads
every cached file's size). Model rows are labelled by catalogue name, an
unknown selection shows its known bytes with "+", one cached only at an
unrecorded commit "Unknown (its bytes)", and the fold says that rows
overlap and that "not referenced" is not "unused". It had no delete control
until `GEN#72` stage 3: the guarded delete was designed only after Matt had
seen this fold.

Matt's look over his real cache (2026-11-14) found one row named by a bare
id, Krea 2 Turbo's Nunchaku NVFP4 source: the page labelled rows from
`/api/models`' list, which carries lite ids only for Nunchaku on Linux. So
the server names every row (`entry`, `label`, `variant`) and the page shows
a lite id as a sub-line of its entry, "Krea 2 Turbo, Nunchaku NVFP4 files"
(`GEN#72` stage 0, [the delete's plan](../maintainer/plans/plan-model-delete.md#naming-the-nunchaku-row)).
The same stage attributes lite-infer's renamed repository (`lite_alias`) to
the lite id the app writes. Adding the alias to the catalogue ids alone
would not do: it has no recipe, so it would land in no `recorded` repository,
its files would count as unreferenced and it would show as an unknown row
of its own. Every revision of it is instead the written id's other
revision (`other_revision_bytes`): its file list is not the one the
retained reference records, even at the same commit. The delete takes an
entry as one group, so its lite and alias repositories have to be on its
row first.

The delete's planner (`GEN#72` stage 1, `model_cache_delete.plan`) is
read-only and works file by file from the inventory's own scan, not through
huggingface_hub's `HFCacheInfo.delete_revisions`: that works per revision
(the whole folder only when no other revision is left), while a revision
two entries share - SDXL base under Illustrious, WAI and RouWei, Anima-Base
under the three Anima entries - has to keep a sharer's files, and its
`DeleteCacheStrategy.execute()` swallows `PermissionError` and coordinates
with none of the app's locks. So the scan keeps a per-file index (first
hops, repository, revision, owners) behind its unchanged answer. A
repository only the entry's recipes name goes whole, old revisions,
unselected files and the rest included (Matt's answer 4); one another
entry names is planned file by file, and a file shared with another entry
is kept while that sharer is present and goes with the last holder
otherwise (answer 3: deleting WAI, RouWei and Illustrious in turn would
otherwise strand SDXL base). "Present" counts the selected, loaded and
saved-for-start entries and a Check fetch in flight, not only bytes on
disk: a selected Illustrious with nothing downloaded still reads its
Check tokenizers from SDXL base, and its next load or conversion needs
them. The selected entry itself is refused (answer 1), which closes every
fetch outside a load with one rule. A pending fetch is every fetch thread
still running, including one `prompt_encoding.unload()` forgot, because
the thread reads the files until it returns. An older converted tree is
attributed by its marker's `source.repo_id` and `source.filename`, never
the folder stem: the stem cannot tell a hand-made folder from the app's,
and the filename is what tells Anima Turbo's tree from Aesthetic's in one
repository. What cannot be proved safe is held, not guessed (a shared Xet
store, an unrecorded revision several entries could own, an older tree
from a shared source repository and a file neither uses now); until
stage 4 so was any removal inside a shared repository. A converted target
is checked against the converted root by name before anything looks at
it: a fake or test whose `HF_HOME` differs from the loaders' would
otherwise have the planner stat the real converted copies. Whether a
memory-mapped safetensors file blocks a rename on Windows is unverified;
refusing the selected entry is the guard, and the delete's rename-first
order (stages 2 and 3) is defence in depth.

The delete's converted-tree removal (`GEN#72` stage 2,
`model_cache_delete.delete`, no route yet) renames before it removes. A
converted tree is published by one rename and checked as a whole (marker
and `model_index.json`), so removing it in place would leave, on the first
file Windows will not let go, a marker-less target: "Incomplete converted
model cache; remove ... and retry", a load refused until someone removes it
by hand. Renamed first into `<target>-<8>/tree`, the loaders' own
`_is_work` shape, it stops being a hit atomically, a refused rename changes
nothing (`model_files_in_use`), and whatever an `rmtree` cannot finish is a
stale work directory the next load's `sweep_work`, or the next delete,
removes. An older recipe's tree is renamed into its entry's *current*
target's shape for the same reason: nothing else would ever sweep a
leftover of a recipe no loader names now. Both run under the loaders'
`WeakFileLock`, with a short timeout, since a conversion holds it for
minutes; the lock file is never unlinked by the delete (another process
may take it the moment it is released), though filelock removes it itself
on release on Windows. Under the lock the tree is re-read file for file
against the plan, so a tree that changed, became a link, or appeared since
is never taken. Until stage 3 the worker refuses any plan with something
to take from the Hub, so a delete can never stop half done at a part not
built yet.

Stage 3 (`POST /api/models/storage/delete`, Models > On disk's Delete…)
removes a repository the entry's group owns outright the same way: renamed
first, out of the Hub cache into a sibling trash
(`<hub>.auradream-deleting/<8 hex>/models--org--name`), then removed from
there. Not inside the hub: `scan_cache_dir` reports an unknown folder there
as a corrupted repository. Every repository of the group (the entry's own,
its lite ones, a cached alias) is moved before any is removed, so the cache
is consistent the moment the last rename lands; what an open file keeps is
already out of the cache, named by the inventory as a warning and swept by
the next delete. On Windows an open file fails its rename with nothing
changed (`model_files_in_use`); a hub that is a mount point fails it as
another drive, the same way. Every part is renamed before any is removed:
the converted trees first, under their lock (so a conversion running
refuses the delete before any Hub folder moves), then the repositories.
A refused rename anywhere, or a download begun since the plan, puts back
every rename already made: the first build removed WAI's converted copy
before trying its Hub rename, so a Hub file open in another program left
the copy gone and the repository on disk, a 200 with `remaining` where
the docs promised nothing removed. Only a rename that will not go back
leaves a partial delete, said in `remaining`.
The route reads the plan off the loop, then checks every guard on the event
loop with no await before `main._deleting_model` is set, and the worker
plans again under the scan reservation and compares the pin: a cache that
changed between the dialog and the press is refused with nothing removed,
and the page reads the plan and asks again. Its own flag, not
`_switching`, because `/api/status` reports it and the page must not say
"switching"; the owner task is shielded from a caller who leaves and
drained by the lifespan, as an unload's. The selected, loaded and
saved-for-start entries are refused, never deleted under a sharer's name
either. A removal inside a repository other entries use was held
(`model_delete_held`, naming them) until stage 4, and the inventory says
a plan's hold on each row (`delete_held`, the entry's plan run on the same
scan's index): the first build learned a plan's hold only from a press, so
Anima Turbo's Delete… looked free until pressed, and again after each
Refresh.
The page keeps a deleted
entry's row as its result line, sub-lines too, across the re-read: without
it every row below would move up and the next row's Delete… would land
under the pointer. A status poll that saw this tab's delete running is
forgotten when the POST answers: left, it said "Deleting …" over the
re-read's "Read at" and held every Delete… until the next poll. An entry whose remaining files are only those a present
sharer keeps has nothing to free, and its Delete… says so rather than ask.
`freed_bytes` is measured (the volumes' free space before and after) and
shown as "about": another writer can move it either way. The fake server
runs on a scratch `HF_HOME` of its own for the whole process, so a smoke's
delete can only ever reach the fake's cache.

Stage 4 deletes inside a repository other entries' recipes name (Anima
Turbo and Aesthetic's one repository at two commits, Anima-Base, SDXL
base) file by file, since no rename can take one entry's files out of a
folder another entry reads. So it cannot promise "nothing or everything"
the way a rename can; it promises the next best thing, a state the Hub's
own scan and the loaders always read: files missing from a pinned
revision, which the next load downloads again, never a corrupted
repository. The order is what keeps that true at every step. A revision
the delete empties loses its refs first: a ref naming a missing snapshot
is what `scan_cache_dir` calls corrupted, and the inventory would then skip
the whole repository, sharer's files included; detached, the revision is
still a plain one. Snapshot entries go before blobs, because an entry
whose blob is gone is the other corruption the scan reports (a broken
link); a blob goes only when no surviving entry's first hop names it,
checked again at the moment of the unlink, not only at plan time. Folders
go last, only empty ones, the snapshot folder only while no ref names it
and the repository's folder only once nothing is left in it, since the
scan needs `snapshots/` wherever the folder is. Before the first unlink the
parts are checked against the plan (sizes, mtimes, refs, a download begun)
after the converted and whole-repository renames, so a refusal still puts
those back and changes nothing; the first unlink refused does the same.
After that, an unlink Windows refuses (an open file) stops the step at
once and what stays is `remaining`: going on past an open file would only
lengthen the list of half-done revisions. One case cannot be made whole:
on a symlink cache a blob whose entries are gone but which is itself open
stays in `blobs/`, named by no revision, so the answer says to remove it by
hand; on Linux an open file unlinks anyway, and Windows caches rarely have
links. The last holder's delete can empty a row the fold was showing only
for its shared files (Turbo's, kept for Preview, once Preview goes), so
the page keeps that row too, as a line saying they went with it: the same
pointer rule as the deleted row's. The shared Xet store stays held: its
payloads serve several repositories, and nothing here can see who else
names them.

Status takes a different path: required-file stats plus selected-source
partial blobs, off-loop under the existing revision retry, sampled at most
every two seconds. Partial blobs can belong to another download in that
repository, so the number is approximate and not network speed. Unknown
selected-file maps or a changed mutable revision remove the denominator.
The server's load clock covers explicit/switch loads and waiting for the
card gate, keeps its first start across waiters and clears when terminal.
The desktop topbar, Models and empty viewer show the tally/clock; the phone
chip keeps its name/state and its Models footer shows the full tally.
Dynamic values are visual-only beside stable live-region state. Cache-free
bytes drive advice, not refusal; disk-full/connection failures get typed
retry words while existing Hub/auth categories retain precedence.

## Use prompt

Built 2026-11-10 (`GEN#53`, [the peer review's R7](../maintainer/reviews/review-2026-11-10-peers.md#r7-prompt-recall)).
A prompt came back only with everything else (Reuse settings, which also
takes the seed, the size and the sampling) or through the clipboard (Copy
prompt, then a paste into each box). Use prompt, after Use seed in the
image's menu, writes the prompt and the negative prompt and nothing else.

Choices, and why:

- The pair, not the prompt alone. A negative written for another prompt is
  rarely the one wanted with this one, and Reuse already treats the two as
  one thing. So a record with no negative empties the negative box. What
  that costs is covered by the Undo.
- Through `rewriteBox`, so Ctrl+Z in each box walks back. A box that holds
  the text already is not written: an identical write would add an empty
  step to its undo history and clear a prompt's translation for nothing.
- The Undo is the note under the prompt (`offerPromptUndo`), as an
  Example's is, not Reuse's note at the panel's foot: only the two boxes
  changed, and that note takes no panel height. It puts the negative back
  only while the box still holds what the write left, since the note
  retires on a change to the prompt and would not notice a negative typed
  since.
- From the lightbox it closes the lightbox, as the lightbox's Reuse does.
  A modal dialog leaves the page inert, so the boxes cannot take the focus
  a typing write needs; the fallback is assigning `.value`, which empties
  the undo history. Use seed can stay in the lightbox because the Seed box
  is written by value.
- Held on an instruction edit. Its words describe a change to its source
  and mean nothing to a text-to-image prompt, which is also why an edit's
  Reuse never fills the panel.
- No scroll of the page. The panel moves to show the prompt where it is
  stuck beside the gallery; on a one-column page the card's "Prompt set"
  is the answer in sight. A phone shows the Create view, where the box is.

Not built: Recent prompts under Examples, the review's second slice, which
waits on whether this one falls short. It would be the only way back to a
prompt whose job saved no image.

## Wave 1 viewer and triage additions

Three standalone classic-script additions extend comparison, derivation
inspection and rapid gallery review:

- **Visual Prompt Diff** (`web/scripts/prompt-diff.js`, tested in
  `tests/frontend/test_prompt_diff.py` and `tools/smokes/smoke-prompt-diff.json`):
  pure prompt tokenizer (tag or word mode, `PROMPT_DIFF_MAX_TOKENS = 400`),
  bounded LCS diff engine and safe DOM renderer reused by lightbox
  comparisons, blind compare reveal, triage Best-anchor comparison and
  contact-sheet summaries.
- **Lineage tree dialog** (`web/scripts/lineage.js`,
  `web/styles/lineage.css`, `tools/smokes/smoke-lineage.json`): renders the
  derivation tree, missing/truncated notes, batch-mate siblings strip and
  lightbox handoffs returned by `GET /api/images/{image_id}/lineage`
  (`backend/lineage.py`).
- **Fast Keyboard Triage** (`web/scripts/triage.js`, `web/styles/triage.css`,
  tested in `tests/frontend/test_triage.py` and
  `tools/smokes/smoke-triage.json`): keyboard-driven review dialog opened from
  the gallery head or the `T` shortcut, supporting Fit/1:1 zoom, Keep/Skip/Bin,
  Set Best, Compare Best (with inline prompt diff) and Undo.


