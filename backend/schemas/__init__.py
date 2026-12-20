"""Request/response models for the HTTP API, lazily re-exported.

Each is defined in the module of its role, and new code may import from
either place:

- `schemas.generate` - the generation request and `applied()`, grids, an
  instruction edit's submission, the job answer (`JobAccepted`),
  `effective_true_cfg`, `error_detail`, Load settings from PNG's request and
  answer
- `schemas.outpaint` - an outpaint's spec (`OutpaintSpec`, `Outpaint`), a
  stored mask's answer (`MaskStored`) and the outpaint presets'
- `schemas.mask_crop` - only the masked area's spec (`MaskCropSpec`) and the
  preview's region (`MaskCropArea`)
- `schemas.prompt` - Expand, Check, the critic's critique, tag lookup
- `schemas.encoder` - `EncoderReport` (also `schemas.prompt`'s) and the grid
  preview's prompt budgets (`GridPromptBudget`, `GridPromptBudgets`)
- `schemas.gallery` - records, runs, the recycle bin
- `schemas.rerun` - Re-render, Swap tags, Mass refine, More seeds
- `schemas.model` - the model status poll, the prompting guide, the switch
- `schemas.snippets` - personal prompt snippets

Re-exports resolve lazily via PEP 562 `__getattr__` so importing a cold leaf
submodule (e.g. `backend.schemas.preset_portability`) does not eagerly pull in
`backend.schemas.generate` or `backend.model_selection`.

`settings` here is a separate binding of `config.settings`, kept for
readers: patching it changes nothing at run time. A test that changes the
running checkpoint through `settings` patches `schemas.generate`, whose
`default_strength` and profile defaults read it.
"""
from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from ..config import settings  # noqa: F401
    from ..instruction_edit import InstructionEditSpec, InstructionEditSource, StoredInstructionEdit  # noqa: F401
    from .snippets import Snippet, SnippetCollection, SnippetFields, SnippetUpdate  # noqa: F401
    from .generate import (  # noqa: F401
        MAX_REFERENCES, default_strength, GenerateRequest, effective_true_cfg, error_detail,
        PromptVariant, GridRequest, GenerateSubmission, InstructionEditSubmission, ThenRefine,
        GridPreview, JobAccepted, MAX_PNG_CHUNKS, PngPanelSampling, PngSettingsRequest, PngSettings,
    )
    from .mask_crop import MaskCropArea, MaskCropSpec  # noqa: F401
    from .outpaint import MaskStored, Outpaint, OutpaintPreset, OutpaintPresets, OutpaintSpec  # noqa: F401
    from .prompt import (  # noqa: F401
        PromptExpansionRequest, PromptExpansion, PromptAnalysisRequest, PromptFinding,
        EncoderReport, PromptMeasureRequest, PromptMeasure, DocumentedOrder, AuthorOrder,
        PromptAnalysis, CritiqueIssue, PromptCritique, TagDescription, TagDescriptionResponse,
        TagSuggestion, TagSuggestionResponse, TAG_SLOT_PROMPT_MAX, TagValidationRequest,
        TagValidationItem, TagSlot, PromptPart, TagValidationResponse,
    )
    from .gallery import (  # noqa: F401
        ImageRecord, RunSummary, GalleryPage, UnstarredPreview, IdsBody, FavoritesBody,
        FavoritesResult, BinResult, RestoreResult, PurgeBody, PurgeResult, BinSummary,
    )
    from .rerun import (  # noqa: F401
        RerenderRequest, RerenderGone, RerenderAccepted, RerenderPreview, RerenderSize,
        RerenderUnmatched, RunAction, RunDetails, FinishRunRequest, FinishRunPreview,
        FinishRunAccepted, TagSwap, SwapTagsRequest, SwapStatus, SwapResult, SwapTagsPreview,
        SwapTagsAccepted, RefineBatchRequest, RefineBatchStatus, RefineBatchResult,
        RefineBatchPreview, RefineBatchAccepted, MoreSeedsRequest, MoreSeedsStatus,
        MoreSeedsResult, MoreSeedsPreview, MoreSeedsAccepted,
    )
    from .model import (  # noqa: F401
        PromptTagGroup, PromptTagHelper, PromptGuide, CriticStatus, ExpanderDownload,
        ExpanderStatus, KeepAwakeStatus, ModelDownloadStatus, ModelDeleteRequest,
        ModelSwitchRequest, ModelStatus,
    )

