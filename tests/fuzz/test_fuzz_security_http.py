"""Deterministic fuzz tests for passcode, response headers, page_html, and origin/host checks."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import math
import mimetypes
import os
import random
import string
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.responses import PlainTextResponse, Response
from fastapi.testclient import TestClient
from starlette.datastructures import Headers
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend import main, page_html, passcode, response_headers, server_probe, server_transport
from backend.response_headers import FRAME_POLICY, ResponseHeadersMiddleware
from tests.helpers.api_helpers import ORIGIN

PASSCODE = "seven-gulls-over-the-pier"
WRONG = "six-gulls-under-the-pier"
PORT = 7860
SEED = 20261225
NOW = 1_800_000_000.0
WEB = Path(__file__).resolve().parents[2] / "web"


class _Clock:
    def __init__(self, at: float) -> None:
        self.at = at

    def __call__(self) -> float:
        return self.at


def _make_gate(clock: _Clock | None = None, now: _Clock | None = None, *, port: int = PORT) -> tuple[passcode.Gate, _Clock, _Clock]:
    mono = clock if clock is not None else _Clock(1000.0)
    wall = now if now is not None else _Clock(NOW)
    return passcode.Gate(PASSCODE, port=port, clock=mono, now=wall), mono, wall


@pytest.fixture(scope="module")
def shared_key() -> bytes:
    """Derive one scrypt key per module to keep the suite fast."""
    return hashlib.scrypt(PASSCODE.encode("utf-8"), salt=passcode.SESSION_SALT, **passcode._SCRYPT)


@pytest.fixture(scope="module")
def shared_gate() -> tuple[passcode.Gate, _Clock, _Clock]:
    """Build one real Gate per module (avoids repeating scrypt N=2^14)."""
    return _make_gate()


@pytest.fixture
def gate(shared_gate: tuple[passcode.Gate, _Clock, _Clock]) -> tuple[passcode.Gate, _Clock, _Clock]:
    installed, mono, wall = shared_gate
    mono.at = 1000.0
    wall.at = NOW
    installed.limiter.reset()
    installed.sign_outs = 0
    return installed, mono, wall


def _raw_asgi_batch(
    app: Any,
    requests: list[dict[str, Any]],
) -> list[tuple[int, Headers, bytes, list[dict[str, Any]]]]:
    async def _one(req: dict[str, Any]) -> tuple[int, Headers, bytes, list[dict[str, Any]]]:
        scope_type = req.get("scope_type", "http")
        sent: list[dict[str, Any]] = []
        body_sent = False
        body = req.get("body", b"")

        async def receive() -> dict[str, Any]:
            nonlocal body_sent
            if scope_type == "websocket":
                return {"type": "websocket.connect"}
            if body_sent:
                return {"type": "http.disconnect"}
            body_sent = True
            return {"type": "http.request", "body": body, "more_body": False}

        async def send(message: dict[str, Any]) -> None:
            sent.append(message)

        path = req.get("path", "/api/status")
        scope: dict[str, Any] = {
            "type": scope_type,
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": req.get("method", "GET"),
            "scheme": req.get("scheme", "http"),
            "path": path,
            "raw_path": path.encode("latin-1", "replace"),
            "query_string": b"",
            "headers": [(k.lower(), v) for k, v in (req.get("headers") or [])],
            "client": req.get("client", ("192.0.2.10", 54321)),
            "server": ("127.0.0.1", PORT),
        }
        await app(scope, receive, send)
        if scope_type == "websocket":
            return 0, Headers(), b"", sent
        start = next(m for m in sent if m["type"] == "http.response.start")
        payload = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
        return start["status"], Headers(raw=start.get("headers", [])), payload, sent

    async def _run_all() -> list[tuple[int, Headers, bytes, list[dict[str, Any]]]]:
        return [await _one(req) for req in requests]

    return asyncio.run(_run_all())


def _raw_asgi_call(
    app: Any,
    *,
    method: str = "GET",
    path: str = "/api/status",
    headers: list[tuple[bytes, bytes]] | None = None,
    body: bytes = b"",
    scheme: str = "http",
    client: tuple[str, int] = ("192.0.2.10", 54321),
    scope_type: str = "http",
) -> tuple[int, Headers, bytes, list[dict[str, Any]]]:
    return _raw_asgi_batch(app, [{
        "method": method,
        "path": path,
        "headers": headers,
        "body": body,
        "scheme": scheme,
        "client": client,
        "scope_type": scope_type,
    }])[0]


def _passcode_app(installed_gate: passcode.Gate | None) -> passcode.PasscodeMiddleware:
    async def inner(scope: Any, receive: Any, send: Any) -> None:
        path = scope.get("path", "")
        if path == "/api/ok":
            resp = Response(b'{"ok":true}', media_type="application/json")
        elif path.startswith("/outputs/"):
            resp = Response(b"png", media_type="image/png")
        elif path.startswith("/api/masks/"):
            resp = Response(b"mask", media_type="image/png", headers={"Cache-Control": "max-age=60"})
        elif path == "/":
            resp = Response(b"<title>AuraDream</title>", media_type="text/html; charset=utf-8")
        else:
            resp = Response(b"ok", media_type="text/plain")
        await resp(scope, receive, send)

    return passcode.PasscodeMiddleware(inner, lambda: installed_gate, WEB / "passcode.html")


# ------------------------------------------------------ tokens and cookies


def test_fuzz_token_expiry_mutations(shared_key: bytes) -> None:
    rng = random.Random(SEED + 1)
    expires = int(NOW) + passcode.SESSION_SECONDS
    valid_token = passcode.mint_token(shared_key, expires)
    assert passcode.token_expiry(shared_key, valid_token, NOW) == expires
    assert passcode.token_expiry(shared_key, valid_token, float(expires)) is None
    assert passcode.token_expiry(shared_key, valid_token, float(expires) - 0.001) == expires

    # Forged key, version, and expiry formatting variants.
    wrong_key = hashlib.sha256(b"wrong-key").digest()
    assert passcode.token_expiry(wrong_key, valid_token, NOW) is None
    for bad in [
        "",
        None,
        valid_token.replace("v1.", "v2.", 1),
        valid_token.replace("v1.", "V1.", 1),
        valid_token.upper(),
        f" {valid_token}",
        f"{valid_token} ",
        f"{valid_token}\n",
        f"v1.0{expires}.{valid_token.split('.')[2]}",
        f"v1.+{expires}.{valid_token.split('.')[2]}",
        f"v1.-{expires}.{valid_token.split('.')[2]}",
        f"v1.{'9' * 13}.{valid_token.split('.')[2]}",
        "v1.\u0661\u0662\u0663." + "a" * 64,
        valid_token + ".extra",
        ".".join(valid_token.split(".")[:2]),
        valid_token + ("a" * 129),
    ]:
        assert passcode.token_expiry(shared_key, bad, NOW) is None, f"accepted {bad!r}"

    # Truncations and single-char/slice tampering of a valid token.
    for cut in range(1, len(valid_token)):
        assert passcode.token_expiry(shared_key, valid_token[:cut], NOW) is None
        assert passcode.token_expiry(shared_key, valid_token[cut:], NOW) is None

    alphabet = string.ascii_letters + string.digits + "._-+/= \t\r\n\x00\u00e9\u2028"
    for _ in range(300):
        chars = list(valid_token)
        op = rng.choice(("flip", "insert", "delete", "swap", "case"))
        idx = rng.randrange(len(chars))
        if op == "flip":
            replacement = rng.choice(alphabet)
            if replacement == chars[idx]:
                continue
            chars[idx] = replacement
        elif op == "insert":
            chars.insert(idx, rng.choice(alphabet))
        elif op == "delete":
            del chars[idx]
        elif op == "swap" and len(chars) > 1:
            j = rng.randrange(len(chars))
            if chars[idx] == chars[j]:
                continue
            chars[idx], chars[j] = chars[j], chars[idx]
        else:
            if not chars[idx].isalpha():
                continue
            chars[idx] = chars[idx].swapcase()
        mutated = "".join(chars)
        if mutated == valid_token:
            continue
        assert passcode.token_expiry(shared_key, mutated, NOW) is None, f"accepted {mutated!r}"

    # Random garbage strings.
    for _ in range(200):
        length = rng.randint(0, 160)
        garbage = "".join(rng.choice(alphabet) for _ in range(length))
        assert passcode.token_expiry(shared_key, garbage, NOW) is None


def test_token_expiry_handles_surrogate_characters(shared_key: bytes) -> None:
    expires = int(NOW) + passcode.SESSION_SECONDS
    assert passcode.token_expiry(shared_key, f"v1.{expires}.\ud800", NOW) is None


def test_fuzz_cookie_header_parsing_and_no_attempt_counting(gate: tuple[passcode.Gate, _Clock, _Clock]) -> None:
    installed, _, wall = gate
    app = _passcode_app(installed)
    valid = installed.mint()
    name = installed.cookie_name.encode("ascii")
    rng = random.Random(SEED + 2)

    # Wrong port cookie name, truncated/tampered/forged cookies never sign in and never count as attempts.
    bad_cookies: list[list[tuple[bytes, bytes]]] = [
        [(b"cookie", f"auradream_session_{PORT + 1}={valid}".encode("ascii"))],
        [(b"cookie", name + b"=")],
        [(b"cookie", name + b"=" + valid[:-1].encode("ascii"))],
        [(b"cookie", name + b"=" + valid.upper().encode("ascii"))],
        [(b"cookie", name + b"=" + b"v1.9999999999." + b"0" * 64)],
        [(b"cookie", name + b"=" + b"\xff\xfe\x00\x01")],
        [(b"cookie", name + b"=" + b"a" * 8192)],
        [(b"cookie", b"foo=bar; ; ; =" + name + b"=" + valid.encode("ascii"))],
        [(b"cookie", b'quoted="' + valid.encode("ascii") + b'"')],
        [(b"cookie", name + b'=invalid'), (b"cookie", b"other=1")],
        [(b"cookie", b""), (b"cookie", name + b"=v1.1.aa")],
    ]
    alphabet = b"abcdefghijklmnopqrstuvwxyz0123456789.=;\"' \t\x00\x0a\x0d\xff"
    for _ in range(100):
        raw = bytes(rng.choice(alphabet) for _ in range(rng.randint(1, 120)))
        if valid.encode("ascii") in raw:
            continue
        bad_cookies.append([(b"cookie", name + b"=" + raw)])

    responses = _raw_asgi_batch(app, [{"path": "/api/ok", "headers": hdrs} for hdrs in bad_cookies])
    for status, headers, body, _ in responses:
        assert status == 401
        assert headers.get("www-authenticate") == "Bearer"
        assert PASSCODE.encode("utf-8") not in body
    assert installed.limiter.wrong_in_a_row == 0

    # Valid cookie passes; expired cookie fails without counting.
    status, _, _, _ = _raw_asgi_call(app, path="/api/ok", headers=[(b"cookie", name + b"=" + valid.encode("ascii"))])
    assert status == 200
    wall.at += passcode.SESSION_SECONDS
    status, _, _, _ = _raw_asgi_call(app, path="/api/ok", headers=[(b"cookie", name + b"=" + valid.encode("ascii"))])
    assert status == 401
    assert installed.limiter.wrong_in_a_row == 0


def test_cookie_renewal_and_sign_out_race_guard(gate: tuple[passcode.Gate, _Clock, _Clock]) -> None:
    installed, _, wall = gate
    token = installed.mint()
    assert not installed.renewable(token)

    wall.at += passcode.RENEW_AFTER_SECONDS
    assert not installed.renewable(token)
    wall.at += 1.0
    assert installed.renewable(token)

    # Active route renews; sign-out during inner app suppresses renewal Set-Cookie.
    seen_renew: list[list[str]] = []

    async def racing_app(scope: Any, receive: Any, send: Any) -> None:
        if scope["path"] == "/api/race":
            installed.sign_outs += 1
        resp = Response(b"ok", media_type="text/plain")
        await resp(scope, receive, send)

    mw = passcode.PasscodeMiddleware(racing_app, lambda: installed, WEB / "passcode.html")
    cookie_hdr = [(b"cookie", f"{installed.cookie_name}={token}".encode("ascii"))]
    status, headers, _, _ = _raw_asgi_call(mw, method="POST", path="/api/race", headers=cookie_hdr)
    assert status == 200
    assert headers.getlist("set-cookie") == []

    status, headers, _, _ = _raw_asgi_call(mw, method="POST", path="/api/ok", headers=cookie_hdr)
    assert status == 200
    renewed = headers.getlist("set-cookie")
    assert len(renewed) == 1
    assert renewed[0].startswith(f"{installed.cookie_name}=v1.")
    seen_renew.append(renewed)
    assert len(seen_renew) == 1


# ----------------------------------------- authorization header and timing


def test_fuzz_authorization_header_schemes_control_chars_and_unicode(
    gate: tuple[passcode.Gate, _Clock, _Clock],
) -> None:
    rng = random.Random(SEED + 3)
    installed, _, _ = gate
    app = _passcode_app(installed)

    # Non-Bearer schemes must NEVER count as attempts or authenticate.
    non_bearer = [
        b"",
        b"   ",
        b"Basic " + PASSCODE.encode("utf-8"),
        b"Digest username=a",
        b"Token " + PASSCODE.encode("utf-8"),
        b"NTLM abc",
        b"Negotiate abc",
        b"BearerX " + PASSCODE.encode("utf-8"),
        b"Bearer\t" + PASSCODE.encode("utf-8"),
        b"Bearer",
        b"Bearer   ",
        b"Bearer \t \r\n",
        b"Bearer\x00" + PASSCODE.encode("utf-8"),
        b" Bearer " + PASSCODE.encode("utf-8"),
    ]
    for _ in range(60):
        scheme = "".join(rng.choice(string.ascii_letters + "-_") for _ in range(rng.randint(1, 12)))
        if scheme.lower() == "bearer":
            continue
        non_bearer.append(f"{scheme} {PASSCODE}".encode("utf-8"))

    non_bearer_responses = _raw_asgi_batch(
        app, [{"path": "/api/ok", "headers": [(b"authorization", raw)]} for raw in non_bearer],
    )
    for raw, (status, headers, body, _) in zip(non_bearer, non_bearer_responses, strict=True):
        assert status == 401, f"bypassed with {raw!r}"
        assert headers.get("www-authenticate") == "Bearer"
        assert PASSCODE.encode("utf-8") not in body
    assert installed.limiter.wrong_in_a_row == 0

    # Control chars, newlines, Unicode, Latin-1 raw bytes, and overlong values never crash or leak.
    weird_values: list[bytes] = [
        bytes([b]) for b in range(0x00, 0x20) if bytes([b]).strip()
    ] + [
        b"\x7f",
        b"\x80\xff\xfe",
        f"{PASSCODE}\x00".encode("utf-8"),
        f"\x00{PASSCODE}".encode("utf-8"),
        f"{PASSCODE}\r\nX-Injected: 1".encode("utf-8"),
        "\u00a0".encode("utf-8") + PASSCODE.encode("utf-8") + b"extra",
        PASSCODE.upper().encode("utf-8"),
        b"a" * (passcode.MAX_LENGTH + 1),
        b"a" * 50_000,
        "p\u00e4ss-\u2603-\U0001f680".encode("utf-8"),
    ]
    for _ in range(100):
        length = rng.randint(1, 300)
        val = bytes(rng.randrange(0, 256) for _ in range(length))
        if val.strip() == PASSCODE.encode("utf-8"):
            continue
        weird_values.append(val)

    async def _run_weird_one(i: int, val: bytes) -> None:
        installed.limiter.reset()
        scheme = rng.choice((b"Bearer", b"bearer", b"BEARER", b"BeArEr"))
        sent: list[dict[str, Any]] = []
        body_sent = False

        async def receive() -> dict[str, Any]:
            nonlocal body_sent
            if body_sent:
                return {"type": "http.disconnect"}
            body_sent = True
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message: dict[str, Any]) -> None:
            sent.append(message)

        scope: dict[str, Any] = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": "/api/ok",
            "raw_path": b"/api/ok",
            "query_string": b"",
            "headers": [(b"authorization", scheme + b" " + val)],
            "client": ("192.0.2.10", 54321),
            "server": ("127.0.0.1", PORT),
        }
        await app(scope, receive, send)
        start = next(m for m in sent if m["type"] == "http.response.start")
        body = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
        expected_wrong = 1 if val.strip() else 0
        assert start["status"] == 401, f"case {i} bypassed with {val!r}"
        assert PASSCODE.encode("utf-8") not in body
        assert installed.limiter.wrong_in_a_row == expected_wrong
        if val.strip():
            assert not installed.matches(passcode._text(val))

    async def _run_weird() -> None:
        for i, val in enumerate(weird_values):
            await _run_weird_one(i, val)

    asyncio.run(_run_weird())

    # Duplicate Authorization headers: first header wins (never bypasses via second).
    installed.limiter.reset()
    status, _, _, _ = _raw_asgi_call(
        app,
        path="/api/ok",
        headers=[
            (b"authorization", f"Bearer {WRONG}".encode("utf-8")),
            (b"authorization", f"Bearer {PASSCODE}".encode("utf-8")),
        ],
    )
    assert status == 401
    assert installed.limiter.wrong_in_a_row == 1

    # Valid Bearer still works with case-insensitive scheme and surrounding spaces.
    installed.limiter.reset()
    status, _, _, _ = _raw_asgi_call(
        app, path="/api/ok", headers=[(b"authorization", f"bEaReR   {PASSCODE}  ".encode("utf-8"))],
    )
    assert status == 200
    assert installed.limiter.wrong_in_a_row == 0

    # server_probe.passcode_headers refuses control chars without leaking secret.
    for ctrl in ("\x00", "\n", "\r", "\x07", "\x1f", "\x7f"):
        secret = f"secret{ctrl}value"
        with pytest.raises(ValueError) as exc_info:
            server_probe.passcode_headers(secret)
        assert "secret" not in str(exc_info.value)
        assert "value" not in str(exc_info.value)


def test_timing_safe_compare_digest_is_used_for_matches_and_tokens(
    monkeypatch: pytest.MonkeyPatch, shared_key: bytes, gate: tuple[passcode.Gate, _Clock, _Clock],
) -> None:
    installed, _, _ = gate
    calls: list[tuple[bytes, bytes]] = []
    real_compare = hmac.compare_digest

    def spy(a: Any, b: Any) -> bool:
        assert isinstance(a, (bytes, bytearray)) and isinstance(b, (bytes, bytearray))
        calls.append((bytes(a), bytes(b)))
        return real_compare(a, b)

    monkeypatch.setattr(hmac, "compare_digest", spy)

    assert not installed.matches(WRONG)
    assert not installed.matches("x")
    assert not installed.matches("p\u00e9ss\u2603")
    assert installed.matches(PASSCODE)
    assert len(calls) == 4
    # SHA-256 digests are always 32 bytes regardless of input length.
    for a, b in calls:
        assert len(a) == 32 and len(b) == 32

    # Overlong values and lone surrogates fail before compare_digest without crashing.
    assert not installed.matches("a" * (passcode.MAX_LENGTH + 1))
    assert not installed.matches("bad\ud800surrogate")
    assert len(calls) == 4

    # token_expiry also delegates MAC comparison to hmac.compare_digest.
    expires = int(NOW) + 100
    tok = passcode.mint_token(shared_key, expires)
    assert passcode.token_expiry(shared_key, tok, NOW) == expires
    assert passcode.token_expiry(shared_key, tok[:-1] + ("0" if tok[-1] != "0" else "1"), NOW) is None
    assert len(calls) == 6
    assert all(len(b) == 64 for _, b in calls[4:])


def test_fuzz_sign_in_body_edge_cases(gate: tuple[passcode.Gate, _Clock, _Clock]) -> None:
    installed, _, _ = gate
    app = _passcode_app(installed)
    malformed_bodies: list[tuple[bytes, int, list[tuple[bytes, bytes]]]] = [
        (b"", 422, []),
        (b"not-json", 422, []),
        (b"[]", 422, []),
        (b'{"passcode": 123}', 422, []),
        (b'{"passcode": null}', 422, []),
        (b'{"passcode": ["a"]}', 422, []),
        (b'{"passcode": "\\ud800"}', 422, []),
        (b"\xff\xfe", 422, []),
        (b"[" * 2100 + b"]" * 2100, 413, []),
        (b'{"passcode":"' + b"a" * passcode.MAX_BODY_BYTES + b'"}', 413, []),
        (b'{"passcode":"x"}', 413, [(b"content-length", str(passcode.MAX_BODY_BYTES + 1).encode("ascii"))]),
        (b'{"passcode":"' + b"a" * passcode.MAX_BODY_BYTES + b'"}', 413, [(b"content-length", b"-1")]),
    ]
    for body, expected_status, extra_headers in malformed_bodies:
        status, _, resp_body, _ = _raw_asgi_call(
            app, method="POST", path=passcode.SIGN_IN_PATH, body=body, headers=extra_headers,
        )
        assert status == expected_status, (expected_status, status, body[:40])
        assert PASSCODE.encode("utf-8") not in resp_body
        assert installed.limiter.wrong_in_a_row == 0

    # Chunked oversized body without Content-Length is refused with 413.
    async def _chunked_oversize() -> int:
        chunks = [b"a" * 1024] * 5
        sent: list[dict[str, Any]] = []

        async def receive() -> dict[str, Any]:
            if chunks:
                data = chunks.pop(0)
                return {"type": "http.request", "body": data, "more_body": bool(chunks)}
            return {"type": "http.disconnect"}

        async def send(msg: dict[str, Any]) -> None:
            sent.append(msg)

        scope: dict[str, Any] = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": passcode.SIGN_IN_PATH,
            "raw_path": passcode.SIGN_IN_PATH.encode("ascii"),
            "query_string": b"",
            "headers": [],
            "client": ("192.0.2.10", 54321),
            "server": ("127.0.0.1", PORT),
        }
        await app(scope, receive, send)
        return next(m for m in sent if m["type"] == "http.response.start")["status"]

    assert asyncio.run(_chunked_oversize()) == 413
    assert installed.limiter.wrong_in_a_row == 0

    # Deeply nested JSON inside MAX_BODY_BYTES triggers RecursionError path safely -> 422.
    nested = b"[" * 1500 + b"]" * 1500
    assert len(nested) <= passcode.MAX_BODY_BYTES
    status, _, _, _ = _raw_asgi_call(app, method="POST", path=passcode.SIGN_IN_PATH, body=nested)
    assert status == 422
    assert installed.limiter.wrong_in_a_row == 0


# -------------------------------------------- rate limiter & spoofed headers


def test_fuzz_limiter_bursts_escalation_and_reset(gate: tuple[passcode.Gate, _Clock, _Clock]) -> None:
    rng = random.Random(SEED + 4)
    installed, clock, _ = gate
    for trial in range(5):
        clock.at = float(trial * 1000)
        installed.limiter.reset()
        expected_wrong = 0
        expected_locked_until: float | None = None

        for _ in range(250):
            if expected_locked_until is None:
                expected_left = 0.0
            else:
                expected_left = max(0.0, expected_locked_until - clock.at)
            assert installed.limiter.locked_for() == pytest.approx(expected_left, abs=1e-9)

            action = rng.choices(
                ["wrong", "right", "advance_small", "advance_expire", "advance_far"],
                weights=[40, 15, 20, 15, 10],
            )[0]
            if action == "wrong":
                attempt = installed.attempt(WRONG)
                if expected_left > 0:
                    assert not attempt.ok
                    assert attempt.retry_after == max(1, math.ceil(expected_left))
                else:
                    assert not attempt.ok and attempt.retry_after is None
                    expected_wrong += 1
                    over = expected_wrong - passcode.Limiter.FREE
                    if over >= 0:
                        expected_locked_until = clock.at + min(passcode.Limiter.CAP, 2.0 ** min(over, 6))
            elif action == "right":
                attempt = installed.attempt(PASSCODE)
                if expected_left > 0:
                    # During lock even the right passcode is refused without resetting.
                    assert not attempt.ok
                    assert attempt.retry_after == max(1, math.ceil(expected_left))
                else:
                    assert attempt.ok and attempt.retry_after is None
                    expected_wrong = 0
                    expected_locked_until = None
            elif action == "advance_small":
                clock.at += rng.choice([0.0, 1e-6, 0.01, 0.25, 0.5, 0.99])
            elif action == "advance_expire" and expected_locked_until is not None:
                clock.at = expected_locked_until
            elif action == "advance_far":
                clock.at += rng.uniform(1.0, 120.0)

            assert installed.limiter.wrong_in_a_row == expected_wrong


def test_limiter_escalation_exact_schedule_and_cap(gate: tuple[passcode.Gate, _Clock, _Clock]) -> None:
    installed, clock, _ = gate
    clock.at = 100.0
    for i in range(passcode.Limiter.FREE - 1):
        res = installed.attempt(WRONG)
        assert not res.ok and res.retry_after is None, i
        assert installed.limiter.locked_for() == 0.0

    expected_locks = [1.0, 2.0, 4.0, 8.0, 16.0, 32.0, 60.0, 60.0, 60.0]
    for expected in expected_locks:
        res = installed.attempt(WRONG)
        assert not res.ok and res.retry_after is None
        assert installed.limiter.locked_for() == expected
        # Just before expiry: even right passcode is locked out.
        clock.at += expected - 0.001
        locked = installed.attempt(PASSCODE)
        assert not locked.ok and locked.retry_after == 1
        clock.at += 0.001
        assert installed.limiter.locked_for() == 0.0

    # Extreme wrong counts never overflow 2**over.
    for _ in range(1000):
        installed.limiter.wrong()
    assert installed.limiter.locked_for() == passcode.Limiter.CAP

    # Right passcode resets cleanly once unlocked.
    clock.at += passcode.Limiter.CAP
    assert installed.attempt(PASSCODE).ok
    assert installed.limiter.wrong_in_a_row == 0
    assert installed.limiter.locked_for() == 0.0


def test_limiter_cannot_be_bypassed_by_spoofed_ip_headers(gate: tuple[passcode.Gate, _Clock, _Clock]) -> None:
    installed, clock, _ = gate
    clock.at = 50.0
    app = _passcode_app(installed)
    rng = random.Random(SEED + 5)

    spoof_header_names = [
        b"x-forwarded-for",
        b"x-real-ip",
        b"forwarded",
        b"client-ip",
        b"cf-connecting-ip",
        b"true-client-ip",
        b"x-originating-ip",
    ]
    for i in range(passcode.Limiter.FREE):
        fake_ip = f"203.0.113.{i + 1}"
        hdrs = [
            (b"authorization", f"Bearer {WRONG}".encode("utf-8")),
            (rng.choice(spoof_header_names), fake_ip.encode("ascii")),
        ]
        status, _, _, _ = _raw_asgi_call(app, path="/api/ok", headers=hdrs, client=(fake_ip, 1000 + i))
        assert status == 401

    assert installed.limiter.locked_for() == 1.0
    # Different spoofed IP headers AND different peer address still get 429 even with valid passcode.
    for i in range(10):
        fake_ip = f"198.51.100.{i + 1}"
        hdrs = [(h, fake_ip.encode("ascii")) for h in spoof_header_names]
        hdrs.append((b"authorization", f"Bearer {PASSCODE}".encode("utf-8")))
        status, headers, _, _ = _raw_asgi_call(app, path="/api/ok", headers=hdrs, client=(fake_ip, 2000 + i))
        assert status == 429
        assert headers.get("retry-after") == "1"

        # Sign-in route is also locked before reading the body.
        status, headers, _, _ = _raw_asgi_call(
            app,
            method="POST",
            path=passcode.SIGN_IN_PATH,
            headers=[(h, fake_ip.encode("ascii")) for h in spoof_header_names],
            body=f'{{"passcode":"{PASSCODE}"}}'.encode("utf-8"),
            client=(fake_ip, 3000 + i),
        )
        assert status == 429
        assert headers.get("retry-after") == "1"

    clock.at += 1.0
    status, _, _, _ = _raw_asgi_call(
        app, path="/api/ok", headers=[(b"authorization", f"Bearer {PASSCODE}".encode("utf-8"))],
    )
    assert status == 200


# ------------------------------------------- Host / Origin cross-site checks


def test_fuzz_origin_key_and_origin_allowed() -> None:
    hosts = ("127.0.0.1", "localhost", "::1")
    extra = ("https://app.example:8443", "not-an-origin", "http://bad host:1234")

    allowed_cases = [
        ("http://127.0.0.1:7860", hosts, 7860, ()),
        ("https://127.0.0.1:7860", hosts, 7860, ()),
        ("HTTP://LOCALHOST:7860", hosts, 7860, ()),
        ("http://[::1]:7860", hosts, 7860, ()),
        ("https://[::1]:7860", hosts, 7860, ()),
        ("http://127.0.0.1", hosts, 80, ()),
        ("https://127.0.0.1", hosts, 443, ()),
        ("https://app.example:8443", ("app.example",), 7860, extra),
        ("HTTPS://APP.EXAMPLE:8443", ("app.example",), 7860, extra),
    ]
    for origin, h, port, extras in allowed_cases:
        assert server_transport.origin_allowed(origin, hosts=h, port=port, extra_origins=extras), origin

    rejected_origins = [
        "",
        " ",
        "null",
        "NULL",
        "file://127.0.0.1",
        "ftp://127.0.0.1:7860",
        "javascript:alert(1)",
        "http://127.0.0.1",
        "http://127.0.0.1:80",
        "http://127.0.0.1:7861",
        "http://127.0.0.1:0",
        "http://127.0.0.1:65536",
        "http://127.0.0.1:-1",
        "http://127.0.0.1:",
        "http://[::1]:",
        "http://::1:7860",
        "http://[::1:7860",
        "http://127.0.0.1:7860/",
        "http://127.0.0.1:7860/api",
        "http://127.0.0.1:7860?",
        "http://127.0.0.1:7860#",
        "http://127.0.0.1:7860?a=1",
        "http://127.0.0.1:7860#frag",
        "http://127.0.0.1.:7860",
        "http://localhost.:7860",
        "http://127.0.0.1@evil.example:7860",
        "http://evil.example@127.0.0.1:7860",
        "http://user:pass@127.0.0.1:7860",
        "http://@127.0.0.1:7860",
        "http://127.0.0.1:@evil.example:7860",
        "http://*.localhost:7860",
        "http://localhost.evil.example:7860",
        "http://evil-localhost:7860",
        "http://127.0.0.1\\@evil.example:7860",
        "http://127.0.0.1:7860\\path",
        " http://127.0.0.1:7860",
        "http://127.0.0.1:7860 ",
        "http://127.0.0.1:7860\n",
        "http://127.0.0.1:7860\r",
        "http://127.0.0.1:7860\t",
        "http://127.0.0.1:7860\x00",
        "http://127.0.0.1\x00.evil.example:7860",
        "http://0.0.0.0:7860",
        "http://127.0.0.2:7860",
        "http://[::ffff:127.0.0.1]:7860",
        "http://[0:0:0:0:0:0:0:1]:7860",
        "http://app.example:8443",  # not in `hosts`
    ]
    for origin in rejected_origins:
        assert not server_transport.origin_allowed(origin, hosts=hosts, port=7860, extra_origins=extra), origin

    # Randomized spoofing combinations.
    rng = random.Random(SEED + 6)
    spoof_hosts = ["127.0.0.1", "LOCALHOST", "localhost.", "127.0.0.1.", "[::1]", "evil.example", "127.0.0.1.evil.example"]
    prefixes = ["", "user@", "127.0.0.1@", "user:pass@", "@"]
    suffixes = ["", "/", "/api", "?x", "#y", "\\", " ", "\t", "\r", "\n", "\x00", ":"]
    ports = ["", ":7860", ":80", ":443", ":0", ":65536", ":99999", ":07860", ":+7860", ":abc"]
    for _ in range(300):
        scheme = rng.choice(["http", "https", "HTTP", "ftp", "ws", "null"])
        prefix = rng.choice(prefixes)
        host = rng.choice(spoof_hosts)
        port = rng.choice(ports)
        suffix = rng.choice(suffixes)
        origin = f"{scheme}://{prefix}{host}{port}{suffix}"
        allowed = server_transport.origin_allowed(origin, hosts=hosts, port=7860, extra_origins=extra)
        if allowed:
            # Every allowed origin must strictly match normalized scheme, host in hosts, and port 7860.
            assert prefix == "" and suffix == ""
            assert scheme.lower() in {"http", "https"}
            assert host.lower() in {"127.0.0.1", "localhost", "[::1]"}
            assert port == ":7860"


def test_middleware_host_and_origin_enforcement_and_passcode_ordering(
    fake: Any, monkeypatch: pytest.MonkeyPatch, gate: tuple[passcode.Gate, _Clock, _Clock],
) -> None:
    installed, _, _ = gate
    monkeypatch.setattr(main, "_passcode_gate", installed)

    evil_hosts = [
        "evil.example",
        "evil.example:7860",
        "localhost.evil.example",
        "127.0.0.1.evil.example",
        "localhost.",
        "127.0.0.1.",
        "127.0.0.1@evil.example",
        "[::1]",
        "0.0.0.0",
        "*.localhost",
        "evil.example:abc",
    ]
    with TestClient(main.app, base_url=ORIGIN) as client:
        for host in evil_hosts:
            resp = client.get("/api/status", headers={"Host": host})
            assert resp.status_code == 400, (host, resp.status_code)
            assert FRAME_POLICY in resp.headers.get_list("content-security-policy")
            assert resp.headers.get("x-content-type-options") == "nosniff"

        cross_site_origins = [
            "http://evil.example",
            "https://evil.example:7860",
            "null",
            "http://127.0.0.1@evil.example:7860",
            "http://localhost.evil.example:7860",
            "http://localhost.:7860",
            "http://127.0.0.1:7860/",
            "http://127.0.0.1:9999",
            "http://127.0.0.1:7860?x",
            "http://127.0.0.1:7860#x",
            "http://127.0.0.1\\@evil.example",
        ]
        for origin in cross_site_origins:
            resp = client.post("/api/passcode", json={"passcode": WRONG}, headers={"Origin": origin})
            assert resp.status_code == 403, (origin, resp.status_code)
            assert FRAME_POLICY in resp.headers.get_list("content-security-policy")
            assert resp.headers.get("x-content-type-options") == "nosniff"
            # Cross-site write block sits OUTSIDE PasscodeMiddleware: no attempts consumed.
            assert installed.limiter.wrong_in_a_row == 0

        # Safe method with cross-site Origin passes cross-site write check and hits passcode (401).
        resp = client.get("/api/status", headers={"Origin": "http://evil.example"})
        assert resp.status_code == 401
        assert FRAME_POLICY in resp.headers.get_list("content-security-policy")
        assert resp.headers.get("x-content-type-options") == "nosniff"


def test_trusted_host_middleware_case_and_ipv6_hosts() -> None:
    mini = FastAPI()

    @mini.get("/ok")
    async def ok() -> dict[str, bool]:
        return {"ok": True}

    mini.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "::1"])
    mini.add_middleware(ResponseHeadersMiddleware)

    with TestClient(mini, base_url="http://127.0.0.1") as client:
        assert client.get("/ok", headers={"Host": "127.0.0.1:7860"}).status_code == 200
        assert client.get("/ok", headers={"Host": "localhost:7860"}).status_code == 200
        assert client.get("/ok", headers={"Host": "evil.example"}).status_code == 400
        assert client.get("/ok", headers={"Host": "localhost."}).status_code == 400


def test_asked_and_is_loopback_edge_cases() -> None:
    assert not passcode.asked("127.0.0.1", ("127.0.0.1", "localhost"))
    assert not passcode.asked("::1", ("::1", "localhost"))
    assert not passcode.asked("LOCALHOST", ("localhost",))
    for host in ("0.0.0.0", "::", "192.168.1.10", "localhost.", "my-box"):
        assert passcode.asked(host, ("127.0.0.1",)), host
        assert passcode.asked("127.0.0.1", (host,)), host
    # In Python 3.13, IPv4-mapped loopback (::ffff:127.0.0.1) is reported as loopback.
    assert not passcode.asked("::ffff:127.0.0.1", ("127.0.0.1",))


# ------------------------------------------------------- page_html @include


def test_fuzz_page_html_traversal_and_malformed_includes(tmp_path: Path) -> None:
    web = tmp_path / "web"
    partials = web / "partials"
    partials.mkdir(parents=True)
    sibling = web / "partials-secret"
    sibling.mkdir()
    (tmp_path / "outside.html").write_text("TOP_SECRET", encoding="utf-8")
    (web / "secret.html").write_text("SECRET", encoding="utf-8")
    (sibling / "leak.html").write_text("SIBLING_SECRET", encoding="utf-8")
    (partials / "dir.html").mkdir()
    (partials / "ok.html").write_bytes(b"<span>OK</span>\n")

    # Escapes that match _INCLUDE_RE must raise ValueError.
    escaping_directives = [
        "partials/../secret.html",
        "partials/../../outside.html",
        "partials/sub/../../secret.html",
        "partials/a/b/c/../../../../outside.html",
        "partials/../partials-secret/leak.html",
    ]
    for rel in escaping_directives:
        (web / "index.html").write_text(f"<!-- @include {rel} -->\n", encoding="utf-8")
        with pytest.raises(ValueError, match="escapes partials directory"):
            page_html.render_index_bytes(web)

    # Non-matching forms (backslash, encoded, absolute, null, inline) must NEVER read any secret file.
    unexpanded_lines = [
        "<!-- @include partials\\..\\secret.html -->",
        "<!-- @include partials/%2e%2e/secret.html -->",
        "<!-- @include partials/%2E%2E%2Fsecret.html -->",
        "<!-- @include partials/%252e%252e/secret.html -->",
        "<!-- @include partials/..\\..\\outside.html -->",
        "<!-- @include /etc/passwd.html -->",
        "<!-- @include C:/Windows/win.ini.html -->",
        "<!-- @include //server/share/x.html -->",
        "<!-- @include partials/secret.html\x00.txt -->",
        "<!-- @include partials/../secret.txt -->",
        "x <!-- @include partials/ok.html -->",
        "<!-- @include partials/ok.html --> y",
        "<!-- @include partials-secret/leak.html -->",
    ]
    for line in unexpanded_lines:
        (web / "index.html").write_bytes((line + "\n").encode("utf-8"))
        out = page_html.render_index_bytes(web)
        assert b"TOP_SECRET" not in out
        assert b"SIBLING_SECRET" not in out
        assert b"SECRET" not in out
        assert line.encode("utf-8") in out

    # Missing partials and directories named *.html raise FileNotFoundError.
    for rel in ("partials/missing.html", "partials/dir.html", "partials/sub/missing.html"):
        (web / "index.html").write_text(f"<!-- @include {rel} -->\n", encoding="utf-8")
        with pytest.raises(FileNotFoundError):
            page_html.render_index_bytes(web)

    # Nested and self-referential includes are NOT expanded recursively (single-pass invariant).
    (partials / "self.html").write_bytes(b"SELF\n<!-- @include partials/self.html -->\n")
    (partials / "outer.html").write_bytes(b"OUTER\n<!-- @include partials/ok.html -->\n")
    (web / "index.html").write_bytes(
        b"<!-- @include partials/self.html -->\n<!-- @include partials/outer.html -->\n"
    )
    assembled = page_html.render_index_bytes(web)
    assert assembled == (
        b"SELF\n<!-- @include partials/self.html -->\n"
        b"OUTER\n<!-- @include partials/ok.html -->\n"
    )

    # Optional symlink escape check (skip only if OS forbids creating symlinks).
    link = partials / "link.html"
    try:
        os.symlink(web / "secret.html", link)
    except OSError:
        pass
    else:
        (web / "index.html").write_text("<!-- @include partials/link.html -->\n", encoding="utf-8")
        with pytest.raises(ValueError, match="escapes partials directory"):
            page_html.render_index_bytes(web)
        link.unlink()

    # Valid path normalization that stays inside partials/ works and handles CRLF/EOF.
    (web / "index.html").write_bytes(b"<!-- @include partials/ok.html -->\r\n<!-- @include partials/./ok.html -->")
    assert page_html.render_index_bytes(web) == b"<span>OK</span>\n<span>OK</span>\n"


def test_fuzz_page_html_huge_comments_no_redos(tmp_path: Path) -> None:
    web = tmp_path / "web"
    partials = web / "partials"
    partials.mkdir(parents=True)
    (partials / "ok.html").write_text("<p>hi</p>", encoding="utf-8")

    huge_unclosed = b"<!-- @include partials/" + b"a/b/" * 25_000 + b"end\n"
    huge_comment = b"<!-- " + b"x" * 200_000 + b" -->\n"
    huge_near_miss = b"<!-- @include partials/" + b"a." * 25_000 + b".html -->!\n"
    payload = huge_unclosed + huge_comment + huge_near_miss + b"<!-- @include partials/ok.html -->\n"
    (web / "index.html").write_bytes(payload)

    t0 = time.monotonic()
    out = page_html.render_index_bytes(web)
    elapsed = time.monotonic() - t0
    assert elapsed < 1.0, f"page_html took {elapsed:.3f}s"
    assert out.endswith(b"<p>hi</p>")
    assert out.startswith(huge_unclosed + huge_comment + huge_near_miss)


def test_fuzz_page_html_random_lines(tmp_path: Path) -> None:
    rng = random.Random(SEED + 7)
    web = tmp_path / "web"
    partials = web / "partials"
    partials.mkdir(parents=True)
    (partials / "a.html").write_text("A\n", encoding="utf-8")
    (partials / "b.html").write_text("B\n", encoding="utf-8")
    (web / "secret.html").write_text("NOPE", encoding="utf-8")

    fragments = [
        b"<!-- @include partials/a.html -->",
        b"<!-- @include partials/b.html -->",
        b"<!-- @include partials/../secret.html -->",
        b"<!-- @include partials/%2e%2e/secret.html -->",
        b"<!-- @include partials\\..\\secret.html -->",
        b"<!-- @include /etc/passwd.html -->",
        b"<div>plain</div>",
        b"<!-- comment -->",
    ]
    for _ in range(40):
        chosen = [rng.choice(fragments) for _ in range(rng.randint(1, 8))]
        sep = rng.choice((b"\n", b"\r\n"))
        (web / "index.html").write_bytes(sep.join(chosen) + sep)
        if b"<!-- @include partials/../secret.html -->" in chosen:
            with pytest.raises(ValueError, match="escapes partials directory"):
                page_html.render_index_bytes(web)
        else:
            out = page_html.render_index_bytes(web)
            assert b"NOPE" not in out


# -------------------------------------------------------- response headers


def test_fuzz_response_headers_invariants_and_500_path() -> None:
    rng = random.Random(SEED + 8)
    paths = [
        "/",
        "/api/status",
        "/api/gallery",
        "/api/gallery/bundles/browse",
        "/api/gallery/bundles/browse/123",
        "/api/gallery/bundles/browse/123/image",
        "/outputs/x.png",
        "/static/scripts/app.js",
        "",
    ]
    statuses = [200, 201, 204, 301, 302, 304, 400, 401, 403, 404, 405, 422, 429, 500, 503]
    csp_variants: list[list[tuple[bytes, bytes]]] = [
        [],
        [(b"content-security-policy", b"default-src 'none'")],
        [(b"Content-Security-Policy", FRAME_POLICY.encode("ascii"))],
        [(b"content-security-policy", b"default-src 'self'"), (b"content-security-policy", b"img-src data:")],
        [(b"content-security-policy", b"frame-ancestors 'self'; script-src 'none'")],
    ]
    nosniff_variants: list[list[tuple[bytes, bytes]]] = [
        [],
        [(b"x-content-type-options", b"sniff-away")],
        [(b"X-Content-Type-Options", b"NOSNIFF"), (b"x-content-type-options", b"bad")],
        [(b"x-content-type-options", b"")],
    ]
    cache_variants: list[list[tuple[bytes, bytes]]] = [
        [],
        [(b"cache-control", b"public, max-age=86400")],
        [(b"Cache-Control", b"no-cache")],
    ]

    def _run_case(
        path: str,
        status: int,
        existing: list[tuple[bytes, bytes]],
        crash_before: bool,
        crash_after: bool,
        exc_cls: type[Exception],
    ) -> Headers:
        async def inner(scope: Any, receive: Any, send: Any) -> None:
            if crash_before:
                raise exc_cls("boom-before")
            await send({"type": "http.response.start", "status": status, "headers": list(existing)})
            if crash_after:
                raise exc_cls("boom-after")
            await send({"type": "http.response.body", "body": b"ok", "more_body": False})

        mw = ResponseHeadersMiddleware(inner)
        if crash_before or crash_after:
            sent: list[dict[str, Any]] = []

            async def send(msg: dict[str, Any]) -> None:
                sent.append(msg)

            async def receive() -> dict[str, Any]:
                return {"type": "http.request", "body": b"", "more_body": False}

            match = "boom-before" if crash_before else "boom-after"
            with pytest.raises(exc_cls, match=match):
                asyncio.run(mw({"type": "http", "path": path, "headers": []}, receive, send))
            starts = [m for m in sent if m["type"] == "http.response.start"]
            assert len(starts) == 1
            if crash_before:
                assert starts[0]["status"] == 500
                body = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
                assert body == b"Internal Server Error"
            return Headers(raw=starts[0]["headers"])
        got_status, headers, _, _ = _raw_asgi_call(mw, path=path)
        assert got_status == status
        return headers

    for _ in range(150):
        path = rng.choice(paths)
        status = rng.choice(statuses)
        existing = (
            rng.choice(csp_variants)
            + rng.choice(nosniff_variants)
            + rng.choice(cache_variants)
        )
        crash_before = rng.random() < 0.2
        crash_after = (not crash_before) and rng.random() < 0.15
        exc_cls = rng.choice((RuntimeError, ValueError, KeyError, OSError))
        headers = _run_case(path, status, existing, crash_before, crash_after, exc_cls)

        csps = headers.getlist("content-security-policy")
        assert FRAME_POLICY in csps
        assert csps.count(FRAME_POLICY) == 1
        assert headers.getlist("x-content-type-options") == ["nosniff"]
        if path.startswith("/api/gallery/bundles/browse"):
            assert headers.getlist("cache-control") == ["private, no-store"]


def test_response_headers_non_http_and_pin_page_types() -> None:
    seen: list[str] = []

    async def inner(scope: Any, receive: Any, send: Any) -> None:
        seen.append(scope["type"])
        await send({"type": "websocket.close", "code": 1000})

    mw = ResponseHeadersMiddleware(inner)
    _, _, _, sent = _raw_asgi_call(mw, scope_type="websocket")
    assert seen == ["websocket"]
    assert sent == [{"type": "websocket.close", "code": 1000}]

    for suffix in response_headers.PAGE_TYPES:
        mimetypes.add_type("application/octet-stream", suffix)
        assert mimetypes.guess_type(f"file{suffix}")[0] == "application/octet-stream"
    response_headers.pin_page_types()
    for suffix, expected in response_headers.PAGE_TYPES.items():
        assert mimetypes.guess_type(f"file{suffix}")[0] == expected


def test_passcode_middleware_websocket_and_open_paths_fuzzed(gate: tuple[passcode.Gate, _Clock, _Clock]) -> None:
    installed, _, _ = gate
    app = _passcode_app(installed)

    # WebSocket is closed with 1008 while gate is installed.
    _, _, _, sent = _raw_asgi_call(app, scope_type="websocket", path="/ws")
    assert sent == [{"type": "websocket.close", "code": 1008}]

    # OPEN_PATHS answer only for GET/HEAD with exact match.
    for path in sorted(passcode.OPEN_PATHS):
        for method in ("GET", "HEAD"):
            status, _, _, _ = _raw_asgi_call(app, method=method, path=path)
            assert status == 200, (method, path)
        for method in ("POST", "PUT", "DELETE", "PATCH", "OPTIONS"):
            status, _, _, _ = _raw_asgi_call(app, method=method, path=path)
            assert status == 401, (method, path)
        for mutated in (path + "/", "/" + path, path.upper(), path + ".bak"):
            status, _, _, _ = _raw_asgi_call(app, method="GET", path=mutated)
            assert status == 401, mutated

    # Cache-Control on authenticated /api/*, /outputs/*, /api/masks/*, and /.
    hdr = [(b"authorization", f"Bearer {PASSCODE}".encode("utf-8"))]
    _, h_root, _, _ = _raw_asgi_call(app, method="GET", path="/", headers=hdr)
    assert h_root.get("cache-control") == "no-cache"
    _, h_api, _, _ = _raw_asgi_call(app, method="GET", path="/api/ok", headers=hdr)
    assert h_api.get("cache-control") == "private, no-store"
    _, h_out, _, _ = _raw_asgi_call(app, method="GET", path="/outputs/a.png", headers=hdr)
    assert h_out.get("cache-control") == "private"
    _, h_mask, _, _ = _raw_asgi_call(app, method="GET", path="/api/masks/abc", headers=hdr)
    assert h_mask.get("cache-control") == "private, max-age=60"
