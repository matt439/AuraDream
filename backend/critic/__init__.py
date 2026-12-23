"""Local prompt critic: prepare its pinned runtime, ask once and release the child process.

Runtime installation, process ownership, question construction and answer validation
live in `backend/critic/runtime.py`, `server.py`, `context.py` and `validation.py`.
The coordinator keeps one server per critique and releases it before the GPU gate opens."""

from __future__ import annotations

import http.client
import logging
import os
import secrets
import subprocess
import tempfile
import threading
import time
from contextlib import contextmanager
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

import backend.critic.context as critic_context
import backend.critic.runtime as critic_runtime
import backend.critic.server as critic_server
import backend.critic.validation as critic_validation
from ..config import settings
from ..backends.base import Cancelled
from ..schemas import CriticStatus, GenerateRequest, PromptAnalysis, PromptCritique

if TYPE_CHECKING:
    from .. import assistant_models

# Public entry points stay available from this module.
from .context import ANSWER_OVERHEAD as ANSWER_OVERHEAD, CriticContext as CriticContext, ISSUE_KINDS as ISSUE_KINDS, MAX_ISSUES as MAX_ISSUES, MAX_TEXT as MAX_TEXT, MIN_TOKENS as MIN_TOKENS, PARTS as PARTS, SAMPLING as SAMPLING, SYSTEM_BUDGET_CHARS as SYSTEM_BUDGET_CHARS, build_context as build_context, check_fits as check_fits, estimate_tokens as estimate_tokens, max_tokens as max_tokens, request_body as request_body
from .reorder import is_reorder as is_reorder
from .runtime import Archive as Archive, BUILDS as BUILDS, Build as Build, CONTEXT as CONTEXT, CriticError as CriticError, CriticUnavailable as CriticUnavailable, MODEL as MODEL, MODEL_LABEL as MODEL_LABEL, MODEL_SHA256 as MODEL_SHA256, MODEL_SIZE as MODEL_SIZE, REASONING_BUDGET as REASONING_BUDGET, RELEASE as RELEASE, download_model as download_model, glibc_version as glibc_version, install_root as install_root, install_server as install_server, installed_server as installed_server, missing_libraries as missing_libraries, pinned_build_refusal as pinned_build_refusal, platform_key as platform_key, preflight as preflight, verify_model as verify_model
from .server import HEALTH_TIMEOUT as HEALTH_TIMEOUT, REQUEST_TIMEOUT as REQUEST_TIMEOUT, STOP_TIMEOUT as STOP_TIMEOUT, server_command as server_command
from .validation import locate as locate, validate as validate

log = logging.getLogger(__name__)


