"""Model list routes: model-free, independent of gallery maintenance."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from .. import model_list
from ..app_context import AppServices
from ..schemas.model_list import ModelList, ModelListChange, ModelListImport
from .bounded_route import fixed_validation_route

PREFIX = "/api/models/list"
PATHS = frozenset({PREFIX, PREFIX + "/import"})


def _translate_model_list(exc: Exception) -> None:
    if isinstance(exc, model_list.ModelListError):
        raise HTTPException(status_code=exc.status, detail=str(exc)) from None


_ModelListRoute = fixed_validation_route(
    "Model list fields are invalid. Check the model ids and the list choice.",
    translate=_translate_model_list,
)


def create_router(services: AppServices) -> APIRouter:
    router = APIRouter(route_class=_ModelListRoute)

    @router.get(PREFIX, response_model=ModelList)
    def get_model_list():
        items, revision, initialized = model_list.read(services.settings().db_path)
        return ModelList(items=items, revision=revision, initialized=initialized)

    @router.post(PREFIX, response_model=ModelList)
    def change_model_list(body: ModelListChange):
        items, revision, initialized = model_list.change(
            services.settings().db_path, body.model_id, body.listed, seed=body.seed,
        )
        return ModelList(items=items, revision=revision, initialized=initialized)

    @router.post(PREFIX + "/import", response_model=ModelList)
    def import_model_list(body: ModelListImport):
        items, revision, initialized, added = model_list.merge(
            services.settings().db_path, body.model_ids, seed=body.seed,
        )
        return ModelList(items=items, revision=revision, initialized=initialized, imported=added)

    return router
