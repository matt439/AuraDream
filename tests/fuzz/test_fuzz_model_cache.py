"""Deterministic fuzz tests for `backend/model_cache_plan.py` and `backend/model_cache_delete.py`.

Exercises randomized isolated Hugging Face cache graphs under `tmp_path`:
- Shared repositories, `@selector` entries, multiple revisions/snapshots, refs
  (including nested `refs/pr/*`), blobs referenced by multiple entries, dangling
  refs, missing blobs, unexpected extra files, nested directories, `.no_exist`
  notes, and link/relative escapes (junctions on Windows, symlinks when allowed).
- Invariants:
  1. Planning never mutates disk.
  2. Deleting an entry with a present sharer preserves every file selected by
     that sharer (on-disk, other-revision, or `PlanContext` sharers).
  3. Inside a shared repository, emptied revision refs unlink before snapshot
     entries, and snapshot entries unlink before blobs.
  4. Never plans or deletes paths lexically outside the cache directory.
  5. Touching a repository between plan and delete causes a clean refusal with
     no mutation.
"""
from __future__ import annotations

import hashlib
import os
import random
import sys
from dataclasses import dataclass, field
from pathlib import Path

import huggingface_hub
import huggingface_hub.constants as hf_constants
import pytest
from huggingface_hub.utils._cache_manager import (
    CachedFileInfo,
    CachedRepoInfo,
    CachedRevisionInfo,
    HFCacheInfo,
)

from backend import (
    launch,
    model_cache_delete as delete,
    model_cache_plan as plan_mod,
    model_cache_storage,
    model_info,
    prompt_encoding,
)
from backend.encoder_table import TokenizerSource
from backend.refusal_codes import MODEL_CACHE_CHANGED, MODEL_DELETE_BUSY, MODEL_DELETE_HELD, MODEL_DOWNLOADING
from tests.helpers.model_cache_fixtures import link_folder, symlinks_work, tree_state

REPO_PREFIX = "models--"


def _repo_folder(hub: Path, repo_id: str) -> Path:
    return hub / (REPO_PREFIX + repo_id.replace("/", "--"))


def _commit(rng: random.Random) -> str:
    return f"{rng.getrandbits(160):040x}"


def _norm(path: Path | str) -> str:
    return os.path.normcase(os.path.abspath(str(path)))


def _is_inside(path: Path | str, root: Path | str) -> bool:
    p = _norm(path)
    r = _norm(root)
    try:
        return p != r and os.path.commonpath([p, r]) == r
    except ValueError:
        return False


def _setup_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path, Path, Path]:
    home = tmp_path / "hf-home"
    hub = home / "hub"
    converted = home / "auradream" / "converted"
    outside = tmp_path / "outside-sentinel"
    hub.mkdir(parents=True)
    converted.mkdir(parents=True)
    outside.mkdir(parents=True)
    (outside / "keep.txt").write_bytes(b"sentinel-must-survive")
    monkeypatch.setenv("HF_HOME", str(home))
    monkeypatch.setenv("HF_HUB_CACHE", str(hub))
    monkeypatch.setattr(hf_constants, "HF_HOME", str(home))
    monkeypatch.setattr(hf_constants, "HF_HUB_CACHE", str(hub))
    monkeypatch.setattr(prompt_encoding, "_running", set())
    return home, hub, converted, outside


def _install_catalogue(
    monkeypatch: pytest.MonkeyPatch,
    checkpoints: list[launch.Checkpoint],
    references: dict,
) -> None:
    tup = tuple(checkpoints)
    monkeypatch.setattr(launch, "CHECKPOINTS", tup)
    monkeypatch.setattr(model_info, "CHECKPOINTS", tup)
    monkeypatch.setattr(model_info, "download_references", lambda: references)
    model_info.invalidate_cache_facts()


@dataclass
class _SyntheticGraph:
    hub: Path
    checkpoints: list[launch.Checkpoint]
    references: dict
    # model_id -> list of (repo_id, commit, [file_rel_paths])
    recipes: dict[str, list[tuple[str, str, list[str]]]]
    # model_id -> set of (repo_id, commit, file_rel_path) actually planted on disk
    planted: dict[str, set[tuple[str, str, str]]] = field(default_factory=dict)
    # (repo_id, commit, file_rel_path) -> (entry_path, blob_path, content)
    files: dict[tuple[str, str, str], tuple[Path, Path, bytes]] = field(default_factory=dict)
    # repo_id -> {commit: set(ref_names)}
    refs: dict[str, dict[str, set[str]]] = field(default_factory=dict)
    # repo_id -> set(dangling_ref_names)
    dangling_refs: dict[str, set[str]] = field(default_factory=dict)
    # repo_id -> list[Path] extra unexpected files
    extras: dict[str, list[Path]] = field(default_factory=dict)
    # All unique repos in the graph
    repos: list[str] = field(default_factory=list)


