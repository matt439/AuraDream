"""Shared helpers for the preset and snippet portability API tests."""
from __future__ import annotations

from typing import Any


def preview_request(client: Any, prefix: str, document: dict[str, Any], decisions: list[dict[str, Any]] | None = None):
    body: dict[str, Any] = {"payload": document}
    if decisions is not None:
        body["decisions"] = decisions
    response = client.post(f"{prefix}/import/preview", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def chosen_rows(shown: dict[str, Any], item_key: str) -> list[dict[str, Any]]:
    result = []
    for row in shown["rows"]:
        decision = {"index": row["index"], "action": row["action"]}
        if row["action"] == "copy":
            decision["name"] = row[item_key]["name"]
        if row["action"] == "replace":
            decision.update(item_id=row["item_id"], revision=row["revision"])
        result.append(decision)
    return result


def commit_body(
    document: dict[str, Any],
    shown: dict[str, Any],
    item_key: str,
    decisions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "payload": document,
        "payload_digest": shown["payload_digest"],
        "collection_revision": shown["collection_revision"],
        "decisions": chosen_rows(shown, item_key) if decisions is None else decisions,
    }


def storage_body(
    database: Any,
    document: dict[str, Any],
    decisions: list[dict[str, Any]],
    *,
    portable_mod: Any,
    store_mod: Any,
    commit_cls: Any,
):
    parsed = portable_mod.validate_payload(document)
    return commit_cls.model_validate({
        "payload": parsed,
        "decisions": decisions,
        "payload_digest": portable_mod.payload_digest(parsed),
        "collection_revision": portable_mod.collection_revision(store_mod.read(database)),
    })
