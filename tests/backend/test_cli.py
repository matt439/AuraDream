"""The headless path, end to end with a backend that draws nothing.

It is the other writer into the same gallery, and the design notes' reason for
its duplicated sweep loop ends with a promise - a cell in the browser and a cell
in the terminal cannot drift apart - kept until now by shared code alone.
"""
from __future__ import annotations

import dataclasses
import io
import os
import sys

import pytest

import backend.backends as backends
from backend import config, generate, generate_remote, storage

from tests.helpers.cli_helpers import (  # noqa: F401  (fixtures by name)
    SIZE,
    project_claiming,
    to_refine,
    cli,
    isolated_execution_environment,
)


@pytest.mark.parametrize("flags", [
    ["--compilation", "regional-v1"], ["--attention", "cudnn-v1"], ["--step-cache", "fbc-005-v1"],
])
@pytest.mark.parametrize("remote", [False, True])
def test_unavailable_cli_recipe_refuses_before_files_project_or_network(monkeypatch, capsys, flags, remote):
    def forbidden(*_args, **_kwargs):
        pytest.fail("unavailable execution reached source, project or network work")
    for module, name in ((generate, "_image_settings"), (generate, "_mask_file"), (generate, "_project"),
                         (generate_remote, "_server_json")):
        monkeypatch.setattr(module, name, forbidden)
    with pytest.raises(SystemExit) as stopped:
        generate.main(["a fox", "--from-image", "must-not-read.png", *flags, *( ["--via-server"] if remote else [])])
    assert stopped.value.code == 2
    assert "not available" in capsys.readouterr().err


@pytest.mark.parametrize("value", ["", "fixed invalid profile"])
@pytest.mark.parametrize("replace_flags", [[], ["--compilation", "eager", "--attention", "native"]])
def test_cli_error_marker_presence_always_refuses_before_files(monkeypatch, capsys, value, replace_flags):
    monkeypatch.setenv("AURADREAM_LOADER_EXECUTION_ERROR", value)
    def forbidden(*_args, **_kwargs):
        pytest.fail("invalid startup intent reached a source read")
    monkeypatch.setattr(generate, "_image_settings", forbidden)
    with pytest.raises(SystemExit) as stopped:
        generate.main(["--from-image", "must-not-read.png", *replace_flags])
    assert stopped.value.code == 2
    assert "configuration is invalid" in capsys.readouterr().err


@pytest.mark.parametrize("variable,value", [
    ("AURADREAM_COMPILATION", "regional-v1"), ("AURADREAM_ATTENTION", "cudnn-v1"),
    ("AURADREAM_COMPILATION", "private invalid fixture"),
])
def test_cli_environment_intent_is_not_ignored_or_echoed_before_source_reads(monkeypatch, capsys, variable, value):
    monkeypatch.setenv(variable, value)
    def forbidden(*_args, **_kwargs):
        pytest.fail("environment execution intent reached a source read")
    monkeypatch.setattr(generate, "_image_settings", forbidden)
    with pytest.raises(SystemExit) as stopped:
        generate.main(["--from-image", "must-not-read.png"])
    assert stopped.value.code == 2
    # Argparse legitimately lists known recipe names in its static usage.
    # The actual diagnostic must not interpolate any environment value.
    diagnostic = capsys.readouterr().err.rsplit(": error: ", 1)[-1]
    assert value not in diagnostic


def test_local_cli_snapshot_is_checked_before_gallery_sources(cli, store, monkeypatch, capsys):
    from backend.execution import ExecutionSpec
    monkeypatch.setattr(config, "settings", dataclasses.replace(
        store.settings, loader_execution=ExecutionSpec(compilation="regional-v1"),
    ))
    def forbidden(*_args, **_kwargs):
        pytest.fail("unavailable local configuration reached gallery/source work")
    monkeypatch.setattr(generate, "_check_carried_source", forbidden)
    assert generate.main(["a fox", *SIZE]) == 2
    assert "not available" in capsys.readouterr().err
    assert cli.loads == 0 and cli.requests == []


def test_size_axis_cli_crosses_pairs_and_resumes_per_canvas(cli, store, capsys):
    flags = ["a fox", *SIZE, "--grid-size", "256x256,512x256", "--grid-steps", "4,8", "--seed", "13"]
    assert generate.main([*flags, "--dry-run"]) == 0
    output = capsys.readouterr().out
    assert "2 sizes" in output and "256x256, 512x256" in output
    assert generate.main([*flags, "-q"]) == 0
    assert [(r.width, r.height, r.steps) for r in cli.requests] == [
        (w, h, steps) for w, h in ((256, 256), (512, 256)) for steps in (4, 8)
    ]
    assert generate.main([*flags, "--resume", "-q"]) == 0
    assert len(cli.requests) == 4


def test_crop_anchor_cli_carries_from_png_and_explicit_choice_wins(cli, store):
    source = to_refine(store)
    flags = ["a fox", *SIZE, "--refine", str(source.id), "--strength", "0.5", "--crop-anchor", "top", "--seed", "3", "-q"]
    assert generate.main(flags) == 0
    made = store.list_images()[0][0]
    assert made.crop_anchor == "top" and cli.requests[-1].crop_anchor == "top"
    path = store.settings.outputs_dir / made.filename
    assert generate.main(["--from-image", str(path), "-q"]) == 0
    assert cli.requests[-1].crop_anchor == "top"
    assert generate.main(["--from-image", str(path), "--crop-anchor", "bottom", "-q"]) == 0
    assert cli.requests[-1].crop_anchor == "bottom"