def _build_graph(
    rng: random.Random,
    hub: Path,
    *,
    num_models: int = 4,
    num_repos: int = 3,
    blob_mode: bool = False,
    allow_dangling_refs: bool = False,
    allow_extras: bool = True,
    allow_notes: bool = True,
    allow_selector: bool = True,
    allow_missing_blobs: bool = False,
) -> _SyntheticGraph:
    repos = [f"org{i}/repo{i}" for i in range(num_repos)]
    commits_by_repo = {repo: [_commit(rng) for _ in range(rng.randint(1, 3))] for repo in repos}
    file_pool = [
        "model_index.json",
        "config.json",
        "weights/model.safetensors",
        "weights/nested/dir/shard-001.safetensors",
        "weights/nested/dir/shard-002.safetensors",
        "tokenizer/tokenizer.json",
        "tokenizer/vocab/merges.txt",
        "text_encoder/config.json",
    ]

    # Build models (some optionally sharing a repo via `@selector`).
    checkpoints: list[launch.Checkpoint] = []
    model_ids: list[str] = []
    for m in range(num_models):
        if allow_selector and m == num_models - 1 and num_repos >= 1:
            mid = f"{repos[0]}@variant-b"
        else:
            mid = f"model{m}/ckpt{m}"
        model_ids.append(mid)
        checkpoints.append(launch.Checkpoint(name=f"Model {m}", repo=mid, gate="open"))

    # Assign sources & files to each model with deliberate overlap.
    sources: dict[str, dict] = {}
    models_ref: dict[str, dict] = {}
    recipes: dict[str, list[tuple[str, str, list[str]]]] = {}

    for m, mid in enumerate(model_ids):
        if "@" in mid:
            chosen_repos = [mid.split("@", 1)[0]]
        else:
            k = rng.randint(1, min(2, len(repos)))
            # Always let models overlap on repo0 frequently.
            chosen_repos = [repos[0]] if rng.random() < 0.75 else []
            for r in rng.sample(repos, k):
                if r not in chosen_repos:
                    chosen_repos.append(r)
        model_sources = []
        model_recipes: list[tuple[str, str, list[str]]] = []
        for repo in chosen_repos:
            commit = rng.choice(commits_by_repo[repo])
            count = rng.randint(1, min(4, len(file_pool)))
            selected = sorted(rng.sample(file_pool, count))
            src_key = f"{repo}@{commit[:8]}-{m}"
            sources[src_key] = {
                "repo_id": repo,
                "revision": commit,
                "commit": commit,
                "files": {name: 1 for name in selected},
                "indexes": {},
            }
            model_sources.append({"source": src_key, "files": selected})
            model_recipes.append((repo, commit, selected))
        models_ref[mid] = {"kind": "pipeline", "sources": model_sources}
        recipes[mid] = model_recipes

    graph = _SyntheticGraph(
        hub=hub,
        checkpoints=checkpoints,
        references={"observed_at": "2026-12-25", "models": models_ref, "sources": sources},
        recipes=recipes,
        repos=repos,
    )

    # Create a small content pool so blobs are genuinely shared across entries/revisions.
    content_pool = [
        f"shared-payload-{i}-{rng.randint(0, 999)}".encode()
        for i in range(max(2, rng.randint(2, 5)))
    ]

    # Plant files on disk (subset of models, or all).
    active_models = [mid for mid in model_ids if rng.random() < 0.85] or [model_ids[0]]
    for mid in active_models:
        planted_set: set[tuple[str, str, str]] = set()
        for repo, commit, selected in recipes[mid]:
            folder = _repo_folder(hub, repo)
            for name in selected:
                key = (repo, commit, name)
                if key in graph.files:
                    planted_set.add(key)
                    continue
                content = rng.choice(content_pool)
                entry = folder / "snapshots" / commit / name
                entry.parent.mkdir(parents=True, exist_ok=True)
                if blob_mode:
                    digest = hashlib.sha256(content).hexdigest()
                    blob = folder / "blobs" / digest
                    blob.parent.mkdir(parents=True, exist_ok=True)
                    if not (allow_missing_blobs and rng.random() < 0.12):
                        if not blob.exists():
                            blob.write_bytes(content)
                    entry.write_bytes(content)
                else:
                    blob = entry
                    entry.write_bytes(content)
                graph.files[key] = (entry, blob, content)
                planted_set.add(key)
            # Plant refs for this commit (sometimes nested refs/pr/1), keeping
            # `graph.refs` consistent with what is actually on disk when a ref
            # name is overwritten by another commit.
            if rng.random() < 0.7:
                ref_name = rng.choice(["main", "stable", "refs/pr/1", "branches/dev"])
                ref_path = folder / "refs" / ref_name
                ref_path.parent.mkdir(parents=True, exist_ok=True)
                ref_path.write_text(commit, encoding="utf-8")
                repo_refs = graph.refs.setdefault(repo, {})
                for old_names in repo_refs.values():
                    old_names.discard(ref_name)
                repo_refs.setdefault(commit, set()).add(ref_name)
            # Optional .no_exist note.
            if allow_notes and rng.random() < 0.4:
                note = folder / ".no_exist" / commit / "missing.safetensors"
                note.parent.mkdir(parents=True, exist_ok=True)
                note.write_bytes(b"")
        graph.planted[mid] = planted_set

    # Optional extra unexpected files, nested dirs, orphan blobs, dangling refs.
    if allow_extras:
        for repo in repos:
            folder = _repo_folder(hub, repo)
            if not folder.exists():
                continue
            if rng.random() < 0.4:
                orphan = folder / "blobs" / f"orphan-{rng.randint(0, 9999)}"
                orphan.parent.mkdir(parents=True, exist_ok=True)
                orphan.write_bytes(b"orphan-blob")
                graph.extras.setdefault(repo, []).append(orphan)
            if rng.random() < 0.4 and repo in graph.refs:
                commit = rng.choice(list(graph.refs[repo]))
                extra = folder / "snapshots" / commit / "extra" / "nested" / "notes.txt"
                extra.parent.mkdir(parents=True, exist_ok=True)
                extra.write_bytes(b"extra-unreferenced")
                graph.extras.setdefault(repo, []).append(extra)
                # Update graph.files? Leave unrecorded in recipes so it is unreferenced.
    if allow_dangling_refs:
        for repo in repos:
            folder = _repo_folder(hub, repo)
            if folder.exists() and rng.random() < 0.5:
                dref = folder / "refs" / "dangling-ref"
                dref.parent.mkdir(parents=True, exist_ok=True)
                dref.write_text("f" * 40, encoding="utf-8")
                graph.dangling_refs.setdefault(repo, set()).add("dangling-ref")

    return graph


