"""Uvicorn server wrapper and `run()` entrypoint for `backend/main.py`.

Server globals that tests rebind on `backend.main` (`Server`, `app`,
`settings`, `jobs`, `_port_busy`, `_auradream_at`, `_passcode_gate`, etc.) are
read from `backend.main` at call time.
"""
from __future__ import annotations

import logging
import sys
import threading
import time
from typing import Any

import uvicorn

from . import log_file, passcode, server_transport


def _main():
    from . import main

    return main


class Server(uvicorn.Server):
    """uvicorn's server, with Ctrl-C reaching the running sweep.

    uvicorn drains open connections *before* it runs the lifespan shutdown,
    and the browser's EventSource stays open until the job emits `done` -
    so `_main().jobs.shutdown()`, the thing that cancels the job, sat behind the
    very stream that was waiting for it, and Ctrl-C printed "Waiting for
    connections to close" for the rest of the night. Cancelling on the
    signal itself lands within a step, `done` goes out, the stream closes
    and the ordinary drain completes. A second Ctrl-C (uvicorn's forced
    exit) skips the lifespan entirely; this still runs on it.

    The critic's server is stopped here for the same reason: a critique
    in flight is an open request too, waiting on that server - typically
    10-20 s, and up to its 600 s request timeout when `--fit` has put
    layers on the CPU. On a thread of its own, since stopping a process
    waits for it and a signal handler should not.

    At module level rather than inside `run()` only so the tests can reach
    `handle_exit`.
    """

    def handle_exit(self, sig: int, frame: Any) -> None:
        _main().jobs.stop_all("shutdown")
        threading.Thread(target=_main()._stop_critic, daemon=True, name="critic-stop").start()
        super().handle_exit(sig, frame)


def _open_when_listening(server: uvicorn.Server, url: str) -> None:
    """Open `url` in the default browser once uvicorn has bound and started,
    from a daemon thread so a slow or missing browser never holds the server;
    nothing if the server stops first."""
    def wait_then_open() -> None:
        while not server.started:
            if server.should_exit:
                return
            time.sleep(0.1)
        try:
            _main().webbrowser.open(url)
        except Exception:  # the server runs whether a browser opens or not
            _main().log.warning("could not open a browser at %s", url, exc_info=True)

    threading.Thread(target=wait_then_open, daemon=True, name="open-browser").start()


# The exit status of a start refused for its own _main().settings (a passcode or TLS
# pair the server cannot use): sysexits' EX_CONFIG. The Linux service's unit
# lists it in RestartPreventExitStatus, since starting again cannot help.
SETTINGS_REFUSED_STATUS = 78


def run(*, open_browser: bool = False) -> None:
    """Serve until a signal. Ctrl-C exits with status 130, as the start-up
    menu's does, and without a traceback: once shutdown is complete uvicorn
    re-raises the signal it captured, which lands here as KeyboardInterrupt
    (`uvicorn.run()` swallows it, and the status with it).

    A port already held is said in plain words before uvicorn's bind error:
    when the holder is AuraDream itself (a second launch), it says so, opens
    the browser at it if `open_browser`, and exits 0; anything else exits 1
    naming the port and AURADREAM_PORT. `open_browser` (--open) otherwise
    opens the page once the server is listening; never by default.

    An AURADREAM_PASSCODE under 8 characters (or past what the sign-in
    takes), or a TLS pair that cannot be loaded (`server_transport`), exits
    SETTINGS_REFUSED_STATUS before any of that, in words that never hold the
    passcode."""
    # An invalid passcode is never handed to a request. Keep only its safe
    # explanation; the _main().log is opened below before that refusal is reported.
    problem = (passcode.setting_problem(_main().settings.passcode)
               or server_transport.setting_problem(_main().settings.ssl_certfile, _main().settings.ssl_keyfile))
    url = _main()._page_url(_main().settings.host, _main().settings.port, secure=_main().settings.ssl_certfile is not None)
    busy = False
    if problem is None:
        # A successful second launch must not open another handle on the
        # running server's _main().log: Windows would then refuse its rollover.
        # Port 0 asks the system for any free port: nothing to collide with.
        busy = bool(_main().settings.port and _main()._port_busy(_main().settings.host, _main().settings.port))
        if busy and _main()._auradream_at(url):
            print(f"AuraDream is already running at {url}", flush=True)
            if open_browser:
                _main().webbrowser.open(url)
            raise SystemExit(0)
    # Every refusal from here is kept, and every exit closes the file.
    log_to_file = log_file.install(_main().settings.db_path, _main().settings.log_level)
    try:
        if problem is not None:
            print(problem, file=sys.stderr, flush=True)
            log_to_file.startup_refusal(problem)
            raise SystemExit(SETTINGS_REFUSED_STATUS)
        if busy:
            message = (
                f"Port {_main().settings.port} is in use by another program (or reserved by the system), "
                f"so AuraDream cannot start on it. Close that program, or set AURADREAM_PORT to "
                f"a free port, such as {_main().settings.port + 1}, and start again."
            )
            print(message, file=sys.stderr, flush=True)
            log_to_file.startup_refusal(message)
            raise SystemExit(1)
        if log_to_file.handler is not None:
            _main().log.info("log file: %s", log_to_file.path)
        if _main()._passcode_gate is not None:
            _main().log.info(
                "Asking for the passcode in %s. Over plain http the passcode, its cookie "
                "and every prompt and image cross the network unencrypted: it keeps out "
                "people who can merely reach this address, not anyone who can capture "
                "the network's traffic.",
                passcode.VARIABLE,
            )
        elif _main().settings.passcode is not None:
            _main().log.info(
                "%s is set but not asked: the server listens on this machine only.",
                passcode.VARIABLE,
            )
        elif not _main()._is_loopback(_main().settings.host):
            # No passcode: anyone who reaches the API can read, delete and import
            # galleries and make this machine download with the HF token.
            _main().log.warning(
                "Serving on %s with no passcode, so anyone who can reach this address "
                "controls the server. Set %s, or expose it only on a trusted network.",
                _main().settings.host, passcode.VARIABLE,
            )
        if not _main()._is_loopback(_main().settings.host) and all(_main()._is_loopback(host) for host in _main().settings.allowed_hosts):
            _main().log.warning(
                "Only this machine's names are allowed. For a phone, add this PC's LAN IP "
                "or name to AURADREAM_ALLOWED_HOSTS and restart; see docs/setup.md.",
            )
        _main().log.info("AuraDream running at %s; keep this window open; Ctrl-C stops it.", url)
        _main().log.info("AuraDream at commit %s", _main().COMMIT or "unknown (not a Git checkout, or git was not found)")
        config = uvicorn.Config(
            _main().app,
            host=_main().settings.host,
            port=_main().settings.port,
            ssl_certfile=str(_main().settings.ssl_certfile) if _main().settings.ssl_certfile else None,
            ssl_keyfile=str(_main().settings.ssl_keyfile) if _main().settings.ssl_keyfile else None,
            log_level=log_file.uvicorn_level(_main().settings.log_level),
            access_log=_main().settings.log_level == "DEBUG",
            # A client that stops reading its stream must not hold shutdown open.
            timeout_graceful_shutdown=30,
        )
        # uvicorn.Config has just replaced its loggers' handlers; an unhandled
        # route's traceback is logged there and nowhere else.
        log_to_file.follow(logging.getLogger(log_file.UVICORN_LOGGER))
        server = _main().Server(config)
        if open_browser:
            _main()._open_when_listening(server, url)
        server.run()
    except KeyboardInterrupt:
        raise SystemExit(130) from None
    finally:
        log_to_file.close()
