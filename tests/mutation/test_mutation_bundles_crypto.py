"""Mutation-killing tests for backend/bundles/crypto.py."""
from __future__ import annotations

import io
import os
from contextlib import contextmanager
from pathlib import Path

import pytest

from backend.bundles import crypto
import backend.bundles.leases as bundle_leases

CHUNK = 4096


def _seal(tmp_path: Path, data: bytes, password: str = "correct horse", name: str = "sealed.ldbundle") -> Path:
    path = tmp_path / name
    with path.open("xb") as stream:
        writer = crypto.EncryptingWriter(stream, password, chunk=CHUNK)
        writer.write(data)
        writer.finish()
    return path


class _FakeReadOwner:
    def __init__(self) -> None:
        self.required: list[Path] = []
        self.retained: list[BaseException] = []

    def require(self, path: Path) -> None:
        self.required.append(Path(path))

    def retain(self, error: BaseException) -> None:
        self.retained.append(error)


class _SpyLease:
    def __init__(self) -> None:
        self.owner = _FakeReadOwner()
        self.exited: list[tuple[object, BaseException | None, object]] = []

    def context(self, _path: Path):
        spy = self

        @contextmanager
        def _cm():
            yield spy.owner

        class _TrackingCM:
            def __init__(self) -> None:
                self._inner = _cm()

            def __enter__(self) -> _FakeReadOwner:
                return self._inner.__enter__()

            def __exit__(self, kind: object, error: BaseException | None, tb: object) -> None:
                spy.exited.append((kind, error, tb))
                self._inner.__exit__(kind, error, tb)

        return _TrackingCM()


class _FailingCloseFile:
    def __init__(self, inner: io.BufferedReader, *, closed_after_error: bool, error: BaseException) -> None:
        self._inner = inner
        self._closed_after_error = closed_after_error
        self._error: BaseException | None = error
        self.closed = False

    def read(self, *args, **kwargs):
        return self._inner.read(*args, **kwargs)

    def seek(self, *args, **kwargs):
        return self._inner.seek(*args, **kwargs)

    def close(self) -> None:
        if self._error is None:
            self.closed = True
            if not self._inner.closed:
                self._inner.close()
            return
        self.closed = self._closed_after_error
        if self._closed_after_error:
            self._inner.close()
        raise self._error

    def disarm(self) -> None:
        self._error = None
        if not self._inner.closed:
            self._inner.close()


class _SpyScope:
    def __init__(self) -> None:
        self.exits: list[tuple[object, BaseException | None, object]] = []
        self.closed = False

    def __exit__(self, kind: object, error: BaseException | None, tb: object) -> None:
        self.exits.append((kind, error, tb))

    def close(self) -> None:
        self.closed = True


# --- L70: if not isinstance(password, str) or not password ---

@pytest.mark.parametrize("bad", ["", 123, None, b"pw"])
def test_secret_refuses_non_str_and_empty_password(bad):
    with pytest.raises(crypto.WrongPassword):
        crypto._secret(bad)


def test_secret_accepts_non_empty_str():
    assert crypto._secret("pw") == b"pw"


# --- L96: if index >= 1 << 32 ---

def test_nonce_index_boundary():
    prefix = b"\x01\x02\x03\x04\x05\x06\x07\x08"
    assert crypto._nonce(prefix, 0) == prefix + b"\x00\x00\x00\x00"
    assert crypto._nonce(prefix, (1 << 32) - 1) == prefix + b"\xff\xff\xff\xff"
    with pytest.raises(crypto.CryptoError):
        crypto._nonce(prefix, 1 << 32)
    with pytest.raises(crypto.CryptoError):
        crypto._nonce(prefix, (1 << 32) + 1)


# --- L114: if len(header) < HEADER_SIZE or not header.startswith(MAGIC) ---