def test_random_prompt_cli_draws_per_image_and_saves_the_same_choices_as_grid(cli, store, capsys):
    from backend import grid
    from backend.schemas import GenerateRequest

    flags = [
        "a {size} fox", "--grid-prompt", "size = small | large | none", "--grid-prompt-mode", "random",
        "--grid-steps", "6,8", "--grid-seeds", "2", "--batch", "2", "--seed", "42", *SIZE,
    ]
    assert generate.main([*flags, "--dry-run"]) == 0
    output = capsys.readouterr().out
    assert "output   : 8 image(s) - 8 run(s) x 1" in output
    assert "one choice per image" in output and "run separately" in output
    assert cli.requests == []
    assert generate.main([*flags, "-q"]) == 0
    expected = grid.expand(
        GenerateRequest(prompt="a {size} fox", width=256, height=256, seed=42, num_images=2),
        prompt="size = small | large | none", prompt_mode="random", steps="6,8", seeds=2,
    )
    assert [(request.prompt, seed) for request, seed in zip(cli.requests, cli.seeds)] == [
        (cell.request.prompt, cell.seed) for cell in expected
    ]
    rows = sorted(store.list_images()[0], key=lambda row: row.id)
    assert [(row.seed, row.variables, row.batch) for row in rows] == [
        (cell.seed, cell.variables, 1) for cell in expected
    ]
    assert generate.main([*flags, "--resume", "-q"]) == 0
    assert len(cli.requests) == 8


def test_a_value_naming_another_variable_is_refused_in_the_cli(cli, capsys):
    # GEN#63's refusal is grid.expand's, so the terminal gets the browser's line.
    code = generate.main([
        "{a}, {b}", "--grid-prompt", "a = {b} hat | none\nb = red | blue", "--dry-run", *SIZE,
    ])
    assert code == 2
    assert "names {b}; a value is filled in once" in capsys.readouterr().err
    assert cli.requests == []


def test_random_prompt_mode_requires_a_variable_block_in_the_cli(cli, capsys):
    # Refused with the flags, as --via-server refuses it (`_grid_flags`).
    with pytest.raises(SystemExit) as stopped:
        generate.main(["a fox", "--grid-prompt-mode", "random", "--dry-run", *SIZE])
    assert stopped.value.code == 2
    assert "random needs --grid-prompt variables" in capsys.readouterr().err
    assert cli.requests == []


def test_grid_seeds_below_one_is_refused_locally_as_through_the_server(cli, monkeypatch, capsys):
    # One check for both paths: a zero was refused by --via-server but
    # silently ran the plain render locally.
    def forbidden(*_args, **_kwargs):
        pytest.fail("--grid-seeds 0 reached the network")
    monkeypatch.setattr(generate_remote, "_server_json", forbidden)
    for remote in ([], ["--via-server"]):
        with pytest.raises(SystemExit) as stopped:
            generate.main(["a fox", *SIZE, "--grid-seeds", "0", *remote])
        assert stopped.value.code == 2
        assert "--grid-seeds must be at least 1" in capsys.readouterr().err
    assert cli.requests == []


@pytest.fixture
def lora_dir(tmp_path, monkeypatch):
    """An adapter directory with two files, so a flag can win over a PNG."""
    from backend import loras

    directory = tmp_path / "loras"
    directory.mkdir()
    for name in ("style.safetensors", "other.safetensors"):
        (directory / name).write_bytes(b"weights")
    monkeypatch.setattr(
        loras, "settings", dataclasses.replace(loras.settings, loras_dir=directory)
    )
    return directory


def test_a_dry_run_loads_and_writes_nothing(cli, store, capsys):
    assert generate.main(["a fox", "--dry-run", "--seed", "7", "--runs", "3", *SIZE]) == 0
    assert cli.loads == 0 and cli.requests == []
    assert store.list_images()[1] == 0
    out, err = capsys.readouterr()
    assert "seed     : 7" in out and "run      : " in out
    assert "Dry run" in err  # stderr, so `--quiet > paths.txt` stays paths


def test_the_header_writes_utf8_where_its_output_is_redirected(cli, store, monkeypatch):
    # `> night.log` on Windows: stdout is the locale's code page, strict, and a
    # CJK or emoji prompt was a UnicodeEncodeError at the header, before
    # anything ran.
    redirected = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(redirected, encoding="cp1252"))
    assert generate.main(["一只狐狸 🦊", "--dry-run", "--seed", "7", *SIZE]) == 0
    sys.stdout.flush()
    assert "prompt   : 一只狐狸 🦊" in redirected.getvalue().decode("utf-8")


class _Nul(io.BytesIO):
    """`> NUL` on Windows: a character device, so isatty() answers True."""

    def isatty(self) -> bool:
        return True


@pytest.mark.parametrize("name", ["generate", "stats", "clear", "reindex"])
def test_every_cli_sets_up_its_stdout_the_same_way(name, monkeypatch):
    # Four copies of one block at the top of main(), held to one behaviour
    # here; `--help` runs it and touches nothing else.
    import importlib

    main = importlib.import_module(f"backend.{name}").main

    def helped(stream):
        monkeypatch.setattr(sys, "stdout", stream)
        with pytest.raises(SystemExit) as stopped:
            main(["--help"])
        assert stopped.value.code == 0
        return sys.stdout

    # pythonw has no stdout, and printing to None is a no-op: the setup must
    # not be what fails a scheduled `clear --yes`.
    helped(None)
    # A StringIO holds text, with no encoding to change.
    assert "usage:" in helped(io.StringIO()).getvalue()
    # Redirected to a file or a pipe: UTF-8, whatever the code page.
    assert helped(io.TextIOWrapper(io.BytesIO(), encoding="cp1252")).encoding == "utf-8"
    # `> NUL` answers isatty() and still encodes with the code page, so on
    # Windows it is UTF-8 too - the console itself is UTF-8 already. Elsewhere
    # a terminal keeps its own encoding.
    nul = helped(io.TextIOWrapper(_Nul(), encoding="cp1252"))
    assert nul.encoding == ("utf-8" if sys.platform == "win32" else "cp1252")


