"""Shared non-route helpers used by multiple routers in ``backend/api/``."""
from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING

from fastapi import HTTPException, Request
from pydantic import SecretStr

from .. import storage
from ..critic import CriticError, CriticUnavailable, pinned_build_refusal
from ..error_text import short_error
from ..refusal_codes import IMAGE_BINNED, IMAGE_UNKNOWN
from ..refusals import Refused

if TYPE_CHECKING:
    from ..app_context import AppServices
    from ..config import Settings
    from ..schemas.gallery import ImageRecord

log = logging.getLogger("auradream")


def parse_content_length(value: str | None) -> int | None:
    """Parse an ASCII non-negative ``Content-Length`` header value, else None."""
    if not value or not value.isascii() or not value.isdigit():
        return None
    return int(value)


async def read_capped_body(request: Request, cap: int, detail: str) -> bytes:
    """Read a request body, refusing with 413 once it exceeds ``cap`` bytes."""
    refusal = HTTPException(status_code=413, detail=detail)
    length = parse_content_length(request.headers.get("content-length"))
    if length is not None and length > cap:
        raise refusal
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > cap:
            raise refusal
        body.extend(chunk)
    return bytes(body)


def bundle_password(value: SecretStr | str | None) -> str | None:
    """Validate and unwrap a bundle password without storing or echoing it."""
    text = value.get_secret_value() if isinstance(value, SecretStr) else value or ""
    if len(text) > 1024:
        raise HTTPException(422, "The bundle password is too long.")
    try:
        # JSON can carry a lone surrogate, which has no UTF-8 form. Refused
        # here, with a fixed message, before any check or worker sees it.
        text.encode("utf-8")
    except UnicodeEncodeError:
        raise HTTPException(422, "The bundle password contains characters that cannot be used.") from None
    return text or None


async def record_or_404(
    image_id: int,
    *,
    binned: bool = False,
    missing_prefix: str = "unknown image",
) -> ImageRecord:
    """Fetch one gallery record, refusing missing or (unless asked) binned ids."""
    record = await asyncio.to_thread(storage.get_image, image_id, True)
    if record is None:
        raise Refused(404, missing_prefix, IMAGE_UNKNOWN, [image_id])
    if record.binned_at is not None and not binned:
        raise Refused(
            404,
            f"{missing_prefix} (#{image_id} is in the recycle bin)",
            IMAGE_BINNED,
            [image_id],
        )
    return record


def prompt_failure(exc: Exception, doing: str) -> HTTPException:
    """Log and map a prompt-analysis/critic failure to its HTTP status and wording."""
    log.error("%s failed: %s", doing, short_error(exc))
    log.debug("%s traceback", doing, exc_info=exc)
    detail = short_error(exc)
    if isinstance(exc, CriticUnavailable):
        status = 503
    elif isinstance(exc, CriticError):
        status = 502
    else:
        status = 500
    if isinstance(exc, CriticError):
        detail = detail.removeprefix(f"{type(exc).__name__}: ")
    return HTTPException(status_code=status, detail=detail)


def critic_unsupported(settings: Settings) -> str:
    """Explain why the local prompt critic cannot run on this machine/config."""
    if not settings.critic:
        return "the prompt critic is switched off (AURADREAM_CRITIC)"
    return pinned_build_refusal() or (
        "llama.cpp publishes no pinned llama-server build for this platform; set "
        "AURADREAM_CRITIC_SERVER to a llama-server of your own"
    )


def refuse_critique_now(services: AppServices) -> None:
    """Refuse with 409 while the GPU is queued, running or loading weights."""
    if services.jobs().busy():
        raise HTTPException(
            status_code=409, detail="an image job is queued or running; wait for it to finish"
        )
    if services.loading():
        raise HTTPException(
            status_code=409, detail="the image model is loading; wait for the load"
        )
