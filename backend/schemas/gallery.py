"""What the gallery stores and serves: the record (the reproduction set as
served), run summaries, a page of records, Delete unstarred's preview, and
the recycle bin's bodies and answers.
"""
from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, Field, computed_field, field_validator, model_validator

from ..config import settings
from ..execution import ExecutionSpec, canonical_execution
from ..instruction_edit import StoredInstructionEdit
from ..detailer import StoredDetailer
from ..refine import Upscaler
from ..png_settings import crop_anchor
from ..metadata import validate_detailer_record, validate_edit_record, validate_tiled_refine_record
from .generate import CropAnchor
from .mask_crop import MaskCropSpec
from .outpaint import OutpaintSpec
from ..spatial_conditioning import SpatialConditioning
from ..tiled_refine_contract import StoredTiledRefine

class ImageRecord(BaseModel):
    id: int
    filename: str
    url: str
    # A ~384 px WEBP beside the PNG, for the cards and the sheet. Null for rows
    # written before it existed; the client then shows the PNG.
    thumb_url: str | None = None
    # Original display name for a user-imported source. Null on generated images.
    imported_name: str | None = None
    prompt: str
    negative_prompt: str | None
    # The prompt-variable assignment that made this cell - `{"size": "big",
    # "ground": "grass"}` - when it came from a prompt grid. The resolved prompt
    # is what ran; this is what varied, so the contact sheet can lay a 2x2
    # night out as a 2x2 rather than a 4-wide strip of finished sentences. Null
    # for a plain prompt and for rows from before it was recorded.
    variables: dict[str, str] | None = None
    width: int
    height: int
    steps: int
    guidance_scale: float
    # The scale the negative prompt was applied at - FLUX.1's separate real
    # CFG, or `guidance_scale` itself on a pipeline whose CFG is real - and
    # None when it was not applied. Read through `effective_true_cfg`, so a
    # row from before the column carries what actually ran.
    true_cfg: float | None = None
    # Persisted since the first release but never served, which left the UI
    # unable to restore it - and on Turbo a different mu is a different image.
    mu: float | None = None
    # The gallery ids this image was conditioned on, in the order they were
    # concatenated. Null for a plain text-to-image row and for anything written
    # before references existed.
    reference: list[int] | None = None
    # The adapter that was applied and the weight it ran at - part of the
    # reproduction set as much as the seed, and null together when none was.
    lora: str | None = None
    lora_scale: float | None = None
    # The gallery image this one is a refine pass of, and the strength it was
    # re-denoised at - null together for a text-to-image row. `steps` is then
    # the schedule's length, of which the pass ran about `steps * strength`.
    refine: int | None = None
    strength: float | None = None
    # Which edge/corner an ordinary Refine retained. NULL is the legacy
    # centered crop; masks and outpaints never carry a noncenter anchor.
    crop_anchor: CropAnchor | None = None
    # The optional GAN that prepared the source for an ordinary Refine pass.
    upscaler: Upscaler | None = None
    # True when `refine` names an image no longer in the gallery: the pass is
    # kept, and so is the id, but it cannot be made again. Read, not stored -
    # the gallery's pages and `GET /api/images/{id}` look the source up.
    refine_missing: bool = False
    # True when that source is in the recycle bin rather than deleted:
    # `refine_missing` is True with it, since a binned source cannot be used
    # either, but a Restore brings it back. Read, not stored, like
    # `refine_missing`.
    refine_binned: bool = False
    # An inpaint's mask, by the 64-digit hash `storage.mask_path` resolves:
    # set only beside `refine`, which stays the source the mask was painted
    # on, so every piece of source machinery reads an inpaint as a pass.
    mask: str | None = None
    # An outpaint's spec - its fill, the padding on each side, the band -
    # set only beside `refine` and `mask` (the mask the server built from
    # it): `refine` is the unpadded source and `width` x `height` the canvas.
    outpaint: OutpaintSpec | None = None
    # Only the masked area's spec (`MaskCropSpec.key()` in the column):
    # set only beside `refine` and `mask`, an outpaint's built mask too.
    mask_crop: MaskCropSpec | None = None
    # The region it ran (`mask_crop.region`): the box on the source,
    # `(x1, y1, x2, y2)`, and the working size. Results beside the peak,
    # for display and pricing, never part of a key; only beside `mask_crop`,
    # None where it is not known (a mask lost before it could be read).
    mask_crop_box: tuple[int, int, int, int] | None = None
    mask_crop_working: tuple[int, int] | None = None
    # Recorded arithmetic, not permission to execute it on this build.
    execution: ExecutionSpec | None = None
    # Frozen source proof survives missing or unproven imported source ids.
    edit: StoredInstructionEdit | None = None
    detailer: StoredDetailer | None = None
    tiled_refine: StoredTiledRefine | None = None
    spatial_conditioning: SpatialConditioning | None = None
    edit_missing: bool = False
    edit_binned: bool = False
    # Derived source availability, never part of the stored Tiled Refine proof.
    tiled_refine_missing: bool = False
    tiled_refine_binned: bool = False
    # How many images the pipeline call that made this one held (the panel's
    # Batch). No part of the reproduction set - each image has its own
    # generator - but what More seeds runs the batch's next images at. Null
    # for rows from before it was recorded.
    batch: int | None = None
    seed: int
    model_id: str
    # The first 16 hex digits of the sha256 of the decoded pixels. What the
    # table never recorded before: anything about what came *out*. "Did the
    # mu axis change anything" is then exact rather than a squint at 96 px
    # cells, and a search for `hash:` finds every image identical to one.
    # Null for rows written before it was recorded.
    content_hash: str | None = None
    # fp8, int8, none, nunchaku: part of the reproduction set - the same seed
    # through a different quantizer is a different picture - and so part of the
    # resume key. Null for rows written before it was recorded.
    quantization: str | None = None
    # The run that made it: a grid, a sweep, or one CLI invocation. Null for
    # anything written before runs were grouped.
    job_id: str | None = None
    # The *definition* that made it - `grid.run_id`, the same across every job
    # that worked on the grid, so a night resumed twice is still one run. Null
    # for anything written before runs had one.
    run_id: str | None = None
    duration_ms: int
    # The most GPU memory PyTorch's allocator held during the call that made
    # it, in bytes, allocated and reserved - a batch's images share their
    # call's. A result, never part of the reproduction set; None where
    # nothing was measured (a CPU, rows from before it).
    vram_peak_allocated: int | None = None
    vram_peak_reserved: int | None = None
    created_at: str
    favorite: bool = False
    # When the image was moved to the recycle bin, as an ISO UTC string like
    # `created_at`; None while it is live. Only the bin's own listing and
    # `GET /api/images/{id}?binned=true` serve a record with one.
    binned_at: str | None = None

    @computed_field
    @property
    def seed_decimal(self) -> str:
        """The complete seed for browser comparisons beyond JS integer precision."""
        return str(self.seed)

    @field_validator("execution", mode="before")
    @classmethod
    def _canonical_execution(cls, value: object) -> ExecutionSpec | None:
        return canonical_execution(value)

    @model_validator(mode="after")
    def _crop_needs_an_ordinary_source(self) -> ImageRecord:
        crop_anchor(self.crop_anchor, source=self.refine, mask=self.mask, outpaint=self.outpaint)
        if self.mask_crop is not None and (self.refine is None or self.mask is None):
            raise ValueError("only the masked area is recorded beside its source and mask")
        if (self.mask_crop_box is None) != (self.mask_crop_working is None) or (
            self.mask_crop_box is not None and self.mask_crop is None
        ):
            raise ValueError("a masked area's box and working size are recorded together, beside its spec")
        if self.mask_crop_box is not None:
            x1, y1, x2, y2 = self.mask_crop_box
            if not (0 <= x1 < x2 <= self.width and 0 <= y1 < y2 <= self.height):
                raise ValueError(f"a masked area's box {self.mask_crop_box} is not inside its picture")
        if self.edit is not None and (
            self.refine is not None or self.mask is not None or self.outpaint is not None
            or self.mask_crop is not None
            or self.reference or self.lora is not None or self.upscaler is not None
            or self.crop_anchor is not None or self.execution is not None
        ):
            raise ValueError("an instruction edit cannot also carry another generation workflow")
        validate_edit_record(self.edit, self.model_dump())
        validate_detailer_record(self.detailer, self.model_dump())
        if self.tiled_refine is not None:
            validate_tiled_refine_record(self.tiled_refine, self.model_dump())
        return self