def _fake_scan_cache_dir(graph: _SyntheticGraph):
    """Build a deterministic `scan_cache_dir` returning real files with separate
    `file_path` (snapshot entry) and `blob_path` (`blobs/<sha256>`), enabling
    shared-blob testing even where OS symlinks require elevated privileges."""

    def fake_scan(cache_dir: Path | None = None) -> HFCacheInfo:
        root = Path(cache_dir or graph.hub).expanduser().resolve()
        by_repo: dict[str, dict[str, list[tuple[str, Path, Path]]]] = {}
        for (repo, commit, name), (entry, blob, _) in sorted(graph.files.items()):
            if not os.path.lexists(entry):
                continue
            by_repo.setdefault(repo, {}).setdefault(commit, []).append((name, entry, blob))
        # Also include extra unexpected files under snapshots/ so the fake scan
        # matches real `scan_cache_dir` (which sees every file in a snapshot).
        for repo in graph.repos:
            snaps_root = _repo_folder(root, repo) / "snapshots"
            if not snaps_root.is_dir():
                continue
            for rev_dir in snaps_root.iterdir():
                if not rev_dir.is_dir():
                    continue
                commit = rev_dir.name
                seen = {entry for _, entry, _ in by_repo.get(repo, {}).get(commit, ())}
                for fpath in rev_dir.rglob("*"):
                    if fpath.is_file() and fpath not in seen:
                        rel = fpath.relative_to(rev_dir).as_posix()
                        by_repo.setdefault(repo, {}).setdefault(commit, []).append((rel, fpath, fpath))

        cached_repos: set[CachedRepoInfo] = set()
        total_size = 0
        for repo, rev_map in sorted(by_repo.items()):
            folder = _repo_folder(root, repo)
            revisions: set[CachedRevisionInfo] = set()
            repo_size = 0
            repo_files = 0
            for commit, items in sorted(rev_map.items()):
                snap = folder / "snapshots" / commit
                file_infos: set[CachedFileInfo] = set()
                rev_size = 0
                for name, entry, blob in items:
                    if blob.exists():
                        st = blob.stat()
                        size, mtime = st.st_size, st.st_mtime
                    else:
                        size, mtime = 0, 0.0
                    file_infos.add(
                        CachedFileInfo(
                            file_name=Path(name).name,
                            file_path=entry,
                            blob_path=blob,
                            size_on_disk=size,
                            blob_last_accessed=mtime,
                            blob_last_modified=mtime,
                        )
                    )
                    rev_size += size
                refs = frozenset(graph.refs.get(repo, {}).get(commit, set()))
                revisions.add(
                    CachedRevisionInfo(
                        commit_hash=commit,
                        snapshot_path=snap,
                        size_on_disk=rev_size,
                        files=frozenset(file_infos),
                        refs=refs,
                        last_modified=0.0,
                    )
                )
                repo_size += rev_size
                repo_files += len(file_infos)
            cached_repos.add(
                CachedRepoInfo(
                    repo_id=repo,
                    repo_type="model",
                    repo_path=folder,
                    size_on_disk=repo_size,
                    nb_files=repo_files,
                    revisions=frozenset(revisions),
                    last_accessed=0.0,
                    last_modified=0.0,
                )
            )
            total_size += repo_size
        return HFCacheInfo(
            size_on_disk=total_size,
            repos=frozenset(cached_repos),
            incomplete_files=frozenset(),
            warnings=[],
            cache_dir=root,
        )

    return fake_scan


def _assert_plan_paths_inside(planned: delete.Plan, hub: Path, converted: Path) -> None:
    roots = {"hub": hub, "converted": converted}
    for removal in planned.removals:
        assert _is_inside(removal.path, roots[removal.root]), (
            f"removal outside root: {removal.path} vs {roots[removal.root]}"
        )
    for part in planned.parts:
        root = converted if part.kind in ("converted", "converted-old") else hub
        for unit in part.units:
            assert _is_inside(unit, root), f"unit outside root: {unit} vs {root}"
        for p in (*part.entries, *part.blobs, *part.refs):
            assert _is_inside(p, root), f"part path outside root: {p} vs {root}"


def _assert_unlink_order(planned: delete.Plan, unlinked: list[str]) -> None:
    """For every shared-repo part, verify all emptied revision refs unlink before
    any snapshot entry in that repo, and all snapshot entries unlink before any
    blob in that repo."""
    for repo in sorted({p.repo for p in planned.parts if p.shared_repository and p.repo}):
        repo_parts = [p for p in planned.parts if p.shared_repository and p.repo == repo]
        ref_keys = {_norm(r) for p in repo_parts for r in p.refs}
        entry_keys = {_norm(e) for p in repo_parts for e in p.entries}
        blob_keys = {_norm(b) for p in repo_parts for b in p.blobs}
        seq = [(i, k) for i, k in enumerate(unlinked) if k in ref_keys | entry_keys | blob_keys]
        ref_idx = [i for i, k in seq if k in ref_keys]
        entry_idx = [i for i, k in seq if k in entry_keys]
        blob_idx = [i for i, k in seq if k in blob_keys]
        if ref_idx and entry_idx:
            assert max(ref_idx) < min(entry_idx), (
                f"repo {repo}: entry unlinked before ref: refs={ref_idx} entries={entry_idx}"
            )
        if ref_idx and blob_idx:
            assert max(ref_idx) < min(blob_idx), (
                f"repo {repo}: blob unlinked before ref: refs={ref_idx} blobs={blob_idx}"
            )
        if entry_idx and blob_idx:
            assert max(entry_idx) < min(blob_idx), (
                f"repo {repo}: blob unlinked before entry: entries={entry_idx} blobs={blob_idx}"
            )


# ------------------------------------------- 1. Real-disk randomized fuzzing


def _present_sharer_ids(other_models: list[str], context: delete.PlanContext) -> set[str]:
    """Sharers that keep their shared files per the documented last-holder rule:
    those with exclusive/other-revision/converted bytes on disk, or named in
    `context` (`selected`, `loaded`, `saved`)."""
    snap = model_cache_storage.snapshot()
    present = {
        row["model_id"]
        for row in snap["models"]
        if row["model_id"] in other_models
        and (row["exclusive_bytes"] or row["other_revision_bytes"] or row["converted_bytes"])
    }
    present.update(m for m in context.present() if m in other_models)
    return present


