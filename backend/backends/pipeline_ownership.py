"""Unpublished and detached pipeline ownership helpers for
`backend/backends/diffusers_backend.py`.
"""
from __future__ import annotations

import logging
import weakref
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from types import TracebackType
from typing import TYPE_CHECKING, Any

from ..execution import EXECUTION_OMITTED, ExecutionSpec, canonical_execution, resolve_execution
from . import attention_selection, fbc_cache

if TYPE_CHECKING:
    from .diffusers_loading import _DiffusersLoadingMixin
    from .regional_compile import RegionalRegistration

log = logging.getLogger(__name__)


@dataclass
class _PipelineCandidate:
    """Own unpublished or detached pipeline references until transfer/close.

    The eager loader uses this transaction too. Private preparation can attach
    its regional, attention or cache owner; public execution stays unavailable.
    """

    release: Callable[[], None]
    pipe: Any = None
    params: set[str] = field(default_factory=set)
    registration: RegionalRegistration | None = None
    execution: ExecutionSpec | None = None
    related: tuple[Any, ...] = ()
    attention: attention_selection.AttentionSelection | None = None
    cache: fbc_cache.FirstBlockCacheOwner | None = None
    disposal: _CacheDisposal | None = None
    _invalid: bool = field(default=False, init=False)

    def __enter__(self) -> _PipelineCandidate:
        return self

    def __exit__(
        self, kind: type[BaseException] | None, error: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        try:
            self.close()
        except BaseException as cleanup:
            if error is None:
                raise
            error.add_note(f"Discarding the pipeline candidate also failed: {type(cleanup).__name__}: {cleanup}")

    def disown(self) -> None:
        self.pipe, self.params, self.registration, self.execution, self.related = None, set(), None, None, ()
        self.attention = None
        self.cache, self.disposal = None, None

    def invalidate(self) -> None:
        # Registration can fail while backend/weights locks are held. Prevent
        # publication now; the outer owner drops references/releases afterward.
        self._invalid = True

    def close(self) -> None:
        release = (self.pipe is not None or self.registration is not None or self.attention is not None
                   or self.cache is not None or bool(self.related))
        registration, attention, cache = self.registration, self.attention, self.cache
        self.disown()
        failure: BaseException | None = None
        if cache is not None:
            try:
                cache.close()
            except BaseException as exc:
                failure = exc
                try:
                    cache.discard()
                except BaseException as cleanup:
                    exc.add_note(f"Discarding the cache owner also failed: {type(cleanup).__name__}: {cleanup}")
        if attention is not None:
            try:
                attention.restore()
            except BaseException as exc:
                if failure is None:
                    failure = exc
                else:
                    failure.add_note(f"Restoring the attention owner also failed: {type(exc).__name__}: {exc}")
                try:
                    attention.discard()
                except BaseException as cleanup:
                    exc.add_note(f"Discarding the attention owner also failed: {type(cleanup).__name__}: {cleanup}")
        if registration is not None:
            try:
                registration.close()
            except BaseException as exc:
                if failure is None:
                    failure = exc
                else:
                    failure.add_note(f"Closing the regional owner also failed: {type(exc).__name__}: {exc}")
        if release:
            try:
                self.release()
            except BaseException as exc:
                if failure is None:
                    failure = exc
                else:
                    failure.add_note(f"Releasing the detached pipeline also failed: {type(exc).__name__}: {exc}")
        if failure is not None:
            raise failure


class _CacheDisposal:
    """One cache owner's weak callback and deferred detached candidate."""

    def __init__(self, backend: _DiffusersLoadingMixin):
        self.backend = weakref.ref(backend)
        self.owner: weakref.ReferenceType[fbc_cache.FirstBlockCacheOwner] | None = None
        self.pending: _PipelineCandidate | None = None
        self.draining = False
        self.done = False

    def bind(self, owner: fbc_cache.FirstBlockCacheOwner) -> None:
        if self.owner is not None:
            raise RuntimeError("this cache disposal is already bound")
        self.owner = weakref.ref(owner)

    def require(self, backend: _DiffusersLoadingMixin, owner: fbc_cache.FirstBlockCacheOwner) -> None:
        if (self.backend() is not backend or self.owner is None or self.owner() is not owner
                or self.pending is not None or self.draining or self.done):
            raise RuntimeError("the cache disposal does not own this loaded cache")

    def detach(self) -> None:
        backend = self.backend()
        owner = self.owner() if self.owner is not None else None
        if backend is None or owner is None:
            return
        with backend._lock:
            if backend._cache_owner is not owner:
                return  # An old callback cannot detach a replacement load.
            if not owner.invalidated:
                raise RuntimeError("only an invalidated cache owner can detach shared pipelines")
            if backend._pending_cache_disposal is not None:
                raise RuntimeError("another cache disposal already owns detached weights")
            self.pending = backend._detach_pipeline_locked()
            backend._pending_cache_disposal = self

    def drain(self) -> None:
        backend = self.backend()
        if backend is None:
            raise RuntimeError("the cache disposal lost its backend owner")
        with backend._lock:
            if self.draining:
                raise RuntimeError("the detached cache candidate is already being disposed")
            if self.pending is None:
                return
            if backend._pending_cache_disposal is not self:
                raise RuntimeError("the detached cache candidate has another disposal owner")
            self.draining = True
            candidate, self.pending = self.pending, None
        try:
            candidate.close()
        finally:
            with backend._lock:
                if backend._pending_cache_disposal is self:
                    backend._pending_cache_disposal = None
                self.draining = False
                self.done = True


class _CallDisposal(AbstractContextManager["_CallDisposal"]):
    """Explicit call lifetime, never an execution-admission bypass."""

    def __init__(self, backend: _DiffusersLoadingMixin, *, request_execution: object = EXECUTION_OMITTED):
        self.backend = backend
        self.request_supplied = request_execution is not EXECUTION_OMITTED
        self.request_execution = canonical_execution(request_execution) if self.request_supplied else None
        self.disposal: _CacheDisposal | None = None
        self.cache: fbc_cache.FirstBlockCacheOwner | None = None
        self.used = False
        self.active = False

    def __enter__(self) -> _CallDisposal:
        if self.active:
            raise RuntimeError("this pipeline call disposal is already active")
        with self.backend._lock:
            if self.backend._pending_cache_disposal is not None:
                raise RuntimeError("finish the pending cache disposal before another call")
            if self.request_supplied:
                loaded = canonical_execution(self.backend._loaded_execution)
                if loaded is not None and loaded.step_cache is not None:
                    raise ValueError("A request cannot borrow a load-owned cache recipe, including for explicit Off.")
                self.request_execution = resolve_execution(loaded, self.request_execution)
                if self.backend._cache_owner is not None or self.backend._cache_disposal is not None:
                    raise RuntimeError("another cache owner already owns this pipeline call")
            else:
                self.disposal = self.backend._cache_disposal
        self.active = True
        return self

    def execution_for(self, backend: _DiffusersLoadingMixin) -> ExecutionSpec | None:
        if not self.active or self.backend is not backend:
            raise RuntimeError("this request does not own an active pipeline call")
        if not self.request_supplied:
            return canonical_execution(backend._loaded_execution)
        if self.used:
            raise RuntimeError("one request cache lifetime permits one pipeline call")
        # Recheck loader identity at the actual boundary, without changing it.
        return resolve_execution(backend._loaded_execution, self.request_execution)

    def prepare_cache(self, runner: Any) -> fbc_cache.FirstBlockCacheOwner:
        """Claim a fresh owner only after the request and call checks pass."""
        if not self.active or not self.request_supplied or self.used:
            raise RuntimeError("this request cache lifetime cannot be prepared again")
        backend = self.backend
        with backend._lock:
            if (backend._pipe is not runner or backend._pending_cache_disposal is not None
                    or backend._cache_owner is not None or backend._cache_disposal is not None
                    or canonical_execution(backend._loaded_execution) is not None):
                raise RuntimeError("this request no longer owns its loaded base pipeline")
        disposal = _CacheDisposal(backend)
        owner = fbc_cache.FirstBlockCacheOwner(getattr(runner, "transformer", None), discard_shared=disposal.detach)
        try:
            disposal.bind(owner)
            with backend._lock:
                if (backend._pipe is not runner or backend._pending_cache_disposal is not None
                        or backend._cache_owner is not None or backend._cache_disposal is not None
                        or canonical_execution(backend._loaded_execution) is not None):
                    raise RuntimeError("the loaded pipeline changed during request cache preparation")
                self.cache, self.disposal, self.used = owner, disposal, True
                backend._cache_owner, backend._cache_disposal = owner, disposal
        except BaseException as error:
            try:
                owner.close()
            except BaseException as cleanup:
                error.add_note(f"Closing the unpublished cache owner also failed: {type(cleanup).__name__}: {cleanup}")
                try:
                    owner.discard()
                except BaseException as discarded:
                    error.add_note(f"Discarding the unpublished cache owner also failed: {type(discarded).__name__}: {discarded}")
            raise
        return owner

    def require(self, backend: _DiffusersLoadingMixin, disposal: _CacheDisposal | None) -> None:
        if not self.active or self.backend is not backend or self.disposal is not disposal or disposal is None:
            raise RuntimeError("this pipeline call does not own the cache disposal lifetime")

    @property
    def pending(self) -> bool:
        return self.disposal is not None and self.disposal.pending is not None

    def __exit__(self, _kind: object, error: BaseException | None, _traceback: object) -> None:
        self.active = False
        failure = error
        if self.cache is not None and not self.pending:
            owner = self.cache
            try:
                # Keep the expected owner attached until assert_off/close has
                # succeeded. A failed close must still be able to detach it.
                owner.close()
            except BaseException as cleanup:
                failure = cleanup if failure is None else failure
                if failure is not cleanup:
                    failure.add_note(f"Closing the request cache owner also failed: {type(cleanup).__name__}: {cleanup}")
                try:
                    owner.discard()
                except BaseException as discarded:
                    failure.add_note(f"Discarding the request cache owner also failed: {type(discarded).__name__}: {discarded}")
                # discard marks the identity invalid before closing its refs;
                # a second close failure must not skip expected-owner detach.
                try:
                    assert self.disposal is not None
                    self.disposal.detach()
                except BaseException as detached:
                    failure.add_note(f"Detaching the request cache owner also failed: {type(detached).__name__}: {detached}")
            else:
                with self.backend._lock:
                    if self.backend._cache_owner is owner and self.backend._cache_disposal is self.disposal:
                        self.backend._cache_owner, self.backend._cache_disposal = None, None
        if self.disposal is not None:
            try:
                self.disposal.drain()
            except BaseException as cleanup:
                if failure is None:
                    failure = cleanup
                else:
                    failure.add_note(f"Disposing the failed cached pipeline also failed: {type(cleanup).__name__}: {cleanup}")
        self.cache = None
        if error is None and failure is not None:
            raise failure