class RunSummary(BaseModel):
    """One run of the gallery - a grid, a sweep, a CLI invocation - as a line.

    What the morning after needs: how many images a night produced, over how
    many jobs (a resumed grid is two), between when and when, and enough of
    its definition to recognise it. `seed` is the *oldest* image's, which is
    the base seed the grid was started from - the one a resume needs.
    """

    run_id: str
    images: int
    # Distinct pixel contents among them, so a run whose axis changed nothing
    # says so in one number. Null when any image of the run predates the hash.
    distinct: int | None = None
    favorites: int
    prompts: int
    jobs: int
    prompt: str
    seed: int
    model_id: str
    quantization: str | None = None
    width: int
    height: int
    # Every concrete canvas in the run; width/height stay a representative
    # legacy field while mixed-size consumers read this list.
    sizes: list[tuple[int, int]] = Field(default_factory=list)
    size_count: int = 1
    started_at: str
    finished_at: str
    # What varied across it, so the Runs picker can name a run by its axes -
    # "steps×CFG 3×2", "strength 0.05-0.15 of #37", "comparison · 3
    # versions" - where every line read "6 img · A weathered…": each setting's
    # count of distinct values, for those with more than one (steps, cfg,
    # mu, true_cfg, lora_scale, strength, reference, seed, variant).
    axes: dict[str, int] = {}
    # The gallery image every image of the run refines, where they share one,
    # and the strengths it ran at, lowest and highest.
    refine: int | None = None
    strengths: list[float] | None = None
    # A picture of it for a phone's run rows: the id of its oldest image
    # outside the recycle bin (whose prompt and seed the line already
    # gives). None for a run with no image left, recovered from its jobs.
    cover: int | None = None


