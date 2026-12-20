"""Model list routes: model-free, independent of gallery maintenance."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute

from .. import model_list
from ..app_context import AppServices
from ..schemas.model_list import ModelList, ModelListChange, ModelListImport

PREFIX = "/api/models/list"
PATHS = frozenset({PREFIX, PREFIX + "/import"})


class _ModelListRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def validated(request):
            try:
                return await handler(request)
            except RequestValidationError:
                # Pydantic's errors can echo the sent ids; keep the answer fixed.
                raise HTTPException(
                    status_code=422,
                    detail="Model list fields are invalid. Check the model ids and the list choice.",
                ) from None
            except model_list.ModelListError as exc:
                raise HTTPException(status_code=exc.status, detail=str(exc)) from None

        return validated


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