def test_a_dry_run_with_resume_creates_no_database(cli, store):
    # The resume lookup connects, and connecting writes the schema into any
    # file it opens; a dry run against a gallery that does not exist yet used
    # to leave a 40 KB auradream.db behind.
    store.settings.db_path.unlink()
    code = generate.main(["a fox", "--dry-run", "--resume", "--seed", "1", "--grid-steps", "6,8", *SIZE])
    assert code == 0
    assert not store.settings.db_path.exists()


def test_a_dry_run_with_resume_does_not_move_existing_thumbnails(cli, store, capsys):
    assert generate.main(["a fox", "--seed", "3", "--grid-steps", "6", *SIZE, "-q"]) == 0
    record = store.list_images()[0][0]
    png = store.settings.outputs_dir / record.filename
    legacy = png.with_suffix(".webp")
    thumb = png.parent / "thumbnails" / legacy.name
    original = thumb.read_bytes()
    thumb.rename(legacy)
    thumb.parent.rmdir()
    capsys.readouterr()

    assert generate.main([
        "a fox", "--seed", "3", "--grid-steps", "6,8", "--resume", "--dry-run", *SIZE,
    ]) == 0

    assert "1 cell(s) already rendered, skipping" in capsys.readouterr().out
    assert not thumb.parent.exists()
    assert legacy.read_bytes() == original
    assert cli.loads == 1 and len(cli.requests) == 1


def test_a_cli_sweep_writes_the_seeds_the_server_would(cli, store):
    # --runs 3 --batch 2 --seed 7: cells at 7, 9, 11 and images 7..12 - the
    # cells `jobs.submit` makes for the same request
    # (test_submit_steps_the_seeds_exactly_as_grid_expand_does).
    assert generate.main(["a fox", "--seed", "7", "--runs", "3", "--batch", "2", *SIZE, "-q"]) == 0
    assert cli.seeds == [7, 9, 11]
    items, total, _ = store.list_images()
    assert sorted(r.seed for r in items) == [7, 8, 9, 10, 11, 12]
    assert len({r.job_id for r in items}) == 1
    assert len({r.run_id for r in items}) == 1 and items[0].run_id


def test_the_cli_saves_its_calls_peak_on_every_image_of_the_batch(cli, store):
    # As the server's worker does: the call's peak whole on each image.
    cli.peak = (3 * 1024**3, 4 * 1024**3)
    assert generate.main(["a fox", "--seed", "7", "--batch", "2", *SIZE, "-q"]) == 0
    items = store.list_images()[0]
    assert len(items) == 2
    assert {(r.vram_peak_allocated, r.vram_peak_reserved) for r in items} == {cli.peak}


def test_then_refine_follows_each_image_with_the_servers_pass(cli, store):
    from backend import grid, refine_batch, then_refine
    from backend.model_defaults import defaults_for
    from backend.model_selection import current_model_id
    from backend.schemas import ThenRefine

    flags = ["--then-refine-scale", "1.5", "--then-refine-strength", "0.5"]
    assert generate.main(["a fox", "--seed", "7", "--runs", "2", "--steps", "8", *SIZE, *flags, "-q"]) == 0
    # Each cell, then its pass, as the server's worker runs them.
    assert [r.refine is not None for r in cli.requests] == [False, True, False, True]
    rows = sorted(store.list_images()[0], key=lambda r: r.id)
    bases = [r for r in rows if r.refine is None]
    passes = {r.refine: r for r in rows if r.refine is not None}
    assert set(passes) == {b.id for b in bases}
    spec = ThenRefine(scale=1.5, strength=0.5)
    running = current_model_id(config.settings)
    for base in bases:
        made = passes[base.id]
        assert made.run_id == then_refine.pass_run_id(base.run_id, spec) and made.job_id == base.job_id
        planned = refine_batch.plan(
            base, running=running, profile=defaults_for(running), scale=1.5, strength=0.5, steps=None,
            include_foreign=False, skip_passes=False,
        )
        assert grid.cell_key(planned.cell) == grid.cell_key(grid.cell_from_record(made))


def test_then_refine_flags_are_refused_in_words(cli, store, capsys):
    for argv, said in (
        (["--then-refine-strength", "0.5"], "need --then-refine-scale"),
        (["--then-refine-scale", "3"], "from 1 to 2"),
        (["--then-refine-scale", "1.5", "--refine", "1"], "are alternatives"),
    ):
        with pytest.raises(SystemExit):
            generate.main(["a fox", *SIZE, *argv])
        assert said in capsys.readouterr().err
    assert generate.main(["a fox", "--steps", "4", *SIZE, "--then-refine-scale", "1.5",
                          "--then-refine-strength", "0.1", "-q"]) == 2
    assert "leaves no step" in capsys.readouterr().err
    assert cli.requests == []


def test_a_failed_cell_is_skipped_and_the_exit_code_says_so(cli, store):
    cli.fail_on = {2}
    code = generate.main(["a fox", "--seed", "1", "--grid-steps", "6,8,10", *SIZE, "-q"])
    assert code == 1
    assert [r.steps for r in cli.requests] == [6, 8, 10]
    assert sorted(r.steps for r in store.list_images()[0]) == [6, 10]


def test_resume_skips_what_the_gallery_holds(cli, store):
    assert generate.main(["a fox", "--seed", "3", "--grid-steps", "6", *SIZE, "-q"]) == 0
    code = generate.main(
        ["a fox", "--seed", "3", "--grid-steps", "6,8", "--resume", *SIZE, "-q"]
    )
    assert code == 0
    assert [r.steps for r in cli.requests] == [6, 8]