def test_parse_refuses_truncated_header_and_wrong_magic_separately(tmp_path):
    path = _seal(tmp_path, b"payload")
    valid = path.read_bytes()[:crypto.HEADER_SIZE]
    assert len(valid) == crypto.HEADER_SIZE
    assert crypto._parse(valid)[3]  # exact HEADER_SIZE succeeds

    truncated = crypto.MAGIC + b"\x00" * (crypto.HEADER_SIZE - len(crypto.MAGIC) - 1)
    assert len(truncated) == crypto.HEADER_SIZE - 1
    assert truncated.startswith(crypto.MAGIC)
    with pytest.raises(crypto.CryptoError, match="not a password-protected"):
        crypto._parse(truncated)

    wrong_magic = b"X" + valid[1:]
    assert len(wrong_magic) == crypto.HEADER_SIZE
    assert not wrong_magic.startswith(crypto.MAGIC)
    with pytest.raises(crypto.CryptoError, match="not a password-protected"):
        crypto._parse(wrong_magic)


# --- L158: EncryptingWriter.writable() returns exact True (+ is_encrypted exact True) ---

def test_writer_writable_and_is_encrypted_return_exact_true(tmp_path):
    writer = crypto.EncryptingWriter(io.BytesIO(), "pw", chunk=CHUNK)
    assert writer.writable() is True

    path = _seal(tmp_path, b"data")
    assert crypto.is_encrypted(path) is True
    assert crypto._is_encrypted(path) is True

    plain = tmp_path / "plain.zip"
    plain.write_bytes(b"PK\x03\x04plain")
    assert crypto.is_encrypted(plain) is False


# --- L255: if body < _TAG or last < _TAG ---

def test_reader_allows_exact_tag_and_refuses_short_body_and_short_last_separately(tmp_path):
    empty = _seal(tmp_path, b"", name="empty.ldbundle")
    assert empty.stat().st_size == crypto.HEADER_SIZE + crypto._TAG
    with crypto.DecryptingReader(empty, "correct horse") as reader:
        assert reader.read() == b""

    full = _seal(tmp_path, b"a" * CHUNK, name="full.ldbundle")
    header = full.read_bytes()[:crypto.HEADER_SIZE]
    first_chunk = full.read_bytes()[crypto.HEADER_SIZE:]
    assert len(first_chunk) == CHUNK + crypto._TAG

    # body == 0 (< _TAG)
    header_only = tmp_path / "header_only.ldbundle"
    header_only.write_bytes(header)
    with pytest.raises(crypto.CryptoError, match="truncated"):
        crypto.DecryptingReader(header_only, "correct horse")

    # 0 < body < _TAG (count == 1)
    short_body = tmp_path / "short_body.ldbundle"
    short_body.write_bytes(header + b"x" * (crypto._TAG - 1))
    with pytest.raises(crypto.CryptoError, match="truncated"):
        crypto.DecryptingReader(short_body, "correct horse")

    # body > _TAG, last < _TAG (count == 2)
    short_last = tmp_path / "short_last.ldbundle"
    short_last.write_bytes(header + first_chunk + b"x" * (crypto._TAG - 1))
    with pytest.raises(crypto.CryptoError, match="truncated"):
        crypto.DecryptingReader(short_last, "correct horse")


# --- L269: if not self._file.closed ---

@pytest.mark.parametrize("closed_after_error", [False, True])
def test_reader_init_cleanup_retains_only_when_file_still_open(tmp_path, monkeypatch, closed_after_error):
    path = _seal(tmp_path, b"secret")
    monkeypatch.setattr(crypto, "_failed_readers", [])
    real_open = Path.open
    cleanup_error = OSError("close boom")
    wrapped_handles: list[_FailingCloseFile] = []

    def fake_open(self: Path, mode: str = "r", *args, **kwargs):
        handle = real_open(self, mode, *args, **kwargs)
        if self == path and mode == "rb":
            wrapped = _FailingCloseFile(handle, closed_after_error=closed_after_error, error=cleanup_error)
            wrapped_handles.append(wrapped)
            return wrapped
        return handle

    monkeypatch.setattr(Path, "open", fake_open)
    owner = _FakeReadOwner()
    try:
        with pytest.raises(crypto.WrongPassword) as exc_info:
            crypto._DecryptingReader(path, "wrong", read_owner=owner)
        notes = getattr(exc_info.value, "__notes__", ())
        assert any("close boom" in note for note in notes)
        if closed_after_error:
            assert crypto._failed_readers == []
            assert owner.retained == []
        else:
            assert len(crypto._failed_readers) == 1
            assert crypto._failed_readers[0]._close_failure is not None
            assert owner.retained == [cleanup_error]
    finally:
        for reader in crypto._failed_readers:
            reader._close_failure = None
            reader._file = None
        for wrapped in wrapped_handles:
            wrapped.disarm()


