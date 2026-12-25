"""CPU-only owned fake process-death/resume probe. Requires a NEW scratch path."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time
from typing import Any, Callable
import urllib.error
import urllib.request
import uuid

ROOT = Path(__file__).resolve().parents[2]


def open_tab_steps(port: int) -> list[dict[str, Any]]:
    """No state injection for outage/recovery: the owned server really stops."""
    return [
        {"navigate": f"http://127.0.0.1:{port}/"},
        {"eval": "window.__until=async fn=>{const end=Date.now()+60000;while(Date.now()<end){if(fn())return true;await new Promise(r=>setTimeout(r,50));}return false;};"},
        {"expect": "__until(()=>!serverOffline && modelRevision!==null && busy && currentJob!==null)", "fatal": True},
        {"eval": "writeBox(els.prompt,'UNSENT reconnect draft');writeBox(els.negative,'keep this negative');persistPanel();window.__draft=JSON.stringify(collect());window.__documentProof={};window.__oldStarted=serverStartedAt;"},
        {"log": "'OPEN_TAB_ATTACHED'"},
        {"expect": "__until(()=>serverOffline && streamLost)", "fatal": True},
        {"expect": "els.dot.className==='dot error' && els.statusText.textContent.includes(LOST_PHRASE) && els.generate.getAttribute('aria-disabled')==='true' && els.stepRow.hidden && jobEta==='' && els.jobMirror.textContent==='' && JSON.stringify(collect())===__draft", "fatal": True},
        {"log": "'OPEN_TAB_OFFLINE'"},
        {"expect": "__until(()=>!serverOffline && serverStartedAt!==__oldStarted && !busy && !jobListing)", "fatal": True},
        {"expect": "!!window.__documentProof && JSON.stringify(collect())===__draft && els.dot.className==='dot ready' && els.generate.getAttribute('aria-disabled')==='false' && els.error.textContent.toLowerCase().includes('restarted') && !queuedIds.length", "fatal": True},
        {"expect": "(async()=>{const jobs=await (await fetch('/api/jobs?include_finished=true')).json();return jobs.length===0;})()", "fatal": True},
        {"log": "'OPEN_TAB_RECOVERED'"},
    ]


def run(data: Path, port: int, *, browser_finish: bool = False, open_tab: bool = False, review_finish: str | None = None, history_review: str | None = None) -> dict[str, Any]:
    data = data.resolve()
    if data.exists() or not data.parent.is_dir() or not 1024 <= port <= 65535:
        raise ValueError("Use a new scratch path with existing parent and a loopback port 1024..65535")

    def listening():
        with socket.socket() as sock:
            sock.settimeout(.2)
            return sock.connect_ex(("127.0.0.1", port)) == 0

    if listening():
        raise ValueError("Port already occupied; refusing")
    data.mkdir()
    browser_process = None
    browser_log = None
    process = None
    runtime = None
    token = None
    log = (data / "server.log").open("ab")

    def api(path: str, body: dict[str, Any] | None = None) -> Any:
        request = urllib.request.Request(f"http://127.0.0.1:{port}" + path,
            data=None if body is None else json.dumps(body).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.load(response)

    def wait(fn: Callable[[], Any], timeout: float = 45) -> Any:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            value = fn()
            if value:
                return value
            time.sleep(.05)
        raise TimeoutError("Owned probe condition timed out")

    def start():
        nonlocal process, runtime, token
        if listening():
            raise RuntimeError("Owned restart port is not closed")
        token = uuid.uuid4().hex
        (data / "fixture-owner.json").write_text(json.dumps({"token": token}), encoding="utf-8")
        process = subprocess.Popen([sys.executable, str(ROOT / "tools/trials/trial_fixture.py"),
            "--data", str(data), "--port", str(port), "--worker-token", token],
            cwd=ROOT, stdout=log, stderr=log, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        def ready():
            nonlocal runtime
            try:
                receipt = json.loads((data / "fixture-runtime.json").read_text(encoding="utf-8"))
                if receipt["token"] != token:
                    return False
                runtime = receipt["pid"]
                return api("/api/gallery/bundles")["directory"].replace("\\", "/").lower() == str(data / "bundles").replace("\\", "/").lower()
            except (OSError, ValueError, urllib.error.URLError):
                return False
        wait(ready)

    def stop():
        nonlocal process, runtime
        if runtime is not None:
            receipt = json.loads((data / "fixture-runtime.json").read_text(encoding="utf-8"))
            if receipt["token"] != token or receipt["pid"] != runtime:
                raise RuntimeError("Runtime ownership changed; refusing to stop")
            try:
                os.kill(runtime, signal.SIGTERM)
            except ProcessLookupError:
                pass
            runtime = None
        if process is not None:
            if process.poll() is None:
                process.terminate()
            process.wait(timeout=15)
            process = None
        wait(lambda: not listening(), 10)

    try:
        start()
        api("/api/fake/step", {"seconds": .08})
        request = {"prompt": "restart probe {weather}", "prompt_axis": "weather = mist | rain",
            "seed": 834600, "seeds": 6, "steps": 8, "guidance_scale": 3,
            "width": 256, "height": 256}
        accepted = api("/api/grid", request)
        job = accepted["job_id"]
        def partial():
            state = api("/api/jobs/" + job)
            return state if len(state["images"]) >= 2 else None
        before = wait(partial)
        assert before["status"] == "running" and 0 < len(before["images"]) < 12
        run_id = before["images"][0]["run_id"]
        zero = None
        if history_review:
            zero = api('/api/generate', {'prompt': 'older never-started recovery', 'seed': 927400,
                'steps': 8, 'width': 256, 'height': 256})
            assert api('/api/jobs/' + zero['job_id'])['status'] == 'queued'
        first_pid = runtime
        if open_tab:
            # Freeze the owned job while the browser attaches; no timing race
            # against a job that can finish during browser startup.
            api("/api/jobs/" + job + "/pause?value=true", {})
            wait(lambda: api("/api/jobs/" + job).get("paused"))
            steps = open_tab_steps(port)
            steps_path = data / "open-tab.json"
            steps_path.write_text(json.dumps(steps, indent=2), encoding="utf-8")
            browser_log = (data / "open-tab.log").open("w", encoding="utf-8")
            env = dict(os.environ)
            env.pop("AURADREAM_PORT_OFFSET", None)
            browser_process = subprocess.Popen(["node", str(ROOT / "tools/browser.mjs"), str(steps_path)],
                cwd=ROOT, env=env, stdout=browser_log, stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            def browser_mark(marker: str) -> bool:
                if browser_process.poll() is not None:
                    raise RuntimeError("Open-tab browser ended before " + marker)
                return (' => "' + marker + '"') in (data / "open-tab.log").read_text(encoding="utf-8")
            wait(lambda: browser_mark("OPEN_TAB_ATTACHED"))
        stop()  # Actual owned process termination, not a fake route or cancellation.
        if open_tab:
            wait(lambda: browser_mark("OPEN_TAB_OFFLINE"))
        start()
        if browser_process is not None:
            if browser_process.wait(timeout=90) != 0:
                raise AssertionError("Open-tab reconnect failed; inspect open-tab.log")
        second_pid = runtime
        assert first_pid != second_pid
        rows = api("/api/gallery?all_models=true")["items"]
        retained = [row for row in rows if row["run_id"] == run_id]
        assert 0 < len(retained) < 12
        assert {r["id"] for r in before["images"]} <= {r["id"] for r in retained}
        retained_by_id = {r["id"]: r for r in retained}
        assert api("/api/jobs") == []
        resume = dict(request, resume=True)
        preview = api("/api/grid/preview", resume)
        assert preview["skipped"] == len(retained) and preview["queued"] == 0
        assert preview["cells"] == preview["images"] == 12 - len(retained)
        api("/api/fake/step", {"seconds": 0})
        newer_rows = []
        if history_review:
            assert zero is not None
            assert api('/api/runs/' + zero['run_id'])['images'] == 0
            for index in range(21):
                newer = api('/api/generate', {'prompt': 'later complete ' + str(index),
                    'seed': 928000 + index, 'steps': 1, 'width': 256, 'height': 256})
                wait(lambda newer=newer: api('/api/jobs/' + newer['job_id'])['status'] == 'done')
            newer_rows = [r for r in api('/api/gallery?all_models=true')['items'] if r['prompt'].startswith('later complete ')]
            assert len(newer_rows) == 21
            assert not {run_id, zero['run_id']} & {r['run_id'] for r in api('/api/runs?limit=20')}
            assert {run_id, zero['run_id']} <= {r['run_id'] for r in api('/api/runs?limit=200')}
        if browser_finish or review_finish or history_review:
            # Reuse the existing browser contract, never its process lifecycle.
            if str(ROOT) not in sys.path:
                sys.path.insert(0, str(ROOT))
            from tools.trials.check_run_continue import Check
            browser = Check(port, data)
            if history_review:
                assert zero is not None
                browser.history(run_id, zero['run_id'], 12 - len(retained), phone=history_review == 'phone')
            elif review_finish:
                browser.review(run_id, 12 - len(retained), phone=review_finish == "phone")
            else:
                browser.browser("restarted-grid-finish", [(run_id, 12 - len(retained), False)])
            jobs = api("/api/jobs?include_finished=true")
            assert len(jobs) == (23 if history_review else 1), 'Unexpected job count after browser Finish'
            candidates = [j for j in jobs if j['run_id'] == run_id]
            assert len(candidates) == 1
            resumed = candidates[0]['job_id']
        else:
            resumed = api("/api/grid", resume)["job_id"]
        def finished():
            state = api("/api/jobs/" + resumed)
            return state if state["status"] in ("done", "error", "cancelled") else None
        result = wait(finished)
        assert result["status"] == "done" and len(result["images"]) == 12 - len(retained)
        final = [r for r in api("/api/gallery?all_models=true")["items"] if r["run_id"] == run_id]
        expected = {(f"restart probe {weather}", seed)
            for weather in ("mist", "rain") for seed in range(834600, 834606)}
        assert len(final) == 12 and {(r["prompt"], r["seed"]) for r in final} == expected
        for row in final:
            assert row["variables"] == {"weather": row["prompt"].split()[-1]}
            assert row["width"] == row["height"] == 256 and row["steps"] == 8
        missing = expected - {(r["prompt"], r["seed"]) for r in retained}
        assert {(r["prompt"], r["seed"]) for r in result["images"]} == missing
        assert all(r["run_id"] == run_id for r in result["images"])
        assert not ({r["id"] for r in result["images"]} & retained_by_id.keys())
        assert all(next(r for r in final if r["id"] == key) == value for key, value in retained_by_id.items())
        complete = api("/api/grid/preview", resume)
        assert complete["cells"] == 0 and complete["skipped"] == 12
        try:
            api("/api/grid", resume)
        except urllib.error.HTTPError as error:
            assert error.code == 409
        else:
            raise AssertionError("Completed resume queued duplicate work")
        if history_review:
            assert zero is not None
            all_rows = api('/api/gallery?all_models=true')['items']
            zero_rows = [r for r in all_rows if r['run_id'] == zero['run_id']]
            assert len(zero_rows) == 1 and zero_rows[0]['seed'] == 927400
            assert all(next(r for r in all_rows if r['id'] == row['id']) == row for row in newer_rows)
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        evidence = {"source": revision, "history_review": history_review, "zero_image_recovered": bool(history_review), "open_tab_reconnect": open_tab, "finish_path": "history-review-" + history_review if history_review else "review-" + review_finish if review_finish else "browser" if browser_finish else "api", "run_id": run_id, "first_pid": first_pid,
            "second_pid": second_pid, "original_job": job, "resumed_job": resumed,
            "persisted_after_restart": len(retained), "generated_missing": len(result["images"]),
            "final_unique_cells": len(final), "completed_resume_status": 409,
            "retained_rows_unchanged": True, "exact_missing_cells_verified": True, "preview": preview}
        (data / "restart-evidence.json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")
        return evidence
    finally:
        try:
            if browser_process is not None and browser_process.poll() is None:
                # Let the fatal browser predicate expire and run its normal browser
                # cleanup before the bounded last-resort process termination.
                try:
                    browser_process.wait(timeout=65)
                except subprocess.TimeoutExpired:
                    browser_process.terminate()
                    try:
                        browser_process.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        browser_process.kill()
                        browser_process.wait(timeout=5)
        finally:
            try:
                if browser_log is not None:
                    browser_log.close()
            finally:
                try:
                    stop()
                finally:
                    log.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", required=True, type=Path)
    parser.add_argument("--port", required=True, type=int)
    parser.add_argument("--browser-finish", action="store_true", help="exercise existing browser Finish and draft-preservation contract after restart")
    parser.add_argument("--open-tab", action="store_true", help="keep the same browser document open through owned process stop/start")
    parser.add_argument("--review-finish", choices=("desktop", "phone"))
    parser.add_argument("--history-review", choices=("desktop", "phone"))
    args = parser.parse_args()
    print(json.dumps(run(args.data, args.port, browser_finish=args.browser_finish, open_tab=args.open_tab, review_finish=args.review_finish, history_review=args.history_review), indent=2))