def test_fuzz_real_disk_plan_readonly_sharer_and_bounds(tmp_path, monkeypatch):
    """Invariant 1, 2, 3, 4 across 8 randomized real-disk HF cache graphs."""
    checked_plans = 0
    for seed in range(8):
        sub = tmp_path / f"real-{seed}"
        rng = random.Random(seed)
        home, hub, converted, outside = _setup_env(sub, monkeypatch)
        graph = _build_graph(
            rng,
            hub,
            num_models=rng.randint(2, 5),
            num_repos=rng.randint(1, 3),
            blob_mode=False,
            allow_dangling_refs=False,
            allow_extras=True,
            allow_notes=True,
            allow_selector=True,
        )
        _install_catalogue(monkeypatch, graph.checkpoints, graph.references)

        target_model = rng.choice([c.repo for c in graph.checkpoints])
        other_models = [c.repo for c in graph.checkpoints if c.repo != target_model]

        # Randomly mark one sharer as selected/loaded/saved/pending in context.
        ctx_kwargs: dict = {}
        if other_models and rng.random() < 0.7:
            ctx_sharer = rng.choice(other_models)
            mode = rng.choice(["selected", "loaded", "saved", "pending"])
            if mode == "pending":
                sharer_repo = graph.recipes[ctx_sharer][0][0]
                ctx_kwargs["pending"] = frozenset({TokenizerSource(sharer_repo, "tokenizer", tree=ctx_sharer)})
            else:
                ctx_kwargs[mode] = ctx_sharer
        context = delete.PlanContext(**ctx_kwargs)

        # Invariant 1: planning NEVER mutates disk.
        before_home = tree_state(home)
        before_outside = tree_state(outside)
        try:
            planned = delete.plan(target_model, context)
        except delete.NotOnDisk:
            assert tree_state(home) == before_home
            assert tree_state(outside) == before_outside
            continue
        checked_plans += 1
        assert tree_state(home) == before_home
        assert tree_state(outside) == before_outside

        # Invariant 4: every planned path is lexically inside its cache root.
        _assert_plan_paths_inside(planned, hub, converted)

        # Record files belonging to present sharers (and non-present sharers separately).
        present_sharers = _present_sharer_ids(other_models, context)
        protected: dict[Path, bytes] = {}
        for mid in present_sharers:
            for key in graph.planted.get(mid, ()):
                entry, _, content = graph.files[key]
                if entry.exists():
                    protected[entry] = content
        non_present_shared: dict[Path, set[str]] = {}
        for mid in other_models:
            if mid in present_sharers:
                continue
            for key in graph.planted.get(mid, ()):
                entry, _, _ = graph.files[key]
                if entry.exists():
                    non_present_shared.setdefault(entry, set()).add(mid)

        # Invariant 3: wrap os.unlink to record ordering.
        unlinked: list[str] = []
        real_unlink = os.unlink

        def spy_unlink(path, *args, _u=unlinked, _real=real_unlink, **kwargs):
            _u.append(_norm(path))
            return _real(path, *args, **kwargs)

        monkeypatch.setattr(os, "unlink", spy_unlink)
        try:
            if planned.fetching(context.pending):
                with pytest.raises(delete.DeleteRefused) as exc_info:
                    delete.delete(target_model, planned.pin, context)
                assert exc_info.value.code == MODEL_DELETE_BUSY
                assert tree_state(home) == before_home
            elif planned.held is not None:
                with pytest.raises(delete.DeleteRefused) as exc_info:
                    delete.delete(target_model, planned.pin, context)
                assert exc_info.value.code == MODEL_DELETE_HELD
                assert tree_state(home) == before_home
            else:
                outcome = delete.delete(target_model, planned.pin, context)
                assert outcome.remaining == []
                _assert_unlink_order(planned, unlinked)
                # Invariant 2: every present sharer's selected file survives byte for byte.
                for path, content in protected.items():
                    assert path.exists(), f"seed={seed}: present sharer file deleted: {path}"
                    assert path.read_bytes() == content
                # If a non-present sharer's file went with the last holder, also_taken_shared named it.
                taken_with = {name for item in planned.also_taken_shared for name in item["with"]}
                labels = {c.repo: c.name for c in graph.checkpoints}
                for path, sharers in non_present_shared.items():
                    if not path.exists():
                        assert any(labels[s] in taken_with for s in sharers), (
                            f"seed={seed}: last-holder deletion omitted from also_taken_shared: {path} {sharers}"
                        )
        finally:
            monkeypatch.setattr(os, "unlink", real_unlink)
        assert tree_state(outside) == before_outside
    assert checked_plans >= 5


# ------------------------------------ 2. Shared-blob fuzzing & unlink ordering


def test_fuzz_shared_blobs_ordering_and_preservation(tmp_path, monkeypatch):
    """Invariant 1, 2, 3, 4 across 8 randomized shared-blob HF cache graphs."""
    checked_plans = 0
    saw_blob_unlink = False
    for seed in range(8):
        sub = tmp_path / f"blob-{seed}"
        rng = random.Random(1000 + seed)
        home, hub, converted, outside = _setup_env(sub, monkeypatch)
        graph = _build_graph(
            rng,
            hub,
            num_models=rng.randint(2, 5),
            num_repos=rng.randint(1, 3),
            blob_mode=True,
            allow_dangling_refs=False,
            allow_extras=True,
            allow_notes=True,
            allow_selector=True,
            allow_missing_blobs=False,
        )
        _install_catalogue(monkeypatch, graph.checkpoints, graph.references)
        monkeypatch.setattr(huggingface_hub, "scan_cache_dir", _fake_scan_cache_dir(graph))

        target_model = rng.choice([c.repo for c in graph.checkpoints])
        other_models = [c.repo for c in graph.checkpoints if c.repo != target_model]
        context = delete.PlanContext()

        # Invariant 1: planning never mutates disk.
        before_home = tree_state(home)
        before_outside = tree_state(outside)
        try:
            planned = delete.plan(target_model, context)
        except delete.NotOnDisk:
            assert tree_state(home) == before_home
            assert tree_state(outside) == before_outside
            continue
        checked_plans += 1
        assert tree_state(home) == before_home
        assert tree_state(outside) == before_outside

        # Invariant 4: bounds check.
        _assert_plan_paths_inside(planned, hub, converted)

        # Protected files and blobs for present sharers (last-holder rule).
        present_sharers = _present_sharer_ids(other_models, context)
        protected_entries: dict[Path, bytes] = {}
        protected_blobs: dict[Path, bytes] = {}
        for mid in present_sharers:
            for key in graph.planted.get(mid, ()):
                entry, blob, content = graph.files[key]
                if entry.exists():
                    protected_entries[entry] = content
                if blob.exists():
                    protected_blobs[blob] = blob.read_bytes()

        # Invariant 3: track exact unlink order.
        unlinked: list[str] = []
        real_unlink = os.unlink

        def spy_unlink(path, *args, _u=unlinked, _real=real_unlink, **kwargs):
            _u.append(_norm(path))
            return _real(path, *args, **kwargs)

        monkeypatch.setattr(os, "unlink", spy_unlink)
        try:
            if planned.held is not None:
                with pytest.raises(delete.DeleteRefused) as exc_info:
                    delete.delete(target_model, planned.pin, context)
                assert exc_info.value.code == MODEL_DELETE_HELD
                assert tree_state(home) == before_home
                continue
            outcome = delete.delete(target_model, planned.pin, context)
            assert outcome.remaining == []
            _assert_unlink_order(planned, unlinked)
            if any(p.shared_repository and p.blobs for p in planned.parts):
                saw_blob_unlink = True
            # Invariant 2: both present sharer snapshot entries AND their shared blobs survive.
            for path, content in protected_entries.items():
                assert path.exists(), f"seed={seed}: present sharer entry deleted: {path}"
                assert path.read_bytes() == content
            for blob, content in protected_blobs.items():
                assert blob.exists(), f"seed={seed}: shared blob deleted while still referenced: {blob}"
                assert blob.read_bytes() == content
        finally:
            monkeypatch.setattr(os, "unlink", real_unlink)
        assert tree_state(outside) == before_outside
    assert checked_plans >= 5
    assert saw_blob_unlink, "fuzz suite should exercise shared-repo blob unlinking"