# --- L288: if error is None ---

def test_reader_exit_raises_close_error_only_when_no_body_error(tmp_path, monkeypatch):
    path = _seal(tmp_path, b"secret")
    cleanup = OSError("close failed")
    cleanup.add_note("extra cleanup detail")

    reader = crypto.DecryptingReader(path, "correct horse")
    monkeypatch.setattr(reader, "close", lambda: (_ for _ in ()).throw(cleanup))
    try:
        with pytest.raises(OSError, match="close failed"):
            with reader:
                pass
    finally:
        monkeypatch.undo()
        reader.close()

    reader2 = crypto.DecryptingReader(path, "correct horse")
    monkeypatch.setattr(reader2, "close", lambda: (_ for _ in ()).throw(cleanup))
    try:
        with pytest.raises(ValueError, match="body failed") as exc_info:
            with reader2:
                raise ValueError("body failed")
        notes = " ".join(getattr(exc_info.value, "__notes__", ()))
        assert "close failed" in notes and "extra cleanup detail" in notes
    finally:
        monkeypatch.undo()
        reader2.close()


# --- L315: _DecryptingReader.seekable() returns exact True ---

def test_reader_seekable_returns_exact_true(tmp_path):
    path = _seal(tmp_path, b"abc")
    with crypto.DecryptingReader(path, "correct horse") as reader:
        assert reader.seekable() is True


# --- L330: if size is None or size < 0 ---

def test_reader_read_size_none_zero_negative_and_positive(tmp_path):
    data = b"0123456789abcdef"
    path = _seal(tmp_path, data)
    with crypto.DecryptingReader(path, "correct horse") as reader:
        assert reader.read(0) == b""
        assert reader.tell() == 0

        assert reader.read(None) == data
        assert reader.tell() == len(data)

        reader.seek(0)
        assert reader.read(-1) == data
        assert reader.tell() == len(data)

        reader.seek(0)
        assert reader.read(-5) == data
        assert reader.tell() == len(data)

        reader.seek(0)
        assert reader.read(4) == data[:4]
        assert reader.tell() == 4

        reader.seek(len(data) + 5)
        assert reader.read(None) == b""
        assert reader.read(-1) == b""


# --- L345: while done < len(view) and self._position < self._size ---

def test_reader_readinto_exact_eof_and_buffer_boundaries(tmp_path):
    # Exact chunk size so mutating _position < _size to <= tries _block(1) and raises CryptoError.
    data = os.urandom(CHUNK)
    path = _seal(tmp_path, data, name="one_chunk.ldbundle")
    with crypto.DecryptingReader(path, "correct horse") as reader:
        empty = bytearray(0)
        assert reader.readinto(empty) == 0
        assert reader.tell() == 0

        small = bytearray(5)
        assert reader.readinto(small) == 5
        assert bytes(small) == data[:5]
        assert reader.tell() == 5

        reader.seek(CHUNK - 8)
        oversized = bytearray(16)
        assert reader.readinto(oversized) == 8
        assert bytes(oversized[:8]) == data[-8:]
        assert bytes(oversized[8:]) == bytes(8)
        assert reader.tell() == CHUNK

        at_eof = bytearray(5)
        assert reader.readinto(at_eof) == 0
        assert at_eof == bytes(5)
        assert reader.tell() == CHUNK

    multi = os.urandom(CHUNK + 10)
    multi_path = _seal(tmp_path, multi, name="multi.ldbundle")
    with crypto.DecryptingReader(multi_path, "correct horse") as reader:
        buf = bytearray(CHUNK + 20)
        assert reader.readinto(buf) == CHUNK + 10
        assert bytes(buf[:CHUNK + 10]) == multi
        assert bytes(buf[CHUNK + 10:]) == bytes(10)


# --- L359: if source is not None ---

def test_reader_close_handles_none_and_present_source(tmp_path):
    orphan = crypto._DecryptingReader.__new__(crypto._DecryptingReader)
    orphan._close_failure = None
    orphan._file = None
    orphan._cache = (0, b"cached")
    orphan._aead = object()
    orphan.close()
    assert orphan.closed is True
    assert orphan._cache is None
    assert orphan._aead is None

    path = _seal(tmp_path, b"open")
    reader = crypto.DecryptingReader(path, "correct horse")
    source = reader._file
    assert not source.closed
    reader.close()
    assert source.closed is True
    assert reader.closed is True
    assert reader._cache is None
    assert reader._aead is None