class GalleryPage(BaseModel):
    items: list[ImageRecord]
    # Everything the filters match, not the page: the badge's number.
    total: int
    limit: int
    offset: int
    # Whether a row older than this page exists under the same filters. Exact -
    # the server fetched one row past the page to know - where `offset < total`
    # is not, once rows have landed at the top since the first page.
    has_more: bool = False
    # Rows the same filters match on other checkpoints, left out because the
    # page is scoped to the running one: the number on the All models tick,
    # and what tells "this run made nothing" from "this run was made on the
    # other model". 0 when `all_models` is on.
    other_models: int = 0
    # The gallery's highest id over every row, read under the same reservation
    # as this page (`storage.list_images_at_head`), so no image lands between
    # the two: the page's starting point for `ModelStatus.newest_image_id`,
    # which a separate status read could put past an image this page missed.
    newest_image_id: int | None = None


class UnstarredPreview(BaseModel):
    """What the gallery's Delete unstarred would remove under a filter, and keep.

    The confirmation's numbers, taken server-side like Re-render's selection:
    the browser holds one page. `unstarred` is the count the dialog asks to
    have typed back. It excludes stars and `sources_kept`, the images a starred
    one was made from (a pass's source, a render's references). `pin` is the
    digest of the IDs covered by the confirmation.
    """
    records: int
    favorites: int
    unstarred: int
    pin: str
    sources_kept: int = 0
    # The first few of those, by id, for the dialog to name.
    sources: list[int] = Field(default_factory=list)
    # How many runs the delete reaches into, and its first and last creation
    # times: the sample prompts are alphabetical and say nothing of either.
    runs: int = 0
    first: str | None = None
    last: str | None = None
    # How many of `unstarred` have an id above the request's `newer_than` -
    # the newest image the asking page held - or None where it was not asked:
    # the dialog's "made since this page last loaded", by the delete's own
    # predicate, which keeps a starred image's sources the page cannot see.
    newer: int | None = None
    # A few of the prompts, and the jobs and checkpoints a substring term
    # matched: the dialog names what is about to go, as `clear --where` does.
    prompts: list[str]
    jobs: list[str]
    models: list[str]
    # Whether a job is queued or running on the server - this page's or
    # another's - which can land an image in scope before the count is typed
    # back, and the pinned delete would then refuse.
    job_active: bool = False