# ------------------------------- 3. Dangling refs, missing blobs & extra files


def test_fuzz_dangling_refs_and_missing_blobs_do_not_corrupt_or_escape(tmp_path, monkeypatch):
    for seed in range(5):
        sub = tmp_path / f"case-{seed}"
        rng = random.Random(2000 + seed)
        home, hub, converted, outside = _setup_env(sub, monkeypatch)
        graph = _build_graph(
            rng,
            hub,
            num_models=3,
            num_repos=2,
            blob_mode=True,
            allow_dangling_refs=True,
            allow_extras=True,
            allow_notes=True,
            allow_missing_blobs=True,
        )
        _install_catalogue(monkeypatch, graph.checkpoints, graph.references)
        monkeypatch.setattr(huggingface_hub, "scan_cache_dir", _fake_scan_cache_dir(graph))

        target_model = rng.choice([c.repo for c in graph.checkpoints])
        before_home = tree_state(home)
        before_outside = tree_state(outside)
        try:
            planned = delete.plan(target_model)
        except delete.NotOnDisk:
            assert tree_state(home) == before_home
            assert tree_state(outside) == before_outside
            continue

        assert tree_state(home) == before_home
        assert tree_state(outside) == before_outside
        _assert_plan_paths_inside(planned, hub, converted)

        if planned.held is not None:
            with pytest.raises(delete.DeleteRefused):
                delete.delete(target_model, planned.pin)
            assert tree_state(home) == before_home
        else:
            # Either succeeds cleanly or refuses cleanly without mutating outside.
            try:
                delete.delete(target_model, planned.pin)
            except delete.DeleteRefused as refused:
                assert refused.code in {MODEL_CACHE_CHANGED, MODEL_DELETE_HELD, MODEL_DOWNLOADING}
                assert tree_state(home) == before_home
        assert tree_state(outside) == before_outside


def test_real_scan_dangling_ref_holds_shared_repo_and_allows_owned_repo(tmp_path, monkeypatch):
    home, hub, converted, outside = _setup_env(tmp_path, monkeypatch)
    c_a = "a" * 40
    c_b = "b" * 40
    owned = "solo/owned"
    shared = "shared/base"
    checkpoints = [
        launch.Checkpoint(name="Solo", repo=owned, gate="open"),
        launch.Checkpoint(name="SharedA", repo="sh/a", gate="open"),
        launch.Checkpoint(name="SharedB", repo="sh/b", gate="open"),
    ]
    refs = {
        "observed_at": "2026-12-25",
        "models": {
            owned: {"kind": "pipeline", "sources": [{"source": "s_owned", "files": ["f.bin"]}]},
            "sh/a": {"kind": "pipeline", "sources": [{"source": "s_sh_a", "files": ["a.bin"]}]},
            "sh/b": {"kind": "pipeline", "sources": [{"source": "s_sh_b", "files": ["b.bin"]}]},
        },
        "sources": {
            "s_owned": {"repo_id": owned, "revision": c_a, "commit": c_a, "files": {"f.bin": 1}, "indexes": {}},
            "s_sh_a": {"repo_id": shared, "revision": c_a, "commit": c_a, "files": {"a.bin": 1}, "indexes": {}},
            "s_sh_b": {"repo_id": shared, "revision": c_b, "commit": c_b, "files": {"b.bin": 1}, "indexes": {}},
        },
    }
    _install_catalogue(monkeypatch, checkpoints, refs)

    # Plant owned repo with dangling ref.
    o_folder = _repo_folder(hub, owned)
    (o_folder / "snapshots" / c_a).mkdir(parents=True)
    (o_folder / "snapshots" / c_a / "f.bin").write_bytes(b"solo")
    (o_folder / "refs").mkdir(parents=True)
    (o_folder / "refs" / "dangling").write_text("f" * 40, encoding="utf-8")

    # Plant shared repo with dangling ref (real scan_cache_dir skips the whole repo).
    s_folder = _repo_folder(hub, shared)
    (s_folder / "snapshots" / c_a).mkdir(parents=True)
    (s_folder / "snapshots" / c_a / "a.bin").write_bytes(b"a")
    (s_folder / "snapshots" / c_b).mkdir(parents=True)
    (s_folder / "snapshots" / c_b / "b.bin").write_bytes(b"b")
    (s_folder / "refs").mkdir(parents=True)
    (s_folder / "refs" / "dangling").write_text("f" * 40, encoding="utf-8")

    before = tree_state(home)
    # Shared repo skipped by scan_cache_dir -> NotOnDisk, nothing mutated.
    with pytest.raises(delete.NotOnDisk):
        delete.plan("sh/a")
    assert tree_state(home) == before

    # Owned repo is still planned and safely deleted whole.
    planned = delete.plan(owned)
    _assert_plan_paths_inside(planned, hub, converted)
    assert planned.held is None
    assert tree_state(home) == before
    outcome = delete.delete(owned, planned.pin)
    assert outcome.remaining == []
    assert not o_folder.exists()
    assert s_folder.exists()
    assert tree_state(outside) == {"keep.txt": ("file", b"sentinel-must-survive", os.lstat(outside / "keep.txt").st_mtime_ns)}


# ------------------------- 4. Mutation between plan and delete -> clean refusal