def _held_gallery(store, monkeypatch, seconds, *, release=None):
    """Another process's long hold - a browser bundle export - beginning as
    the first image is saved, past a shortened SESSION_WAIT."""
    import threading

    from backend import gallery_lock

    monkeypatch.setattr(gallery_lock, "SESSION_WAIT", 0.2)
    started = threading.Event()

    def hold():
        with gallery_lock.hold(store.settings.db_path):
            started.set()
            if release is None:
                threading.Event().wait(seconds)
            else:
                release.wait(30)

    holder = threading.Thread(target=hold, daemon=True)
    holder.start()
    assert started.wait(30)
    return holder


def test_a_save_refused_by_a_busy_gallery_waits_rather_than_ending_the_night(
    cli, store, monkeypatch, capsys
):
    # The server's job worker retries a GalleryBusy save; the CLI lost the
    # rendered image and every cell after it, returning 1 with nothing saved.
    real_save = storage.save_image
    holders = []
    import threading
    from backend import gallery_lock
    release = threading.Event()

    def save_after_a_hold(*args, **kwargs):
        if not holders:
            holders.append(_held_gallery(store, monkeypatch, None, release=release))
        try:
            return real_save(*args, **kwargs)
        except gallery_lock.GalleryBusy:
            # Release only after the real reservation refuses. Encoding or a
            # busy runner cannot consume a fixed hold before the save arrives.
            release.set()
            raise

    monkeypatch.setattr(storage, "save_image", save_after_a_hold)
    try:
        assert generate.main(["a fox", "--seed", "7", "--runs", "3", *SIZE]) == 0
    finally:
        release.set()
        if holders:
            holders[0].join(30)
    assert store.list_images()[1] == 3
    err = capsys.readouterr().err
    assert err.count("gallery busy in another process; still waiting to save") == 1
    holders[0].join(30)


def test_resume_against_a_busy_gallery_says_so_without_a_traceback(cli, store, monkeypatch, capsys):
    holder = _held_gallery(store, monkeypatch, 0.8)
    code = generate.main(["a fox", "--seed", "3", "--grid-steps", "6,8", "--resume", *SIZE, "-q"])
    assert code == 1 and cli.requests == []
    assert "--resume: another AuraDream process is using the gallery" in capsys.readouterr().err
    holder.join(30)


def test_a_seed_list_runs_the_grid_at_exactly_those_seeds(cli, store, capsys):
    code = generate.main(["a fox", "--seed-list", "4471,8823", "--grid-steps", "6,8", *SIZE, "--dry-run"])
    assert code == 0
    out = capsys.readouterr().out
    assert "seeds    : 4471, 8823  (listed)" in out and "2 listed seeds" in out
    assert generate.main(["a fox", "--seed-list", "4471,8823", "--grid-steps", "6", *SIZE, "-q"]) == 0
    assert cli.seeds == [4471, 8823]
    # Resume needs no --seed when the seeds are listed.
    assert generate.main(["a fox", "--seed-list", "4471,8823", "--grid-steps", "6", "--resume", *SIZE, "-q"]) == 0
    assert cli.seeds == [4471, 8823]  # nothing ran the second time
    with pytest.raises(SystemExit):
        generate.main(["a fox", "--seed-list", "1,2", "--grid-seeds", "3"])


