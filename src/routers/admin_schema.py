from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Query

from src.adapters.database import DatabaseConnectionError, get_meta_client
from src.auth.admin_deps import require_admin
from src.auth.models import User
from src.core.configs import config
from src.routers.api import _preview_sql
from src.routers.schemas import QueryResultDTO, SchemaDTO, serialize_query_result, serialize_schema

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/admin/schema", tags=["admin"])


@router.get("", response_model=SchemaDTO)
def get_admin_schema(
    schema: str = config.APP_DB_SCHEMA,
    _: User = Depends(require_admin),
) -> SchemaDTO:
    client = get_meta_client()
    try:
        info = client.introspect(schema)
    except DatabaseConnectionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("admin schema introspection failed")
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return serialize_schema(info, internal_tables={table.name.lower() for table in info.tables})


@router.get("/tables/preview", response_model=QueryResultDTO)
def preview_admin_table(
    table: str,
    schema: str = config.APP_DB_SCHEMA,
    limit: int = Query(default=20, ge=1, le=100),
    _: User = Depends(require_admin),
) -> QueryResultDTO:
    client = get_meta_client()
    try:
        info = client.introspect(schema)
        table_info = next((t for t in info.tables if t.name == table), None)
        if table_info is None:
            raise HTTPException(status_code=404, detail=f"table '{table}' not found in schema '{info.schema}'")

        sql = _preview_sql(client, info.schema, table_info.name, limit)
        result = client.execute_sql(sql, limit=limit)
    except HTTPException:
        raise
    except DatabaseConnectionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("admin table preview failed")
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return serialize_query_result(result, sql=sql)
