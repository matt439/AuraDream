# Design notes — Prompt guides and assistant

[All design notes](../design-notes.md)

## The prompting guide

**Every profile carries a `guide`**: `prompt` and `size` prose for the ?
badges on the Prompt box and the Size presets, a `pixels` range in
megapixels with a `pixels_word`, and the authors' `examples`. The prose
rides in `/api/status`'s `hints` under `prompt` and `size`, beside the
control tooltips it is shaped like; the data is `ModelStatus.guide`
(`backend/schemas/model.py` `PromptGuide`), because the size line, Examples menu and optional tag
helper need numbers and lists, not a sentence. `hints_for` passes the guide's
prose through the same `.format` as the control hints, so the paragraphs
hold no braces. The checkpoints here disagree about nearly everything a
prompt can be - FLUX.1's CLIP reads 77 tokens and its T5 512 (256 on
schnell in BFL's reference, not in this app; schnell's guide says both),
Qwen-Image's encoder is prompted to *describe the image by detailing the
color, shape, size, texture, quantity, text, spatial relationships*, ERNIE
ships a rewriter this backend leaves out and so expects the expanded form
typed in - and about sizes: FLUX.1 is documented
for 0.1-2 MP, Krea 2 Turbo for 1k-2k, Krea 2 Raw *trained to 1k*, Baidu
lists 1 MP shapes only. A user who has read that "some are only validated
at 1 MP" was right to ask which.

**The word matters as much as the range.** A model card's "supports 0.1 to
2 MP", a README's "recommended 1024-1280" and a report's "trained to
1328x1328" are three different promises, so the size line quotes the
profile's word - `above the 1.64 MP this checkpoint is recommended for`,
`below the 1 MP this checkpoint is documented for` - rather than one
verb for all. The line warns a tenth outside the range: the 1 MP presets
land at 1.04-1.08 MP and every profile's range has to admit them
(`test_every_guide_admits_the_1_mp_presets`), or a fresh page would open
on a warning. The preset buttons use that same tolerance and are marked
(`.recommended`) when the full size they would choose is inside the range and,
when a guide publishes a finite `aspects` list, uses one of those framings:
aspect buttons are judged at the current megapixel tier, and tier buttons at
the current aspect. The VRAM warning stays and stacks after it.

**An example is not a range** (2026-10-05). NetaYume, NewBie and WAI publish no
size range at all; their `pixels` is the span of the sizes their authors' own
examples use - NetaYume's 1024² and 1024x1536, NewBie's 1024², WAI's 1024² floor
and 1024x1344 reference. That span still drives the presets' marks, but the
line said "above the 1.6 MP this checkpoint is documented for" under a tip
saying 1.57 MP was no supported maximum. Their `pixels_word` is `example`, and
`pixels_source` says whose sizes they are, in the size prose's words: NetaYume
"above the 1.57 MP of the authors' example sizes" (two guides' sizes, so
authors), NewBie "of the author's example" (one size, one author), WAI "of the
author's reference sizes", since its floor is the size its author says to
exceed rather than an example; the presets' titles read "within the span of
…", or "about the size of …" for one size, never what the checkpoint is "for".
The word decides this, not equal bounds: ERNIE's (1, 1) is documented and
Kohaku's 1024² recommended. A test ties the word to the size tips that say no
maximum and sets `pixels_source` exactly there
(`test_the_example_word_is_exactly_where_the_prose_says_no_bound`). `fmtMp`
quotes every bound to at most two decimals, trailing zeros dropped: one decimal
had misquoted 1024²'s 1.05 MP as 1.0, Anima's 512²-1536² (0.26-2.36) as 0.3-2.4,
Illustrious's 2.25 as 2.3, Animagine's 0.98 as 1.0, Krea's 1.64 as 1.6 and
Qwen-Image's 1.77 as 1.8.