_EXPORTS: dict[str, str] = {
    "settings": "..config",
    "InstructionEditSpec": "..instruction_edit",
    "InstructionEditSource": "..instruction_edit",
    "StoredInstructionEdit": "..instruction_edit",
    "Snippet": ".snippets",
    "SnippetCollection": ".snippets",
    "SnippetFields": ".snippets",
    "SnippetUpdate": ".snippets",
    "MAX_REFERENCES": ".generate",
    "default_strength": ".generate",
    "GenerateRequest": ".generate",
    "effective_true_cfg": ".generate",
    "error_detail": ".generate",
    "PromptVariant": ".generate",
    "GridRequest": ".generate",
    "GenerateSubmission": ".generate",
    "InstructionEditSubmission": ".generate",
    "ThenRefine": ".generate",
    "GridPreview": ".generate",
    "JobAccepted": ".generate",
    "MAX_PNG_CHUNKS": ".generate",
    "PngPanelSampling": ".generate",
    "PngSettingsRequest": ".generate",
    "PngSettings": ".generate",
    "MaskCropArea": ".mask_crop",
    "MaskCropSpec": ".mask_crop",
    "MaskStored": ".outpaint",
    "Outpaint": ".outpaint",
    "OutpaintPreset": ".outpaint",
    "OutpaintPresets": ".outpaint",
    "OutpaintSpec": ".outpaint",
    "PromptExpansionRequest": ".prompt",
    "PromptExpansion": ".prompt",
    "PromptAnalysisRequest": ".prompt",
    "PromptFinding": ".prompt",
    "EncoderReport": ".prompt",
    "PromptMeasureRequest": ".prompt",
    "PromptMeasure": ".prompt",
    "DocumentedOrder": ".prompt",
    "AuthorOrder": ".prompt",
    "PromptAnalysis": ".prompt",
    "CritiqueIssue": ".prompt",
    "PromptCritique": ".prompt",
    "TagDescription": ".prompt",
    "TagDescriptionResponse": ".prompt",
    "TagSuggestion": ".prompt",
    "TagSuggestionResponse": ".prompt",
    "TAG_SLOT_PROMPT_MAX": ".prompt",
    "TagValidationRequest": ".prompt",
    "TagValidationItem": ".prompt",
    "TagSlot": ".prompt",
    "PromptPart": ".prompt",
    "TagValidationResponse": ".prompt",
    "ImageRecord": ".gallery",
    "RunSummary": ".gallery",
    "GalleryPage": ".gallery",
    "UnstarredPreview": ".gallery",
    "IdsBody": ".gallery",
    "FavoritesBody": ".gallery",
    "FavoritesResult": ".gallery",
    "BinResult": ".gallery",
    "RestoreResult": ".gallery",
    "PurgeBody": ".gallery",
    "PurgeResult": ".gallery",
    "BinSummary": ".gallery",
    "RerenderRequest": ".rerun",
    "RerenderGone": ".rerun",
    "RerenderAccepted": ".rerun",
    "RerenderPreview": ".rerun",
    "RerenderSize": ".rerun",
    "RerenderUnmatched": ".rerun",
    "RunAction": ".rerun",
    "RunDetails": ".rerun",
    "FinishRunRequest": ".rerun",
    "FinishRunPreview": ".rerun",
    "FinishRunAccepted": ".rerun",
    "TagSwap": ".rerun",
    "SwapTagsRequest": ".rerun",
    "SwapStatus": ".rerun",
    "SwapResult": ".rerun",
    "SwapTagsPreview": ".rerun",
    "SwapTagsAccepted": ".rerun",
    "RefineBatchRequest": ".rerun",
    "RefineBatchStatus": ".rerun",
    "RefineBatchResult": ".rerun",
    "RefineBatchPreview": ".rerun",
    "RefineBatchAccepted": ".rerun",
    "MoreSeedsRequest": ".rerun",
    "MoreSeedsStatus": ".rerun",
    "MoreSeedsResult": ".rerun",
    "MoreSeedsPreview": ".rerun",
    "MoreSeedsAccepted": ".rerun",
    "PromptTagGroup": ".model",
    "PromptTagHelper": ".model",
    "PromptGuide": ".model",
    "CriticStatus": ".model",
    "ExpanderDownload": ".model",
    "ExpanderStatus": ".model",
    "KeepAwakeStatus": ".model",
    "ModelDownloadStatus": ".model",
    "ModelDeleteRequest": ".model",
    "ModelSwitchRequest": ".model",
    "ModelStatus": ".model",
}

