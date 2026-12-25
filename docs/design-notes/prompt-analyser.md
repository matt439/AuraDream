# Design notes — Prompt analyser

[All design notes](../design-notes.md)

## The prompt analyser

The request was a tool that says whether a natural-language prompt is
structured right and in the right order, and how to improve it. The research
behind it (2026-09-27) found that "the right order" has an author's answer
on only some checkpoints: BFL's family guide puts the subject first for FLUX.1,
its FLUX.2 guide gives subject, action, style, context for klein, the tag
checkpoints' cards and Illustrious's report give tag orders, and NewBie's
captioning instruction gives XML field orders - while Krea 2's guide gives no
order, Qwen-Image's only in the 2512 rewriter's portrait flow, Z-Image's
rewriter a processing order rather than an output one, ERNIE's only in a
rewriter prompt its README does not link, Z-Anime's only for its 4-step
variant, NetaYume's only from its parent, and WAI's only its quality recipe
at the end (checked as a two-step order: subject and scene, then quality).
So there are three layers, each answering what the one before cannot, and
each held to the one before:

1. **Check** (`POST /api/prompt/analyze`) - what the checkpoint's own
   tokenizers do to the text (`prompt_encoding`) and what the guide says that
   a rule can check (`prompt_rules`). Deterministic, instant, on the CPU, and
   sourced by construction.
2. **The critic** (`POST /api/prompt/critique`) - what only reading can
   judge: whether the subject really comes first in a sentence, whether "shot
   on film" is a camera, what a better sentence would be. A local model held
   to numbered author sources, told the rule findings, and its rewrite put
   back through layer 1.
3. **Compare** (`GridRequest.prompt_variants`) - where the authors wrote no
   order, or an order is only a claim, the user's own seeds on this checkpoint
   are the evidence: original, reordered, rewrite and the user's own version
   as one grid, one sheet row each. A "reordered" row is a pure permutation
   of the original, so a difference between the two rows is the order and
   nothing else - which is why the user's own version exists: on a sentence
   prompt Check has no reordering and the critic's rarely survives
   `is_reorder` (below), so the reorder the user writes is the only
   one there is.

**Check works cold.** It takes the body Generate would send
(`PromptAnalysisRequest`), because half of what a checker says depends on
the rest of it: a negative prompt at CFG 0 on Krea 2 Turbo, or without True
CFG on FLUX.1, never runs, and that is `applied()`'s answer, which
`backend.applied()` gives from the profile before a load. It runs off the
loop, on a daemon thread of its own as the model load does (`_detached`),
never calls `ensure_loaded` and never takes the gate, so it answers in
a moment on a cold server and beside a running night - a first use's tokenizer
download holds it `LOAD_WAIT` at most (below). The negative prompt is
measured and checked only as `applied()` runs it: a budget for a negative the
pipeline drops is a number about nothing, and a negation in the prompt is a
warning only where no negative prompt runs. `POST /api/prompt/measure` is its
encoder layer alone, for the tag chips' count and cut and the token line under
the prompt where no chips show (both under "Animagine XL 4.0"): the same
`_detached` thread, no rules and no tag lookup.

