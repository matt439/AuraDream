"""What the gallery read tests share: a guard that a query stays cold, and a
snapshot of every row and PNG to show a read changed neither.

Imported by name (the fixture too) by the search tests and More seeds'
headline tests.
"""
from __future__ import annotations

import hashlib

import pytest

from backend import main


@pytest.fixture
def cold_queries_only(client, monkeypatch):
    """Fail a gallery read that loads the model, generates or queues.

    Yields the attempts list, which a test may also assert empty itself;
    after the test, the queue must still be empty.
    """
    attempts = []

    def forbidden(*_args, **_kwargs):
        attempts.append("model-or-queue")
        pytest.fail("a gallery query entered model loading, generation or queue submission")

    monkeypatch.setattr(main, "ensure_loaded", forbidden)
    monkeypatch.setattr(main.backend, "load", forbidden)
    monkeypatch.setattr(main.backend, "generate", forbidden)
    monkeypatch.setattr(main.jobs, "wait_for_gate", forbidden)
    monkeypatch.setattr(main.jobs, "submit", forbidden)
    yield attempts
    assert attempts == []
    assert client.get("/api/jobs").json() == []


def gallery_state(store):
    """Every images row, in id order, and each PNG's sha256 by file name."""
    with store._session() as connection:
        rows = [tuple(row) for row in connection.execute("SELECT * FROM images ORDER BY id").fetchall()]
    pngs = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in store.settings.outputs_dir.glob("*.png")}
    return rows, pngs


# The table as it was written before runs were grouped. Deliberately a literal
# rather than _SCHEMA with a line removed: it has to keep meaning "an old
# database" however the current schema moves on.
OLD_SCHEMA = """
CREATE TABLE images (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    filename        TEXT    NOT NULL UNIQUE,
    prompt          TEXT    NOT NULL,
    negative_prompt TEXT,
    width           INTEGER NOT NULL,
    height          INTEGER NOT NULL,
    steps           INTEGER NOT NULL,
    guidance_scale  REAL    NOT NULL,
    mu              REAL,
    seed            INTEGER NOT NULL,
    model_id        TEXT    NOT NULL,
    duration_ms     INTEGER NOT NULL,
    favorite        INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT    NOT NULL
);
CREATE VIRTUAL TABLE images_fts USING fts5(prompt, content='images', content_rowid='id');
CREATE TRIGGER images_ai AFTER INSERT ON images BEGIN
    INSERT INTO images_fts(rowid, prompt) VALUES (new.id, new.prompt);
END;
"""


def keep(store, prompt="a fox in the snow", **overrides):
    """Write one image, returning its record."""
    from PIL import Image

    from backend.schemas import GenerateRequest

    fields = {"prompt": prompt, "width": 256, "height": 256, "steps": 8, "guidance_scale": 0.0}
    job_id = overrides.pop("job_id", None)
    run_id = overrides.pop("run_id", None)
    quantization = overrides.pop("quantization", None)
    seed = overrides.pop("seed", 1)
    fields.update(overrides)
    # The row records the *image's* size, not the request's, so the two have to
    # agree for anything that matches on dimensions - resume included.
    return store.save_image(
        Image.new("RGB", (fields["width"], fields["height"])),
        GenerateRequest(**fields),
        seed=seed,
        duration_ms=1000,
        model_id=fields.pop("model_id", "krea/Krea-2-Turbo"),
        job_id=job_id,
        run_id=run_id,
        quantization=quantization,
    )