__all__ = [
    "settings",
    "InstructionEditSpec",
    "InstructionEditSource",
    "StoredInstructionEdit",
    "Snippet",
    "SnippetCollection",
    "SnippetFields",
    "SnippetUpdate",
    "MAX_REFERENCES",
    "default_strength",
    "GenerateRequest",
    "effective_true_cfg",
    "error_detail",
    "PromptVariant",
    "GridRequest",
    "GenerateSubmission",
    "InstructionEditSubmission",
    "ThenRefine",
    "GridPreview",
    "JobAccepted",
    "MAX_PNG_CHUNKS",
    "PngPanelSampling",
    "PngSettingsRequest",
    "PngSettings",
    "MaskCropArea",
    "MaskCropSpec",
    "MaskStored",
    "Outpaint",
    "OutpaintPreset",
    "OutpaintPresets",
    "OutpaintSpec",
    "PromptExpansionRequest",
    "PromptExpansion",
    "PromptAnalysisRequest",
    "PromptFinding",
    "EncoderReport",
    "PromptMeasureRequest",
    "PromptMeasure",
    "DocumentedOrder",
    "AuthorOrder",
    "PromptAnalysis",
    "CritiqueIssue",
    "PromptCritique",
    "TagDescription",
    "TagDescriptionResponse",
    "TagSuggestion",
    "TagSuggestionResponse",
    "TAG_SLOT_PROMPT_MAX",
    "TagValidationRequest",
    "TagValidationItem",
    "TagSlot",
    "PromptPart",
    "TagValidationResponse",
    "ImageRecord",
    "RunSummary",
    "GalleryPage",
    "UnstarredPreview",
    "IdsBody",
    "FavoritesBody",
    "FavoritesResult",
    "BinResult",
    "RestoreResult",
    "PurgeBody",
    "PurgeResult",
    "BinSummary",
    "RerenderRequest",
    "RerenderGone",
    "RerenderAccepted",
    "RerenderPreview",
    "RerenderSize",
    "RerenderUnmatched",
    "RunAction",
    "RunDetails",
    "FinishRunRequest",
    "FinishRunPreview",
    "FinishRunAccepted",
    "TagSwap",
    "SwapTagsRequest",
    "SwapStatus",
    "SwapResult",
    "SwapTagsPreview",
    "SwapTagsAccepted",
    "RefineBatchRequest",
    "RefineBatchStatus",
    "RefineBatchResult",
    "RefineBatchPreview",
    "RefineBatchAccepted",
    "MoreSeedsRequest",
    "MoreSeedsStatus",
    "MoreSeedsResult",
    "MoreSeedsPreview",
    "MoreSeedsAccepted",
    "PromptTagGroup",
    "PromptTagHelper",
    "PromptGuide",
    "CriticStatus",
    "ExpanderDownload",
    "ExpanderStatus",
    "KeepAwakeStatus",
    "ModelDownloadStatus",
    "ModelDeleteRequest",
    "ModelSwitchRequest",
    "ModelStatus",
]


def __getattr__(name: str) -> Any:
    target = _EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module = importlib.import_module(target, __name__)
    value = getattr(module, name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
