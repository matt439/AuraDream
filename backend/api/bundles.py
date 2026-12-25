"""Browser gallery bundles' routes. Their exclusive admission and durable
background work are `backend/bundles/manager.py`'s, their request bodies
`backend/schemas/bundles.py`'s; both are re-exported here."""
from __future__ import annotations

import asyncio
import base64
import binascii
import logging
import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.requests import ClientDisconnect

from ..bundles import crypto as bundle_crypto
from .. import bundles, refusal_codes, storage, submission
from ..app_context import AppServices
from ..bundles.common import sentence
from ..bundles.leases import LeasedFileResponse
# Re-exported: main, the tests and the automatic backup's tests reach the
# service objects and models as `api_bundles.<name>`.
from ..bundles.manager import (
    BUSY as BUSY,
    PREFIX as PREFIX,
    BundleManager as BundleManager,
    GalleryAdmission as GalleryAdmission,
    is_ticket_control_path as is_ticket_control_path,
)
from ..refusals import Refused, refusal
from ..schemas.bundles import ExportRequest as ExportRequest, ImportRequest as ImportRequest, PasswordCheck as PasswordCheck
from .helpers import bundle_password as _password, parse_content_length

log = logging.getLogger(__name__)
PASSWORD_HEADER = "X-Bundle-Password"
_UPLOAD_BUFFER = 8 * 1024 * 1024
_UPLOAD_FREE_HEADROOM = 64 * 1024 * 1024
UPLOAD_STOPPED = "The upload stopped before the whole file arrived; nothing was imported."


def _check_upload_space(directory: Path, extra_bytes: int = 0) -> None:
    free = shutil.disk_usage(directory).free
    if free < _UPLOAD_FREE_HEADROOM + extra_bytes:
        raise bundles.BundleError("not enough free space to receive the uploaded bundle")


class _ByteWriter(Protocol):
    def write(self, data: bytearray, /) -> int: ...


async def _receive_upload(request: Request, stream: _ByteWriter, manager: BundleManager, directory: Path) -> None:
    """Stream an uploaded bundle body to `stream` using shielded chunk writes."""
    total = parse_content_length(request.headers.get("content-length")) or 0
    received = 0
    pending = bytearray()
    writing = None
    try:
        async for chunk in request.stream():
            pending += chunk
            received += len(chunk)
            if len(pending) >= _UPLOAD_BUFFER:
                if writing is not None:
                    # Shielded: a cancelled request must not orphan the thread writing.
                    await asyncio.shield(writing)
                _check_upload_space(directory, len(pending))
                # Each batch is a new bytearray, never changed while its write runs.
                writing = asyncio.ensure_future(asyncio.to_thread(stream.write, pending))
                pending = bytearray()
                manager.report("receiving", received, total)
        if writing is not None:
            await asyncio.shield(writing)
            writing = None
        if pending:
            _check_upload_space(directory, len(pending))
            writing = asyncio.ensure_future(asyncio.to_thread(stream.write, pending))
            await asyncio.shield(writing)
            writing = None
    finally:
        # A write still running holds the file: let it finish before close/unlink,
        # even across repeated cancellations.
        if writing is not None:
            while not writing.done():
                try:
                    await asyncio.shield(writing)
                except asyncio.CancelledError:
                    continue
            if not writing.cancelled():
                writing.exception()


def _header_password(request: Request) -> str | None:
    # A raw upload body is the file, so its password travels base64-encoded
    # (UTF-8) in a header rather than in the URL.
    value = request.headers.get(PASSWORD_HEADER)
    if not value:
        return None
    try:
        return _password(base64.b64decode(value, validate=True).decode("utf-8"))
    except (binascii.Error, UnicodeDecodeError) as exc:
        raise HTTPException(400, "The bundle password header is not valid.") from exc


async def _selection(services: AppServices, request: ExportRequest) -> tuple[list[int], list[int]]:
    """The ids a picked or starred bundle holds, and the picked ids it leaves out.

    Through `submission.resolve_selection`, as every action on several
    images: the picked ids whatever the filter (one binned or deleted since
    it was picked is left out and reported), or Starred over every
    checkpoint with no search, the recycle bin never part of it.
    """
    try:
        records, gone, _ = await submission.resolve_selection(
            services, ids=request.ids if request.scope == "picked" else None, search=None,
            favorites=request.scope == "starred", all_models=True,
        )
    except HTTPException as exc:
        if exc.status_code == 404:
            raise HTTPException(404, "No image is starred; star some, or bundle the whole gallery.") from None
        if exc.status_code == 422:
            raise HTTPException(422, f"More images are starred than the {services.settings().max_grid_images} a bundle "
                                     "of a selection takes; bundle the whole gallery instead.") from None
        raise
    if not records:
        raise HTTPException(404, "None of the picked images is in the gallery any more; nothing was archived.")
    return [record.id for record in records], gone