class IdsBody(BaseModel):
    """Gallery ids to move to the recycle bin or back out of it."""

    ids: list[int] = Field(min_length=1, max_length=settings.max_grid_images)


class FavoritesBody(IdsBody):
    """Gallery ids to star (`value` true) or unstar together: the gallery's
    picked cards, Star picked and Unstar picked."""

    value: bool = True


class FavoritesResult(BaseModel):
    """What `POST /api/images/favorite` did with each id: starred or
    unstarred now, so already, in the recycle bin (which keeps the flag it
    was binned with, as a single star's 404 says), or not in the gallery."""

    changed: list[int]
    already: list[int]
    binned: list[int]
    missing: list[int]


class BinResult(BaseModel):
    """What `POST /api/images/bin` did with each id: moved now, in the bin
    already (a second tab, a double press), or not in the gallery at all."""

    binned: list[int]
    already: list[int]
    missing: list[int]


class RestoreResult(BaseModel):
    """What `POST /api/images/restore` did with each id: back in the gallery
    now, never in the bin (live already), or not in the gallery at all."""

    restored: list[int]
    not_binned: list[int]
    missing: list[int]


class PurgeBody(BaseModel):
    """Exactly the binned picks confirmed, repeated as their identity pin."""

    ids: list[Annotated[int, Field(strict=True, ge=1, le=2**63 - 1)]] = Field(
        min_length=1, max_length=settings.max_grid_images
    )
    expected_ids: list[Annotated[int, Field(strict=True, ge=1, le=2**63 - 1)]] = Field(
        min_length=1, max_length=settings.max_grid_images
    )


class PurgeResult(BaseModel):
    """The picked rows permanently deleted; a changed set refuses as a whole."""

    deleted: list[int]
    files: int


class BinSummary(BaseModel):
    """The recycle bin's footer count and what Empty recycle bin's
    confirmation says before it deletes from disk.

    `bytes` is the PNGs and thumbnails of the binned images; `sources_in_use`
    the binned ids a live image names as its refine source or a reference,
    which cannot be made again once the bin is emptied. `job_active` is
    whether a job is queued or running, whose cell using one would fail.
    `pin` names the binned ids (`gallery_delete.bin_pin`): Empty recycle
    bin sends it back, so a bin whose count is the same but whose images
    are not is refused.

    Asked with `older_than_days`, `records`, `bytes`, `sources_in_use` and
    `pin` are those of the images binned before `before` (the cutoff the
    server fixed, which Empty sends back), and `bin_records` the whole bin.
    """

    records: int
    bytes: int
    sources_in_use: list[int] = Field(default_factory=list)
    pin: str = ""
    bin_records: int = 0
    older_than_days: int | None = None
    before: str | None = None
    job_active: bool = False


class LineageNode(BaseModel):
    """One image in a derivation graph returned by `GET /api/images/{id}/lineage`."""

    id: int
    url: str
    thumb_url: str | None = None
    prompt: str
    model_id: str
    width: int
    height: int
    seed_decimal: str
    steps: int
    guidance_scale: float
    strength: float | None = None
    favorite: bool = False
    binned: bool = False
    binned_at: str | None = None
    created_at: str
    run_id: str | None = None
    is_focus: bool = False


class LineageEdge(BaseModel):
    """A directed derivation edge from source image id to target image id."""

    source: int
    target: int
    kind: str


class LineageSibling(BaseModel):
    """A same-run batch-mate shown beside the lineage tree."""

    id: int
    url: str
    thumb_url: str | None = None
    prompt: str
    model_id: str
    width: int
    height: int
    seed_decimal: str
    strength: float | None = None
    favorite: bool = False
    binned: bool = False
    binned_at: str | None = None
    created_at: str


class LineageResponse(BaseModel):
    """The full connected lineage tree around one image, capped for safety."""

    focus_id: int
    nodes: list[LineageNode]
    edges: list[LineageEdge]
    missing_parents: list[int] = Field(default_factory=list)
    truncated: bool = False
    siblings: list[LineageSibling] = Field(default_factory=list)
    siblings_total: int = 0