**The encoder layer measures the string the pipeline builds.** No pipeline
here parses A1111 or ComfyUI weighting - diffusers has no prompt weighting,
and compel and sd_embed are not installed - and every overflow is cut silently
from the right: the SDXL negative prompt, every Qwen-encoded pipeline, ERNIE
and Anima never say so, and the others' warnings go to the server console.
`prompt_encoding` loads each checkpoint's own tokenizers on the CPU and counts
over the exact string: Krea 2 and Qwen-Image's 34-token system turn, Z-Image's
and klein's chat template with the pipeline's `enable_thinking` (on and off
respectively), NetaYume's system instruction and `<Prompt Start>` (the
negative gets none), and a boundary merge counted the way the tokenizer counts
it. The budgets that come out, which builder A matched against each pipeline's
own truncating tokenizer call: FLUX.1 CLIP 75 (one pooled vector - T5 reads
on, so its cut is info) and T5 511; Krea 2 507, its suffix appended after
truncation and never cut; Qwen-Image 512 after its 34 system tokens, the
template tail lost past 507; Z-Image and Z-Anime 509 (504 before the assistant
turn goes); klein 509 (500); NetaYume about 237 (255 for the negative, which
is sent bare, so its row carries no `role`; until the 2026-09-28 review it
said the negative shared the instruction's budget); NewBie Gemma 3 511 and
Jina 2046; Anima Qwen 512 and T5 ids 511; ERNIE 2047; SDXL 75 per CLIP. Past
the clean budget Z-Image, klein and Qwen-Image encode an unterminated user
turn (`encoder.template_tail`). The cut finding quotes the words from the cut
on, starting at the beginning of the word the cut splits. Chinese and Japanese
put no spaces between words, and until the 2026-09-28 review that walk back
ran to the prompt's first character, so the message named the opening as where
reading stops. Now Han and kana, and their 、，。, stand alone; Hangul does
not, since Korean spaces its words. A walk back longer than half the
40-character snippet (a URL, Thai, an unspaced Hangul run) quotes from the cut
instead. Every template string, length and thinking switch copied into
`encoder_table` is held equal to the installed diffusers source - and to this
repo's Anima and NewBie pipelines - by reading those files in
`tests/test_prompt_encoding.py`, so a diffusers upgrade that moves one fails a
test rather than the counts. The table is first-match on the id like
`_PROFILES`, exact ids first, reusing the loaders' pinned constants; its
tokens are narrower than the profiles' (`flux.1`, so FLUX.2 klein never
reaches FLUX.1's CLIP and T5). Control tokens are found by tokenizing, from
each tokenizer's own special tokens and the markers its chat template uses,
not from a list: Gemma 2's and 3's `<s>` and `</s>` turned out to be ordinary
HTML-strikethrough tokens beside `<b>` and `<table>`, which the research's
table had wrong, and `<think>` counts only where the template uses it (klein,
Z-Image, Z-Anime). A typed control token is compared with the stored one
through the tokenizer's own normalizer. CLIP lowercases before it matches its
added tokens, so `<|EndOfText|>` is its EOS; until the 2026-09-28 review that
typing read as an unknown character, because EOS is also CLIP's unk id, and
`<|STARTOFTEXT|>` went unflagged. FLUX.1-Krea-dev's CLIP-L stores its EOS with
`normalized=False`, so there the same typing is text and is not flagged.

**A first load is a download, and nothing waits on it for long.** Tokenizers
load from a directory - converted tree, then the Hub cache, then the Hub - not
a Hub id, because transformers 5.16 loading a fully cached pinned tokenizer by
id with `local_files_only` failed; the download patterns are tokenizer files
only (`*.json`, `*.txt`, `*.model`, `*.jinja`), since NewBie's tokenizer
folder sits beside 8 GB of weights. A load runs on a daemon thread of its own
and is kept only after it succeeds, so a gated repo or a first use offline is
retried next time. Until the 2026-09-28 review a load was cached under the
lock `unload()` takes (`translation.py`'s pattern), and the Hub fetch inside
it held that lock: `snapshot_download`'s `repo_info` and `list_repo_tree`, on
huggingface_hub's shared httpx client with `timeout=None`. So Unload and
shutdown waited out a first Check's download, forever on a stalled connection,
while `/api/status` said ready over no weights. Now the lock guards only the
cache and the loads in flight (`_loading`), and concurrent checks share one
load. `measure` starts every encoder's load before waiting on any, and waits
`LOAD_WAIT` (30 s) for all of them at most; past that the encoder is reported
as still loading while the load goes on, and the next check finds it cached.
`unload()` forgets the loads in flight: one that lands afterwards is handed to
the check waiting on it but not cached, and the next check starts a fresh
load, so Unload is also how a stalled fetch gets retried. The bound is a wait,
not an HTTP timeout: the only way to give that client a timeout is
`set_client_factory`, which is process-wide and would bound the weight
downloads too, so a fetch stalled for good keeps its thread until the process
exits. The Unload route says "unloaded" as soon as `try_unload` succeeds,
before the translator, critic and tokenizers let go. `measure` never raises
and says what it could not check in `encoders_detail`, each unchecked encoder
under its own reason, so "check again in a moment" never speaks for a gated or
broken tokenizer beside it. It did raise once: `json.loads` on 3,000 nested
`[` throws `RecursionError`, well inside the 4,000-character limit -
`_is_json`, `detect_style` and `is_reorder` now catch it. No status route
loads a tokenizer, because a first load can be a download; Unload and shutdown
drop them with the pipeline.

**The rule layer makes "never invented" mechanical.** Each guide's
`analysis` entry (previous section) holds the words a rule rests on as a
verbatim piece of the prose the ? badge shows, and
`test_every_cite_is_the_guides_own_words` fails an entry the prose does not
contain - so a rule can only be a statement the page already makes, and a
`guide` finding carries that cite and its URL to the page. What rests on an
author's example rather than the prose is `author` (Z-Anime's `[character]`
and `[location]` slots). Pattern matching with no author sentence
behind it - quality boilerplate on a prose checkpoint, a repeated tag - is
`heuristic`, carries no cite, and the page labels it Heuristic. The authors'
own example prompts raise no warning against their own guide (a test), apart
from those template slots; some raise info - Kohaku's own example departs
from its documented Epsilon order, two of Illustrious's put `masterpiece`
mid-prompt, FLUX.1's and klein's are under 30 words - which is why order and
length are advice, not warnings. A tag's Danbooru category (character,
series, artist) comes from the chips' own lookup (`_lookup_tags`, so the two
cannot disagree), only on a Danbooru-vocabulary guide - or one whose rules
read artists, Anima's - and a tag or hybrid prompt, or, for the artist rule
alone, a prose prompt's tag-shaped items (`prompt_rules.lookup_items`, below);
without it the order check places only what the guide's own groups
know and never guesses a slot, and any failure there - a truncated reply
raised `IncompleteRead`, which `tags.request_json` now also treats as
unavailable - costs the order check, never the answer, and says so
(`categories_detail` and `order_detail`, below). `reorder_tags` moves
the items and keeps their spelling and the text between them, a pure
permutation the tests assert, which is what the comparison's "reordered" row
needs. A rule's `suggestion` is always the whole field rewritten, so the page
can apply it in one click; advice that cannot be applied that way ("no
people" - BFL's table suggests "empty", "deserted", "solitary") stays in the
message. The review of the first build found the warnings that would have
cost trust: unquoted sign text ("reading NO PARKING") and romanised titles
("Sousou no Frieren") read as negations, and "A mother says goodbye" read as
text to render; negations now skip text-to-render spans and a lowercase
"no" between capitalised words, and "says", "labeled" and "spells" need
something that carries text earlier in the sentence. The final review found
the quote rule's one-click fix quoting half a sign: the text to render ended
at the first "and", "to", "with" or "for", so "says Fish and Chips" became
`"Fish" and Chips` and "reads Welcome to Paradise" `"Welcome" to Paradise`,
and the re-check then found nothing, so the user believed it fixed. A joining
word now carries the lettering on when a capital follows it (a name or a
title), a run of capitals before a lowercase one is the whole of it ("says
OPEN and a cat"), and where the end is a guess - "says fish and chips for
sale", or more than six words - the finding asks for the exact words in
quotation marks and offers no Apply. It also found the reported style
worked out without the tag categories while the rules used them, so the
summary read "tags and prose" beside an order finding only a tag list gets;
`detect_style` now takes the categories and `PromptAnalysis.style` is the
rules' own. "images 1 and 2", "images 1-3" and "images 1, 2 & 3" name every
image in them for the references rule. And `guide.artist_prefix` (Anima's
"put @ before an artist name") never fired: it needs an artist's category,
and Anima's guide has no tag helper, so the route never asked. The route now
asks the tag index for any guide whose rules read artists
(`wants_artist_categories`), with no cutoff and no special tags of its own;
Anima's card says it was trained on Danbooru-style tags.

**A one-click quote only where the lettering's end is sure.** The 2026-09-28
review found the quote rule's one-click fix quoting description as lettering,
after which the re-check came back clean: "with the words printed across the
chest" quoted "printed", "a book of spells glowing" quoted "glowing", and "a
newspaper reading without glasses by the fire" hid its negation as lettering.
The first word after a trigger now cannot be one that describes the text
(`_DESCRIBES`): a participle such as printed or carved, a preposition such as
into, about, by or without, an article or a possessive, or an -ly adverb
leading into one - in lowercase only, so "reads Into the Woods" is still a
title. A trigger that can be a noun (an -ing form, or "spells") is one after
"of", "with", an article or a possessive, unless a capital follows
(`_NOUN_USE`: "a book of spells" and "with reading glasses" are nouns, "a sign
above her reading OPEN" is lettering); a finite reads, says or said never is a
noun, because "her" is also an object: "a sign above her reads NO ENTRY" is
lettering, not an absence. Lowercase words after a participle trigger (reading,
saying, spelling) are not exact, because the participle may belong to any
earlier noun ("a boy on a box reading comics"): the finding stays, the Apply
goes. Lowercase lettering after a finite verb keeps its one-click quote where a
stop word ends it ("a wooden sign that says open above the bakery door", which
the analysis smoke applies). Making every lowercase target inexact, as the
review first suggested, would have taken that away, and requiring the bearer
directly before the verb would have lost "a shop sign in the window says
CLOSED". The price is accepted: lowercase lettering that opens with a
describing word - "a sign that says by appointment only", "says the end", a
clause-final "says daily." - now gets no finding at all, where it was quoted
rightly before, and "says without limits" reads as an absence instead.
Capitalised ("says By Appointment Only") it is
still lettering. Phase-4 re-verification found the noun triggers still
quoting description in one click, since the describing words are a closed
list: "with the words shimmering across the chest" quoted "shimmering", and
blinking, hanging, dripping, scratched, piped and "set in bold type" went the
same way. The reason for sparing lowercase targets was "says open", a finite
verb, and it does not reach "with the words". After a noun trigger ("with the
words", "the text", "the slogan", "the headline" and the rest) only words in
capitals now get the Apply ("with the words HAPPY BIRTHDAY", "2024", "FISH and
CHIPS"). Anything else keeps the finding and loses the one click, as the
review asked: "Happy Birthday" and "coming soon" there are likely lettering,
but "set in bold type" has the same shape. A lowercase -ing or -ed word with a
preposition of place after it ("shimmering across", "piped in", "dripping
down", "spelled out") places the words rather than being them, so it is no
lettering at all, and the critic flags a rewrite that quotes it. The price,
like "says by appointment only", is that lowercase lettering of that shape
after a noun trigger ("with the words dancing in the rain") gets no finding
unless it is quoted or in capitals. That left an irregular participle and
an -ing form with no place word after it as targets with a sure end: no
Apply, but the critic kept "set" in "the headline set in bold type" as text
to render and let a rewrite quote it. Since 2026-10-17 (`PA#3`) an
irregular participle with a place word after it (`_IRREGULAR_PARTICIPLE`:
"set in", "lit up", "woven into it"; "up" is a place word now) describes
too, and so does an -ing form the clause ends on or an -ly adverb follows
("with the words flickering", "flickering softly"), though not an adverb
of when (`_WHEN_ADVERB`), which a sign says ("opening shortly", "closing
early today"). Not an -ed one there, which a sign says as often ("with the
words closed", "closed temporarily"), and the list is closed, so "sold
out" is still lettering. The price is the same shape again: lowercase
lettering that is an -ing word alone ("with the word spring.", "with the
text loading"), an -ing word and an adverb off that list ("with the words
serving proudly"), or an irregular participle and a place word ("with the
words made in Japan") gets no finding unless quoted or in capitals. The
same re-verification found a negation hidden further into a participle's
lowercase words: "a boy on a box reading
comics without pictures" read "comics without pictures" as lettering. Those
words now stop at without, never, no or not, and the negation rule has the
rest. A review of that stop found it cutting lettering that opens with a
negation or holds "do not": "a red sign reading do not enter" became "do",
"please do not touch" "please do" and "no pain no gain" "no pain", and nothing
warned, since the negation began inside the words it had stopped. So the words
stop only where the negation rule's own reading finds an absence starting at
that word (`_absence_at`) - not inside a negation that starts earlier, nor at
one with nothing after it ("now or never") - and those are lettering whole
again. The cost is lettering that holds a negation further in ("a banner
reading love without limits", "a sign reading dogs not allowed"), which warns
as an absence until it is quoted or in capitals. That cost reached further
than those two: "a shop sign reading we are not open", "gone but not
forgotten" and "say no to war" warned as absences, and "no shoes no shirt
no service" was cut to "no shoes no shirt" with a warning on "no service".
Since 2026-10-17 (`PA#3`) the words before a negation can make it their
own (`_owns_negation`), and then it stops nothing: a verb it negates (am,
is, are, will, can, do, have and the rest, or a contraction such as
"we're"), "but", a verb of saying, whose object it is, or a negation
already among the words. A joining word right after a negation among a
participle's words goes on with it ("say no to war", "we are not for
sale"), where it would have ended them. The price is a negation after a
verb in words that are no lettering: "a boy on a box reading comics that
are not illustrated" takes the whole run for lettering and does not warn.
That stop is the rules' own:
the lettering may hold the negation, so the critic should still take "love
without limits" whole as text to render and not flag a rewrite quoting it,
which is the fix the quote rule's finding asks for. A first fix left the stop
in `rendered_targets` with `ends` False, a guess the lettering may run on
past, and the review's final completeness check found the critic then
reading on to the clause's end: "a banner reading love without limits above
the stage" kept "love without limits above the stage" as text to render and
let a rewrite quote it, description passing as lettering. `rendered_targets`
now reads the words on through the negation to where they would stop
without it - "love without limits", as "love forever" stops at "above" - with
`ends` True, so what follows is description, as after any participle's
words. The quote and negation rules keep the stop at the negation. The
review of that fix found the critic then taking the negation's own words for
lettering: a rewrite quoting only "without pictures" in "a boy on a box
reading comics without pictures" - the absence the negation rule warns on -
passed as a piece of "comics without pictures", where it had been flagged
while the lettering stopped at the negation. Each target now carries
`head`, the rules' stop (its `end` wherever there is none), and the critic
takes as lettering only words that start before it, as its run-on past a
guess always did: "comics", "comics without" and "comics without pictures"
pass, and "without pictures" alone is flagged. That review also found the
stop still cutting "now or never" wherever description followed it: "a
poster reading now or never in bold type" quoted "now or" and warned on
"never in bold type" as an absence, and "better late than never on the
door" went the same way. A negation right after "or" or "than" closes the
phrase ("now or never", "better late than never", "ready or not", "yes or
no"), so it stops nothing either; a place word after the negation would not
have told them apart, since "comics not in color" are black and white. The
2026-09-28 review also found the negation rule warning on "a cat trying to
avoid the rain" and "the film Dr. No". "avoiding" is no longer a head, and
"avoid" or a capital "No" asks for nothing mid-clause: right after a word
("trying to avoid", "the film No") or an abbreviation that goes before a
name (Dr., Mr., Mrs., Ms., Mt., Prof.), spaced or not ("Dr. No", "Dr.No").
One that comes after a name ends a sentence as often: with St., Jr. and Sr.
on the list too, the final completeness check found "a photo taken on Main
St. No cars." and "Martin Luther King Jr. No crowds." silent, so those now
open a clause, like any other full stop.
Anything else opens a clause - the text's start, a line break, a full stop
(after a year, a short word or "a.m." too), a spaced dash, a bullet, a bar or
a slash - and so do "please" and "also". A first fix also read a capital "No"
before any title-case word as a name. Phase-4 re-verification found that
silencing real absences: "Kyoto. No English text.", "No Chinese characters",
"No Apple logo", "No People on the beach". A clause's own "No" is capitalised
by grammar whatever follows it, so that reading is gone. A capital "No" is a
name only mid-clause ("a poster for No Country for Old Men", "a No Smoking
sign"). The accepted cost is a title that opens a clause: "No Country for Old
Men poster on a wall" warns as an absence, its span taking in the whole name.
And a negated phrase is no longer cut inside a run of capitalised words
("without ropes on El Capitan", not "... on El"). Since 2026-10-17 (`PA#4`)
the run also crosses a lowercase particle between two capitals ("Rio de
Janeiro", "Ludwig van Beethoven") and the full stop of an abbreviation that
opens a name: the titles above, and St. for Saint ("no boats in St. Ives",
"Avoid Dr. Smith", not "... in St" or "Avoid Dr"). Only where it opens the
name, after the head or a lowercase word: after a capitalised word it is a
street, whose full stop ends a sentence as often, so "no cars on Elm Dr.
Lovely day" stops at "Elm Dr". Nor does it cross into a word that opens an
absence of its own: "no boats in St. No cars." is two, "no boats in St" and
"No cars", where "Avoid Dr. No" is the film whole. The clause test does not draw that line. It
keeps "Dr." a title after a capitalised word too, since a sentence's first
word is one ("A Dr. No poster on the wall", "Watching Dr. No"), and a
street and a title read alike there ("Elm Dr. No cars." against "a James
Bond Dr. No poster"). The price of keeping "Dr. No" silent is the absence
after a street's "Dr.": "a house on Elm Dr. No cars." is silent, where
"Main St. No cars." warns (St. opens a clause, as above).

English lettering can also continue through a word normally read as a
location or through punctuation. A capitalized stop word in `MADE IN JAPAN`
or `OPEN AT NOON`, marks within `9:00`, `$9.99` or `www.example.com`, and a
comma before another capital in `HELLO, WORLD` now make the end uncertain.
Check asks for explicit quotes and offers no Apply, instead of quoting only
`MADE`, `9` or `$9`. `rendered_targets` carries that uncertainty to the critic.
Ordinary lowercase location descriptions and terminal sentence punctuation
still give the existing one-click quote.

**Chinese lettering has no spaces to end it.** The same review found the
Chinese triggers (写着, 印有 and the rest) taking up to twelve characters of
whatever followed as exact: 一块写着欢迎光临的木质招牌挂在门口 quoted the sign
and the door along with the words, and split 门口. A Chinese target is now
exact only where whitespace, punctuation, a quotation mark, a bracket or the
end of the text ends it - not an ASCII mark with a letter or digit on both
sides (营业时间9:00-21:00, 3.14, www.shop.com), nor a space inside Latin
lettering (写着OPEN NOW的). A target stopped at 的 or 之 is a guess and gets
no Apply, unless it is all Latin letters and digits, where the change of
script ends it (写着OPEN的招牌); so is one stopped by the twelve-character cap
with more text after. A title in 《》 is the lettering, marks and all. With no
word segmentation, a run that punctuation ends could still hold description:
写着营业中挂在门口， quoted 营业中挂在门口 in one click, and 写有欢迎字样，
quoted 字样 along with 欢迎. 字样, or a count of the characters (两个大字),
now ends the lettering for certain, so 写有欢迎字样 becomes `写有"欢迎"字样`
in one click; a 等 before either is a guess, "and so on" in 欢迎光临等字样 but
the end of the word in 平等字样, where a first draft quoted "平". A verb that
puts the sign somewhere, followed by 在 or 于 (挂在, 贴在, 悬挂在, 站在, 位于
and the like), ends it as a guess, the way 的 does: no Apply, and nothing past
it is read as lettering. The exception is a verb the sign itself asks for,
with a request or a prohibition right before it - an adverb such as 随意 may
stand between them, or 将 or 把 with one or two characters (请站在黄线外,
禁止停放在此, 请勿随意停放在此, 请将车辆停放在指定区域). A first draft
exempted only a prohibition up to two characters back, and cut 请站在黄线外 to
请; a request anywhere earlier in the run would have quoted 请勿吸烟挂在墙上
and 请把门关好挂在门上 whole. 在 alone never ends it, so 正在营业, 现在 and
在线 keep their Apply. Two gaps are left: a description that starts with a
bare 在 (写着营业中在门口) keeps a wrong Apply, and a slogan with a placing
verb of its own and no request before it (我们站在一起) loses its Apply. Every
target, English or Chinese, carries two flags: `exact` says whether the Apply
is offered, and `ends` whether what follows is description (False where the
lettering may run on past it), which `rendered_targets` hands the critic. Past
的 or a placing verb, or after a participle, the Apply is withheld but what
follows is still description, so the critic's run-on fallback does not take
it. Where a negation stopped a participle's words, `rendered_targets` reads
them on through it to their ordinary stop first, and what follows that is
description too; its `head` keeps the stop, before which lettering starts.
Words not in capitals after a noun trigger lose the Apply and keep the
`ends` their stop gave them.

**A stretch of lettering is one item, and no rule rewrites it.** The
2026-09-28 review found three rules rewriting lettering in one click -
repeated items, Anima's lowercase and the underscore rule - since each rewrote
a comma item whole, lettering included, and a comma inside quoted lettering
splits it into items: a quoted `"Ho, ho, ho, Merry Christmas"` lost a "ho",
`"HELLO"` became `"hello"` and `"user_name"` became `"user name"`. Its
follow-up found four more failures of the chips' split, which cuts
`"hello, world"` in two at its comma. The order
rule placed the halves apart (`1girl, world", holding sign, "hello, smile`); a
rating or artist rule rewrote a piece of a quotation that happened to be a tag
(`"hi, safe, bye"` became `"hi, general, bye"`, or `"@nnn yryr"`); a tag
inside lettering counted as present (a quality tier, the recommended finish,
NewBie's `2girls`); and an inserted or dropped item shifted `, ` into a
quotation's `"hi,there"`. A stretch of lettering - quoted, or unquoted text to
render such as a 《title》 - is now one item with its commas (`_units`), to
every rule that reads the prompt's items and to `reorder_tags`. It is matched
as no tag (`_Context.norms` is None for it), the tag index is never asked
about it, and it is placed by its shape alone: prose-shaped, it goes in the
general slot whether or not the index was asked about anything else. The
lowercase and underscore rules leave the lettering inside an item as written
(`_Context.segments`), and its words do not make a tag beside it prose for the
underscore rule. A "，" inside the lettering splits nothing for the order
check; one between it and a tag (`"hi"，1girl`) still stands the order down,
since that tag would sit inside the lettering's item where nothing places it
(the follow-up's first draft blanked the lettering to spaces and read such a
prompt as placed). Standing the order down wherever a comma fell inside
lettering was the alternative, and would have left a tag prompt with a quoted
sign unchecked; as one item the prompt is placed, and `order_checked` stays
true to what the rule did. A move that would still change what `QUOTED` reads
is not offered - `reorder_tags` is None and the order finding has no Apply: a
stray inch mark (`12" figure`) moved ahead of a quotation would pair with its
opening mark. Two such marks that `QUOTED` reads as one quotation
(`5" doll, 1girl, 7" doll`) are lettering to every rule, 1girl included -
`QUOTED`'s reading, shared with the critic and the encoder layer. And the
prose guides' style rule, which wants three pieces before it calls a prompt a
tag list, counts `1girl, "hi, there"` as two. The review also found NetaYume's
system-prefix rule locating the instruction in `text.lower()`, whose offsets
are not the text's: a leading "İ" lowers to two characters, and the Apply cut
into the tags. The rule now searches the same-length `ctx.bare`, with
lettering blanked, case-insensitively. A sign that explicitly says
`"<Prompt Start>"`, or quotes the system instruction itself, therefore keeps
its inscription; a real duplicate after it is still found. Apply tidies only
the cut's seam - one space, and one comma where there was one on either side -
instead of collapsing every run of whitespace in the prompt.

**The order is shown as checked only where it was.** Only a tag
checkpoint's order has slots a comma item can take (`_OrderSpec`); FLUX.1's
"subject first", klein's four steps and NewBie's blocks are documented and
shown, but nothing reads a sentence's order. The final review found the
panel reading as a pass on the default checkpoint - a prose prompt with its
subject last and one with it first got identical panels, "nothing to flag"
beside the chain. `PromptAnalysis.order_checked` says whether the rules held
the text to the order at all, and the page says "Not checked" under the
chain and, where nothing is flagged, "order not checked" in the summary. A
pattern check for a prose
prompt whose first clause is only light, camera or style was considered and
left out: BFL's own steps start with the image type, Krea's own example
opens "Moody night photography", and a rule that flags the authors' own
examples fails `test_the_authors_examples_raise_no_warning` for good
reason. Where a guide states no order, the page no longer says "the authors
document no word order": Anima's card, Neta Lumina's prompt book and the
ERNIE and Qwen rewriter instructions do give one, and the critic cites them.
It says the app checks none, and shows those excerpts (`Excerpt.order`,
`PromptAnalysis.author_orders`) as the authors', with their links, as
information.

**Where the rules placed nothing, or not every tag, the page says so.** The
2026-09-28 review found a list written one tag per line, or with fullwidth
commas, reading as tags while nothing in it was placed: `detect_style` splits
at commas, line breaks and "，", the chips and the order rule (`comma_items`)
at commas alone. The order still showed as checked, and the quality rules
called a present `masterpiece` or `best quality` missing (Animagine's suffix
rule appended it again). `_placeable` is now the one answer `order_checked`,
`reorder_tags` and the order rule share: a guide with slots, not XML or JSON,
at most 256 comma items, and no comma item that a line break or a fullwidth
comma splits (a stretch of lettering is one item with its commas, and one
piece of it). Prose written over several lines on a tag checkpoint is
therefore "Not checked" too, and `test_an_order_not_checked_is_never_flagged`
holds, on every catalogue checkpoint, that an order not checked is never
flagged. `_suffix` and `_quality_tier` count a tag on its own line, or after
"，", as present. The review also found the panel reading as a pass offline.
`_tag_categories` returned None for a failed lookup just as for nothing to
ask, and never asked about items past the chips' 64, so an out-of-order tag
prompt and an in-order one got identical answers with `order_checked` true.
The rules still place only what the guide's groups know, and a category is
never guessed; what changed is that `PromptAnalysis.categories_detail` says
why categories are missing or partial: the index unreachable (a connection
error, the cause under `TagLookupUnavailable`), no usable reply from it (an
HTTP error status, a cut or unreadable body), or the cap. The page then said
"Partly checked:" and that reason under the chain, and "order partly checked"
in the summary. Nor is a partly placed prompt's "nothing to move" a verdict,
so the server keeps a critic's reordering there that the order rule, placing
with the same categories, finds nothing wrong with (the critic's paragraph
below). The server reads "partly placed" off the placement itself
(`places_every_item`), so it also covers a tag the index answered for and did
not know, and a clause of a prose prompt a name could still be, which is never
looked up. Phase-4 re-verification of the review's fixes found the page
still keyed on `categories_detail`: for an OC's name the index did not know
(`zzkx oc, green hair` on Animagine) or a prose prompt's clauses, the Order
section drew the order as fully checked while the server, and the critic
block's "though it could not place every tag", treated it as partly placed,
and an out-of-order prompt and an in-order one again got the same "checked"
answer - F12's class. There is now one rule. `_analyse` computes the
placement once, `prompt_rules.unplaced_items` with the categories the rules
placed with (`places_every_item` is its emptiness, the critic's
`placed_partly`), and `PromptAnalysis.order_detail` is set exactly where
`order_checked` and some item went unplaced, naming the items (three, then
a count) under the reason each has no category: the lookup's own reason
(`categories_detail`, kept word for word), a tag the index does not know, a
prose prompt's clauses that are not whole sentences (prose is never looked
up, and a whole sentence sits in the general slot), and an item never asked
about (lettering, an @ name). The page shows "Partly checked:
<order_detail>" and the summary's "order partly checked" from that field
alone, wording it as a combination with `order_checked` rather than a second
copy of its conditions; `categories_detail` alone - a cap past which every
item was placed anyway, as prose - no longer makes an order "partly
checked". The note names no slot, because which slots an unplaced item keeps
is each guide's own. Phase-4 review of that fix found it said "Partly
checked" too widely, and one reason too narrowly. Every unplaced item
counted, so a one-tag or one-clause prompt, which no order can be wrong
about (the order rule and `reorder_tags` read fewer than two items not at
all), and an unknown tag every category would leave in order
(`1girl, zzkx oc, masterpiece`) or out of it (`zzkx oc, 1girl`, which is
flagged) read as partly checked, where before they had rightly shown as
checked - and the note told the user such a tag "may sit out of order
unflagged". And a tag the index knew but withheld a category for,
deprecated or newer than the checkpoint's cutoff, was said to be one the
index "does not know", beside chips giving the real reason. `unplaced_items`
now names an unplaced item only where its slot decides the order: some slot
it could take puts it out of order beside another item and another slot
does not (`_undecided`), a pair `_violation`, flagging only what is out of
order beyond doubt, passes. Where no item is, the rule's answer and
`reorder_tags`' order are the same whatever category each item has, and
`test_an_item_is_left_unplaced_exactly_where_its_category_decides` holds
that by enumerating the categories. So on Animagine `zzkx oc, green hair` is
checked (a character, a series or a general tag, it is in order ahead of
`green hair`), while `green hair, zzkx oc` is partly checked; on Kohaku,
whose meta tags follow quality, `1girl, zzkx oc, masterpiece` is partly
checked too. The review's final completeness check found a tag written
twice still partly checked: `1girl, zzkx oc, zzkx oc, masterpiece` named
both copies, since `_undecided` read each against the other as though their
slots were independent. Two items written the same, and both lettering or
neither, are placed alike under any categories (`_place` reads nothing
else), so they take one slot whatever it is and
are never out of order beside each other; that pair no longer counts, and
the prompt is checked. Beside another item a copy still counts (`green hair,
zzkx oc, zzkx oc` is partly checked, the tag named once). The critic's
`placed_partly` reads the same predicate, so a
reorder of the critic's where no missing category decides anything is held
to Check's own order, which is then the documented one (the critic's
paragraph below). The unknown tag's reason now reads "the tag index has no
usable Danbooru category for", which is true of all of them; the chips say
which. Where the guide states no order, the one rule that
reads a category is Anima's artist prefix (`lookup_items`). It reads none when
the lookup fails, and the page says no tag was checked for an artist name
(`categories_unread`); past the cap it reads not all, and the page says not
every tag was.

**Anima's artists are read item by item** (2026-10-05 area review). The review
found Check calling Anima's own recommended shape clean over an artist written
without its @. The card says "Use tags, natural language, or both", and its
positive prefix and tags followed by two sentences read as prose, so the tag
index was never asked, the @ rule (gated on a tag or hybrid prompt) never ran,
and nothing said it had not. On a guide whose rules read artists, a prose
prompt's tag-shaped items are now looked up too (`prompt_rules.lookup_items`),
never its clauses: the rule reads a whole comma item, a clause is no artist's
name, and asking about every clause would cost the index a request each Check.
The rule reads each item that is no sentence and no lettering, whatever the
whole prompt reads as, and names several artists with one verb, each once
("wlop and kantoku are artists"). The order rules keep their gate, since their
"partly checked" names a prose prompt's clauses as never asked; no guide that
states an order read artists then, which a test held. (2026-10-17: Anima's
does now, and that assumption was redesigned rather than dropped - see the
open questions below: where a guide reads artists and its order places by
category, a prose prompt's clauses are asked too.) An outage - no category at
all, `PromptAnalysis.categories_unread` - now says no tag was checked ("artists
not checked"), where "not every tag" understated it, "artists not all checked"
being kept for the cap, and the empty line above the note no longer says its
reason twice. The critic's rewrite is checked for artists with the analysis's
own answer, with no lookup of its own, and the critique says whether that answer
reads every artist the rewrite may name (`rewrite_artists_checked`,
`prompt_rules.artists_read`): every item a Danbooru name could be, a prose
rewrite's clauses included, must have been asked (`categories_asked`, kept off
the response), and no artist the answer named may stand in the rewrite other
than as a whole item the rule reads or after its @. A rewrite that adds the @ is
then fixed, not "may still apply" (the page, below). One naming an artist the
analysis never asked about, or keeping a named artist inside a clause or a
sentence ("in the style of wlop", which the rule never reads), keeps the hedge;
a first version asked only about the rewrite's tag-shaped items and called the
prompt's finding fixed over such a clause. The order and style rules' lint is
unchanged: the rewrite's new tags have no category.

**A slot is one finding, quoting its own line.** The same review found a
template slot standing as a whole comma item (`[character], soft rim lighting`)
reported twice on one span, as the author's slot and as A1111 de-emphasis. The
assembled check (`prompt_check.checked`) now drops the encoder layer's weighting
finding on exactly an author slot's span, that finding's own message having
already allowed it might be a slot. The card's "Backgrounds & Landscapes"
template is a second Z-Anime Example, and its four slots are the author's.
NewBie's second label was then treated as a slot and quoted the first one's
line (`<n>$character_1$</n>`); the labels are accepted unchanged since the
2026-10-07 source review above. An
`author.placeholder` finding now quotes the entry's cite where it shows that
slot, else the shortest line of the examples that does (`_slot_cite`,
`test_each_slot_cites_the_authors_own_words`), and says what to put there (the
entry's `fill`). Z-Anime's guide says to use a negative prompt, so its analysis
notes a missing one, without a suggestion, since the card names no text.

**A list is a tag list however it is parted, and a Chinese count is
characters.** The style note counted the chips' comma items, while the style
was read from pieces split at commas, fullwidth commas and line breaks, so on
ERNIE a Chinese list read "a tag list · nothing to flag" with the note silent. It
now counts those pieces, lettering one piece, three or more, and the note says
"a tag list", not "comma-separated". `word_count` counts a Han or kana
character as a word, and the rules keep that; the analysis sends how many of its
words are such characters (`PromptAnalysis.characters`), and the summary says
"12 characters", or both counts for mixed text (`wordsLine`).

**NetaYume's instruction as it is retyped.** The system-prefix rule matched the
loader's string exactly: without its full stop, or with diffusers' own Lumina 2
instruction ahead of the marker, Apply cut the marker alone and the check of the
result read clean. The loader's instruction is now matched in any case and
spacing, its stop optional. Where no such instruction precedes the first
`<Prompt Start>` and the text before the marker opens as an instruction, it and
the marker are cut as one span, worded as another workflow's instruction - but
only where that text has no lettering and is one sentence (`_MORE_SENTENCES`).
An instruction opens "You are a/an", up to three words, then assistant, model,
AI, generator or bot, the noun ending the opener: a stop or the end after it,
or a word an instruction goes on with (designed, that, which, who, built,
trained, made, specialised, capable, for, to; `_INSTRUCTION`). Each limit came
from a scene Apply deleted. A first pass took any "You are", and cut "You are
looking at a girl in the rain" whole. A second took any of those nouns, and cut
"You are a model student walking in the rain", "You are an AI artist painting a
girl" and, past a sentence break, "You are an AI. A girl stands in the rain."
Past a sentence nothing says how much is instruction, so the marker alone goes.
An ambiguous follower ("a model for a fashion shoot") can still read as one; the
span is quoted, and Ctrl+Z undoes the Apply.

**The critic's XML reorders.** Check reads no XML order, but NewBie's guide
states one and the critic is told to move pieces into it. A reorder with
`<general_tags>` ahead of a character block is now set aside against the
documented order (`prompt_rules.scene_ahead`), saying the critic "puts" it
there, or "keeps" it where the prompt already had it so; swapping the
characters stays an unchecked reorder. An XML candidate with the prompt's own
words that is not a pure reorder of whole pieces is still refused, since blocks
move whole so no attribute changes owner, but the set-aside sentence now says
what it did, where it used to say it changed words: it moved words inside an
XML block or between blocks, it changed only punctuation or spacing ("happy,
smile" to "happy smile", `<n> miku </n>`), or it changed the text outside the
blocks (`backend/critic/reorder.py` `_not_a_reorder`). The area review's optional `_xml` info
finding for a scene block ahead of a character (newbie-5) was not built:
Check's "order not checked" for XML is deliberate, and the note under the chain
would contradict it.

**Deliberately not checked**, each for a reason: schnell's "about 180 words",
BFL's reference 256-token limit, which this app does not apply (below; the
prose says T5 reads 512 here and gives the 256 as BFL's, in a sentence the
critic is not given); a negative prompt on the undistilled Z-Image, which its
card calls "Optional, but would be powerful when you want to remove some
unwanted content" (the prose said Tongyi "strongly recommends" one until the
2026-09-28 review) and which is not in the catalogue; the order of a sentence,
an XML prompt's blocks or a JSON prompt's keys (above: shown as not checked);
Anima's card tag order and prefix, which are not in the guide prose - the
critic has them as excerpts and the page shows the order as the authors'; an
Illustrious prompt "missing" a composition or artist tag, which the authors'
own examples lack (the prose's "Give it a style" is the app's reading and
`unsourced`, so the critic cannot cite it to ask for an artist tag either; the
composition sentence is the v0.1 card's and stays citable); quality tags
placed past CLIP's 77 tokens, which the encoder cut already reports;
Illustrious's `sfw`, `nsfw` and `r-18`, which its release post accepts (only
`safe` is corrected, to `general`); a single klein reference with no "image 1"
(BFL's own "Turn this cat into a dog" names none - two or more are checked;
with none attached, an edit of "this" picture - `EDIT_PROMPT` - gets the
app's own note, `heuristic.no_reference`, since it renders from the words
alone, a plain text-to-image that looks like a success);
and `\(`/`\)` escapes, which the authors' own examples and pasted A1111
prompts carry, though the autocomplete writes parentheses bare (below).
FLUX.1's "English is the most precise language" was on this list until the
2026-09-28 review took it out of the prose: BFL's current basics page says
other languages work "with the same level of quality", and while unchecked it
was still citable by the critic.

**The critic runs in llama.cpp, not in-process.** Measured on this card
(RTX 5080) with Qwen3-4B: llama.cpp b11206's CUDA build decodes Q8_0 at 170
tokens/s (`llama-bench`), about 151 end to end under a JSON grammar with
reasoning on - 8.8-9.0 s for 1,320-1,348 tokens at temperature 0, 2.8 s with
reasoning off - at about 5,160 MiB of VRAM over the desktop's (7,260 against
2,099 by `nvidia-smi`) at an 8k context, and the server loads in 1.7-1.9 s.
That was the research's greedy decoding; with the shipped sampling
`docs/verified.md` records 8.1-16.0 s per critique (median 10.5), 19.3 s
for a tag prompt, and 5,581-5,611 MiB (about 5.5 GiB) over the
baseline. In-process transformers decodes the same model in bf16 at 33
tokens/s, so a reasoning-length answer takes about 40 s;
the image pipeline's own torchao fp8 encoder decodes at 9.4 (reusing it is
out); on the CPU, bf16 manages about 6. Constrained decoding in-process would
also need a new dependency. llama-cpp-python's CUDA wheels are built for
sm_75 to sm_90 only (Blackwell would JIT the PTX, cost unmeasured) with an
untuned CPU path, and a CUDA abort in-process takes the FastAPI server with
it; Ollama is a separate install with its own model store and a GPU scheduler
that knows nothing of the image jobs. The official release archives run as a
child process, so a crash is the child's. The model is Qwen's own Q8_0 GGUF
of Qwen3-4B (Apache-2.0) at a pinned revision - the research measured the
same weights converted from klein's text encoder, which is unmodified
Qwen3-4B, but a conversion needs tooling the app does not install and klein's
files exist only where klein does. Qwen3.5-9B had the strongest published
instruction-following scores the research found among Apache-licensed models
of 9B or less, but its speed on this build was not measured, so the pin is
the model that was.

**Reasoning stays on.** Without it the 4B models tried were unreliable in
ways that do harm: one called the camera missing when the prompt said "shot
on film", one applied the reference-image sentence to sign text, one advised
putting the negative phrase "don't make it look like a painting" in quotation
marks - which asks the model to letter it into the image - and rewrites kept
"no blur, no extra fingers" against the guide's negation rule. Krea 2's
Qwen3-VL and NewBie's Gemma 3, tried as critics, missed unquoted text and
negations too. With reasoning on, Qwen3-4B caught subject order, unquoted
text and negative phrasing and wrote a clean rewrite - and on one prompt
still kept the negatives in its rewrite, which is why the rewrite goes back
through the rules. The request uses Qwen3's recommended thinking sampling
(temperature 0.6, top-p 0.95, top-k 20; its card warns greedy decoding loops
in thinking mode), `--reasoning-budget 2048` so a long thought cannot run the
JSON off the end, and a `max_tokens` sized per request: the budget plus the
prompt's tokens as the running server counts them times the copies the answer
repeats (parts, the rewrite and, under a documented order, the reordered
version) plus 800, between 4,096 and 8,192. A fixed 4,096 failed review: a
4,000-character English prompt is 966 real tokens, and three copies after
2,048 tokens of thought do not fit.

**What cannot fit is refused before it is asked.** A question whose answer
cannot fit the 8k window even with no thought is refused with a `CriticError`
(`check_fits`), in two steps. Before a server starts, `critic.estimate_tokens`
scaled by 0.6 (`_ESTIMATE_FLOOR`) refuses only what cannot fit however the
text tokenizes - 4,000 characters of Chinese with as many again in a negative
prompt that runs, say. The estimate splits the text as Qwen2's pre-tokenizer
does after its NFC (Qwen3 keeps both), counts each piece a token at least, and
charges letters past ASCII at a per-script rate measured against Qwen3-4B's
own tokenizer: FLUX.2 [klein]'s `tokenizer.json`, whose ids equal b11206's
`llama-tokenize` on the pinned GGUF. It is a bound in neither direction. It
runs long on ordinary text, by a quarter to two fifths on English prose and at
most three fifths (Vietnamese), which the 0.6 covers - a bare list of
camel-case brands, two and a half times over, is the exception - and short on
vocabulary it cannot see: Turkish or Icelandic words and romanised names by a
fifth, Cantonese by two fifths, rare Han characters by half. So the server
counts too: once it is up and its listener checked, `_counted` asks its
`/apply-template` for the messages as it will read them and its `/tokenize`
for their count and the prompt's. A question that does not fit is refused
there, unasked - what it admits fits, unless the answer outgrows its copies of
the prompt and 800 tokens - and `max_tokens` is sized from the same count; on
the real server on 2026-09-28 the count of the messages equalled the prompt
tokens it then reported (1,072 of 1,072). A server that does not answer those
endpoints, such as one of the user's own, is sized by the estimate, with a
warning in the log. A refusal on the count costs a server start, 3 s on the
card and 28 s under WSL with the GGUF on /mnt/c; under WSL with it in the
Hugging Face cache on ext4, the default, a start and stop took about 3 s
while the file was in the page cache and 8-9 s after a drop (`docs/verified.md`,
2026-09-29). Over 183 cases counted with
the real tokenizer (the 2026-09-28 review's 160, ten kinds of text from
Turkish to Cantonese and romanised names at 500-4,000 characters on klein and
Krea [dev]; English, brand-heavy, English under a 4,000-character negative and
Greek prompts on klein, Krea [dev] and Qwen-Image; Chinese on ERNIE), none
that fits was refused before a server started, none admitted failed to fit,
and no thought was cut while the window had room; 8 were refused before a
server started and 46 on the count. That review found the first estimate - a
token per digit and a third of one per other ASCII character or UTF-8 byte -
short by up to 45% on Greek, base64, Hindi and joined emoji: scaled by 0.6 it
admitted prompts needing 1.4 to 2.4 times the window, which ran to its end and
answered 502, and its `max_tokens` cut the thought short while the window had
room (F37). A second, per-script and unscaled, was still short on the
languages above and, long on the rest, refused prompts that fit.

**The page's "about 15 seconds" is the pinned pair's.** `docs/verified.md` ("Prompt
analyser") has the times with the pinned GGUF and b11206: the 8.1-16.0 s above
over 19 FLUX.1 Krea [dev] critiques (median 10.5 s), each back at the baseline
VRAM a second later with no server left, and the Animagine tag prompt's
19.3 s, before the final review's fixes; 7.4-22.3 s over 20 after them (median
13.2 s), the card at its baseline and no server left after each run of ten.
The times include the server's start and stop; the page's figure lies within
both ranges and above both medians. The critiques generated 705-2,568 tokens,
thought included, which is what `MIN_TOKENS` (4,096) has to cover. An earlier
smoke by builder C, 12.7-18.6 s, once cited here as the basis, is history: it
ran the research's own `llama-quantize` conversion of klein's text encoder
(4,280,404,896 bytes against the pinned 4,280,404,704) with an earlier system
message, and is not in `docs/verified.md` (review 2026-09-28, F79). Only the pinned
pair is promised it: `PromptCritic.describe()` (`ModelStatus.prompt_critic`)
gives the page the model's label - the name the answer's footer uses - and
what a first use would fetch, from the settings and file checks, and a server
or GGUF of the user's own gets neutral wording and no time. The review found
the fixed line naming Qwen3-4B and its time beside a footer naming another
GGUF, and promising a llama.cpp download that a configured server never makes
(F45). Card measurements belong in `docs/verified.md` under "Prompt analyser".

**One pinned server per critique, keyed, and stopped before the gate opens.**
`critic.BUILDS` pins release b11206's Windows CUDA 13.4 archives and the
Ubuntu ones for WSL (the default architecture list includes sm_120) by size
and the sha256 the GitHub release API publishes, and `MODEL` pins
`Qwen/Qwen3-4B-GGUF` `Qwen3-4B-Q8_0.gguf` by revision, size and sha256. The
binaries are a download like the weights and handled like them: each archive
to `.part`, verified, extracted into a sibling with zip members that escape
the target refused and tarballs through `filter="data"`, the marker written
last and the tree renamed into place under `HF_HOME/auradream/llama.cpp`;
a tree without the marker is never used, nor is one whose marker does not
decode (re-saved as UTF-16, say): that counts as none, so `ready()` answers
False rather than failing every `/api/status` poll, and the install replaces
the tree (review 2026-09-28, F18). The sibling is a
`tempfile.TemporaryDirectory`, which removes itself on the way out - but not
after a hard kill, nor on Windows when the interpreter exits with a file in it
still open on the prepare thread, and each such attempt left up to 744 MB
(F39). The lock holds through the extraction, so any such directory found
under it is stale, and `_sweep_work` removes them on every install call,
installed or not. The review's first fix took every `<target>-*` directory
that was not another build's target, which would have deleted a user's
`b11206-win-cuda-13.4-x64-backup` beside the install. The sweep takes only
what `tempfile` makes there (`_is_work`): the target's name, a hyphen and
eight characters of `tempfile`'s alphabet (`[a-z0-9_]`), as a real directory -
not a link or junction - and never another build's own (a key of this one's
and eight more characters would be named like work, and empty it would pass
the contents check), holding nothing but the `tree` and the `archive-<n>`
scratch directories an install extracts into. The contents check is what
spares a copy of an install named `...-backup01`, eight characters `tempfile`
could have written, since a copy holds the server and its marker. Removal is
best-effort and never fails an install: a file another process holds, a work
directory or an install root that cannot be listed are logged or passed over,
and what cannot go yet is tried again by the next
(`test_the_sweep_never_fails_an_install`, the converters'
`test_the_sweep_never_fails_a_load`). The model converters save into work
directories the same way and are swept by the same kind of check
(`single_file.sweep_work`). The GGUF is hashed
once, and a stamp of its path, size and mtime spares every later critique
hashing 4 GB again. A cached GGUF off its pin is downloaded again, once per
call, rather than left to "delete it and retry" (F40): in a Hub cache with
symlinks, deleting the snapshot entry leaves the blob, which `hf_hub_download`
relinks without downloading, and in one without them (Windows without
Developer Mode) the entry is the file itself, and `force_download` alone
replaces only the blob beside it - so the entry is removed and the download
forced. If the file is still off its pin, the error names the resolved file
and says it was freshly downloaded, so the pin or the download path is wrong,
rather than advising a retry that has just been made; the pin is the LFS
object's own sha256, so such bytes mean a wrong pin or corruption on the way,
a later click may legitimately succeed, and nothing is remembered. A forced
download that fails (the Hub unreachable, `HF_HUB_OFFLINE=1`) is a
`CriticError`, the route's 502, quoting the cause of `hf_hub_download`'s
error, whose own words for an unreachable Hub are only "the above error"; the
entry is gone by then, which is right, since it was off the pin. A first use
is about 5 GB (576 MB of binaries and runtime on Windows, 4.3 GB of model) -
the page sums the pins' sizes for only what is still missing (`describe()`)
and prints them in binary units, labelled so: "about 4.5 GiB" for both and
"about 4.0 GiB" for the model alone. Every size the page shows - the card's
memory, the free disk, a download, a grid's PNGs - was computed in 1024s and
labelled GB and MB, which made the critic's 4,856,283,677 bytes "about
4.5 GB" where the Hub lists 4.86 GB; they are labelled as computed now
(2026-10-05), GiB, MiB and KiB, as nvidia-smi reads the card, rather than
recomputed to decimal, in which a 16 GiB card would read 17.1 GB. The CLI's
`gallery_reports.human_bytes` says the same. So `prepare()` runs before the gate, on a daemon thread
as the model load does (a Ctrl-C must not wait out a download), and the route
checks the queue and the load again afterwards, since minutes may have passed.
A cached `prepare()` is not quite offline: `hf_hub_download` builds
huggingface_hub's user agent before it looks in the cache, and that fetches
the Hub's `/api/agent-harnesses` list, best-effort and at most once a day,
unless `HF_HUB_OFFLINE` or `HF_HUB_DISABLE_TELEMETRY` is set - the library's
request, left as it is. Only `critique()` runs inside `jobs.run_when_idle`:
`llama-server` on 127.0.0.1 and a free port, `--offline`, `--no-ui`,
`-c 8192`, `-np 1`, `--jinja`, `--fit on` (b11206 adapts only unset arguments,
so layer placement follows the VRAM actually free while the context stays
pinned by `-c`; hence the 180 s health and 600 s request timeouts, for layers
that land on the CPU), then, after the listener check below, the question
counted by the server itself and one chat completion, then terminate, wait,
kill in `finally`, applied to the whole process tree, so the card is free
before an image job is let in. A resident server would hold ~5 GB against the
pipeline for nothing when a start costs two seconds;
`--sleep-idle-seconds 120` is only the backstop for a server this process
could not stop.

**The stop takes the server's whole process tree.**
`AURADREAM_CRITIC_SERVER` may name a wrapper - a .bat, a venv launcher,
a script that does not `exec` - whose server is a grandchild. The 2026-09-28
review found that stopping the child alone left such a server listening, and
holding the card, after the gate opened, and that the log it still held turned
a finished critique into a 500 (F19). So `backend/critic/server.py` (`_ServerProcess`) stops a tree,
even when the child itself has already exited, since a wrapper's server
outlives it. On Windows the tree is a job object with kill-on-close. The child
is created suspended and resumed only once it is in the job (by ntdll's
`NtResumeProcess`, since Popen keeps only the process handle), so nothing it
starts escapes; where Windows refuses a job, the child runs alone and only it
is stopped, with a warning in the log. The stop waits until each process's own
handle is signalled, not merely until the job's process list is empty: a
process leaves that list before its handles close, and when only the list was
polled, 17 of 30 wrapped critiques under full CPU load returned with the log
still held and the gate opening mid-teardown, against 0 of 30 with the handles
waited on. On POSIX the tree is a session of the child's own. On Linux every
live process in it is signalled and waited for, whichever process group it has
moved to (`set -m`) - the same set the listener check accepts - and a process
counts as gone only when its last thread has exited, since /proc shows a
multithreaded process as a zombie while its other threads still hold its
sockets; elsewhere on POSIX the child's process group is signalled. A kill
that is still not waited out is a `CriticError`, since the card may still be
taken, and the critic forgets the process either way. The log's removal is
retried for a few hundred milliseconds, as `save_image`'s rename is, and a log
still held after that is a warning, not a lost answer. On Windows the job's
kill-on-close takes the server down with an app killed outright (checked with
a stand-in server on 2026-09-28, not with llama-server).

The November 18 WSL run found the detached session still listening after
the owning app was killed. Linux now starts `backend/critic/linux.py` as the first
command in that session. The bootstrap uses a pidfd opened by the owning
app, so a death during startup is observable too. It starts the guard in
its own process group and reparents it before executing the requested
command in place. The command keeps the same direct-child identity and
exit status. The guard stays armed until the app dies or ordinary Stop
releases it. It anchors the session and signals remaining members through
pidfds after confirming their session membership. Ordinary Stop signals
the server tree, releases the guard once the tree appears empty, and waits
for the guard to finish checking the session. Other POSIX systems still
rely on the idle-sleep backstop if the app dies. The Linux process tests
use a stand-in listener. The real WSL critic and its listener were gone by
the first sample after app death on November 24. The session was empty by
0.331 s. [Card result](../verified.md#wsl-critic-cleanup-after-abrupt-owning-app-death-2026-11-24)

**The key, and who listens on the port.** Its CORS allows every origin, so a
web page in this browser could reach a keyless server: each start gets a fresh
random key, and before the prompt is sent a keyless `GET /v1/models` must
answer 401 (b11206 leaves only its health endpoints public), or the server is
refused. The key goes to the server as `LLAMA_API_KEY` in its environment,
which b11206 reads in place of `--api-key` (its `--help` says so): on the
command line, as first built, any local user could read it
(`/proc/<pid>/cmdline` under WSL). The child's environment otherwise drops
`LLAMA_*` - `LLAMA_ARG_TOOLS` would switch on its shell and file tools - and
loopback requests bypass any proxy. The 2026-09-28 review found the 401 probe
proving less than it was taken to: a process that took the port first - it is
on the command line for any local user to see - and refused keyless requests
would have been sent the prompt and the key, and could have answered in the
server's place (F43). Neither the bind failing (b11206 sets `SO_REUSEADDR`)
nor the 401 probe (a stranger can answer 401 too) guards the gap between
`_free_port()` and the server's bind. So, last before the key goes out (the
count and the question both carry it), the port's listener must be the
server's own process tree (`backend/critic/server.py` `_listener_is_ours`, as
`_wait_until_healthy`'s comment says): on Windows the TCP tables' owning pid
is checked against the job's processes, and on Linux, WSL included, the
listening socket's inode in /proc/net/tcp and tcp6 against the descriptors of
the session's processes, a listener on 127.0.0.1, on every address or
dual-stack counting alike. A listener that belongs to anyone else, or no
visible listener at all, is refused with a `CriticError`, and neither the
prompt nor the key is sent; the real b11206 server passed the check on Windows
and under WSL 2 on 2026-09-28. Where /proc/net/tcp is empty or incomplete
(WSL 1, gVisor) that refuses every critique, which is accepted: the app runs
on Windows and WSL 2. On other platforms, or where the tables cannot be read,
nothing reads the owner, and the key and the 401 probe are the only guard. The
check reads the owner once, just before the first keyed request; a listener
bound beside the server after that moment is not seen. A Unix socket in a
private directory, the review's other suggestion, was left out: b11206's
`--host` takes a `.sock` path, but urllib has no transport for one.

**A server or a model of one's own is the user's choice.**
`AURADREAM_CRITIC=false` switches the critic off;
`AURADREAM_CRITIC_SERVER` and `AURADREAM_CRITIC_MODEL` name files
already on disk in place of either download (made absolute, because the server
starts in its own directory, but not resolved: a Hub snapshot's entry is a
link to a blob named by its hash, and the critique's footer shows the
configured file's name; `server_command` still resolves both for the command
line), and naming one is choosing it: neither is held to the pins, but a
server of one's own must take b11206's flags and its key from the environment,
and should answer `/apply-template` and `/tokenize` with the key - without
them the question is sized by the estimate. The server setting should name the
llama-server binary itself, not a script or launcher that starts it: a wrapper
is stopped with everything it starts - its job on Windows, its session on
Linux whichever process group it moves to, its process group elsewhere - but a
server that leaves the tree (on POSIX, into a session of its own: `setsid`, a
daemon's double fork) escapes the stop, and where the platform can tell, the
listener check refuses its port.

**The Linux build needs what its tree does not carry.** The WSL tarballs'
layout - one top-level directory each, flattened on install so the CUDA
runtime sits beside the binary - was read from b11206's `release.yml` when
this was built and verified on the card on 2026-09-27 (`ldd` resolves every
library inside the tree; `docs/verified.md`). What the tree does not carry was read
off its ELF headers under WSL 2 on 2026-09-28: symbols up to GLIBC_2.38 and
GLIBCXX_3.4.32, libgomp.so.1 for the CPU backends, and OpenSSL 3's libssl.so.3
and libcrypto.so.3 (`Build.glibc`, `Build.libraries`). The 2026-09-27 `ldd`
ran with libgomp1 already installed (it came with gcc); a fresh WSL Ubuntu has
none, and the 2026-09-28 review found its first critique downloading about
4.9 GB to end in exit 127, with the button still offered (F44). `supported()`
is False below glibc 2.38, as on Ubuntu 22.04 and Debian 12, unless a server
of one's own is named; the version is `os.confstr`'s, a libc call cheap enough
for the status poll. A direct call to the critique route then gets a 422
saying so (`critic.pinned_build_refusal`, read by `backend/api/prompt.py` `critic_unsupported`),
not that no build is published for the platform. `critic.preflight`, called
from `prepare()` ahead of both downloads, asks the dynamic loader for the
three libraries in a child interpreter (`ctypes.CDLL` there, so no second
OpenMP runtime is loaded beside torch's) and raises `CriticUnavailable`, the
route's 503, naming the apt packages (libgomp1, libssl3; libssl3t64 provides
the latter on 24.04 and later). A missing library leaves the critic offered:
the fix is one `apt install`, and the 503 says which. A probe that cannot run
checks nothing, GLIBCXX is not checked separately, and a server that still
exits 127 on a missing library names its package (`_exited`). `wsl/setup.sh`
checks the same with `getconf` and `ldconfig -p` and prints the apt command
rather than running sudo; it installs none of them.

**The critic cites only what it is given, and what it says is checked
before it is shown.** `prompt_sources` gives it, per guide constant, the
guide's own `prompt` prose split into sentences (G1..Gn - the text the ?
badge shows) and short verbatim excerpts the checkpoint's authors put in
writing (A1..An); the answer's JSON schema makes `cite_id` an enum of
exactly those ids, so a citation cannot be invented, only misapplied, and an
id that names nothing drops its issue (`dropped`). A G sentence links to the
page of the `analysis` entry whose cite it carries - the page that entry's
rule finding links - so a rule finding and a critic cite of the same words
open the same page, and the prose gives each page's words a sentence of
their own: `test_a_sentence_links_the_page_its_rule_findings_do` fails on a
sentence carrying two pages' words. Until the 2026-09-28 review every
sentence without a `sentence_urls` entry took the guide's `analysis["url"]`,
and 15 rule findings in 7 guides (13 sentences) linked one page from the
rule and another from a critic cite; the opening summaries of FLUX.1's,
schnell's, Krea [dev]'s and Krea 2's prose, which folded several of BFL's or
Krea's pages into one sentence, were split one page to a sentence. A
sentence no entry cites links to the page `Grounding.sentence_urls` names
for it, else to the guide's `analysis["url"]`: Krea [dev]'s "AI look" to
BFL's launch post (<https://bfl.ai/blog/flux-1-krea-dev>), its settings
sentence to Krea's README and its camera sentence to BFL's building page;
Krea 2's report claims (dense captions, the text-rendering reward, the
encoder) to the technical report and its CFG and Raw sentences to the
README (<https://github.com/krea-ai/krea-2>); Illustrious's untuned-base,
natural-language-example and v2.0-negative sentences to the v2.0 release
post through CivArchive
(<https://civarchive.com/models/1369089?modelVersionId=1546777>) and its
v0.1 negative prompt to the v0.1 card; ERNIE's encoder to the report
(<https://arxiv.org/abs/2605.25347>) and its 2048 tokens to each repo's
`tokenizer/tokenizer_config.json`; NewBie's 512/2048 to the author's
`finetune.py`; the undistilled ERNIE-Image's and Z-Image's settings to their
own cards. `test_each_sentence_links_the_page_that_says_it` pins each
of those guides but Z-Image sentence by sentence, and FLUX.1's and
schnell's; Z-Image's one `sentence_urls` entry is held only by the
check that every entry is followed, not by which page it names.
Z-Image's "Long, detailed natural language" rule entry cites the
maintainers' discussion 8 in the Turbo repo, where that advice is;
other sentences stating how this app's pipeline reads the prompt
(a CLIP or T5 limit) still link the guide's page. A sentence the prose
carries with no author behind it - the app describing its own menus,
autocomplete and chips, the Expand button, the sampler it runs, what it does
not implement, or a starting point or reading of its own - is listed
`unsourced` and never citable, and no rule entry may cite one: the
2026-09-28 review listed nineteen across ten guides, among them
Illustrious's "masterpiece, newest is a practical starting tail" and "Give
it a style", Kohaku's "Keep prompts concise" (its card's context is 300
tokens) and schnell's BFL-reference 256-token sentence, which does not hold
here. How the pipeline reads the prompt - a token limit, where guidance
brings the negative prompt in, the system instruction NetaYume's loader
adds - stays citable, because it is what runs:
`test_no_citable_sentence_misstates_a_token_limit` holds every stated limit
to `encoder_table`'s table and
`test_no_citable_sentence_is_the_app_talking` keeps the UI markers out; a
test fails if a listed sentence stops matching the prose. Krea [dev]'s
"photo language" and "give it room" were the first two such sentences,
until the final review found the critic, grounded in BFL's pages, telling
users to remove the camera details the badge beside it asked for - they
were taken out of the prose and replaced by what BFL's building page does
say (camera settings "when framing matters"). The fallback guide's
sentences are the app's general advice: its system message names no
authors (`build_context` drops "from the checkpoint's authors" when
`Sources.url` is None), its citations carry no url, and its "Unrecognised
checkpoint." label is unsourced.

Excerpts, checked against copies fetched 2026-09-27 - verbatim but for
markdown emphasis, elisions marked "…" and a few labelled reformattings
(three rows of BFL's replacement table, Neta's vague/specific pair, orders
flattened from lists): BFL's family pages for FLUX.1, schnell and Krea [dev]
(<https://docs.bfl.ai/guides/prompting_unified_basics>, `_building`,
`_technical`); for klein,
<https://docs.bfl.ai/guides/prompting_guide_flux2> (written for [pro] and
[max], klein by family) and the T2I upsampling instruction in
<https://github.com/black-forest-labs/flux2/blob/main/src/flux2/system_messages.py>,
which BFL's own CLI also runs for klein; Krea 2's `docs/prompting.md` and
`docs/expansion.txt`; Qwen's
<https://github.com/QwenLM/Qwen-Image/blob/main/src/examples/tools/prompt_utils.py>
(and the portrait flow from `prompt_utils_2512.py`, labelled same-family);
the Z-Image Turbo Space's rewriter
(<https://huggingface.co/spaces/Tongyi-MAI/Z-Image-Turbo/blob/main/pe.py>)
and Baidu's <https://github.com/baidu/ERNIE-Image/blob/main/src/pe_prompt.txt>,
both Chinese, so `text` is this app's translation, labelled, with the
original kept; the Neta Lumina prompt book
(<https://neta.art/blog/neta_lumina_prompt_book/>), labelled inherited from
NetaYume's parent; NewBie's card and the XML field rules of its captioning
instruction (`XML Prompt.json`), nothing of its adult-content captioning;
the Anima, Animagine, Z-Anime, Kohaku Zeta and Epsilon-rev2 cards; the
Illustrious report (<https://arxiv.org/html/2409.19946v1>); and WAI's v17
description through its archive
(<https://civarchive.com/models/827184?modelVersionId=2883731>).
A per-guide `caveat` says how far the sources reach: Krea published no
prompting rules for Krea [dev], so both lists are BFL's; on every FLUX.1
checkpoint, that BFL's steps start with the image type and subject - so
"Photo of" or "Moody night photography" still puts the subject first - and
that camera settings are part of BFL's template, not a fault (the excerpts
now carry "Start with the image type and subject" and the template with
"not a strict formula"; a critic held to a bare "subject first" called
Krea's own example out of order and told it to put its style first in the
same answer); NetaYume's excerpts are its parent's and the app adds the
system prefix itself; Z-Anime's "details early" is its 4-step variant's.
An excerpt's note travels with its citation to the page too
(`Citation.note` -> `CritiqueIssue.note`), shown under the issue and in the
cite's tooltip, as Order shows the same notes; until the 2026-09-28 review
it reached only the system message, so a cite of ERNIE's translated
rewriter instruction read as Baidu's words and NetaYume's inherited prompt
book as its own authors'. The fallback's cites carry this app's note
instead ("this app's general advice: no author sources are known for this
checkpoint"), and the page labels them General, not Guide.
The critic is also told that order templates position the parts actually
supplied, not require every slot. Generic and original subjects are valid;
character and series names are optional and must not be invented or flagged
as absent. The deterministic tag rules already work this way, and
Animagine's own examples include generic subjects without either name.

The system message also says the rewrite adds no object, scenery, mood or
text and never pads toward a word range - a range is the guide's band for
most images, not a minimum (almost every rewrite on the card padded a short
prompt, against the sources' own "Start short") - that quotation marks go
only around lettering, never the prompt, and that the authors' example
prompts lend their form, not their subjects or text. It stays under about
1.5k tokens (the phase-1 review measured 500-880 with the real Qwen3
tokenizer before findings; the budget test holds every checkpoint's under
6,000 characters).

Then every answer is checked (`validate`). A quote is looked for in the
prompt as whole words - "man" is not the end of "woman", "pen" not the
middle of "OPEN", "OPEN" not the start of "OPENING" - though Han, kana, Thai,
Lao, Myanmar and Khmer, written without spaces, match anywhere, as does Hangul
(Korean spaces its words, but a particle joins the word before it; `_SPACED`
builds on `QUOTED`'s `_WORD_NOT_CJK`), and a tag's underscore counts as a space
("hair" in "long_hair"). Case, runs of whitespace, and curly against straight
apostrophes, quotation marks and dashes are set aside (folded one character for
one, Word's non-breaking hyphen included, so the span is still the prompt's
own); the quote is nulled when absent, the span located on the server so the
page selects the prompt's own characters. A part is kept only if each of its
comma pieces is in the prompt, and "none" or "n/a" is no part, and
`text_to_render` only if it is lettering the prompt asks for
(`prompt_rules.rendered_targets`: its quoted stretches and unquoted sign
text) - on the card it held the whole prompt in most runs. Words may run on
within their clause past an end the rules had to guess; past one they are
sure of ("says OPEN in red letters") only words starting with a capital or
a digit run on - "OPEN IN 5 MINUTES", or "Cafe On Main", a name the rules
stop at its "On" - so lowercase description never passes as lettering.
Either way they start before the target's `head`: where lettering may hold
a negation the rules stop at ("reading comics without pictures"), the
negation's words alone are the absence the rules read, not lettering.

An issue that repeats a rule finding reported on the prompt (a negation,
quotation marks, tag order, weighting, quality boilerplate, a tag guide's
quality finish, tier or year modifier) is left out,
whether it repeats it in its wording or by a quote that takes in the words
the finding points at, since the model did so in nearly every answer
however it was told not to; a finding on the negative prompt counts only
for an issue that says it is about the negative prompt, and the missing or
idle negative prompt only for one saying it is missing, not running or
recommended ("Missing negative prompt", "Add the recommended negative
prompt"), not one moving a word there ("put 'blurry' in the negative
prompt"). Those two were added after the 2026-09-29 run on the card kept
"Missing negative prompt" (G5), "No negative prompt" (A3) and the missing
quality finish (A2) beside Check's own findings; an issue naming
`masterpiece` or another recipe tag goes whenever the quality finding is
reported, even one only about where the tag sits. Left out too is one
that speaks to the prompt's own length wherever the guide has a range and the
rules counted it (not XML or JSON), reported or not, since the model
miscounted words beside the rules' correct count; in range, `set_aside`
says the check measured the length (N words, inside the range) rather than
naming a finding that is not there. The 2026-09-28 review narrowed all
three checks. The length pattern had caught "a focal length of 85mm", "the
dress length is" and "add 3 words on its glow"; it now reads a sentence at
a time, and only claims about the prompt's length (its count, the guide's
band, a bound, "Too short"), not a number of words about something ("add at
least 5 words about the lighting") or lettering ("keep the sign text under
5 words"). Phase-4 re-verification found that narrowing held only for a
count followed by "on", "about", "of" or "describing": "add at least 5
words for the lighting", "add more than 3 words to the lighting", "only 2
words describe the setting", "describe the umbrella in more than 2 words",
"give the lighting at least 5 words", "the lighting gets only 3 words" and
"the ideal length of the raincoat" still went, under a note saying the
check had measured the prompt's length. Its fix made a count some part's
where "for", "to", "in", "covering" or "describe" followed it
(`_SOME_PART`), "in" came ahead of it, or a part was given it ahead ("give
the lighting", "the lighting gets"; `_PART_COUNT`), unless what followed
named the prompt, its guide or range, "it", a total or all, or a verb of
fit - and review of that fix found each exception wider than its purpose.
"Only 3 words of the prompt are about the lighting", which the first
narrowing had kept, went again, since "of the prompt" named the prompt;
"to match the lighting", "for all three figures", "the dynamic range" and
"the style guide" were the prompt's, since a fit verb, "all", or any range
or guide was; "the lighting has only 3 words" was still the prompt's
length; and the other way, "keep it in under 80 words", "the recommended
length of 30 words" and "too long a description" were no longer length
claims. Now a count of the prompt's words is a part's where the sentence
goes on to give them to one ("are about", "cover", "describe", "go to"); a
fit is the prompt's only where it fits the guide, its range, a limit or a
number ("to reach the range", "to stay under 80"); a range or guide only
bare or as the guide's, the model's, the recommended or suggested one or a
span of numbers; "all" only as "in all". A part named ahead takes its
count by give or devote, by has, is, are, gets, receives or uses, or by
cut, trim, shorten, expand, keep or limit to or under a bound
(`_PART_COUNT`); "in" or "with" ahead of a bound is how a part is to be
described unless "it", "this", the prompt or its description comes before
it (`_MANNER`); and a recommended length of so many words, of prompts or
of the description is the prompt's. Each of those words has a test row of
its own. It is still a reading of the critic's wording, so a phrasing
unlike these can go either way. "The prompt runs long" (reads, seems, a
little, slightly) counts as a length claim; "too long a shadow" does not,
"too long a description" or "a list" does. The last fix round found "keep
the lighting description under 5 words" still left out under the note that
the check had measured the prompt's length, since any description was the
prompt's: now the word just ahead of "description" decides. A determiner
("the description", "your description") or a word for the whole ("the
full description", "the image description"; `_WHOLE_WORDS`) makes it the
prompt's; any other word names a part ("the lighting description", "the
background description"), as an object other than the image or picture
does in "the description of the lighting" - in `_PART_COUNT` and in
`_MANNER` alike. It also found "the prompt reads as long" kept: a claim
about the prompt's length, like "reads long", it is now left out with the
measured note where the count was in range, and as repeating the finding
where one was reported. Review of that fix found any word the list did not
name taken for a part: "keep the revised description under 80 words", "the
new description has only 12 words" and the like, the critic's words for its
own version or for the whole, were kept where they had been left out. The
other way, "your lighting description", "a lighting description" and "the
soft warm lighting description" were still the prompt's in a count, whose
determiners lacked "your", "my", "our", "a" and "an" and which named a
part in two words at most, while a manner read them as parts; plural
descriptions were the prompt's in a count and a part's in a manner; and
"as" after any verb made "the prompt is as long as it needs to be, but the
lighting is vague" a length claim. Now one list of determiners
(`_DETERMINERS`) and one of words for the whole (`_WHOLE_WORDS`, the
critic's "revised", "new", "final", "short" and "detailed" among them)
decide both readings, singular or plural, a noun for the whole as a
possessive too ("the image's description"); a count takes a part named in
up to four words; "a" or "an" names a part only with its description, so
"keep a single paragraph under 80 words" is still the prompt's; and only
"reads as" is a length claim, never "as long as". The same words for the
whole make "too long a full description" and "the recommended length of
the full description" the prompt's length (2026-10-17), where "a full
lighting description" is still a part's.
`CriticContext.reported` counted negative-prompt findings, so weighting in Animagine's negative prompt left
out "give the expression more emphasis".
A quote within 8 characters of any finding's span counted, so "a shop" and
"rain" beside "no people" went as restating the negation, and on FLUX.1
T5's `unknown_chars` spans, which cover nearly all of a Chinese prompt,
took every quoted issue. A quote now counts only if it takes in some of the
finding's words and runs at most 8 characters past them (none past a
single word, surrounding punctuation aside), and only the spans of
findings about meaning count: guide, author and heuristic rules and
weighting syntax, not a cut, a template tail, unknown characters or a
control token. Order issues are read as what each asks for: a part first,
or one part before another ("put the camera settings before the
lighting"); an instruction in the negative ("avoid placing the style before
the subject", "don't start with the style") asks for nothing it names. One
the documented order reverses is left out - a part first that the order
puts another part ahead of, or a pair it puts the other way: on FLUX.1
[dev], "lighting first" or lighting before camera; on Krea [dev], whose one
step is "subject first", anything but the subject asked for first or put
ahead of it. A step names every part in it, so WAI's "Subject and scene"
puts the scene first too. Then the order issues whose wants cannot all
hold together are all left out. The review found "Start with the subject"
and "Put the camera settings before the lighting" both left out as a
conflict, because the pair had been read as "camera first"; with the
documented order applied first, "Move subject to the beginning" beside
"Place style description first" on klein keeps the former, where both used
to go.

`reordered` survives only where the app has a documented order and only as
a pure reorder - the same whole tags, clauses, sentences or XML blocks (for
JSON, the same values written back with the keys sorted, each number as the
text writes it (`_json_forms`), with no key repeated, in another key
order), every quoted span unchanged, typed marks folded
(`is_reorder`). The movable pieces also protect every `rendered_targets`
span, including unquoted lettering such as `《你好, 世界》`; this protection
applies before either tag-order validation or the unchecked prose path.
Initials and common abbreviation periods stay inside their piece, so
`Mr. Green` cannot trade names with `Ms. Blue`, and `J. M. W. Turner`
cannot become `J. W. M. Turner`. An ambiguous abbreviation at a sentence end
conservatively prevents that split. Here "quoted" is `prompt_rules.QUOTED`,
the one pattern the rules, the encoder layer and the critic share (the
critic's own narrower copy let a «…» or „…“ quotation split across two pieces), whose
single-quote pair may touch Han, kana and Hangul but no other letter or
digit: Chinese writes 写着'营业中'的 with no space, and ERNIE's own
rewriter asks for single quotes. Until the 2026-09-28 review the pattern
refused that pair, so such lettering was nulled from `text_to_render` and a
rewrite that changed it was kept. Word multisets were the first reorder
check, and review broke it: "a woman in a red dress and a blue hat" came
back with the colours swapped and the sign text's quotes gone, and passed.
The 2026-09-28 review found the JSON check comparing values with Python's
1 == 1.0 == True, so a literal retyped as another type passed; its fix
compared `json.dumps(sort_keys=True)`, and phase-4 re-verification found
that still a comparison of values: 0.50 written 0.5 or 5e-1, 1.0 written
1.00 or 1e0, -0 written 0, passed beside a key moved, and the kept version,
the critic's text, gave the encoder other text than the user's. Numbers are
now read as written. What is kept (JSON aside, which keeps the critic's
text: its values are the prompt's writing, only the space between them the
critic's) has the prompt's own pieces, each as the prompt writes it, in
the critic's order, with the critic's space and punctuation between them: a
case-folded comparison once let an upper-cased reorder through, and T5 and
Qwen3 read case, while separators left where they lay turned "says EAT!"
into "says EAT." once the sentences moved. Where Check placed the tags
itself (`order_checked`), the critic's version stands only if its pieces
are the rules' `reorder_tags` result, and the text kept is that result: any
other permutation is not the documented order. That holds where every item
was placed. Where the rules could not place some item the order rule reads
(`prompt_rules.places_every_item` false, placing with the categories the
analysis used, `PromptAnalysis.categories`, kept off the response), that
item keeps every slot a category could give it, and Check's order - or its
"nothing to move" - is one the documented order allows, not the only one.
That covers an item never looked up (offline, an unusable reply, past the
64-tag cap) and one the index was asked about and had no usable category
for - an OC's name, a trigger word, a typo, a tag past the cutoff - where
that item's slot decides the order (below). There the critic's
version stands where the order rule, run again on it with the same
categories (`prompt_rules.order_finding`), flags nothing, and is set aside
in the rule's own words where it flags something. It must also keep the
items the order rule reads whole (`prompt_rules.order_items`) and be text
the rule reads at all: outside protected lettering, the critic's pieces
break at "、", ";" and line breaks too, so four tags joined by "、" are one
item to the rule, which no order can be wrong about. Lettering such as
"《你好, 世界》" is now protected directly during piece splitting, including
on prose checkpoints whose order the rules do not check. The first fix of
the 2026-09-28 review put this exception on the page: Compare offered the
critic's reordering where the lookup was partial (`categories_detail`), while the server still dropped
every such reorder, so the page's branch was reachable only by injection.
The follow-up moved the one rule to the server, first keyed on
`categories_detail`; its review found that key wrong - 64 tags the index
did not know were set aside with a note saying Check had placed them,
while 65 were kept - and the raw comma items it compared letting a critic
part 《…》 lettering at its comma. Both were fixed as described above.
Phase-4 re-verification found the page's "Partly checked" still on the old
key, so the critic's "allowed" reordering could sit under an order drawn as
fully checked; the page now reads `PromptAnalysis.order_detail`, set from
the same placement (`prompt_rules.unplaced_items`), and
`test_the_page_and_the_critic_read_partial_placement_alike` holds the two
to the same prompts. The review of that fix narrowed the predicate for both:
an unplaced item counts only where its slot decides the order. Where none
does, `reorder_tags`' order is in the documented order whatever the missing
categories are - a pair it swaps was out of order beyond doubt, and one it
keeps was in order beyond doubt, or is a tag and its copy, in order
whatever that tag is - so it is the documented
order itself, and a critic's other permutation is set aside as before. With
`green hair` known and `firefly` not, `1girl, firefly, green hair,
masterpiece` is in order whatever `firefly` is, and the critic's swap
putting `firefly` after `green hair` - out of order were it a character -
is now set aside instead of being kept as "allowed"; with the prompt the
other way round, `firefly`'s slot decides the order, and the swap putting it
first is kept.

On the real server the model's `reordered` added "great score, absurdres"
and once copied a character tag from the example prompts; on FLUX prose it
survived in 1 of 10 runs, and in 0 of 20 after the final fixes, being the
rewrite again 17 times (`docs/verified.md`). So on tag checkpoints the rules'
`reorder_tags` is the dependable reordered version, and the page prefers
it; on prose the user writes one (Compare). The comparison takes the rules'
reordering, else the critic's as the server kept it, and adds no rule of
its own. The critic's Use reordered says which it is as the server says
(`PromptCritique.reordered_kind`: `check`, `allowed`, `unchecked`), not as
the page reads its own last check: Check's own order, one Check's rule
finds nothing wrong with though it could not place every tag, or - where
Check read no order - the critic's reading of the order, not one the app
checked. The critique route analyses the prompt again, and a lookup that
failed is not cached, so the page's last check may have placed the tags
with other categories than the ones the server decided with. On a tag or
hybrid checkpoint Check places a prose prompt too: a clause that
`_is_sentence` reads as a sentence takes the general slot, so there a
sentence order is tested under Your version, while a clause that a Danbooru
name could still be keeps every slot, since prose is never looked up, and a
critic's reorder of such clauses can stand as `allowed`. Where every clause
was placed, a critic's reorder of its sentences is set aside like any other
order but Check's; the note said Check placed "these tags" until phase-4
re-verification found it said so of sentences, and it now names tags only
on a prompt read as tags, and "this prompt" elsewhere. The last fix round
found its sibling, for a reorder that does not keep the comma items whole,
still saying Check would read "other tags" on a prose prompt ("a girl
standing in the rain. smiling softly, holding a red umbrella", whose items
`order_detail` calls clauses) and a hybrid one; it follows the same rule
now: "other tags" on a prompt read as tags, "other clauses" on prose and
"other tags and clauses" on a hybrid prompt.

Retained tag items keep their original parenthesis escaping. The critic had
returned tag prompts with only the backslashes in series names removed,
which looked like an improvement and became a redundant comparison row.
Validation restores the original spelling where a whole tag differs only
in parenthesis escaping, before the unchanged check; it does not normalize
prose, lettering, or other changes to a tag. The critic is instructed to
keep escapes and return the original when no useful edit is needed.

A rewrite that is the prompt as it stands (whitespace, a closing stop and
how its marks are typed aside) is dropped and said so, since the schema
requires a rewrite and an echo is the critic proposing none. One wrapped
whole in quotation marks, as four of the 19 FLUX rewrites on the card were
(`docs/verified.md`), is unwrapped, sentence punctuation after the closing mark
included: a stop, spaced or not, stays on the text, closed up, and a comma,
semicolon or colon - the critic's own sentence going on - goes. The
2026-09-28 review found '"…sofa".' dropped as invented lettering, and the
fix set aside only a stop right after the mark; phase-4 re-verification
found '"…sofa" .', '"…sofa";' and '"…sofa",' still dropped that way. One
that quotes words the prompt does not have is dropped -
lettering nobody asked for, such as the sign example's "Black Forest
Labs" - and one that quotes the prompt's description gets a
`heuristic.rewrite_quote` warning where it sits: the rules skip quoted
text, so none of these reached the layer-1 re-check. Quoted words are held
to the prompt's lettering with the same folding as a quote, so “Joe’s
Diner” retyped with a straight apostrophe, or 24–7 with a hyphen, is the
same lettering; until the 2026-09-28 review such a rewrite was dropped as
inventing lettering. The review's optional warning that a rewrite changed
only its lettering's punctuation was not built. A rewrite with six or more
content words the prompt has in no form gets `heuristic.rewrite_adds`
(info), naming them: the instruction not to pad did not stop the card's
critic from adding lenses, light and scenery to short prompts, and a
comparison against such a rewrite tests new content, not only wording. Its
counterpart for removals, `heuristic.rewrite_drops` (info, built
2026-10-25, TODO `PA#10`), names the user's tags the rewrite has in no form
- a tag is kept where its words, in order, run whole inside one of the
rewrite's comma pieces, the words compared run together, so a reorder,
case, underscores, spacing (Danbooru's alias `twin tails` for
`twintails`), parenthesis escapes, a weight, an inflection or a longer tag
holding it ("long twintails") lose nothing, while a changed tag (`zzkx oc` -> `zzkx
(series)`) is lost - and, on prose and a hybrid prompt's phrases, three or
more of the prompt's content words it has in no form (one is rewording,
"no people" -> "empty"). Neither sets the rewrite aside. What
validation takes out besides uncited issues is said on the page
(`PromptCritique.set_aside`): restated issues and ones speaking to a length
the check measured, order issues the documented order reverses or that
cannot all hold, parts the model named that are not the prompt's words or
its lettering, a rewrite or reordered version over the 4,000-character
limit, a rewrite that is the prompt unchanged, came back wrapped or quotes
words the prompt lacks, and a reordered version that changed words or that
Check's order does not take (above).

The answer is read from the content after the reasoning, but not only after
the last `</think>`: a prompt pasted from another model can hold one, and
the answer quotes it back. Qwen3's control and reasoning tokens as typed in
either message - `<|im_end|>` and every `<|...|>`, `<think>`,
`<tool_call>`, `<tool_response>` and their closers - reach llama-server
defused by a zero-width joiner after the "<"; one already there gets
another, so the escape is reversible. llama-server tokenizes the rendered
chat with special tokens parsed, so until the 2026-09-28 review a typed
`<|im_end|>` ended the user's turn and opened one of its own, and on klein,
Z-Image and Qwen-Image the control-token finding that quotes it ended the
app's system message early. `validate` takes the joiners out of the
answer's strings, so quotes and parts are looked for in the prompt as
typed. The rewrite's layer-1 findings are the rules and encoders run over
it by the route (`_lint`, without the tag lookup), added to `validate`'s
own - after `run_when_idle` returns, not inside it: the lint can load a
tokenizer the analysis failed to, from the Hub, waiting up to `LOAD_WAIT`
(30 s) for it, and inside the gate that held image jobs back;
`test_the_rewrite_is_linted_once_the_gate_is_open` holds it. What survives
all this is still a 4B model's reading - it misapplies sources and pads
prompts - which is why the page shows every version to be read before it is
used, and the comparison exists.

**The comparison is a grid, and its statistics are the caveat.** The
variants are one `POST /api/grid` with every other axis empty, the panel's
seed (or a drawn one, written back as grids do), and 4 seeds per version
by default, 8 offered. Its own Batch select offers 1 (default), 2 or 4:
`num_images` is Batch and grid `seeds` is the chosen total divided by Batch.
Each grid seed-axis step advances the base seed by Batch, so every version receives
the same 4 or 8 seeds and the image count stays versions times that total.
The preview gives the count, seeds per version, batch size and estimate before
anything runs, and the page opens that submission as the sheet when its
stream says done (`showJob(jobId, { fresh: true })`). A run can contain the
same prompts with original and yours swapped; `job:<id>` keeps each row's
meaning fixed. If Starred is ticked, it comes off first and the sheet's
note says so: nothing in the new comparison is starred yet, so
under the tick the sheet opened empty. The tick is removed rather than
bypassed because the gallery's filters are the sheet's, and Re-render sends
the tick with the search - a sheet of unstarred images under it would
re-render none of them. At Batch 1, for a 1 MP 28-step Krea [dev] image in fp8,
`docs/verified.md` records 41.6-42.6 s (2026-09-27), so three versions on four
seeds take about 8.5 minutes. The 15.4 s once set beside it was an 8-step
image, and the parent commit 7a9c651 rendered at the same ~42 s through the
CLI, so neither points to a slowdown. The preview's estimate, from the
measured per-step time, is the one to go by.
The seeds are shared, so the rows are pairs, and the test that fits is a
paired sign test on the seeds where the two rows differ: four of four the
same way is p = 0.125, so four seeds cannot tell even a change on every seed
from chance; six of six is 0.031 and eight of eight 0.008 (seven of eight,
0.070, is not enough). An unpaired two-sided Fisher exact test on the hit
counts (0/4 against 4/4 is p = 0.029; at eight, 2/8 against 7/8 0.041) assumes
independent images, which shared seeds are not. Hence the line under the
Seeds select: 4 seeds is a first look - even a change on every seed could be
chance - and 8 can tell a consistent change from chance. The first wording,
"4 seeds only shows all-or-nothing differences", took the unpaired figure.
The fourth version, the user's own (`yours`), is what makes a comparison of
order dependable on a prose prompt: the rules never move one prose clause past
another, and on FLUX prose the critic's `reordered` rarely survived its check
(above). Scoring the images automatically (a VLM asked whether each element
appears) was left for later: nothing about its accuracy on these checkpoints
has been measured, and published judges are weakest exactly on text rendering
and style. Stars (`stats --job <id> --by variant`) and the run's `distinct`
count are the signals that exist.

**The page.** A retained rewrite shows **Changed from original**, with
character counts and an expandable exact diff. `promptChanges` aligns whole
words, whitespace and individual punctuation using a bounded common-subsequence
table after stripping common ends; it retains every character, including
escapes and emoji. Added and removed text is built with `textContent` in
`ins`/`del` elements, never HTML from the prompt. It compares against the
checked source even if the editor has since changed. An absent rewrite says
**No rewrite offered** alongside the existing set-aside explanations.
The diff stays closed by default - opened, it prints the whole rewrite a
second time directly above its own box - and a gist line after the
`<details>` (a closed one shows only its summary) gives the first three
changes, a few words of each, marked as the diff marks them ("Changed A
quiet → An empty · added film grain · moved masterpiece"). The 2026-10-04
review found the change hidden behind a click. The gist groups the diff's
runs first (`changeHunks`, `gistItems`): a word replaced is one change, not a
removal and an addition; edits only spaces and marks keep apart are one; and
words taken out in one place and put back in another, separators aside, are
one move. Run by run, a real rewrite's gist spent its three places on single
words ("Removed A · added An · removed quiet"). Each finding the check makes
on the rewrite says whether the prompt has one under the same rule and field
("also in your prompt") or not ("new"), and the prompt's findings the
rewrite no longer has follow as "No longer flagged: ..."; they are matched,
never collapsed, by rule, since the same rule can be another instance - on
Animagine the rewrite's order finding names other tags than the prompt's.
The rewrite's check asks the tag index nothing of its own (`prompt_check.lint`), so a
prompt finding that rests on it - the order, the style a known name reads as,
an artist's @ (`readsTagIndex`) - is never called fixed: gone from the rewrite,
it is listed as "Not flagged on the rewrite, whose check asks the tag index
nothing of its own - these may still apply". Review found "No longer flagged"
naming a Series-before-Character order the rewrite kept word for word. An
artist's @ is the exception (2026-10-05): the rewrite is checked with the
analysis's own artists, and where they answer for every artist the rewrite may
name (`rewrite_artists_checked`, above), a rewrite that adds the @ is called
fixed. The answer's parts list is captioned "How the critic
read it"; uncaptioned, it read as part of the issue under it.
`smoke-rewrite.json` checks the rendered diff, exact reconstruction,
escape-only changes, Unicode, markup as text, unchanged/absent rewrites, the
gist and the carried, no-longer-flagged and not-flagged marks;
`smoke-analysis-tags.json` the not-flagged one end to end on Animagine.

Check sits in the Prompt caption after Tags and before Expand
and sends what Generate would (`collect()`); its panel moves with the chips
(`placeTagValidation`), above the results on a two-column page - beside them
from 1800 px, docked by the stylesheet (below) - so its length cannot push
Generate down the sticky settings column. The move keeps
whatever had focus: `moveBefore` where the browser has it, elsewhere the
focused element and its selection put back by hand. The 2026-09-28 review
found the move re-appending the subtree, which blurred whoever was typing in
Your version or sitting on a chip when the window crossed 901 px, and the
next keystroke went to `<body>`. The panel describes one text - the prompt
and the negative prompt as `collect()` sent them, plus whether the panel's
CFG or True CFG applies that negative - because every offset in the answer
counts from that text and every Use and Apply is a whole replacement worked
out from it. Any change to either box marks it stale: typing, each
programmatic write through the one
`promptReplaced()` hook (an example, Reuse, Reset, a chip, an accepted
suggestion), `syncCfg()` greying or waking the negative, or changing its
effective activation while an open grid keeps the editor enabled for other
CFG values. The raw text and effective negative are captured before either
Check or the critic awaits a reply; later settings cannot relabel that answer.
Raw edits still invalidate a check when the enabled negative is inactive,
since some rules read what was typed and Apply must preserve edits. Adding or
removing a reference image also marks it stale (`setReferences`, or Reuse
through its `syncCfg()`): the check read those too, since klein's `guide.references`
counts them. Stale results stay visible, dimmed, with "Check again" and a
badge - "references changed since" where only the references moved, else
"prompt changed since", written only when its words change, not on every
keystroke; every Use, Apply and Run comparison goes dead, and a finding's
words are selected only while they are still where the check found them.
The first build compared the prompt alone, and "Apply to the negative
prompt" then overwrote a negative typed after the check; the 2026-09-28
review found the references still left out, so a third one left the panel
looking current, with no "image 3" note. The critic's answer is always
about the checked text: asking checks again first when either box or the
references moved on, a check of other text drops the answer, and an answer
that lands after an edit is shown dimmed and applies nothing. The critic's
hold starts at the click, that check included. The 2026-09-28 review found
it set after the check: Generate, Expand and Unload stayed live through it,
so a job started then got the critique a 409, and a Check pressed meanwhile
replaced the critic's check, so the critique was never sent, with no
message. Check and Check again are disabled while that check runs, and
re-enabled in a `finally`; a check replaced anyway says the critic was not
asked, while one a Reset or another checkpoint clears says nothing, since
the cleared panel shows nothing pending. Close pressed meanwhile hands focus
to the prompt: the disabled Check would drop it to `<body>`. A checkpoint
change clears the panel.

`UI#31` separates dismissal from computation ownership. Close/Escape keep
findings, but a pending ordinary Check used to unhide the panel when its
accepted reply arrived and main Check could focus the heading again. A
separate dismissal counter suppresses only that reply's reveal/focus; it
still updates the retained result and normal stale/button/critic state.
The critic pre-check continues to its existing inert/real route ownership,
including errors in `#error` while the block is hidden. A later explicit
Check reopens the panel, including the same prompt; Reset/model/supersession
still retire computations as before. [The dismissal review](../maintainer/reviews/review-2026-10-29-check-dismissal.md)
owns the source/fake qualification and its no-service boundary.

Apply is offered on rule findings only - a rule's
`suggestion` is the field rewritten - while an encoder's suggestion (for
`((masterpiece:1.2))`, `Write "masterpiece" plainly; ...`) is advice and
shows as text. Use and Apply write through `replaceBoxText`, which selects
the box and inserts with `execCommand`, so Ctrl+Z brings back what was
typed; assigning `.value` emptied the undo history, and the re-check that
follows would have made the replacement the comparison's original, leaving
the typed prompt nowhere on the page. Use rewrite and Use reordered (the
critic's, and Check's own reordering) also put the prompt they replace into
Your version while that box is empty, with a note under it saying so: the
2026-10-04 review tried the rewrite and then compared it with what it had,
the obvious order, and found Compare offering only the new text and Run
comparison dead. A box holding words of the user's own is left alone, the
answer is still dropped by the re-check, and no new version label is added:
Your version already has the lifetime rules the replaced prompt needs. A
prompt finding's Apply does the same since 2026-10-05: applying a fix and
comparing it with what was there is then one click and a Run comparison
(U38's optional part, left out the day before as fixing one rule's complaint
rather than offering a version - which is exactly what wanted comparing). The
negative prompt has no Your version, and Ctrl+Z is its way back. The order
finding, whose suggestion is the Order section's reordering byte for byte,
says "Same as Use reordered above" instead of a second button for the one
action. Server offsets count
code points, as Python indexes a str (`PromptFinding` says so); the page's strings count
UTF-16 units, so `units()` converts before selecting - one emoji ahead of a
finding selected the wrong words, and the still-in-place guard, comparing
two JS slices, could not notice. The cut link's excerpt ("stops reading at
...") is cut in code points too: cut in UTF-16 units, as until the
2026-09-28 review, it could end in half an emoji wherever there was no space
to cut at, which on CJK is everywhere. An encoder row is drawn as a caution
only when the server says `pooled_only` (FLUX.1's CLIP-L); keyed on `role`,
it drew NetaYume's only encoder's cut as mild. The critic holds what Expand
holds - Generate and Run grid aria-disabled, Expand, Unload - and `startJob`
refuses while it runs. Its own button is aria-disabled while it runs
("Thinking…"), while Expand runs and while a job is queued or running, the
title saying why, and `askCritic` refuses each case; the 2026-09-28 review
found it disabled, which dropped a keyboard user's focus to `<body>` at the
click. An answer takes focus (`#critic-result`, tabindex=-1, a labelled
group) if focus is still on the button: nothing else announces it, since the
line under the button goes back to the cost. Check pressed on a two-column
page moves focus to the panel heading (tabindex=-1, its `scroll-margin-top`
clearing the sticky topbar) if focus is still on the button, because the
panel is about forty Tab stops away there; under 901 px it is three stops
away and focus stays. Check again hides itself once its check lands, so it
hands focus to the heading first. The comparison temporarily sent `num_images: 1`
because inheriting the panel's Batch 4 had made "4 seeds" sixteen. It now
uses its own Batch select and divides the grid seed count by that batch
size, preserving the total seeds per version. The main panel's Batch and
Repeat (the count once labelled Runs) still do not apply; that line and the
rest of the mechanics are a `?` badge after the comparison's Batch select,
its tip hung from the window (`floatTip`: placed inside the check, which
scrolls inside itself, it was cut off by the check's edge and lay under its
sticky head, and the `.compare-seeds .tip` rule that opened it upward is
gone), while the 4-or-8 caveat
stays in view beside it as the decision aid. It reads both comparison
selects directly for its preview and its run (a browser restoring form state sets a select
without a change event, and a copied variable had stayed at 4), never writes
the prompt box or the grid's variables, which are the user's and persisted,
and leaves out a version identical to another. Its Your version box is the
user's too: kept across checks (a check of other text still compares against
it), cleared with the rest of the panel, never persisted (autocomplete=off,
as are Seeds and comparison Batch, to discourage browser restoration).
`smoke-comparison-batch.json` checks all six Seeds/Batch pairings, preview
and request counts, select values changed without an event, and paired
output seeds, sheets and stale-run disabling. API tests cover paired saved
seeds, batch grouping and preview counts for all six pairings.
The Order section says "Not checked" under a documented order the rules did
not read (`order_checked`),
and the summary "nothing flagged · order not checked" rather than "nothing
to flag"; a prompt the rules placed only partly (`order_detail`: some tag
or clause kept every slot where that decides the order - the lookup failed
or stopped at its 64-tag cap, the index had no usable category for the tag,
a prose clause is never looked up) gets
"Partly checked: <why>" under the chain, naming those items, and the summary
adds "order partly checked" whatever else it counts. Until phase-4
re-verification the page keyed this on `categories_detail`, so an unknown
tag or a prose clause showed the order as checked beside a critic block
saying Check could not place every tag; the first fix then said it of a
lone tag or clause, and of an unknown tag no category could move, too. A negative prompt finding's Apply is dead while the negative box is
greyed, with a line saying what CFG would wake it: `collect()` sends nothing
from a greyed box, so the write changed nothing the re-check could see and
the same finding came back with the same button. The critic's `set_aside`
lines are shown under its answer, and the `dropped` line says what dropping
means - a citation that named nothing it was given, or an empty issue; an
unfound quote only loses its quote.

**Beside the results from 1800 px.** The 2026-10-04 review measured the
check at QHD: opened above the viewer it was 2,161 px wide and 669 px tall
after Check, 1,136 after the critic, and the image just made went from wholly
in view to 59% and then 61 px of it; at 2048x1040 at 125% none of it was left
after the answer - while about 1,270 px beside the image stood empty. So from
1800 px the stylesheet docks the open check in a column of its own beside the
viewer (`--dock-w`, 520-760 px) - except with Gallery beside, where it takes
the gallery's column instead (The gallery beside the viewer): `.stage` becomes
a grid while `#prompt-analysis` is open in its wide host (`:has()`), the chips
across both columns in the first row, then the viewer and its note on the left
and the check on the right across their rows, scrolling inside itself - and
everything from the gallery head on spans both columns in the rows after, in
document order. The check takes the height of the left column's rows rather
than setting it (`contain: size`, stretched), at most the window's height under
the topbar and the chips (`--chips-h`, the tray's height, which tags.js's
`chipsResized` writes on `.stage` from a ResizeObserver); the viewer, while the check is
docked, is at least 36rem or that height, whichever is less, so beside an
empty viewer the column is still one to read. (The minimum sat on the column
first, and since the column spans the note's `1fr` row, Chromium grew that
row by what the minimum lacked over the empty viewer's 380 px even beside a
917 px image.) The integration review found the first version's
two faults with it. It was sticky under the topbar, and a sticky grid item
is held by the whole stage, not by its rows: as the page scrolled it slid
down over the gallery head, the cards and an open comparison sheet, hiding
the search box, Starred and Sheet and taking their clicks. And it was
sized by its own content up to the window's height, so the critic's answer
always set the rows' height and put the gallery head past the fold at QHD,
beside an empty viewer as much as beside an image (1,313 px of 1,305); it
is now at 708 px beside the empty viewer and, beside a 1024x1024 image, at
1,049 with the check open or closed (866 of 1,040 at 2048x1040 at 125%).
The note's row is `1fr`, so a check taller than the viewer would have its
excess below the viewer rather than above it; with no
chips there is no row for them, since an empty one kept its gap and opening
the check moved the image down by it. The check's head - the title, the
stale badge, Check again, Close - sticks at the top of the column's own
scroll: the critic's answer takes focus and scrolls the column down to it,
and the head went with it, so a prompt edited after the answer left only
the light dimming to say the check no longer described it. It sits at the
scroller's very top (`top: 0`), the column's top padding moved into its
own: stuck 10 px up into a padding that stayed the column's, a sliver of
the findings scrolled past above it at 125%, their text cut in half. Close
is absolute in its top right corner; in the head's wrapping row it fell to a
line of its own under a long summary in the 614 px column. And beside an
idle viewer - nothing made this session - the 36rem minimum made the one
line an empty 576 px box with its sentence in the middle and dropped the
gallery head 535 px (U5 again, on a fresh session): there the viewer stays
its line, everything from the gallery head on goes into the first column
under it, and the check is as tall as what it holds up to the window under the
topbar and the chips (`contain: none`), spanning the rows down to the
gallery's, which is `1fr` and takes whatever the check needs past the rest. A
long run's strip stays in the ordinary layout: in the first column a
comparison's sheet would have been half its width. Check, focusing
the heading, puts the column back at its top by hand, since a stuck heading
is always in view and `focus()` no longer did. The image stays where it was
after Check, after the answer and for a Generate pressed meanwhile, chips or
none, and Generate does not move.

**The chips stay across both columns** (2026-10-05). They had moved from the
full width into the left column, where they wrapped onto more lines, and the
image moved down by them as the check opened: with the tray's own label,
`+ tag` and pinned hint, none for six tags at QHD (one line of chips either
way), 69 px for 40 tags at QHD and 65 px for 32 at 2048x1040 at 125%, where a
prompt of 40 tags - well past CLIP's 75 tokens - took the image's bottom 8 px
past the fold (U5's leftover). Keeping them across both columns was left out
then, because the check would start under them and its bottom, sized for a
column under the topbar, would sit below the fold by their height beside an
idle viewer. So the cap now leaves the chips out (`--chips-h`, above), and the
chips are as wide as with the check closed, the check starting under them: the
image does not move at all with 6, 32 or 40 tags at either size, and at QHD with
40 tags and the critic's answer the idle check ends at 1,295 of 1,305 px, where
it would have ended about 160 px past the fold. With `#recent` docked the chips
span all three columns. It is CSS but for that height: the DOM order - chips,
then the check, each in a wide host of its own (below) - is unchanged, the focus
rules still hold (the heading after Check, the answer after the critic:
`focus()` scrolls the panel's own box), and without `:has()` the check stays
above the viewer, as below 1800 px.

**Not built, by decision: a `.many` batch out of the dock, and a strip
minimum of its own.** The cost of the dock is a `.many` batch's slots at about
160 px while the check is open; the review's optional
`:not(:has(> #viewer.many))` would take such a batch out of the dock, flipping
the layout as the batch starts and bringing back the push-down U5 removed, and
it matters only between 1800 and 2000 px, below the capped strip. Beside a long
run's strip the docked check keeps the viewer's 36rem minimum too, which
outranks the strip's own `min(560px, 45vh)` cap. The way round it is the idle
layout, the gallery in the first column beside the check, and there a
comparison's sheet would open at half its width; the strip is capped already,
so the minimum stays.

**Tab goes as the dock is drawn** (2026-10-05 area review). In the DOM order the
check comes before the viewer, so docked, Tab went from the panel through the
check on the right before reaching the image just made on the left: at
2560x1305 the image was the 41st stop from the prompt, against the 26th with
the check closed. The docked grid first took `reading-flow: grid-rows`, but the
check starts in the image's row, so by rows the note under the image (a pass's
"Refined from #N") came after every stop in the check. It now reads in source
order (`reading-flow: source-order`, Chromium's; elsewhere the DOM order stands)
with the check's host after the stage's own items (`reading-order: 1` on
`#tag-validation-wide`, 2 on `.library`), so Tab goes: the chips, the image and
its tools, `#viewer-note`, `#recent` where it docks between, the check, the
gallery. Tag checkpoints needed more. The chips and the check shared one
`display: contents` host, and a reading-flow container orders such a host as one
item, where its first child is drawn (the chips' row), with its children in DOM
order, so no reading order could take the image ahead of the check. On a
two-column page each now has a host of its own, the chips' first:
`#tag-chips-wide`, then `#tag-validation-wide`, which keeps the id the check's
selectors use; `placeTagValidation` moves each to its own host, and both back
under the prompt below 901 px, chips first. The rules that read "no chips" from
the shared host (`#tag-validation[hidden] + #prompt-analysis`) now read the
chips' host, `:has(> #tag-chips-wide > #tag-validation[hidden])`; the old form
can no longer match, so CSS written against it fails silently. The reading
order is the accessibility tree's too, and a reading-flow container reads what
is out of its flow after all its items: an unseen "Results" heading before
`#viewer` was read after the gallery, which is why the viewer is a named region
instead (Headings and landmarks) and nothing absolute, fixed or `.sr-only` is a
child of `.stage`. With Gallery beside the open check is a fixed column at the
window's right, out of the stage's flow, and the stage takes `reading-flow:
flex-visual`, which visits a fixed box after the flow's items. Findings with
nothing to select are no longer tab stops (Show, below), which shortens the path
through the check too: on FLUX the image is now the first stop after the Grid
search summary, then its tools, then the check. In the
column the sections stack - side by side, Order had 356 px - and full width
above the results, from 1400 px, Encoders keeps a 260-360 px track and Order
the rest, where `auto-fit` had made seven 286 px tracks of which two were
used. Text is capped at 120 characters' width (`.analysis-list`,
`.analysis-text`, `.critic-diff`): at QHD a finding's words ended 800-1,400 px
from the badge saying what they rest on, and a version ran 400 characters a
line. A guide or author cite under 80 characters is in the line, after the
claim, as `<q class="analysis-cite">`; it was only the badge's tooltip, which
nothing but a hover shows. The badge keeps its title and link. The critic's
Rewrite and Reordered sit side by side where both fit at 60 characters a
line: full width above the results from 1400 px; in the docked column,
narrower than two such lines, they stack.
Badges are sentence case at the notes' size; Ask the critic and Run comparison
are lit while they would act (never while `disabled` or `aria-disabled`),
since as ghost buttons enabled differed from disabled only by opacity; Close
is a 28 px target. The reordering under Order is shown whole, scrolling past
six lines - clamped at three, it cut off what Use reordered writes - and a
version's tick under Compare outlines the box holding its text while it is
pointed at or focused (`data-version`).

The panel's own messages - a finding's words no longer where the check found
them, an answer set aside or never asked for - are written to a status slot
under Ask the critic (`analysisMessage`: unhidden before it is written, never
rewritten with the same words, and `#error` where the critic's section is
hidden), between the findings and the answer they are about; in `#error` they
sat under Generate, a column away. The slot stays at full strength while the
rest of a stale panel is dimmed - what it says is mostly why the panel went
stale, and its amber at 0.55 opacity fell under 4.5:1 - so the dimming is on
its siblings, since a child cannot undo an ancestor's opacity. Those are
dimmed lightly, to 0.8 with the quiet text raised from `--muted` to
`--text-3` under it (about 5:1 on the panel), not to 0.55, where the notes
fell under 3:1: stale results are still the last answer and must still read,
and the amber badge, Check again and the dead buttons say they are stale
(U89). The Refine dialog's own check goes stale by the same rule, one
declaration for both; its lines had kept 0.55, about 2.5:1. The refusals
("Enter a prompt first.", "Wait for ...") stay in `#error`. A dead Use or
Apply says why in its title, as Run comparison does, rather than keeping the
offer it refuses. They stay `disabled`, not `aria-disabled` as Ask the critic
and Refine are: they are dead as a set, a dozen at a time, while the stale
badge and Check again - at full strength in the head - say why to every
reader, and what makes them stale is an edit somewhere else - a prompt box,
the references, the CFG - so focus is seldom on one when it dies. A critique
that fails leaves a row in the critic's block in the
server's words ("The critic did not answer: ...") and takes focus like an
answer. `#error` gets that sentence only where the critic's block is not on
show (the panel closed while the critic thought): it had it every time at
first, and the one failure was then read out twice, from two slots a column
apart from 1800 px. Nothing generic follows the reason: the server's messages say
what to do where anything can be done (shorten the prompt, install a
library), and "Ask again", added to every row at first, contradicted a
refusal that asking again only repeats. The failure is `critiqueFailure`,
never a `critiqueResult`, which Use and Apply read as an answer, and is
cleared by the next Ask, a check of other text and a cleared panel. The route
sends `CriticError`'s and `CriticUnavailable`'s messages without the class
name, which led every one of them; the log line keeps it. A critique the
server never answered is the server's failure, not the critic's: it reads "The
critic did not answer: the server did not answer." (`critiqueOffline`), and
the status poll that answers again takes it back (`takeBackCriticOffline`), as
every offline message is; it had stayed in the critic's block for good as "No
answer from the AuraDream server — is it still running?.".
`critiqueFailureText` drops any closing stop, question mark or exclamation
mark of the reason's own, so a question no longer ends in "?.".

**Ask the critic is held for what the server would refuse** (2026-10-05).
Expand and Unload were held while the server did not answer, and Unload while
the image model loaded, but the critic was left live for both: a press got the
offline sentence in its block for good, or the route's 409 about the load
(`backend/api/prompt.py` `refuse_critique_now`; Expand, by contrast, waits for the load). It is now held (`criticHold`) while the server does not answer and
while the image model loads, then for a job (this page's or another tab's)
and for Expand, aria-disabled with the reason as its title and on
`#critic-cost`; `goOffline`, the poll that answers again and a change of the
model's state each sync it. A press says why: offline, the offline words
(`OFFLINE_MESSAGE`), which the poll that answers takes back; during the load,
a note taken back when the load ends (`criticLoadNote`); during this page's
job, a job note gone with the job (`showJobNote`); during another tab's job,
said until it ends (`elsewhereNote`).
While the critic runs, the seconds since the click count beside the line
(aria-hidden, outside its live region, so it is not read out every second),
in the line's run of text, at the end of its last line (`.critic-words`,
2026-10-05): a flex item of its own, the clock took a line to itself under a
first use's long sentence at QHD. It is kept whole and joined to the word
before it by a word joiner (U+2060) in its `::before` - its text stays
"· 12 s" - so a sentence that fills its line gives its last word to the
clock's line rather than leave the clock alone there;
and a first use's line says the download can take a few minutes: with nothing
moving, slow could not be told from stuck while every generation button was
held. The line was one polite live region, and it spoke at every job's start
and end about a button nobody had pressed; it is now a live half that answers
the press (`#critic-progress`: Downloading…, Thinking…) and a quiet half for
the cost and what holds the button - no server, the load, a job
(`#critic-cost`, 2026-10-05). After a
first answer it said a 4.5 GiB download was still to come until the next poll;
any answer now marks the critic ready at once (`promptCritiqueReady`), one set
aside because the prompt changed meanwhile included. Generate's, Run grid's and
Run comparison's titles say the critic holds them while it does
(`syncSubmitButtons`, whose reasons are `submitHold()`'s, and
`syncCompareRun`), and so does the Refine dialog's Refine (`syncRefineRun`,
which checks `submitHold()` ahead of its own reasons; a press says it in the
dialog as a sentence): it had looked live while the critic or Expand ran,
and only a press said why. A finding clicked, the cut link and a critic quote scroll the box to the
words they select (`scrollToSelection`, a hidden copy of the box laid out as
it is): `setSelectionRange` scrolls nothing in a box that has focus, and after
typing a long prompt the box sits at its end while the words are near its
start. The Order section's "Not checked" says the app checks word order only
in a tag checkpoint's comma-separated tags - of the app, not of "Check" in the
third person, and of a tag checkpoint's tags, since a comma tag prompt on FLUX
is not placed and a prose one on Animagine is. The comparison's preview counts
versions, the panel's word, not variants. `smoke-analysis.json` checks the
dock at 2560x1305 and 2048x1040 at 125%, and the stacking at 1400x900;
`smoke-analysis-tags.json` the dock on Animagine, where the image does not move
with 6, 32 or 40 tags at either size, the stacked check's cap under the chips at
1400x900 and 1280x720 and its floor at 1280x600, and the check in the gallery's
column with Gallery beside, over an idle viewer and beside an image.

**Above the results the check is capped** (2026-10-05). Below 1800 px, on a
two-column page, the check stacks over the viewer, and with the critic's answer
in it it ran past a thousand pixels and put the image just made off the screen -
U5's own observation, its optional 55vh cap left out the day before. It is
capped there and scrolls inside itself, its head sticky at the scroller's top
with the panel's top padding moved into the head's, as in the dock, where the
dock's own cap replaces this one. The cap is 55vh less a tag checkpoint's chips
above it (`--chips-h`), never under `clamp(8rem, 15vh, 12rem)`: at a plain 55vh,
40 tags' chips and the answer put the image's top at 817 of 900 px at 1400x900,
83 px of it in view, and it is at 622 now. A fixed 12rem floor overrode the cap
beside smoke-analysis-tags' 40 tags (chips 227 px), starting the image just made
at 0.76 of a 1280x720 window (175 px of it showing) and 0.91 of a 1280x600 one;
at 15% of the window it starts at 0.73 (197 px) and 0.80, and at 1280x600 the
floor itself sets the cap - the check is 8rem, a head and two or three lines of
findings, which scroll under it. Windows 1280 px tall and more keep 12rem. In the
panel under 901 px the check is as long as it is.

**Escape closes it** as Close does (`escapeAnalysis`, app.js's keydown), once
nothing nearer took the key: the Examples menu, the Tags helper, a suggestion
list or a chip editor (`defaultPrevented`), the lightbox and the Refine dialog
keep theirs, and a search box with text, or a composition, keeps its native
Escape. Focus inside the check (or on `<body>`) goes to Check - to the prompt
while Check is held - as it would otherwise fall to `<body>`. Focus elsewhere
stays, since the caret in a prompt being typed in should not jump to a button.

**A selection says where it is.** A finding, the cut link or a critic quote
outlines the box it selected in for 600 ms (`flashBox`, `.box-flash`;
2026-10-05, U50's option), which confirms a click whose words may be a column
away. Reduced motion takes away the flash, not the selection or the scroll;
`smoke-analysis.json` tests both through browser.mjs's `media` step, since the
flash expectation alone failed on a host with animation effects off. In klein's
references finding each "image N" is a link to that chip (`findingText`,
`referenceLink`, the words unchanged; U62's option): a press focuses the chip's
× (`revealInPanel` brings it into view) and flashes the chip, since a pointer
press leaves no focus ring. Past the last chip the status slot says image N is
not attached now; the link stays live while the check is stale. A later press
that finds its chip takes back only that sentence of its own
(`notAttachedSaid`): clearing the slot outright wiped sentences the user still
needed, such as why the critic's answer cannot be applied.

**Show, not a focusable finding** (2026-10-05 area review). Every finding and
critic issue was a tab stop (an `li` with tabIndex 0). One with words to select
read as a list item titled "Select these words", whose Enter and Space did what
no role said they would; one with nothing to select was a stop that did nothing.
A finding or issue with a span now has a Show button after its words
(`makeSelectable`, `.analysis-show`; the Refine dialog's check's word for the
same act), described by what the item says through `aria-describedby` to
`.analysis-said` - its severity in words and its message, or the issue's problem
and quote - and titled with the box it selects in: the prompt, the negative
prompt, or, for the rewrite's own findings, the rewrite. The item is no stop; a
click elsewhere on it still selects, for the pointer. Show stays live while the
panel is stale: it selects only while the words are still where the check found
them, and says so otherwise, as the click did. A negative-prompt finding's Show
pressed while CFG greyed the box did nothing at all, since a greyed box takes no
focus or selection; it is now aria-disabled with the reason as its title while
the box is greyed (`syncNegativeShow`, from `syncNegativeApply`) - a held
button by the page's rule rather than the dead Use/Apply exception, since it
comes back with the box and not with a Check - and any selection in a greyed box
(Show, a click on the finding, an encoder's cut link) says why in
`#analysis-status` (`selectIn`), with what would wake it. Show is a word in a
sentence, an inline target: from 1800 px a tiny button is 30 px tall, and inline
it stretched its line, so there it is the line's height (Design tokens). The
smoke steps that asked an encoder finding or the order finding for no button at
all now ask for no Apply (`[data-writes]`), since the cut's words and the order
finding's have a Show. The comparison's always-run Original box carries the
`aria-description` "Always runs: the other versions are compared against it".

### Open questions from the analyser

These record policy decisions rather than implementation defects. The
omission-warning policy below was resolved as `PA#11` on 2026-10-27.
Historical `PA#10` labels were used for
both the completed 2026-10-25 warning and the completed 2026-10-26 hybrid-prompt
fix; refer to those completed changes by name and date, not as open rows.

- Found on the card 2026-10-25 (TODO `PA#10`), reported since the same
  day: the critic's rewrite lost tags the user wrote and nothing said so -
  8 of 19 SDXL rewrites lost or changed one (`docs/verified.md`, Prompt
  analyser, the defect row). `heuristic.rewrite_drops` (info) now names
  them beside the rewrite (`backend/critic/validation.py` `_dropped`): any tag the
  rewrite has in no form, a changed one included, and on prose three or
  more lost content words, as the lighthouse rewrite's "a dramatic and
  melancholic mood" was. Tested in `tests/prompt/test_critic_lettering.py` on the
  card's recorded prompt and rewrite pairs (`green hair` lost, `zzkx oc` ->
  `zzkx (series)`, `twintails` lost beside `[series], [rating]`, the
  lighthouse's mood; `zzkx (oc)`, a reorder and `zzkx oc (qqvr series)`
  silent), with stand-in prompts for an escape, underscore, case, spacing
  or weight difference, also silent; a CPU replay of the 19 saved SDXL
  critiques flags exactly the 8. Not re-run on the card. **Decision,
  2026-10-27 (`PA#11`):** Matt chose to keep the rewrite available with the
  warning. The omission finding remains informational: it does not block
  Use rewrite or remove the Rewrite comparison option. The check is a
  lexical heuristic, not proof that meaning was lost or preserved. This
  keeps the existing behavior; no implementation change is needed.
- Resolved 2026-10-17: the tag autocomplete wrote Danbooru names with A1111
  escapes - `tags.display_tag` turned `(` into `\(` - to match the authors'
  own examples (Animagine's has them). Diffusers never unescapes, so CLIP
  reads `firefly \ ( honkai : star rail \ )`, ten tokens where the name is
  eight. Matt decided 2026-10-17, and it was built the same day: the
  autocomplete writes bare parentheses (`hatsune miku (vocaloid)`), and so
  does validation's `canonical` (`display_tag` only swaps `_` for a space);
  a chip whose typed tag differs from it only by escapes gets no
  "canonical:" note. Escapes stay unflagged (`prompt_weighting`), since the
  examples and pasted A1111 prompts carry them, and the critic still keeps a
  tag's spelling as typed (`backend/critic/validation.py` `_keep_tag_escapes`). The
  reason is the 77-token window: a qualified tag costs two CLIP tokens fewer
  bare (NoobAI's example goes from 76 tokens to 70), diffusers never
  unescapes, and everything in the app already treats `\(` and `(` as the
  same tag. Not measured on the card is whether the image changes, and the
  Animagine and NoobAI cards themselves put escapes in their Diffusers code,
  so neither form is known to be closer to what the models were trained on.
  The guides' examples stay verbatim, and prompts already typed are
  untouched.
- Resolved 2026-09-28: schnell's guide said its T5 stops at 256 tokens,
  "about 180 words" - BFL's reference
  (`load_t5(..., max_length=256 if name == "flux-schnell" else 512)` in
  <https://github.com/black-forest-labs/flux/blob/main/src/flux/cli.py>) -
  while this app passes no `max_sequence_length`, so `FluxPipeline` encodes
  512 on schnell too and the encoder report says 511. The guide was reworded
  rather than the pipeline changed: "schnell's T5 encoder reads up to 512
  tokens in this app", and BFL's 256 is named as the reference in an
  `unsourced` sentence the critic is not given; the word rule stays out.
- Resolved 2026-10-17: Qwen-Image's guide says to sample "with True CFG 4
  and a negative prompt - a single space if there is nothing to remove", but
  `generation.js`'s `collect()` sent `els.negative.value.trim() || null`, so
  a single space went as no negative prompt and no True CFG pass ran. Matt
  decided 2026-10-17 to keep a lone space, and it was built the same day:
  every `collect()` (the panel's, `refineRequest`, `inpaintRequest`,
  `outpaintRequest`) sends the negative through one helper,
  `negativeSent(box)` in `sizes.js`, which sends a negative that is not
  empty but only whitespace as `" "` - only where `trueCfgSupported`
  (Qwen-Image and the FLUX.1 family) and only while the box is live (True
  CFG above 1). A truly empty box is still null, a text negative is trimmed
  as before, and everywhere else blank means none: where CFG is the knob the
  uncond pass runs against an empty prompt anyway, so a space would only put
  an invisible difference into the row. The guide's sentence now holds. The
  live caption under True CFG reads "(~2× slower; one space counts)"
  (`TRUE_CFG_LIVE_NOTE`, the app's words, in the panel and the three
  dialogs), Qwen-Image's True CFG tip says "a word, or a single space, will
  do", and the facts list and the sheet's negative axis name a
  whitespace-only negative "a single space" (`negativeShown`) rather than a
  blank that reads as none. No backend or schema change - `applied()` keeps
  `" "`, which is truthy - and old rows and resume keys are unchanged.
- Resolved 2026-09-27: Krea [dev]'s "It answers best to photo language: a
  mood, a lens, a light, a film stock, a colour grade" and "Krea calls it
  opinionated - give it room rather than over-specifying" had no literal
  source in Krea's README, Krea's release post or BFL's, and the critic, held
  to BFL's pages, told users the opposite on the same page. They are out of
  the prose; what BFL's building page says about camera settings replaced
  them.
- Resolved 2026-10-17: Anima's guide prose left out the card's tag order -
  `[quality/meta/year/safety tags] [1girl/1boy/1other etc] [character]
  [series] [artist] [general tags]` - and its recommended prefix
  `masterpiece, best quality, score_7, safe, `, so Anima had no documented
  order in the app: the critic saw both as excerpts and the page showed the
  order as the authors', unchecked. Matt decided 2026-10-17, and it was
  built the same day. Both guides' prose now quotes the card
  (<https://huggingface.co/circlestone-labs/Anima>, read that day)
  verbatim: the order line, "Within each tag section, the tags can be in
  arbitrary order.", "You can mix tags and natural language in arbitrary
  order." and "When using a tag that is different between Danbooru and
  Gelbooru, prefer the Gelbooru version."; Turbo's adds 'Recommended
  positive prefix: "masterpiece, best quality, score_7, safe, "'. The
  app's own sentences beside them (the step names, the vocabulary, the
  Start with button) are `unsourced` for the critic. The order cites the
  order line (`guides._anima_order`), with the steps
  Quality/meta/year/safety, Person count, Character, Series, Artist and
  General; the Tags menu (`_anima_helper`) is the card's named tags -
  Person count, the human quality tags, the score tags on Turbo, Period
  with the year form, the five Meta tags it lists, Safety (exclusive) -
  over Danbooru's index with no cutoff (the card names none) and the `@`
  artist prefix, so autocomplete writes it. Danbooru's meta category goes
  in General, not the first section: the card's full tag example writes
  `twitter username`, a meta tag, among its general tags, and the meta
  tags the card names place by the menu's group. An `@` name takes the
  Artist step by its spelling (`_OrderSpec.prefix`), never looked up.
  Sentences stand anywhere on Anima only (`free_sentences` in the guide's
  order, read by `prompt_order._anywhere`): they take every slot, are
  never "not placed", and keep their place in Use reordered while the
  tags around them move, as a grid placeholder does; Kohaku's prose keeps
  its "general tags or prose" slot, which a test holds. The card's full
  tag example passes Check clean on both variants
  (`test_anima_cards_full_tag_example_passes_check_clean`). The old
  assumption that no ordered guide reads artists guarded one thing: once
  any categories come back, `_place` takes a clause the lookup answered
  nothing for as prose, asked and not known. Where a guide reads artists
  and its order places by category (`prompt_order.places_by_category`), a
  prose prompt's every `category_items` item is now asked, clauses
  included, not only its tag-shaped ones; where an order stands without
  the artist rule, prose is never looked up, so the categories an order
  places with are always None or a lookup of every item a category could
  place (`test_prose_is_looked_up_only_where_the_rules_read_artists`
  holds it across the catalogue). On Anima Turbo only, the Tags menu's
  "Start with masterpiece, best quality, score_7, safe" writes the prefix
  tags the prompt has not got ahead of it - offered, never a finding -
  skipping `safe` where an exclusive group already holds another tag
  (`sensitive`, `nsfw` or `explicit`; `prefixMissing`), through
  `writePromptTags` and so `writeBox`, which Ctrl+Z undoes; it is held,
  its reason the title and said on a press, where it would add nothing.
  Aesthetic gets no prefix and no score tags in its menu, since its
  section advises against `score_*`, but its order still places them
  (`order.tags`), so the card's example is in order there too.
- NewBie's guide prose names a block's fields "name, gender, appearance, ...",
  but the authors' XML example and captioning instruction spell the first one
  `<n>`. The XML rule accepts both. Tried on the card 2026-10-20 (fp8, CFG 4,
  28 steps, a one-character XML prompt with no hair colour, seeds 2024-2026,
  negative "low quality, worst quality, blurry"): `<n>hatsune_miku</n>` and
  `<name>hatsune_miku</name>` both drew Hatsune Miku (long twintails, hair
  ornaments) on all three seeds, and the authors' unnamed `$character_1$`
  did not, so the model reads `<name>` as it reads `<n>`. Three seeds and
  one name, by eye.
- NewBie broke under its own defaults (found 2026-10-20 on the card, fixed
  2026-10-21). At CFG above 1 with an empty negative, the app's default, the
  picture was the right composition under saturated high-frequency noise and
  glitch patterns. The 2026-09-26 commit (019f3dc) rendered the same hash
  as main, so it was never a regression; the 2026-09-26 check most likely
  ran with a negative. The cause was Jina reading `""` for the
  unconditional, which training never showed the model; see "The
  unconditional is the trained caption dropout" under NewBie Exp0.1.
  Evidence: `%TEMP%/local-diffusion-pa8/` and
  `%TEMP%/local-diffusion-gen13*/`.