def _content(response: Any) -> tuple[str, str | None]:
    try:
        choice = response["choices"][0]
        content = choice["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise critic_runtime.CriticError("llama-server returned no answer") from exc
    if not isinstance(content, str):
        raise critic_runtime.CriticError("llama-server returned no answer text")
    return content, choice.get("finish_reason")


# --- The critic --------------------------------------------------------------


@dataclass(frozen=True)
class PreparedAssistant:
    """The exact local files and settings captured for one assistant request."""

    server: Path
    model: Path
    label: str
    profile: assistant_models.AssistantModel | None = None


class PromptCritic:
    """Prepare once, critique on demand, never leave a server running."""

    def __init__(self) -> None:
        self._prepare_lock = threading.Lock()
        self._run_lock = threading.Lock()
        self._process_lock = threading.Lock()
        self._stop_lock = threading.Lock()
        self._process: subprocess.Popen | None = None
        self._prepared: tuple[Path, Path] | None = None

    def supported(self) -> bool:
        """Switched on, and a server to run: one of the user's, or a pinned
        build this system's glibc can run. A missing library is not checked
        here - one `apt install` away, it is `prepare()`'s to name."""
        if not settings.critic:
            return False
        if settings.critic_server is not None:
            return True
        key = critic_runtime.platform_key()
        return key is not None and critic_runtime._old_glibc(key) is None

    def ready(self) -> bool:
        """The server and the model are both on disk - no network, no hashing."""
        return self.supported() and self._server_ready() and self._model_ready()

    def _server_ready(self) -> bool:
        if settings.critic_server is not None:
            return settings.critic_server.is_file()
        key = critic_runtime.platform_key()
        return key is not None and critic_runtime.installed_server(key) is not None

    def _model_ready(self) -> bool:
        if settings.critic_model is not None:
            return settings.critic_model.is_file()
        return critic_runtime.model_cached() is not None

    def describe(self) -> CriticStatus:
        """The model's name and what a first use would download, for the
        line under the critic's button. File checks only - no network, no
        hashing - as `ready()` is, so `/api/status` can ask it on every poll.
        A file an override names is never a download, whether or not it is
        there: `prepare()` says so if it is not."""
        fetch: list[tuple[str, int]] = []
        key = critic_runtime.platform_key()
        if settings.critic_server is None and key is not None and critic_runtime.installed_server(key) is None:
            size = sum(archive.size for archive in critic_runtime.BUILDS[key].archives)
            fetch.append((f"llama.cpp {critic_runtime.RELEASE}", size))
        model = settings.critic_model
        if model is None and critic_runtime.model_cached() is None:
            fetch.append((critic_runtime.MODEL_LABEL, critic_runtime.MODEL_SIZE))
        return CriticStatus(
            # The footer's name for the same file (`_label`).
            label=model.stem if model is not None else critic_runtime.MODEL_LABEL,
            pinned=settings.critic_server is None and model is None,
            fetch=[name for name, _ in fetch],
            fetch_bytes=sum(size for _, size in fetch),
        )

    def prepare(self) -> None:
        """Download, verify and install what is missing. Idempotent, and no GPU:
        the route runs it before taking the generation gate."""
        if not settings.critic:
            raise critic_runtime.CriticUnavailable("the prompt critic is switched off (AURADREAM_CRITIC)")
        with self._prepare_lock:
            self._prepared = (self._server_path(), self._model_path())

    def assistant_models(self) -> list[dict[str, Any]]:
        """Catalogue and first-use costs, using local file checks only."""
        from .. import assistant_models

        default = self.describe()
        options: list[dict[str, Any]] = [{
            "id": "default", "label": default.label, "ready": self.ready(),
            "fetch": default.fetch, "fetch_bytes": default.fetch_bytes,
            "model_bytes": critic_runtime.MODEL_SIZE if settings.critic_model is None else None,
            "pinned": default.pinned, "qualification": "unmeasured",
        }]
        # Server installation is shared, while each GGUF has its own cache.
        key = critic_runtime.platform_key()
        server_bytes = 0
        if settings.critic_server is None and key is not None and not self._server_ready():
            server_bytes = sum(archive.size for archive in critic_runtime.BUILDS[key].archives)
        for profile in assistant_models.MODELS:
            cached = profile.cached() is not None
            fetch = [f"llama.cpp {critic_runtime.RELEASE}"] if server_bytes else []
            if not cached:
                fetch.append(profile.label)
            options.append({
                "id": profile.key, "label": profile.label,
                "ready": self.supported() and self._server_ready() and cached,
                "fetch": fetch, "fetch_bytes": server_bytes + (0 if cached else profile.size),
                "model_bytes": profile.size, "pinned": settings.critic_server is None,
                "qualification": "unmeasured",
            })
        return options

    def prepare_assistant(self, key: str = "default") -> PreparedAssistant:
        """Prepare one selection without replacing the critic's baseline files."""
        from .. import assistant_models

        if key == "default":
            self.prepare()
            assert self._prepared is not None
            server, model = self._prepared
            return PreparedAssistant(server, model, self._label(model))
        profile = assistant_models.get_model(key)
        if not settings.critic:
            raise critic_runtime.CriticUnavailable("the prompt critic is switched off (AURADREAM_CRITIC)")
        with self._prepare_lock:
            # Resolve the server before downloading weights, preserving its preflight.
            server = self._server_path()
            model = profile.download()
        return PreparedAssistant(server, model, profile.label, profile)

    def _server_path(self) -> Path:
        if settings.critic_server is not None:
            if not settings.critic_server.is_file():
                raise critic_runtime.CriticUnavailable(
                    f"AURADREAM_CRITIC_SERVER={settings.critic_server} is not a file"
                )
            return settings.critic_server
        key = critic_runtime.platform_key()
        if key is None:
            raise critic_runtime.CriticUnavailable(
                "llama.cpp publishes no pinned build for this platform here; "
                "set AURADREAM_CRITIC_SERVER to a llama-server of your own"
            )
        # Ahead of both downloads: `prepare()` fetches the model after this.
        critic_runtime.preflight(key)
        return critic_runtime.install_server(key)

    def _model_path(self) -> Path:
        if settings.critic_model is not None:
            if not settings.critic_model.is_file():
                raise critic_runtime.CriticUnavailable(
                    f"AURADREAM_CRITIC_MODEL={settings.critic_model} is not a file"
                )
            return settings.critic_model
        return critic_runtime.download_model()

    def _label(self, model: Path) -> str:
        return model.stem if settings.critic_model is not None else critic_runtime.MODEL_LABEL

    def critique(
        self,
        model_id: str,
        request: GenerateRequest,
        applied: GenerateRequest,
        analysis: PromptAnalysis,
    ) -> PromptCritique:
        """Ask the critic about `request.prompt` on `model_id`. Blocking, and on
        the GPU: run it through `jobs.run_when_idle`, after `prepare()`.

        The rewrite's layer-1 lint is the route's, once the gate is open,
        since layer 1 can fetch a tokenizer; `rewrite_findings` here holds
        only `validate`'s own checks on it."""
        prepared = self._prepared
        if prepared is None or not all(path.is_file() for path in prepared):
            raise critic_runtime.CriticUnavailable("the prompt critic is not prepared; prepare() fetches it first")
        server, model = prepared
        context = critic_context.build_context(model_id, request, applied, analysis)
        critic_context.check_fits(context, estimated=True)
        with self._run_lock:
            started = time.perf_counter()
            response = self._run(server, model, context, request.prompt)
            seconds = time.perf_counter() - started
        timings = response.get("timings") if isinstance(response, Mapping) else None
        if isinstance(timings, Mapping):
            log.info(
                "critique in %.1f s: %s prompt tokens, %s generated at %.0f tok/s",
                seconds, timings.get("prompt_n"), timings.get("predicted_n"),
                timings.get("predicted_per_second") or 0.0,
            )
        content, finish = _content(response)
        try:
            return critic_validation.validate(
                content, context, request.prompt, model=self._label(model), seconds=seconds
            )
        except critic_runtime.CriticError as exc:
            if finish == "length":
                raise critic_runtime.CriticError(
                    "the critic ran out of tokens before it finished its answer; its answer "
                    f"repeats the prompt {context.copies} times, so a shorter prompt leaves "
                    "it more room"
                ) from exc
            raise

    def resolve_prepared_assistant(self, prepared: PreparedAssistant | None = None) -> PreparedAssistant:
        """Return the caller's prepared assistant or the critic's own verified baseline."""
        if prepared is None and self._prepared is not None:
            server, model = self._prepared
            prepared = PreparedAssistant(server, model, self._label(model))
        if prepared is None or not prepared.server.is_file() or not prepared.model.is_file():
            raise critic_runtime.CriticUnavailable("the local prompt model is not prepared; prepare() fetches it first")
        return prepared

    def run_assistant_completion(
        self,
        body: dict[str, Any],
        counted_body: Callable[[str, str, dict[str, Any]], dict[str, Any]],
        should_cancel: Callable[[], bool],
        prepared: PreparedAssistant | None = None,
    ) -> tuple[str, str, float]:
        """Run one assistant completion on the transient keyed server.

        Returns `(content, model_label, elapsed_seconds)`. The caller owns the
        image gate and validates the returned text.
        """
        resolved = self.resolve_prepared_assistant(prepared)
        with self._run_lock:
            if should_cancel():
                raise Cancelled("prompt assistant stopped")
            started = time.perf_counter()
            response = self._run_completion(
                resolved.server, resolved.model, body, counted_body,
                should_cancel, resolved.profile,
            )
            seconds = time.perf_counter() - started
        if should_cancel():
            raise Cancelled("prompt assistant stopped")
        content, finish = _content(response)
        if finish == "length":
            raise critic_runtime.CriticError(
                "the prompt assistant ran out of room before finishing; start a new conversation "
                "or shorten the prompt and ask again"
            )
        return content, resolved.label, seconds

    def _run(self, server: Path, model: Path, context: critic_context.CriticContext, prompt: str) -> Any:
        def counted_body(base: str, key: str, body: dict[str, Any]) -> dict[str, Any]:
            counted = critic_context._counted(base, key, body, context, prompt)
            if counted is None:
                log.warning("llama-server did not count the question's tokens; sized by the estimate")
            else:
                critic_context.check_fits(counted)
                body["max_tokens"] = critic_context.max_tokens(counted)
            return body

        return self._run_completion(server, model, critic_context.request_body(context), counted_body)

    @contextmanager
    def _transient_server(
        self, server: Path, model: Path, port: int, api_key: str,
        profile: assistant_models.AssistantModel | None,
        should_cancel: Callable[[], bool] | None,
    ) -> Iterator[tuple[Any, Path]]:
        """Own one transient keyed llama-server, its log file and stop watcher."""
        handle, name = tempfile.mkstemp(prefix="llama-server-", suffix=".log")
        log_path = Path(name)
        try:
            try:
                log_file = os.fdopen(handle, "wb")
            except BaseException:
                os.close(handle)
                raise
            with log_file:
                try:
                    command = (critic_server.server_command(server, model, port) if profile is None
                               else critic_server.server_command(server, model, port, profile))
                    process = critic_server._spawn(command, log_file, api_key)
                except OSError as exc:
                    where = (
                        f"AURADREAM_CRITIC_SERVER={server}"
                        if settings.critic_server is not None else str(server)
                    )
                    raise critic_runtime.CriticError(
                        f"llama-server could not be started from {where}: {exc}"
                    ) from exc
                with self._process_lock:
                    self._process = process
                finished = threading.Event()
                stop_errors: list[Exception] = []
                stopped_cleanly = False

                def watch_stop() -> None:
                    nonlocal stopped_cleanly
                    while not finished.is_set():
                        if should_cancel is not None and should_cancel():
                            try:
                                with self._stop_lock:
                                    critic_server._stop(process)
                                    stopped_cleanly = True
                            except Exception as exc:  # observed below before the gate opens
                                stop_errors.append(exc)
                            return
                        time.sleep(0.05)

                watcher = None
                if should_cancel is not None:
                    watcher = threading.Thread(target=watch_stop, name="prompt-assistant-stop", daemon=True)
                    watcher.start()
                try:
                    yield process, log_path
                finally:
                    # Always, and before the gate opens: an image job admitted
                    # next must not find 5.5 GiB of the card still taken.
                    try:
                        finished.set()
                        if watcher is not None:
                            watcher.join()
                        with self._stop_lock:
                            if not stopped_cleanly:
                                critic_server._stop(process)
                                stopped_cleanly = True
                        if stop_errors:
                            log.debug("critic stop watcher error resolved by cleanup retry: %s", stop_errors[0])
                    finally:
                        with self._process_lock:
                            if self._process is process:
                                self._process = None
        finally:
            critic_server._remove_log(log_path)

    def _run_completion(
        self, server: Path, model: Path, body: dict[str, Any],
        counted_body: Callable[[str, str, dict[str, Any]], dict[str, Any]],
        should_cancel: Callable[[], bool] | None = None,
        profile: assistant_models.AssistantModel | None = None,
    ) -> Any:
        def check_cancelled() -> None:
            if should_cancel is not None and should_cancel():
                raise Cancelled("prompt assistant stopped")

        check_cancelled()
        if should_cancel is not None:
            critic_runtime.report_progress("starting")
        api_key = secrets.token_urlsafe(32)
        port = critic_server._free_port()
        base = f"http://127.0.0.1:{port}"
        with self._transient_server(server, model, port, api_key, profile, should_cancel) as (process, log_path):
            try:
                critic_server._wait_until_healthy(process, base, log_path)
                check_cancelled()
                try:
                    status, _ = critic_server._request("GET", base + "/v1/models", None, None, 5.0)
                    if status != 401:
                        raise critic_runtime.CriticError(
                            f"llama-server answered {status} without its API key; a "
                            "server any web page could reach is not one to send prompts to"
                        )
                    # Last before the key goes out: the gap after
                    # `_free_port` is on the command line for any local
                    # user to race, and a stranger can answer 401 too.
                    owned = critic_server._listener_is_ours(port, process.pids())
                    if owned is False:
                        raise critic_runtime.CriticError(
                            f"what listens on port {port} is not the llama-server this app "
                            "started; neither the prompt nor its key was sent"
                        )
                    if owned is None:
                        log.debug("port %d's listener unchecked here; its key guards it", port)
                    body = counted_body(base, api_key, body)
                    check_cancelled()
                    if should_cancel is not None:
                        critic_runtime.report_progress("writing")
                    status, payload = critic_server._request(
                        "POST", base + "/v1/chat/completions", api_key, body, critic_server.REQUEST_TIMEOUT
                    )
                except (OSError, http.client.HTTPException) as exc:
                    check_cancelled()
                    raise critic_runtime.CriticError(
                        f"llama-server did not answer: {exc}; {critic_server._tail(log_path)}"
                    ) from exc
                check_cancelled()
                if status != 200:
                    raise critic_runtime.CriticError(
                        f"llama-server answered {status}: {critic_server._error_message(payload)}"
                    )
                return payload
            except Exception:
                # A stopped server often reports its exit while loading,
                # before reaching the completion request's socket handler.
                check_cancelled()
                raise

    def unload(self) -> None:
        """Stop a server still running: on Unload, or with the app shutting
        down under it. A kill not waited out raises `CriticError` - the card
        may still be taken - which `main._stop_critic` logs."""
        with self._process_lock:
            process = self._process
        if process is not None:
            with self._stop_lock:
                critic_server._stop(process)


prompt_critic = PromptCritic()