def test_from_image_reads_the_pngs_own_record(cli, store, capsys, monkeypatch):
    # The PNG's metadata was write-only: starting from an image you already
    # have cost a browser trip and six numbers retyped by hand.
    monkeypatch.delenv("AURADREAM_MODEL_ID", raising=False)
    assert generate.main([
        "a fox in fog", "-n", "blurry", "--seed", "7", "--steps", "6", "--cfg", "0.5",
        "--mu", "1.3", *SIZE, "-q",
    ]) == 0
    path = capsys.readouterr().out.strip().split("  seed ")[0]
    assert path.endswith(".png")

    assert generate.main(["--from-image", path, "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "prompt   : a fox in fog" in out
    assert "negative : blurry" in out
    assert "size     : 256x256" in out
    assert "sampling : 6 steps, CFG 0.5, mu 1.3" in out
    assert "seed     : 7" in out
    assert f"from     : {path}" in out and "job " in out
    # The checkpoint travels too - a Turbo PNG must not render on FLUX while
    # claiming to reproduce - which is why the PNG is read before the flags
    # reach the environment.
    import os

    assert os.environ["AURADREAM_MODEL_ID"] == store.settings.model_id
    # An explicit flag still wins over the record.
    assert generate.main(["--from-image", path, "--steps", "9", "--aspect", "16:9", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "sampling : 9 steps" in out and "size     : 1360x768" in out


def test_true_cfg_is_a_flag_where_the_checkpoint_keeps_it_apart(cli, store, monkeypatch, capsys):
    from backend import config

    flux = dataclasses.replace(store.settings, model_id="black-forest-labs/FLUX.1-Krea-dev")
    monkeypatch.setattr(config, "settings", flux)
    monkeypatch.setattr(storage, "settings", flux)
    # The fake stands in for FluxPipeline's shape, as the profile predicts it.
    cli.cfg_threshold, cli.true_cfg_supported = 1.0, True
    # On FLUX.1 the negative prompt needs --true-cfg; --cfg is the distilled
    # guidance value and has no say.
    assert generate.main(["a fox", "-n", "blurry", "--cfg", "3.5", "--dry-run", *SIZE]) == 0
    out = capsys.readouterr().out
    assert "[ignored: True CFG is at or below 1 - set --true-cfg]" in out
    assert generate.main(["a fox", "-n", "blurry", "--true-cfg", "1.5", "--dry-run", *SIZE]) == 0
    out = capsys.readouterr().out
    assert "negative : blurry\n" in out and "true CFG 1.5" in out
    # Rendered, the record carries the real scale and --from-image reads it back.
    assert generate.main(["a fox", "-n", "blurry", "--true-cfg", "1.5", "--seed", "3", *SIZE, "-q"]) == 0
    path = capsys.readouterr().out.strip().split("  seed ")[0]
    assert cli.requests[-1].true_cfg == 1.5 and cli.requests[-1].negative_prompt == "blurry"
    assert store.list_images()[0][0].true_cfg == 1.5
    assert generate.main(["--from-image", path, "--dry-run"]) == 0
    assert "true CFG 1.5" in capsys.readouterr().out

    # Where --cfg is real CFG already the flag is ignored and says so.
    turbo = dataclasses.replace(store.settings, model_id="krea/Krea-2-Turbo")
    monkeypatch.setattr(config, "settings", turbo)
    monkeypatch.setattr(storage, "settings", turbo)
    cli.cfg_threshold, cli.true_cfg_supported = 0.0, False
    assert generate.main(["a fox", "--true-cfg", "3", "--dry-run", *SIZE]) == 0
    assert "true cfg : 3  [ignored" in capsys.readouterr().out


def test_a_dry_run_warns_about_cells_that_render_the_same_image(cli, store, capsys):
    # A negative-prompt variable under a CFG that never clears the threshold:
    # the cells differ on paper and not in pixels, and the warning is the
    # cheapest place to find out.
    cli.cfg_threshold = 1.0
    assert generate.main([
        "a fox", "-n", "{avoid}", "--grid-prompt", "avoid = blurry | dark | noisy",
        "--cfg", "0.5", "--seed", "1", "--dry-run", *SIZE,
    ]) == 0
    assert "WARNING  : 2 of 3 image(s) would be identical" in capsys.readouterr().out


def test_a_mu_the_checkpoint_cannot_take_is_reported_as_ignored(cli, store, capsys):
    # applied() drops it and the row records none, so the header must not
    # print it as though it ran - as a dropped negative prompt is marked.
    assert generate.main(["a fox", "--mu", "1.3", "--dry-run", *SIZE]) == 0
    out = capsys.readouterr().out
    assert "mu 1.3\n" in out and "takes no Mu" not in out
    cli.mu_supported = False
    assert generate.main(["a fox", "--mu", "1.3", "--dry-run", *SIZE]) == 0
    assert "mu 1.3  [ignored: this checkpoint takes no Mu]" in capsys.readouterr().out
    assert generate.main(["a fox", "--dry-run", *SIZE]) == 0
    assert "takes no Mu" not in capsys.readouterr().out
    # A Mu sweep there: every cell is the same image, and the axis and the
    # warning both name Mu as the reason.
    assert generate.main(["a fox", "--grid-mu", "1,1.5,2", "--seed", "1", "--dry-run", *SIZE]) == 0
    out = capsys.readouterr().out
    assert "1, 1.5, 2  [ignored: this checkpoint takes no Mu]" in out
    assert "2 of 3 image(s) would be identical" in out and "a Mu where it takes none" in out


def test_from_image_refuses_a_file_without_the_record(cli, tmp_path):
    from PIL import Image

    plain = tmp_path / "plain.png"
    Image.new("RGB", (8, 8)).save(plain)
    with pytest.raises(SystemExit) as exc:
        generate.main(["--from-image", str(plain), "--dry-run"])
    assert exc.value.code == 2
    with pytest.raises(SystemExit) as exc:
        generate.main(["--dry-run"])  # neither a prompt nor an image
    assert exc.value.code == 2


def test_from_image_refuses_a_record_that_is_not_one(cli, tmp_path, capsys):
    # Through png_settings, which the page's Load settings from PNG shares: a
    # record that is JSON but no object is an argument error, not a traceback.
    from PIL import Image, PngImagePlugin

    info = PngImagePlugin.PngInfo()
    info.add_text("auradream", "[1, 2]")
    odd = tmp_path / "odd.png"
    Image.new("RGB", (8, 8)).save(odd, pnginfo=info)
    with pytest.raises(SystemExit) as exc:
        generate.main(["--from-image", str(odd), "--dry-run"])
    assert exc.value.code == 2
    assert "is not a settings record" in capsys.readouterr().err


def test_a_server_holding_the_gpu_is_refused_with_its_own_code(cli, store, monkeypatch, capsys):
    # A second copy of the weights beside a server's resident copy is an OOM
    # after a multi-minute load. Advisory, after the dry-run guard, exit 4.
    monkeypatch.setattr(
        generate, "_server_holds_gpu", lambda host, port, timeout=2.0: "krea/Krea-2-Turbo (ready)"
    )
    assert generate.main(["a fox", *SIZE, "--dry-run"]) == 0  # a dry run touches nothing
    assert generate.main(["a fox", *SIZE, "-q"]) == 4
    assert "Krea-2-Turbo" in capsys.readouterr().err and cli.requests == []
    assert generate.main(["a fox", *SIZE, "-q", "--ignore-server"]) == 0
    assert len(cli.requests) == 1


def test_the_probe_tells_no_server_from_a_busy_one(monkeypatch):
    import urllib.error

    from backend import server_probe

    def refused(url, passcode=None, timeout=None):
        raise urllib.error.URLError(ConnectionRefusedError(111, "refused"))

    monkeypatch.setattr(server_probe, "status_json", refused)
    assert generate._server_holds_gpu("127.0.0.1", 7860) is None

    def slow(url, passcode=None, timeout=None):
        raise TimeoutError("timed out")

    monkeypatch.setattr(server_probe, "status_json", slow)
    assert "did not answer" in generate._server_holds_gpu("127.0.0.1", 7860)

    monkeypatch.setattr(
        server_probe, "status_json",
        lambda url, passcode=None, timeout=None: {"state": "unloaded", "model_id": "m"},
    )
    assert generate._server_holds_gpu("0.0.0.0", 7860) is None
    monkeypatch.setattr(
        server_probe, "status_json",
        lambda url, passcode=None, timeout=None: {"state": "loading", "model_id": "m"},
    )
    assert generate._server_holds_gpu("127.0.0.1", 7860) == "m (loading)"


def test_the_probe_allows_the_windows_closed_port_refusal_to_arrive(monkeypatch):
    import urllib.error
    from backend import server_probe

    observed = []

    def refused(url, passcode=None, timeout=None):
        observed.append(timeout)
        # The native Windows probe took about 2.03 s to receive WSAECONNREFUSED.
        # Model the result without sleeping or racing CI's clock.
        if timeout < 2.05:
            raise urllib.error.URLError(TimeoutError("timed out"))
        raise urllib.error.URLError(ConnectionRefusedError(10061, "refused"))

    monkeypatch.setattr(server_probe, "status_json", refused)
    assert generate._server_holds_gpu("127.0.0.1", 7992) is None
    assert observed == [5.0]


@pytest.mark.parametrize("state, expected", [
    ("unloaded", None), ("ready", "m (ready)"), ("loading", "m (loading)"),
])
def test_the_longer_probe_keeps_loaded_and_unloaded_server_verdicts(monkeypatch, state, expected):
    from backend import server_probe

    def answer(url, passcode=None, timeout=None):
        assert timeout == 5.0
        return {"state": state, "model_id": "m"}

    monkeypatch.setattr(server_probe, "status_json", answer)
    assert generate._server_holds_gpu("127.0.0.1", 7992) == expected


@pytest.mark.parametrize("error", [
    TimeoutError("timed out"), OSError("unavailable"), ValueError("invalid status JSON"),
])
def test_the_longer_probe_still_refuses_timeout_and_unknown_status(monkeypatch, error):
    from backend import server_probe

    def refused(url, passcode=None, timeout=None):
        assert timeout == 5.0
        raise error

    monkeypatch.setattr(server_probe, "status_json", refused)
    assert "did not answer" in generate._server_holds_gpu("127.0.0.1", 7992)


def test_the_probe_handles_non_dict_status_and_invalid_passcode(monkeypatch):
    from backend import server_probe

    monkeypatch.setattr(
        server_probe, "status_json",
        lambda url, passcode=None, timeout=None: ["unexpected"],
    )
    assert "did not answer" in generate._server_holds_gpu("127.0.0.1", 7992)

    def bad_passcode(url, passcode=None, timeout=None):
        raise ValueError(f"{server_probe.PASSCODE_VARIABLE} holds a control character")

    monkeypatch.setattr(server_probe, "status_json", bad_passcode)
    with pytest.raises(ValueError, match="control character"):
        generate._server_holds_gpu("127.0.0.1", 7992)


@pytest.mark.parametrize("status", [401, 429])
def test_the_longer_probe_passes_its_budget_through_passcode_refusals(monkeypatch, status):
    from backend import server_probe

    calls = []

    def checked(url, passcode=None, timeout=None):
        calls.append(timeout)
        raise server_probe.PasscodeRefused(status, sent=True)

    monkeypatch.setattr(server_probe, "status_json", checked)
    with pytest.raises(server_probe.PasscodeRefused) as refused:
        generate._server_holds_gpu("127.0.0.1", 7992)
    assert refused.value.status == status and calls == [5.0]


def test_the_cli_card_probe_does_not_redirect_an_authenticated_request(monkeypatch):
    from tests.helpers.passcode_stub import AskingServer

    secret = "correct-horse-battery"
    elsewhere = AskingServer(None, {"/api/status": {"state": "unloaded", "model_id": "elsewhere"}})
    server = AskingServer(secret, {"/api/status": (307, {"Location": elsewhere.url + "api/status"})})
    try:
        monkeypatch.setenv("AURADREAM_PASSCODE", secret)
        assert "did not answer" in generate._server_holds_gpu("127.0.0.1", server.port)
        assert server.requests == [("GET", "/api/status", False), ("GET", "/api/status", True)]
        assert elsewhere.requests == []
    finally:
        server.close()
        elsewhere.close()


def test_the_probe_asks_a_server_that_wants_a_passcode_with_this_environments(monkeypatch):
    from backend import server_probe
    from tests.helpers.passcode_stub import AskingServer

    secret = "correct-horse-battery"
    server = AskingServer(secret, {"/api/status": {"state": "ready", "model_id": "m"}})
    try:
        monkeypatch.delenv("AURADREAM_PASSCODE", raising=False)
        with pytest.raises(server_probe.PasscodeRefused) as missing:
            generate._server_holds_gpu("127.0.0.1", server.port)
        assert (missing.value.status, missing.value.sent) == (401, False)
        # Never a header to a server that has not asked for one.
        assert all(not carried for _, _, carried in server.requests)

        monkeypatch.setenv("AURADREAM_PASSCODE", secret)
        assert generate._server_holds_gpu("0.0.0.0", server.port) == "m (ready)"
        server.locked = True
        with pytest.raises(server_probe.PasscodeRefused) as locked:
            generate._server_holds_gpu("127.0.0.1", server.port)
        assert locked.value.status == 429

        server.passcode = None                       # a server that asks for nothing
        del server.requests[:]
        assert generate._server_holds_gpu("127.0.0.1", server.port) == "m (ready)"
        assert server.requests == [("GET", "/api/status", False)]
    finally:
        server.close()


def test_a_server_that_would_not_say_is_refused_in_its_own_words(cli, store, monkeypatch, capsys):
    # Not a server that is down (which would load beside it), nor one that
    # holds a checkpoint: what it holds could not be asked.
    from backend import server_probe

    secret = "correct-horse-battery"
    monkeypatch.setenv("AURADREAM_PASSCODE", secret)

    def refuses(host, port, timeout=2.0):
        raise server_probe.PasscodeRefused(401, sent=True)

    monkeypatch.setattr(generate, "_server_holds_gpu", refuses)
    assert generate.main(["a fox", *SIZE, "--dry-run"]) == 0
    assert generate.main(["a fox", *SIZE, "-q"]) == 4
    said = capsys.readouterr()
    assert "did not accept the passcode in AURADREAM_PASSCODE, so whether it holds a checkpoint" in said.err
    assert "Or pass --ignore-server." in said.err and "holds a checkpoint on the GPU could not be asked" in said.err
    assert secret not in said.err + said.out and cli.requests == []
    assert generate.main(["a fox", *SIZE, "-q", "--ignore-server"]) == 0


def test_a_budget_stops_the_cli_between_cells(cli, store, capsys):
    cli.step_seconds = 0.02
    code = generate.main(
        ["a fox", "--seed", "1", "--steps", "5", "--grid-steps", "5,6,7,8", "--budget", str(0.05 / 60), *SIZE]
    )
    assert code == 130
    err = capsys.readouterr().err
    assert "time budget" in err and "--resume" in err
    assert 1 <= len(cli.requests) < 4
    assert store.list_images()[1] == len(cli.requests)


def test_mu_and_no_mu_are_exclusive(cli):
    with pytest.raises(SystemExit) as exc:
        generate.main(["a fox", "--mu", "1.15", "--no-mu"])
    assert exc.value.code == 2


def test_a_bad_axis_prints_one_line(cli, capsys):
    assert generate.main(["a fox", "--grid-steps", "90-120x10", *SIZE]) == 2
    err = capsys.readouterr().err.strip()
    assert err.startswith("Steps: 110 is above 100") and "\n" not in err


def test_a_batch_past_the_budget_names_the_flag_to_use(cli, capsys):
    # The command line's words: --runs for a plain sweep, a smaller --batch
    # on a grid, which refuses --runs.
    big = ["--width", "1440", "--height", "1440", "--batch", "12"]
    assert generate.main(["a fox", *big]) == 2
    assert "use --runs instead of --batch" in capsys.readouterr().err
    assert generate.main(["a fox", *big, "--grid-steps", "6,8"]) == 2
    assert "lower --batch: a grid runs its seeds one batch at a time" in capsys.readouterr().err


def test_durations_have_an_hours_branch():
    assert generate._duration(45) == "45s"
    assert generate._duration(150) == "2m30s"
    assert generate._duration(4 * 3600 + 12 * 60 + 30) == "4h12m"


# --------------------------------------------------------- conditioning flags


def test_a_reference_is_refused_before_the_load(cli, store, capsys):
    # The same refusal the server makes at submit: a night that renders every
    # cell as plain text-to-image because the pipeline ignores `image` looks
    # like a success, and by morning it is one.
    code = generate.main(["a fox", "--reference", "1", *SIZE])
    assert code == 2 and cli.loads == 0
    assert "takes no reference images" in capsys.readouterr().err


def test_a_reference_that_is_not_in_the_gallery_is_named(cli, store, monkeypatch, capsys):
    monkeypatch.setattr(
        generate, "_project", project_claiming(generate, "black-forest-labs/FLUX.2-klein-4B")
    )
    code = generate.main(["a fox", "--reference", "4242", *SIZE])
    assert code == 2 and cli.loads == 0
    assert "no gallery image with id 4242" in capsys.readouterr().err


def test_an_adapter_that_is_not_there_is_refused_before_the_load(cli, store, capsys, tmp_path):
    from backend import loras

    code = generate.main(["a fox", "--lora", "missing.safetensors", *SIZE])
    assert code == 2 and cli.loads == 0
    err = capsys.readouterr().err
    assert "no LoRA named" in err and str(loras.settings.loras_dir) in err


def test_an_adapter_for_another_checkpoint_is_refused_before_the_load(cli, store, capsys, lora_dir):
    cli.lora_mismatches = {"style.safetensors": "style.safetensors attaches to 494 modules X has not got"}
    code = generate.main(["a fox", "--lora", "style.safetensors", *SIZE])
    assert code == 2 and cli.loads == 0
    assert "494 modules X has not got" in capsys.readouterr().err
    assert generate.main(["a fox", "--lora", "other.safetensors", "--dry-run", *SIZE]) == 0


def test_a_weight_sweep_needs_an_adapter(cli, store):
    with pytest.raises(SystemExit) as raised:
        generate.main(["a fox", "--grid-lora-scale", "0,1", *SIZE])
    assert raised.value.code == 2


def test_from_image_carries_the_conditioning_it_recorded(cli, store, monkeypatch, capsys, lora_dir):
    from PIL import Image

    from backend.schemas import GenerateRequest

    def keep(**extra):
        return store.save_image(
            Image.new("RGB", (256, 256)),
            GenerateRequest(prompt="a fox", width=256, height=256, **extra),
            seed=11, duration_ms=10, model_id="black-forest-labs/FLUX.2-klein-4B",
        )

    source = keep()  # the image the second one was conditioned on
    record = keep(reference=[source.id], lora="style.safetensors", lora_scale=0.4)
    monkeypatch.setattr(
        generate, "_project", project_claiming(generate, "black-forest-labs/FLUX.2-klein-4B")
    )
    path = str(store.settings.outputs_dir / record.filename)
    # A dry run, so nothing loads: what is being checked is that the flags the
    # PNG fills in are the whole reproduction set, adapter and references too.
    assert generate.main(["--from-image", path, "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert f"reference: {source.id}" in out
    assert "lora     : style.safetensors @ 0.4" in out

    # An explicit flag still wins over the file - and the recorded weight goes
    # with the recorded adapter, since it is that adapter's number.
    assert generate.main(["--from-image", path, "--dry-run", "--lora", "other.safetensors"]) == 0
    assert "lora     : other.safetensors @ 1" in capsys.readouterr().out


def test_from_image_carries_the_variables_while_the_prompt_is_the_images(cli, store, capsys):
    # A comparison version's name lives in its variables alone, and a `{var}`
    # grid's assignment is what its sheet lays out: a reproduction that
    # dropped them filed the new image as an unnamed prompt.
    import json
    from pathlib import Path

    from PIL import Image

    from backend import grid
    from backend.schemas import GenerateRequest

    def made(*argv):
        """What each new image recorded, on its row and in its PNG's chunk."""
        assert generate.main([*argv, "-q"]) == 0
        paths = [line.split("  seed ")[0] for line in capsys.readouterr().out.splitlines()]
        rows = {r.filename: r for r in store.list_images()[0]}
        recorded = []
        for path in paths:
            with Image.open(path) as png:
                chunk = json.loads(png.info["auradream"])["variables"]
            row = rows[Path(path).name]
            assert chunk == row.variables  # the PNG's own record, for a reindex
            recorded.append((row.prompt, row.variables))
        return paths, recorded

    (small, _), recorded = made(
        "a {size} cat", "-n", "blurry", "--grid-prompt", "size = small | large", "--seed", "5", *SIZE
    )
    assert recorded[0] == ("a small cat", {"size": "small"})
    assert made("--from-image", small, "--width", "512", "--height", "512")[1] == [
        ("a small cat", {"size": "small"})
    ]
    # Retyped, the pair is still the image's; changed, either half is another
    # text, which a label would misname - a variable may fill the negative.
    assert made("--from-image", small, "a small cat", "-n", "blurry")[1] == [
        ("a small cat", {"size": "small"})
    ]
    assert made("--from-image", small, "a large cat")[1] == [("a large cat", None)]
    assert made("--from-image", small, "-n", "noisy")[1] == [("a small cat", None)]
    # Every cell of a sweep carries them, and names them in the log as the
    # grid's own cells did.
    assert made("--from-image", small, "--grid-steps", "6,8")[1] == [
        ("a small cat", {"size": "small"})
    ] * 2
    assert generate.main(["--from-image", small, "--grid-steps", "6,8"]) == 0
    out = capsys.readouterr().out
    assert "size=small, 6 steps" in out and "size=small, 8 steps" in out

    # A comparison's version is taken verbatim, as the grid took it: its
    # `{word}` is text, not a placeholder with no values.
    version = store.save_image(
        Image.new("RGB", (256, 256)),
        GenerateRequest(prompt="a sign reading {word}", width=256, height=256),
        seed=9, duration_ms=10, model_id=store.settings.model_id,
        variables={grid.VARIANT: "rewrite"},
    )
    path = str(store.settings.outputs_dir / version.filename)
    assert made("--from-image", path, "--grid-steps", "6,8")[1] == [
        ("a sign reading {word}", {grid.VARIANT: "rewrite"})
    ] * 2
    assert generate.main(["--from-image", path, "--grid-steps", "6,8", "--dry-run"]) == 0
    assert "prompt   : a sign reading {word}" in capsys.readouterr().out
    # `--grid-prompt` is a prompt axis of its own, and names its own cells.
    assert made("--from-image", path, "--grid-prompt", "word = open | shut")[1] == [
        ("a sign reading open", {"word": "open"}),
        ("a sign reading shut", {"word": "shut"}),
    ]
    # A blank one is no axis, and ends nothing.
    assert made("--from-image", path, "--grid-prompt", "")[1] == [
        ("a sign reading {word}", {grid.VARIANT: "rewrite"})
    ]

    # A user's own grid may name its variable `variant` too. `none` records an
    # empty value and this one is past a label's 40 characters: no label a
    # comparison could have recorded, so each is an assignment, carried as one.
    long = "an extremely fluffy, long-haired orange tabby"
    (bare, spelled), _ = made(
        "a {variant} cat", "--grid-prompt", f"variant = none | {long}", "--seed", "5", *SIZE
    )
    assert made("--from-image", bare)[1] == [("a cat", {grid.VARIANT: ""})]
    assert made("--from-image", spelled)[1] == [(f"a {long} cat", {grid.VARIANT: long})]


@pytest.mark.parametrize("model_id,words", [
    ("black-forest-labs/FLUX.1-Kontext-dev", "does not run instruction edits"),
    ("BLACK-FOREST-LABS/flux.1-kontext-dev", "does not run instruction edits"),
    ("Qwen/Qwen-Image-Edit", "it has no recipe"),
])
def test_cli_refuses_kontext_before_backend_import(monkeypatch, capsys, model_id, words):
    # The command line renders from text: an edit-only checkpoint is refused
    # before the project, the backend or a gallery file is touched.
    def forbidden(*_args, **_kwargs):
        pytest.fail("an edit-only checkpoint reached the project or the backend")

    monkeypatch.setenv("AURADREAM_MODEL_ID", os.environ.get("AURADREAM_MODEL_ID", ""))
    monkeypatch.setattr(generate, "_project", forbidden)
    monkeypatch.setattr(backends, "get_backend", forbidden)
    assert generate.main(["a fox", "--model", model_id, *SIZE]) == 2
    assert words in capsys.readouterr().err