def test_fuzz_touch_between_plan_and_delete_refuses_cleanly(tmp_path, monkeypatch):
    """Invariant 5: touching a repository between plan and delete refuses cleanly."""
    refused_count = 0
    for seed in range(8):
        sub = tmp_path / f"touch-{seed}"
        rng = random.Random(3000 + seed)
        home, hub, converted, outside = _setup_env(sub, monkeypatch)
        graph = _build_graph(
            rng,
            hub,
            num_models=3,
            num_repos=2,
            blob_mode=True,
            allow_dangling_refs=False,
            allow_extras=False,
            allow_notes=False,
            allow_selector=False,
        )
        _install_catalogue(monkeypatch, graph.checkpoints, graph.references)
        monkeypatch.setattr(huggingface_hub, "scan_cache_dir", _fake_scan_cache_dir(graph))

        # Pick a model that has a non-held plan with at least one removal.
        candidates = [c.repo for c in graph.checkpoints]
        rng.shuffle(candidates)
        planned = None
        target_model = None
        for mid in candidates:
            try:
                p = delete.plan(mid)
            except delete.NotOnDisk:
                continue
            if p.held is None and p.removals:
                planned = p
                target_model = mid
                break
        if planned is None or target_model is None:
            continue

        file_removals = [r for r in planned.removals if r.path.is_file()]
        if not file_removals:
            continue
        chosen = rng.choice(file_removals)
        repo_part = next((p for p in planned.parts if p.repo), None)
        assert repo_part is not None and repo_part.repo is not None
        repo_folder = _repo_folder(hub, repo_part.repo)

        mutations = ["touch_mtime", "change_content", "add_incomplete", "delete_file"]
        if repo_part.whole or repo_part.emptied:
            mutations.append("add_ref")
        if repo_part.whole or (repo_part.emptied and repo_part.refs):
            mutations.append("add_extra_file")
        mutation = rng.choice(mutations)

        if mutation == "touch_mtime":
            st = chosen.path.lstat()
            os.utime(chosen.path, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
        elif mutation == "change_content":
            chosen.path.write_bytes(chosen.path.read_bytes() + b"!")
        elif mutation == "add_extra_file":
            if repo_part.revision:
                extra = repo_folder / "snapshots" / repo_part.revision / "intruder.bin"
            else:
                extra = repo_folder / "intruder.bin"
            extra.parent.mkdir(parents=True, exist_ok=True)
            extra.write_bytes(b"new-file")
        elif mutation == "add_incomplete":
            inc = repo_folder / "blobs" / "abc123.incomplete"
            inc.parent.mkdir(parents=True, exist_ok=True)
            inc.write_bytes(b"partial")
        elif mutation == "delete_file":
            chosen.path.unlink()
        elif mutation == "add_ref":
            rev = repo_part.revision
            if rev is None:
                snaps = sorted((repo_folder / "snapshots").iterdir())
                rev = snaps[0].name if snaps else "a" * 40
            ref_path = repo_folder / "refs" / "unexpected-ref"
            ref_path.parent.mkdir(parents=True, exist_ok=True)
            ref_path.write_text(rev, encoding="utf-8")
            graph.refs.setdefault(repo_part.repo, {}).setdefault(rev, set()).add("unexpected-ref")

        after_mutation = tree_state(home)
        with pytest.raises(delete.DeleteRefused) as exc_info:
            delete.delete(target_model, planned.pin)
        if mutation == "add_incomplete":
            if repo_part.shared_repository:
                assert exc_info.value.code == MODEL_DOWNLOADING
            else:
                # Whole repo tree changed its pin before the downloading check runs.
                assert exc_info.value.code in {MODEL_CACHE_CHANGED, MODEL_DOWNLOADING}
        else:
            assert exc_info.value.code == MODEL_CACHE_CHANGED, (
                f"seed={seed} mutation={mutation} got code={exc_info.value.code}"
            )
        refused_count += 1
        # Clean refusal: nothing further mutated on disk.
        assert tree_state(home) == after_mutation
        assert tree_state(outside) == {
            "keep.txt": ("file", b"sentinel-must-survive", os.lstat(outside / "keep.txt").st_mtime_ns)
        }
    assert refused_count >= 5


# ------------------------- 5. Lexical escapes, junctions & symlink edge cases


def test_lexical_and_path_escape_checks(tmp_path):
    hub = tmp_path / "hub"
    hub.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    sibling = tmp_path / "hub-evil"
    sibling.mkdir()

    # Basic lexical escape attempts.
    assert not plan_mod._lexically_inside(hub, hub)
    assert not plan_mod._lexically_inside(outside / "file", hub)
    assert not plan_mod._lexically_inside(sibling / "file", hub)
    assert not plan_mod._lexically_inside(hub / ".." / "outside" / "file", hub)
    assert not plan_mod._lexically_inside(hub / "a" / ".." / ".." / "outside" / "file", hub)
    assert plan_mod._lexically_inside(hub / "models--a--b" / "file", hub)

    # Repo id traversal attempts stay inside hub or are rejected.
    for bad_repo in ("../outside", "../../etc/passwd", "org/../../outside"):
        folder = _repo_folder(hub, bad_repo)
        assert plan_mod._lexically_inside(folder, hub), f"escaped hub: {folder}"

    if sys.platform == "win32":
        # Backslash traversal in repo id must never pass `_inside` / `assert_inside_roots`.
        backslash_folder = _repo_folder(hub, r"a\..\..\outside")
        assert not plan_mod._lexically_inside(backslash_folder, hub)
        assert not plan_mod._inside(backslash_folder, hub)


def test_junction_escape_in_owned_repo_is_held(tmp_path, monkeypatch):
    home, hub, converted, outside = _setup_env(tmp_path, monkeypatch)
    c = "a" * 40
    owned = "escape/junction"
    _install_catalogue(
        monkeypatch,
        [launch.Checkpoint(name="Esc", repo=owned, gate="open")],
        {
            "observed_at": "2026-12-25",
            "models": {owned: {"kind": "pipeline", "sources": [{"source": "s", "files": ["f.bin"]}]}},
            "sources": {"s": {"repo_id": owned, "revision": c, "commit": c, "files": {"f.bin": 1}, "indexes": {}}},
        },
    )
    folder = _repo_folder(hub, owned)
    snap = folder / "snapshots" / c
    snap.mkdir(parents=True)
    (snap / "f.bin").write_bytes(b"ok")
    link_folder(snap / "escaped-dir", outside)

    before_home = tree_state(home)
    before_outside = tree_state(outside)
    planned = delete.plan(owned)
    assert planned.held is not None and planned.held["code"] == MODEL_DELETE_HELD
    assert tree_state(home) == before_home
    assert tree_state(outside) == before_outside
    with pytest.raises(delete.DeleteRefused) as exc_info:
        delete.delete(owned, planned.pin)
    assert exc_info.value.code == MODEL_DELETE_HELD
    assert tree_state(home) == before_home
    assert tree_state(outside) == before_outside


def test_assert_inside_roots_refuses_tampered_plan(tmp_path, monkeypatch):
    home, hub, converted, outside = _setup_env(tmp_path, monkeypatch)
    tampered = delete.Plan(
        entry="x/y",
        label="XY",
        model_ids=("x/y",),
        context=delete.PlanContext(),
        hub=hub,
        converted_root=converted,
        parts=[delete.Part("hub", repo="x/y", whole=True, units=[outside])],
        removals=[delete.Removal("hub", "hub", "../outside-sentinel/keep.txt", outside / "keep.txt", 1, 0)],
    )
    with pytest.raises(delete.DeleteRefused) as exc_info:
        delete.assert_inside_roots(tampered)
    assert exc_info.value.code == MODEL_DELETE_HELD


def test_fuzz_symlinks_and_relative_escapes(tmp_path, monkeypatch):
    if not symlinks_work(tmp_path):
        pytest.skip("OS does not allow creating symlinks without privilege")

    home, hub, converted, outside = _setup_env(tmp_path, monkeypatch)
    rng = random.Random(4040)
    c_a, c_b = _commit(rng), _commit(rng)
    owned = "sym/owned"
    shared = "sym/shared"
    checkpoints = [
        launch.Checkpoint(name="SymOwned", repo=owned, gate="open"),
        launch.Checkpoint(name="SymA", repo="sym/a", gate="open"),
        launch.Checkpoint(name="SymB", repo="sym/b", gate="open"),
    ]
    refs = {
        "observed_at": "2026-12-25",
        "models": {
            owned: {"kind": "pipeline", "sources": [{"source": "so", "files": ["f.bin"]}]},
            "sym/a": {"kind": "pipeline", "sources": [{"source": "sa", "files": ["a.bin"]}]},
            "sym/b": {"kind": "pipeline", "sources": [{"source": "sb", "files": ["b.bin"]}]},
        },
        "sources": {
            "so": {"repo_id": owned, "revision": c_a, "commit": c_a, "files": {"f.bin": 1}, "indexes": {}},
            "sa": {"repo_id": shared, "revision": c_a, "commit": c_a, "files": {"a.bin": 1}, "indexes": {}},
            "sb": {"repo_id": shared, "revision": c_b, "commit": c_b, "files": {"b.bin": 1}, "indexes": {}},
        },
    }
    _install_catalogue(monkeypatch, checkpoints, refs)

    # Case 1: relative symlink escape inside owned repo is held.
    o_folder = _repo_folder(hub, owned)
    snap = o_folder / "snapshots" / c_a
    snap.mkdir(parents=True)
    rel_target = os.path.relpath(outside / "keep.txt", snap)
    os.symlink(rel_target, snap / "f.bin")
    before_home = tree_state(home)
    before_outside = tree_state(outside)
    planned = delete.plan(owned)
    assert planned.held is not None and planned.held["code"] == MODEL_DELETE_HELD
    with pytest.raises(delete.DeleteRefused) as exc_info:
        delete.delete(owned, planned.pin)
    assert exc_info.value.code == MODEL_DELETE_HELD
    assert tree_state(home) == before_home
    assert tree_state(outside) == before_outside

    # Case 2: real symlink shared-blob cache verifies refs -> entries -> blobs order.
    s_folder = _repo_folder(hub, shared)
    (s_folder / "blobs").mkdir(parents=True)
    blob_a = s_folder / "blobs" / hashlib.sha256(b"aaa").hexdigest()
    blob_b = s_folder / "blobs" / hashlib.sha256(b"bbb").hexdigest()
    blob_a.write_bytes(b"aaa")
    blob_b.write_bytes(b"bbb")
    snap_a = s_folder / "snapshots" / c_a
    snap_b = s_folder / "snapshots" / c_b
    snap_a.mkdir(parents=True)
    snap_b.mkdir(parents=True)
    os.symlink(os.path.relpath(blob_a, snap_a), snap_a / "a.bin")
    os.symlink(os.path.relpath(blob_b, snap_b), snap_b / "b.bin")
    (s_folder / "refs").mkdir(parents=True)
    (s_folder / "refs" / "main").write_text(c_a, encoding="utf-8")
    (s_folder / "refs" / "b").write_text(c_b, encoding="utf-8")

    unlinked: list[str] = []
    real_unlink = os.unlink

    def spy_unlink(path, *args, **kwargs):
        unlinked.append(_norm(path))
        return real_unlink(path, *args, **kwargs)

    monkeypatch.setattr(os, "unlink", spy_unlink)
    p_a = delete.plan("sym/a")
    assert p_a.held is None
    _assert_plan_paths_inside(p_a, hub, converted)
    assert delete.delete("sym/a", p_a.pin).remaining == []
    _assert_unlink_order(p_a, unlinked)
    assert (snap_b / "b.bin").read_bytes() == b"bbb"
    assert not blob_a.exists()
    assert blob_b.exists()


def test_real_shared_repo_unlink_order_and_dangling_symlink_check(tmp_path, monkeypatch):
    """Also verify ordering via a mocked symlink-like shared repo where one
    blob is strictly kept by a surviving revision while another is freed."""
    home, hub, converted, outside = _setup_env(tmp_path, monkeypatch)
    c_a, c_b = "1" * 40, "2" * 40
    shared = "shared/multi"
    checkpoints = [
        launch.Checkpoint(name="A", repo="m/a", gate="open"),
        launch.Checkpoint(name="B", repo="m/b", gate="open"),
    ]
    refs = {
        "observed_at": "2026-12-25",
        "models": {
            "m/a": {"kind": "pipeline", "sources": [{"source": "sa", "files": ["only_a.bin", "shared.bin"]}]},
            "m/b": {"kind": "pipeline", "sources": [{"source": "sb", "files": ["shared.bin"]}]},
        },
        "sources": {
            "sa": {
                "repo_id": shared,
                "revision": c_a,
                "commit": c_a,
                "files": {"only_a.bin": 1, "shared.bin": 1},
                "indexes": {},
            },
            "sb": {
                "repo_id": shared,
                "revision": c_b,
                "commit": c_b,
                "files": {"shared.bin": 1},
                "indexes": {},
            },
        },
    }
    _install_catalogue(monkeypatch, checkpoints, refs)

    folder = _repo_folder(hub, shared)
    (folder / "blobs").mkdir(parents=True)
    blob_only = folder / "blobs" / ("0" * 64)
    blob_shared = folder / "blobs" / ("1" * 64)
    blob_only.write_bytes(b"only-a")
    blob_shared.write_bytes(b"shared-ab")

    snap_a = folder / "snapshots" / c_a
    snap_b = folder / "snapshots" / c_b
    snap_a.mkdir(parents=True)
    snap_b.mkdir(parents=True)
    entry_a_only = snap_a / "only_a.bin"
    entry_a_shared = snap_a / "shared.bin"
    entry_b_shared = snap_b / "shared.bin"
    entry_a_only.write_bytes(b"only-a")
    entry_a_shared.write_bytes(b"shared-ab")
    entry_b_shared.write_bytes(b"shared-ab")
    (folder / "refs" / "pr").mkdir(parents=True)
    ref_main = folder / "refs" / "main"
    ref_pr = folder / "refs" / "pr" / "1"
    ref_b = folder / "refs" / "b"
    ref_main.write_text(c_a, encoding="utf-8")
    ref_pr.write_text(c_a, encoding="utf-8")
    ref_b.write_text(c_b, encoding="utf-8")

    graph = _SyntheticGraph(
        hub=hub,
        checkpoints=checkpoints,
        references=refs,
        recipes={},
        files={
            (shared, c_a, "only_a.bin"): (entry_a_only, blob_only, b"only-a"),
            (shared, c_a, "shared.bin"): (entry_a_shared, blob_shared, b"shared-ab"),
            (shared, c_b, "shared.bin"): (entry_b_shared, blob_shared, b"shared-ab"),
        },
        refs={shared: {c_a: {"main", "pr/1"}, c_b: {"b"}}},
    )
    monkeypatch.setattr(huggingface_hub, "scan_cache_dir", _fake_scan_cache_dir(graph))

    unlinked: list[str] = []
    real_unlink = os.unlink

    def spy_unlink(path, *args, **kwargs):
        unlinked.append(_norm(path))
        return real_unlink(path, *args, **kwargs)

    monkeypatch.setattr(os, "unlink", spy_unlink)

    planned = delete.plan("m/a")
    assert planned.held is None
    [part] = planned.parts
    assert part.emptied
    assert {_norm(r) for r in part.refs} == {_norm(ref_main), _norm(ref_pr)}
    assert {_norm(e) for e in part.entries} == {_norm(entry_a_only), _norm(entry_a_shared)}
    assert {_norm(b) for b in part.blobs} == {_norm(blob_only)}

    outcome = delete.delete("m/a", planned.pin)
    assert outcome.remaining == []
    _assert_unlink_order(planned, unlinked)
    assert unlinked == [
        _norm(ref_main),
        _norm(ref_pr),
        _norm(entry_a_only),
        _norm(entry_a_shared),
        _norm(blob_only),
    ]
    assert entry_b_shared.exists() and entry_b_shared.read_bytes() == b"shared-ab"
    assert blob_shared.exists() and blob_shared.read_bytes() == b"shared-ab"
    assert ref_b.exists() and ref_b.read_text(encoding="utf-8") == c_b
    assert tree_state(outside) == {"keep.txt": ("file", b"sentinel-must-survive", os.lstat(outside / "keep.txt").st_mtime_ns)}


def test_unreadable_blob_in_shared_repo_is_held_not_stale_pin_loop(tmp_path, monkeypatch):
    home, hub, converted, outside = _setup_env(tmp_path, monkeypatch)
    shared = "shared/base"
    c_a, c_b = "a" * 40, "b" * 40
    cps = [
        launch.Checkpoint(name="A", repo="m/a", gate="open"),
        launch.Checkpoint(name="B", repo="m/b", gate="open"),
    ]
    refs = {
        "observed_at": "2026-12-25",
        "models": {
            "m/a": {"kind": "pipeline", "sources": [{"source": "sa", "files": ["a.bin"]}]},
            "m/b": {"kind": "pipeline", "sources": [{"source": "sb", "files": ["b.bin"]}]},
        },
        "sources": {
            "sa": {"repo_id": shared, "revision": c_a, "commit": c_a, "files": {"a.bin": 1}, "indexes": {}},
            "sb": {"repo_id": shared, "revision": c_b, "commit": c_b, "files": {"b.bin": 1}, "indexes": {}},
        },
    }
    _install_catalogue(monkeypatch, cps, refs)

    folder = _repo_folder(hub, shared)
    snap_a = folder / "snapshots" / c_a
    snap_b = folder / "snapshots" / c_b
    (folder / "blobs").mkdir(parents=True)
    snap_a.mkdir(parents=True)
    snap_b.mkdir(parents=True)
    fa = snap_a / "a.bin"
    fd = snap_a / "unreadable.bin"
    fb = snap_b / "b.bin"
    fa.write_bytes(b"aaa")
    fd.write_bytes(b"")
    fb.write_bytes(b"bbb")
    missing_blob = folder / "blobs" / ("f" * 64)

    def fake_scan(cache_dir: Path | None = None) -> HFCacheInfo:
        rev_a = CachedRevisionInfo(
            c_a,
            snap_a,
            3,
            frozenset(
                {
                    CachedFileInfo("a.bin", fa, fa, 3, 0, 0),
                    CachedFileInfo("unreadable.bin", fd, missing_blob, 0, 0, 0),
                }
            ),
            frozenset(),
            0,
        )
        rev_b = CachedRevisionInfo(
            c_b,
            snap_b,
            3,
            frozenset({CachedFileInfo("b.bin", fb, fb, 3, 0, 0)}),
            frozenset(),
            0,
        )
        repo = CachedRepoInfo(shared, "model", folder, 6, 3, frozenset({rev_a, rev_b}), 0, 0)
        return HFCacheInfo(6, frozenset({repo}), frozenset(), [], hub)

    monkeypatch.setattr(huggingface_hub, "scan_cache_dir", fake_scan)
    planned = delete.plan("m/a")
    # Either plan() holds it, or delete() succeeds; refusing with MODEL_CACHE_CHANGED on an
    # unchanged cache whose re-plan produces the exact same pin is a bug.
    if planned.held is None:
        outcome = delete.delete("m/a", planned.pin)
        assert outcome.remaining == []