def create_router(get_manager: Callable[[], BundleManager], services: AppServices) -> APIRouter:
    router = APIRouter()

    @router.get(PREFIX)
    async def saved_bundles():
        items = await asyncio.to_thread(bundles.list_bundles)
        return {"bundles": items, "directory": str(storage.bundle_directory())}

    @router.get(PREFIX + "/preview")
    async def preview():
        return await asyncio.to_thread(bundles.preview)

    @router.get(PREFIX + "/status")
    async def status():
        return get_manager().status()

    @router.post(PREFIX + "/password")
    async def check_password(request: PasswordCheck):
        # Lets the page refuse a wrong password before uploading a large file.
        try:
            header = base64.b64decode(request.header, validate=True)
        except binascii.Error as exc:
            raise HTTPException(400, "The bundle header is not valid.") from exc
        password = _password(request.password)
        try:
            await asyncio.to_thread(bundle_crypto.check_password, header, password or "")
        except bundle_crypto.DeriveBusy as exc:
            raise HTTPException(429, str(exc)) from exc
        except bundle_crypto.CryptoError as exc:
            raise HTTPException(400, sentence(str(exc))) from exc
        return {"ok": True}

    @router.post(PREFIX + "/export", status_code=202)
    async def export(request: ExportRequest):
        password = _password(request.password)
        if request.scope != "all" and not request.keep_gallery:
            raise HTTPException(422, "Only a bundle of the whole gallery can clear it; back up a selection instead.")
        if (request.scope == "picked") != (request.ids is not None):
            raise HTTPException(422, "Send the picked ids with a bundle of picked images, and only then.")
        if not request.keep_gallery and request.expected is None:
            raise HTTPException(422, "Type the gallery record count to confirm the clear.")
        manager = get_manager()
        if manager.running:
            # Refused before the selection is read, which would wait on the
            # gallery the worker holds.
            raise HTTPException(409, BUSY)
        ids, gone = await _selection(services, request) if request.scope != "all" else (None, [])
        # A backup is its own operation to the page: it deletes nothing, and
        # its running and finished words are not a clear's.
        manager.reserve("backup" if request.keep_gallery else "export")

        def run() -> dict[str, Any]:
            result = bundles.export_bundle(request.expected, password, manager.report,
                                           keep_gallery=request.keep_gallery, ids=ids)
            return {**result, "scope": request.scope, "left_out": sorted({*gone, *result.get("left_out", [])})}
        return manager.start(run)

    @router.post(PREFIX + "/import", status_code=202)
    async def import_saved(request: ImportRequest):
        path = bundles.bundle_path(request.name)
        if not path.is_file():
            raise HTTPException(404, "Bundle file not found.")
        password = _password(request.password)
        manager = get_manager()
        manager.reserve("import")
        return manager.start(lambda: bundles.import_bundle(path, password, manager.report))

    @router.post(PREFIX + "/upload", status_code=202)
    async def upload(request: Request):
        password = _header_password(request)
        declared = parse_content_length(request.headers.get("content-length")) or 0
        directory = await asyncio.to_thread(storage.bundle_staging_dir)
        try:
            await asyncio.to_thread(_check_upload_space, directory, declared)
        except bundles.BundleError as exc:
            raise HTTPException(507, sentence(str(exc))) from exc
        manager = get_manager()
        manager.reserve("import")
        path = None
        try:
            # Raw streamed uploads avoid buffering a multi-gigabyte gallery in
            # RAM. The archive reader validates its contents before any merge.
            # Staged on the images' volume, where the import unpacks too;
            # writes are batched, and one runs while the next batch arrives,
            # so the socket does not wait on the disk.
            with tempfile.NamedTemporaryFile(prefix=".bundle-upload-", suffix=".part", dir=directory,
                                             delete=False) as stream:
                path = Path(stream.name)
                await _receive_upload(request, stream, manager, directory)
            # A Cancel just after the last byte ends the body normally; one
            # the server has already seen still stops the import. A later
            # one is too late: the page then reports what the status says.
            if await request.is_disconnected():
                raise ClientDisconnect()
            # This worker owns the newly received private partial through its
            # cleanup. It is not a published archive, even if staging happens
            # to share a destination with installed shared mode.
            return manager.start(lambda: bundles._import_uploaded_bundle(path, password, manager.report), cleanup=path)
        except BaseException as exc:
            # The browser's Cancel, a reload or a closed tab ends the body
            # early (ClientDisconnect); shutdown cancels the request.
            stopped = isinstance(exc, (ClientDisconnect, asyncio.CancelledError))
            manager.fail(UPLOAD_STOPPED if stopped else exc)
            if path is not None:
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    log.warning("could not remove incomplete uploaded bundle %s", path, exc_info=True)
            if isinstance(exc, ClientDisconnect):
                # Nobody is listening; an answer instead of a traceback in the log.
                return JSONResponse({"detail": UPLOAD_STOPPED}, status_code=400)
            raise

    @router.get(PREFIX + "/files/{name}")
    async def download(name: str):
        path = bundles.bundle_path(name)
        if not path.is_file():
            raise HTTPException(404, "Bundle file not found.")
        media = "application/zip" if path.suffix.lower() == ".zip" else "application/octet-stream"
        return LeasedFileResponse(path, media_type=media, filename=path.name)

    @router.delete(PREFIX + "/files/{name}")
    async def delete_saved(name: str):
        # One saved file, confirmed in the page (GAL#26). Outside the
        # gallery's admission count (`GalleryAdmission`'s control paths), so
        # a running operation reaches this and is refused in its own code.
        if get_manager().running:
            raise Refused(409, "Wait for the gallery bundle operation to finish; nothing was deleted.",
                          refusal_codes.BUNDLE_IN_USE)
        try:
            return await asyncio.to_thread(bundles.delete_saved_bundle, name)
        except (bundles.ManagedBundle, bundles.CannotDelete) as exc:
            raise HTTPException(409, sentence(str(exc))) from None
        except refusal_codes.CodedLookupError as exc:
            raise refusal(404, str(exc), exc) from None
        except refusal_codes.CodedError as exc:
            raise refusal(409, str(exc), exc) from None

    return router
