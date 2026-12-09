import logging
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.api.v1.routes import router
from app.core.errors import BusinessError
from app.core.context import request_id

app = FastAPI(title="运营分析系统", version="0.1.0", docs_url="/api/docs", redoc_url=None)
app.include_router(router)


@app.middleware("http")
async def context(request: Request, call_next):
    request.state.request_id = str(uuid4())
    token = request_id.set(request.state.request_id)
    try:
        response = await call_next(request)
    finally:
        request_id.reset(token)
    response.headers["X-Request-ID"] = request.state.request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Cache-Control"] = "no-store"
    return response


def error(request, code, message, status, fields=None):
    return JSONResponse(
        {"code": code, "message": message, "fields": fields, "request_id": getattr(request.state, "request_id", "")},
        status_code=status,
    )


@app.exception_handler(BusinessError)
async def business_error(request, exc):
    return error(request, exc.code, exc.message, exc.status, exc.fields)


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    fields = {".".join(map(str, e["loc"])): "字段格式错误或缺失" for e in exc.errors()}
    return error(request, "VALIDATION", "请检查表单字段", 422, fields)


@app.exception_handler(IntegrityError)
async def conflict(request, exc):
    return error(request, "CONFLICT", "识别键已存在，或记录被引用而不能删除，请检查资料及关联", 409)


@app.exception_handler(SQLAlchemyError)
async def database_error(request, exc):
    logging.getLogger("linlin").error(
        "Database request failed; request_id=%s; type=%s", request.state.request_id, type(exc).__name__
    )
    return error(request, "DATABASE_UNAVAILABLE", "数据服务暂时不可用，请稍后重试", 503)


@app.exception_handler(Exception)
async def unexpected(request, exc):
    logging.getLogger("linlin").error(
        "Request failed; request_id=%s; type=%s", getattr(request.state, "request_id", ""), type(exc).__name__
    )
    return error(request, "SERVER_ERROR", "操作未完成，请重试并保留请求编号", 500)


@app.get("/api/health")
def health():
    from sqlalchemy import text
    from app.db.session import engine

    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    return {"status": "ok"}