# --- L387: if getattr(self, "_close_failure", None) is None ---

@pytest.mark.parametrize("closed_after_error", [False, True])
def test_public_reader_init_exits_scope_only_without_close_failure(tmp_path, monkeypatch, closed_after_error):
    path = _seal(tmp_path, b"secret")
    monkeypatch.setattr(crypto, "_failed_readers", [])
    spy = _SpyLease()
    monkeypatch.setattr(bundle_leases, "reading", spy.context)
    real_open = Path.open
    cleanup_error = OSError("init close boom")
    wrapped_handles: list[_FailingCloseFile] = []

    def fake_open(self: Path, mode: str = "r", *args, **kwargs):
        handle = real_open(self, mode, *args, **kwargs)
        if self == path and mode == "rb":
            wrapped = _FailingCloseFile(handle, closed_after_error=closed_after_error, error=cleanup_error)
            wrapped_handles.append(wrapped)
            return wrapped
        return handle

    monkeypatch.setattr(Path, "open", fake_open)
    try:
        with pytest.raises(crypto.WrongPassword):
            crypto.DecryptingReader(path, "wrong")
        if closed_after_error:
            assert len(spy.exited) == 1
            assert spy.exited[0][0] is crypto.WrongPassword
            assert spy.owner.retained == []
        else:
            assert spy.exited == []
            assert spy.owner.retained == [cleanup_error]
    finally:
        for reader in crypto._failed_readers:
            reader._close_failure = None
            reader._file = None
        for wrapped in wrapped_handles:
            wrapped.disarm()


# --- L396: if scope is not None and getattr(self, "_close_failure", None) is None ---

def test_public_reader_close_scope_exit_guards(tmp_path, monkeypatch):
    path = _seal(tmp_path, b"secret")
    monkeypatch.setattr(crypto, "_failed_readers", [])
    spy = _SpyLease()
    monkeypatch.setattr(bundle_leases, "reading", spy.context)

    # 1. scope is not None, _close_failure is None, super().close() raises -> scope.__exit__ called
    r1 = crypto.DecryptingReader(path, "correct horse")
    err1 = OSError("close reported error")
    f1 = _FailingCloseFile(r1._file, closed_after_error=True, error=err1)
    r1._file = f1
    spy_scope_1 = _SpyScope()
    r1._reader_scope = spy_scope_1
    try:
        with pytest.raises(OSError, match="close reported error"):
            r1.close()
        assert len(spy_scope_1.exits) == 1
        assert spy_scope_1.exits[0][1] is err1
        assert not spy_scope_1.closed
    finally:
        f1.disarm()

    # 2. scope is not None, _close_failure is set, super().close() raises -> scope.__exit__ NOT called
    r2 = crypto.DecryptingReader(path, "correct horse")
    err2 = OSError("close left open")
    f2 = _FailingCloseFile(r2._file, closed_after_error=False, error=err2)
    r2._file = f2
    spy_scope_2 = _SpyScope()
    r2._reader_scope = spy_scope_2
    try:
        with pytest.raises(OSError, match="close left open"):
            r2.close()
        assert r2._close_failure is not None
        assert spy_scope_2.exits == []
        assert not spy_scope_2.closed
        assert err2 in spy.owner.retained
    finally:
        r2._close_failure = None
        f2.disarm()

    # 3. scope is None, super().close() raises -> original error propagates (no AttributeError)
    r3 = crypto.DecryptingReader(path, "correct horse")
    err3 = OSError("no scope close error")
    f3 = _FailingCloseFile(r3._file, closed_after_error=True, error=err3)
    r3._file = f3
    r3._reader_scope = None
    try:
        with pytest.raises(OSError, match="no scope close error"):
            r3.close()
    finally:
        f3.disarm()

    # 4. scope is None, super().close() succeeds -> clean close
    r4 = crypto.DecryptingReader(path, "correct horse")
    r4._reader_scope = None
    r4.close()
    assert r4.closed is True