**A typed size takes the nearest framing.** Where a guide has `aspects`, a size
typed in is judged by the preset aspect nearest its ratio within 3%
(`framingOf`), not by any guided aspect within 3%: 7:4 and 16:9 are 1.6% apart,
and 1400x800, exactly 7:4 (which ERNIE's table has not got), had read as 16:9.
A size in a guided framing that is not one of `resolutions` (1008x1008 on ERNIE,
1232x832 on Animagine) is "not one of the recommended sizes"; any other framing
is "not a recommended aspect". The test holds every listed size to the same rule
(`test_a_guides_aspects_are_presets_and_its_sizes_their_framings`): Animagine's
1216x832 is its 3:2 at 2.6%, ERNIE's 768x1376 its 9:16 at 0.8%.

**The selection reads first; the range is a mark.** A marked preset used to be
filled green, and on Turbo all 17 buttons were, on FLUX 15 - the largest
saturated block in the panel - while the chosen one differed from its
neighbours by a 1.4:1 fill (the 2026-10-04 UI review, U81). Now the chosen
preset is the accent's fill with white text and `aria-pressed="true"`, and a
marked one has brighter text, a green edge and a dot in its corner, absolutely
placed so it widens nothing. A strip where every button is marked
(`all-guided`: FLUX's aspects at 1 MP, everything on Turbo) drops the marks,
which say nothing there; the size line still quotes the range. The classes and
`presetIsInGuide` are unchanged. Each strip is a `role="group"` with one tab
stop, the chosen preset (or the first where the size is none of them), and
the arrow keys, Home and End move focus along `strip.querySelectorAll('button')`
- the pairs are nested - without choosing: a choice persists the panel and asks
for a preview, so it waits for Enter, Space or a click. The 17 size stops had
put Generate 36 Tab presses from the prompt (U105).

**A tag checkpoint's empty prompt shows tags.** The static placeholder is
prose, which failed Animagine's own style check. `applyGuide` writes the start
of the authors' first example, cut at the last comma within 60 characters and
ended with ", …", where the guide's `tag_helper` is Danbooru vocabulary and
not `hybrid_prompt` (Kohaku, Illustrious and WAI document prose as well), and
puts the markup's placeholder back elsewhere (U133).

**A pair of inverses is one box on the strip.** The thirteen aspects used to
sit in the order they were added - landscape/portrait pairs, but 16:9 ahead
of 3:2 and 9:7 behind both - and the strip, `Object.keys` of the table, showed
that. The table now lists 1:1 and then each portrait framing followed by its
landscape inverse, pairs from nearest-square to widest; `buildPresets` wraps
two adjacent inverses in a `.pair` container drawn as a segmented box, so
the pairing is the table's order and nothing else, and `syncSize` walks the
strip's buttons rather than its children. `test_the_aspects_are_in_strip_order`
holds the order, and the browser and README copy tests compare key order along
with the values. Portrait first in a pair is how the request was phrased.

**Orientation is the inverse preset, not a width/height swap.** The button
derives `b:a` from the selected `a:b`, looks it up in the same `SIZES` table and
routes the result through `choose()`, so dimensions, active/recommended states,
grid preview and panel persistence all move together at the current tier. Every
non-square entry is asserted to have an inverse with transposed dimensions.
For 1:1 there is no distinct inverse, so the button is disabled and greyed.

**FLUX.1 Krea [dev] has its own profile entry for the guide alone.**
`krea-dev` sits ahead of `flux` (its id carries that token) as a copy of
the flux profile with Krea's guide: Krea's README recommends 1024-1280 px
sides and 28-32 steps at CFG 3.5-5, which FLUX.1 [dev]'s card does not,
and the checkpoint's whole point is photographs without the oversaturated
look. `test_krea_dev_is_flux_to_the_controls_and_its_own_to_the_guide`
holds the numbers and the control hints identical so nothing about a
request changed. `test_every_catalogue_entry_has_a_prompting_guide`
refuses the fallback's "Unrecognised checkpoint" text under a checkpoint
the menu offers by name, on the official id and the lite-infer one.

**The Examples menu builds on open** from the list the last status
carried, so a status that lands minutes late behind a load is not stale by
the first click. A pick writes the box through `writeBox`, as typing would,
so Ctrl+Z brings back what it held, and tells the preview, the chips and the
remembered panel the way `choose` does; over a prompt of the user's own it
also shows "An example replaced your prompt." with an Undo, until the box
holds anything else or 15 s pass. On a two-column page it lies over the next
field's caption, out of the sticky panel's flow, so nothing moves; on one
column the chips come straight under the box, and lying over their first
row it took their clicks, so there it takes a line of its own - and so it
does while the negative box is greyed, when that caption says why and holds
the button that wakes it: lying over it, the note left "Negative prompt
(ne" of the sentence. A Reuse takes it, and it takes a Reuse's Undo: one
Undo on offer at a time ("Per-control defaults and Reuse"). Assigning
`.value` had emptied the undo history: the menu opens over
the prompt, and one stray click replaced minutes of work for good, the
panel saving it at once. The note is the prompt's one note (`#prompt-note`,
which Expand's and Reset's words share since 2026-10-05, Reset's lying in
the box it emptied rather than under it: ERNIE-Image Turbo, Panel
persistence), and hangs under the token line where that shows (Animagine
XL 4.0). It is a `role=menu`, named by its button (`aria-labelledby`), and keeps that promise: ArrowDown,
Enter or Space on the button opens it on its first item (its items are no
Tab stops, so a Tab from the button went on to Tags and closed it unread),
the arrows walk it round the ends,
Home and End jump, Escape hands focus back to the button, and focus leaving
it closes it - it stayed open over the prompt after a Tab. Where the
checkpoint takes reference images and none is attached, an example that
edits a picture "this" prompt takes to be there (`prompt_rules.EDIT_PROMPT`,
copied as `EDIT_PROMPT` in prompt-examples.js and held equal by a test) says "needs a
reference image" beside the authors' words, which stay as written. An
example that is a template - Z-Anime's portrait and landscape templates -
says beside it which slots it leaves to fill ("fill in
[character]"; two by name, more as the first and a count), and a pick selects
the first (`templateSlots`, `setSelectionRange`, `scrollToSelection`), so what
is typed next replaces it; selecting writes nothing. When the pick left the
caret at the end, the obvious first image on Z-Anime encoded "[character]" as
words, and only a manual Check said so (2026-10-05 area review). The slots are
the placeholder rule's own patterns, sent as `guide.slots` (`guide_for` passes
them on, and nothing else of `analysis`), read case-insensitively and held by
a test to syntax both engines read alike: data, like the examples, not the
rule. The
examples are verbatim from the authors - a model card's demo
prompt, a prompting guide's, a blog caption - because a checkpoint's own
examples are the shortest way to learn its voice, and because an invented
one would be a claim about the model with nothing behind it.

**Examples describe a scene** (2026-10-07). The catalogue audit found three
quality-only stubs: WAI, NoobAI and RouWei. NoobAI now uses its complete
Diffusers example; Z-Anime puts its complete "Good" scene before its two
editable templates. WAI and RouWei use explicitly labelled, contiguous
author scene excerpts: WAI's full gallery prompts exceed the 77-token CLIP
window, while RouWei separates style/quality from its scenes with `BREAK`,
which this app does not implement. The words inside each excerpt are unchanged
(including RouWei's original `kimonostand` typo). Quality actions remain in
Tags; an excerpt is not the author's full sampling recipe or a claim to
reproduce their image.

`guide.example_notes` maps the exact prompt to its editing note; `guide_for`
and `PromptGuide` carry it to `applyGuide`, which resets the map on every
status. The Examples menu displays it beside the text and never inserts the
note into the editor. Keying by text keeps a note attached when examples are
reordered. The catalogue regression rejects quality-only examples and a menu
containing only fill-in templates. Existing author-rule checks still apply.

**An example that parts from its own guide says so** (2026-10-12 review,
R27). Every rule over every example found the authors' own samples drawing
the check's notes: all four FLUX.1 Krea [dev] examples under the 30-80 words
the tip above the menu asks for, BFL's hello-world sign unquoted on eight
checkpoints, Illustrious's and Kohaku's prompts out of their documented
order, Qwen-Image's bookstore without its positive magic. A user who picked
one and pressed Check was told the authors' sample was wrong. The examples
stay verbatim; an `example_notes` entry says the gap beside each ("Author
sample: under 30-80 words, its sign's text unquoted"), and
`test_the_authors_examples_draw_no_finding_unnoted` runs every rule over
every example and fails on a finding about the example's words that no note
covers. Findings about something else - the negative box, the references, a
template's slots - are left out: the menu says the last two itself.

Sources checked 2026-10-07; token counts include special tokens in **both**
of each SDXL checkpoint's actual CLIP tokenizers, loaded on CPU:

- WAI: [Miku underwater](https://tensor.art/images/990778028365743217?model_id=990778216270553015)
  and [oni in kimono](https://tensor.art/images/990778122855024231?model_id=990778216270553015),
  WAI0731's v17 gallery; prefix excerpts, 44 and 40 tokens.
- NoobAI: [pinned author card](https://huggingface.co/Laxhar/noobai-XL-Vpred-1.0/blob/66aa55e3469c27c29a89813cd35dd95fb7485fa1/README.md),
  complete Arlecchino/graphite prompt, 76 tokens.
- RouWei: the PNG parameter metadata in [epsilon example 28](https://huggingface.co/Minthy/RouWei-0.8/blob/95b524750edf2dcbc84967ded3d1bc99deed3b53/examples_epsilon/28.png)
  and [epsilon example 33](https://huggingface.co/Minthy/RouWei-0.8/blob/95b524750edf2dcbc84967ded3d1bc99deed3b53/examples_epsilon/33.png),
  complete scene chunks, 71 and 72 tokens. Both identify epsilon hash
  `1aba15decd`; their omitted recipe includes hires/ADetailer.
- Z-Anime: [pinned card's Prompting Guide](https://huggingface.co/SeeSee21/Z-Anime/blob/0f5fb51464638a2f7328a1d74590281e63e1fde2/README.md),
  complete shrine-maiden scene; the template examples remain available.

All other catalogue menus already had substantive author examples. The
unknown-checkpoint fallback stays empty: there is no known author guide for
an arbitrary model id. These are source and text-budget checks, not new GPU
image-quality measurements.

Sources, checked 2026-09-10. FLUX.1: BFL's prompting basics
(<https://docs.bfl.ai/guides/prompting_unified_basics>), the launch post's
"0.1 and 2.0 megapixels" (<https://bfl.ai/blog/24-08-01-bfl>), the model
cards, the reference CLI's 1360x768 and its multiple-of-16 rounding
(<https://github.com/black-forest-labs/flux>), diffusers' 77/512/256
limits. Above 2 MP degrading is community evidence
(<https://huggingface.co/black-forest-labs/FLUX.1-dev/discussions/32>), and
the guide says "users report". Krea [dev]: <https://github.com/krea-ai/flux-krea>
(1024-1280, 28-32 steps, CFG 3.5-5), <https://bfl.ai/blog/flux-1-krea-dev>
("overcomes the oversaturated 'AI look'") and
<https://www.krea.ai/blog/flux-krea-open-source-release> ("opinionated",
the "AI look"). FLUX.2 [klein]: <https://docs.bfl.ai/guides/prompting_guide_flux2>
(subject-action-style-context, 30-80 words, quotes, no negative prompt,
JSON prompts, 64x64 to 4 MP with 2 MP recommended) - written for [pro]
and [max], applied to klein by family; the klein cards say only "prompt
following is heavily influenced by the prompting style", and every example
is 1024x1024. Krea 2: <https://github.com/krea-ai/krea-2> `docs/prompting.md`
("natural language", "long detailed prompts yield best results", quotes
for text, "up to 2k"), its README ("1k ~ 2k", Raw "trained to generate
upto 1k", "TRAIN on Raw and RUN on Turbo"), the technical report
(<https://www.krea.ai/blog/krea-2-technical-report>: 256/512/1024 px
stages, a text-rendering reward, an encoder chosen for multilingual
generalisation) and "rich, carefully constructed captions that describe
images with dense visual detail". The "validated at 1 MP only" claim was
**not** found for Turbo in any official source; the guide says 1k-2k
documented and 1024 px the top pretraining stage. Qwen-Image: the README's
positive magic and resolution table (<https://github.com/QwenLM/Qwen-Image>;
the HF copy's 1472x1140 is not a multiple of 16 and GitHub's 1104 is used),
the report's 1328x1328 final stage (<https://arxiv.org/abs/2508.02324>). Z-Image:
<https://huggingface.co/Tongyi-MAI/Z-Image-Turbo> ("512x512 to 2048x2048
total pixel area", bilingual text), the maintainers' "works best with long
and detailed prompts" and "does not use negative prompts at all"
(<https://huggingface.co/Tongyi-MAI/Z-Image-Turbo/discussions/8>), the
report's "up to the 1k-1.5k range" (<https://arxiv.org/abs/2511.22699>).
The undistilled Z-Image: <https://huggingface.co/Tongyi-MAI/Z-Image>
(guidance 3.0-5.0, 28-50 steps, and a negative prompt "Optional, but would
be powerful when you want to remove some unwanted content"; checked
2026-09-28). ERNIE-Image: the card's seven 1 MP shapes and 8 steps at
guidance 1 (<https://huggingface.co/baidu/ERNIE-Image-Turbo>), the rewriter's
system prompt in `pe/chat_template.jinja` (expand a brief description into a
"content-rich, detail-sufficient visual description"), the report's
Ministral-3 encoder and 256/512/1024 stages (<https://arxiv.org/abs/2605.25347>);
its tokenizer's 2048 is the config's, not a card statement
(`model_max_length` in each repo's `tokenizer/tokenizer_config.json`, and the
report's own words are "we adopt Ministral-3(3B) ... as the text encoder";
checked 2026-09-28). The undistilled ERNIE-Image:
<https://huggingface.co/baidu/ERNIE-Image> (guidance 4.0, 50 steps; checked
2026-09-28). FLUX.1 Kontext [dev] (`KONTEXT_GUIDE`, kept by its exact id,
the catalogue's last entry; checked 2026-10-29): BFL's Kontext image-editing page
(<https://docs.bfl.ai/kontext/kontext_image_editing>: "Change the car color
to red", the iterative edits' captions, "The most effective way to edit text
is using quotation marks around the specific text you want to change", "tries
to match the input image dimensions as closely as possible (rounded to
multiples of 32)", 3:7 to 7:3, "All outputs are ~1MP total") and its overview
(<https://docs.bfl.ai/kontext/kontext_overview>: "keeping everything else
untouched", "Replace 'joy' with 'BFL'", and [dev] as "Editing mode only").
Both are written around the [pro] API. The guide's `pixels` are the span of
those examples' output sizes; the 512x512 it runs at is this card's
qualification (`docs/verified.md`), not BFL's, and the measured drift is the
one sentence the critic is not given.

**The guide is also data: `analysis`.** Each guide dict carries its
checkable statements as an `analysis` entry for the prompt analyser's rule
checks (`prompt_rules`) - a documented order's steps, a word range, "quote
the text", "describe what you want" - and every entry holds the words it
rests on as `cite`, a verbatim piece of that guide's own `prompt` prose (or,
for `author.placeholder`, of one of its examples), with a URL of its own or
the guide's. The prose stays the claim and the entry only points at it; the
next section says why that is enforced by a test. `analysis` is a key inside
the guide, not a profile key - a top-level one would reach
`ModelStatus.defaults` through `defaults_for` and fail its validation - and
is left out of `guide_for`, because the page shows findings, not the rules
behind them; the one exception is the placeholder rule's patterns, passed on as
`guide.slots` for the Examples menu (above). `FALLBACK_GUIDE`'s is empty. Sources the entries cite beyond
those above, checked 2026-09-27: BFL's unified guide covers the whole FLUX
family (FLUX.1, Kontext, FLUX.2; <https://docs.bfl.ai/guides/prompting_summary>),
and its technical page (<https://docs.bfl.ai/guides/prompting_unified_technical>)
is where "working without negative prompts" lives, with a table of
replacements ("no people" to "empty", "deserted", "solitary") and "Front-load
the positive description — word order signals priority"; its building page
(<https://docs.bfl.ai/guides/prompting_unified_building>) carries the 30-80
word table and "Start with a clear subject". Krea 2's
<https://github.com/krea-ai/krea-2/blob/main/docs/prompting.md> is the
natural-language, long-detailed and quotes guidance, and its companion
<https://github.com/krea-ai/krea-2/blob/main/docs/expansion.txt> - the system
prompt Krea publishes for an LLM of your choice to expand prompts with - is
where "one cohesive paragraph" comes from ("Write one cohesive paragraph
after the thinking block. No bullets, JSON, or markdown").

## A local prompt-writing assistant

`PA#18`, 2026-11-16. Matt asked for all three tasks: turn ideas into prompts
with conversational follow-ups, improve an existing prompt, and find Danbooru
tags from a description. The [implementation and card handoff](../maintainer/plans/plan-prompt-assistant.md)
own the detail. He commissioned the source and preparation for GPU testing,
explicitly holding that testing.

The critic already supplies a pinned, measured local runtime with bounded
context, verified downloads and process ownership. Its request is deliberately
conservative: it may not invent scenery, objects, mood or lettering. A new
assistant request gives Create permission to develop ideas while asking Improve
to keep the user's intent unless its instruction changes it. It uses the same
Qwen3-4B Q8_0 and llama.cpp pin as its default. On 2026-11-17 Matt requested
selectable Qwen3-8B and Qwen3.5-4B alternatives. Qwen3-8B uses the author's
Q4_K_M GGUF; Qwen3.5-4B uses llama.cpp's maintainers' Q8_0 GGUF. Each has a
fixed revision, size, hash and sourced sampling/thinking profile, using the
existing b11206 build whose source supports both architectures. Source support
does not qualify their runtime, memory or prompt quality. Qwen3-4B stays the
baseline for the held GPU comparison. The existing critic remains its own
Check workflow and keeps its configured model.

The assistant's model select remembers only its id, in guarded localStorage.
Each request captures its selection before preparation, which returns immutable
paths, label and profile rather than changing shared critic state. Concurrent
preparation cannot substitute weights or settings for a waiting answer. Switching
between answers retains the bounded conversation; each answer keeps its own
model label. During an answer the select is held with a reason. Opening the
sidebar only checks files; Send triggers verified downloads of the selected
GGUF and shared runtime if missing. The UI distinguishes download bytes from
unmeasured memory requirements. All assistant card testing remains held.

Matt's 2026-11-17 layout review moved writing out of Examples into a direct
Assistant button. His follow-up placed it at the right end of the desktop
topbar, above the sidebar it opens, rather than across the screen in the left
prompt toolbar. Phones retain their prompt-toolbar access to the full-screen
assistant. A nonmodal right sidebar keeps the editor
usable alongside the conversation. Wide windows reserve its width; smaller
windows overlay the workspace, with a full visible-viewport panel on phones.
Both phone and narrow desktop overlays contain focus and make covered
workspace surfaces inert. Closing the pane or reaching the side-by-side
layout restores the workspace. At short fine-pointer sizes the pane scrolls
its controls so a returned draft still has readable space.
Native tool dialogs remain available. A synchronous scoped release lets the
existing editor writer retain native Undo while the phone pane covers it.
Earlier messages retain their drafts, while only the latest answer offers Use.
Conversation stays in page memory. Apply is explicit and undoable, tied to the
source editor/checkpoint snapshot, and keeps the sidebar open. Its own applied
text becomes the next conversational source; external edits and Undo still hold
stale suggestions. The follow-up text box stays in a fixed compose area while
replies scroll above it; incoming drafts and progress text cannot move the
writing controls. Sending clears the message field immediately and shows the
sent instruction in the conversation. Replies leave newer typing and focus
alone. A failed or stopped request restores its exact instruction only when the
field has stayed empty and untouched, so retry is explicit and later edits win.
Send takes the conversation to its end; new replies follow only while the reader
stays near the bottom. Reading earlier messages never moves the workspace or
pulls the conversation down. The wider chat pane is 600 px on ordinary desktop
windows and 680-900 px in the wide tier. Task selection shares its header where it fits;
the two-line message box and Send/Stop share one compact composer. Drafts put Use beside
their title and show explanations directly below the prompt as compact secondary
text, so no Notes disclosure row consumes space. Three short drafts fit together
on a wide desktop. About the local assistant holds setup and privacy details
at the bottom. A line beside Send identifies the items that may go to
Danbooru for verification in Find tags or on a tag-vocabulary checkpoint.
Prompt/help stay above the writing tools. Reset is the last button on the same
toolbar row as Examples, Tags and Check, aligned at its right edge.
Draft cards use the same muted purple surface as the tag tray, with a strong
outer border. Their inline notes share the card's surface, distinguished by
smaller, softer text and a little space rather than an internal dividing line
or a second coloured block. If a model repeats a
complete draft in its conversational message, that prose stays in a closed
Assistant note below the cards. Unique conversational replies stay visible;
the complete message and structured drafts remain in the conversation data.
The model's output contract also explicitly keeps prompt text and notes in
their structured fields rather than repeating them in the message.
The latest draft cards carry numbered badges. Plain 1-3 within the assistant
uses the matching option outside fields; Alt+1/2/3 works from the message box.
These press the ordinary Use action, retaining its source holds and Undo, while
editing fields, modals, menus, composition and held/repeated keys keep their
usual ownership. Old conversation cards do not advertise active number keys.
Each tag-list option also shows Added and Removed names with +/− prefixes and
green/red text. These are server-computed exact name changes against the prompt
sent for that reply, using the existing text reader and tag normalization. They
are not model explanations or dictionary verdicts. Prose and ambiguous mixed or
structured prompts offer a literal wording comparison inside More instead.
Equal/added/removed segments are computed by the server and reconstruct both
texts; a bounded broad replacement handles expensive repetitive comparisons.
The page uses text nodes rather than interpreting model text as HTML.
The response's aligned
`draft_changes` metadata remains with its page-memory answer, so Apply or later
edits cannot change that comparison; the model's history excludes those lists.
Replies that arrive after Stop, closure, reset or a newer request cannot change
the editor. Bounded history refuses excess input instead of forgetting earlier
instructions silently. Task changes now keep the conversation, so Create,
Improve and Find tags can be stages of the same idea. A question-only answer
is valid instead of forcing the model to invent a draft before clarifying it.

The 2026-11-17 workflow review added an explicit continuation after manual
editing or a context limit. Continue shows the current prompt, negative prompt
and a short editable brief. A changed negative prompt is shown immediately,
including when cleared. Acceptance checks that source again, keeps the transcript
visible and starts a new bounded model-history span; it does not silently
discard old instructions. Old draft application stays held until a new answer.
If an option was chosen for Refine, Continue previews it and offers an explicit
checked choice to keep that focus; adopting the brief still leaves the editor
unchanged.
Pinned requirements accompany the brief. Their server checks mean only that
an exact, case-sensitive phrase occurs with appropriate word boundaries;
they cannot establish semantics or image fidelity. Each reply captures its
pins: changing them holds its Apply controls while allowing a new request with
the revised requirements. Refine this option captures
its own focused prompt without writing the main editor or rebasing the source
snapshot. Selecting an old option after an external edit, then clearing its
focus, still requires Continue to review that changed source and its brief.
An exact editor match marks Current prompt. An unread reply offers Jump to
latest and leaves the earlier transcript's controls, focus and scroll position
in place. Jump focuses the sidebar's status so Ctrl+Enter still sends to
Assistant. The compact composer can explicitly expand.

More actions work on current and earlier cards: Copy, Save as snippet, Refine,
CPU Check and comparison selection. Saving prepares the existing snippet editor
for an explicit Save and preserves unsaved/recovery state. Check reads a draft
with current settings without applying it. Comparison preparation captures the
chosen prompts and settings on four shared seeds, previews that payload and
requires Generate comparison to submit it. It leaves prompt/grid fields alone;
Repeat, grid axes and Then refine do not apply. This lets prompt alternatives
be evaluated without claiming that polished wording predicts image quality.
Requirements and Compare stay reachable in short panes. A phone snippet Insert
closes the covering assistant before rewriting, making the destination visible
and preserving the normal native Undo path.

The phone sidebar permits vertical overflow when its header and composer no
longer fit the visible viewport. Its conversation remains the only scroller
when they fit. This also covers a focused option and expanded message: the
earlier below-200-pixel fallback left Send, Stop and Requirements clipped at
250-300 pixels, a plausible visible height above a software keyboard.

Find tags separates the model's proposed explanations from authoritative tag
verdicts. Candidate names go through the same tag index as the existing tools;
a confident model answer does not validate a tag. Network failure is unchecked,
and the UI cannot insert it as a verified choice. Message instructions and
dialogue history stay local; candidate tag names and draft comma items reach
Danbooru. This extends
the earlier wiki-finder decision without making the LLM a replacement index.

Matt's follow-up screenshot showed unrecognised Danbooru names inside Create
and Improve drafts. Their prompt text now uses the prompt editor's existing
validation endpoint on tag-vocabulary checkpoints, sending the exact draft
plus its first 64 comma items. The frontend adds read-only underlines and a
More > Tag validation disclosure, including full verdicts and Recheck. Known
names, unknown names, aliases and unchecked items remain distinct; index failure
never makes a name invalid. Server-classified hybrid prose stays neutral, with
dictionary lookup details kept separate from the known-tag count. This is
authoritative name lookup, not an LLM judging its own suggestions or a guarantee
that a checkpoint was trained on every indexed tag.

Per-answer cache records follow the exact text, checkpoint and revision across
current/earlier renderings. Request/epoch guards and aborts prevent closed,
reset or switched conversations receiving late annotations; reopening can
resume an unfinished check. No annotation changes the original draft used by
Use, Copy or follow-ups, and aliases are shown rather than silently rewritten.
The change is frontend-only over the existing tag API and does not expand the
assistant's backend response schema or lift its GPU hold.

Matt's next screenshot showed the drafting problem behind those verdicts:
sentence fragments used as tags, invented template metadata and an old
assistant-created identity carried into a newly named character. The writing
question now explicitly prioritizes a latest subject/scene replacement over
earlier dialogue and source text, while preserving pinned-conflict clarification.
The first draft stays close to the request; variants cannot add people or change
the count unasked. Danbooru tag portions are asked to use established individual
names and preserve complete multiword names, rather than filling optional
template slots with invented metadata. Strict tag guides get a separate
pose/setting/object decomposition instruction; hybrid guides keep prose support.
Up to three complete guide examples share a 1,200-character allowance and are
marked as format references, never extra scene requirements. This improves the
question sent to the model without silently rewriting its answer. Dictionary
annotations remain authoritative; fewer invalid names and better semantic
fidelity still need real-model evidence under the existing GPU hold.

The subsequent model-guidance review made each checkpoint's positive order,
offered prefix/suffix and negative recipe explicit in every assistant question.
This is drawn from the existing guide and order reader, not a second model
table. Recommendations keep their qualifications; no template asks the model
to invent missing metadata. A negative recipe belongs in labelled draft notes,
never the positive prompt. The request has no generation scales, so profile
support and CFG/True CFG thresholds are conditional facts, not proof the typed
negative runs. All sourced sentences and excerpt caveats are retained; the
existing token gate refuses excess input instead of silently pruning later rules.

Examples previously lost their guide notes: some are inherited, omit a quality
chunk or intentionally differ from the preferred order. Both LLM questions now
retain those qualifications and prioritize explicit guidance over example
exceptions. The critic keeps its existing system budget by omitting an example
and its note together when necessary, retaining all sources and reported findings.
The source audit also added the Anima family card's conditional negative recipe
without passing its score tags to Aesthetic or Preview, and RouWei's partial
advice to place prose after style/quality tags without changing its artist-at-end
fallback or claiming a complete tag order. The
[assistant owner](../maintainer/plans/plan-prompt-assistant.md#checkpoint-tag-and-field-review-2026-11-17)
records the model coverage and CPU checks. These question changes remain
unmeasured for real-model accuracy under the existing GPU hold.

Inference shares the critic's transient child and the job gate. Preparation and
post-answer tag verification stay outside the gate; no assistant request loads
image weights. Stop names one ticket, including when it overtakes its POST, and
must not stop a different request. The child must be gone before the next card
holder begins. A ticket-owned metadata status route names preparation,
downloads, waiting, startup, writing and verification, including actual transfer
bytes where supplied by the downloader. A stopped/terminal ticket is frozen;
its bounded status retention cannot update a later answer. These polls do not
count as activity or acquire a model reader, and contain no conversation text.
Local readiness and first-use download size are visible before Send. Download
bytes remain distinct from VRAM. The old critic's latency and memory measurements do not qualify
the new task's input/output budgets, semantic fidelity or cancellation path.

The offline test-pack tool writes no measurements and executes no session.
CPU and fake-browser checks are recorded in the owner; actual GPU evidence is
still a future, separately authorized session.

