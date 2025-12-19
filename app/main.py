from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from uuid import UUID, uuid4

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.content_store import ContentStore
from app.llm import GeminiLLMClient
from app.logging_utils import configure_logging, log_event
from app.models import WellbeingRequest, WellbeingResponse
from app.repository import SupabaseWellbeingEventRepository, WellbeingEvent, WellbeingEventRepository
from app.workflow import WellbeingWorkflow

logger = logging.getLogger(__name__)


def get_event_repository(request: Request) -> WellbeingEventRepository:
    settings = get_settings()
    return SupabaseWellbeingEventRepository(
        http=request.app.state.http,
        supabase_url=settings.supabase_url,
        supabase_service_key=settings.supabase_service_key,
        table_name=settings.supabase_table,
    )


def get_workflow(request: Request) -> WellbeingWorkflow:
    workflow: WellbeingWorkflow | None = getattr(request.app.state, "workflow", None)
    if workflow is None:
        raise HTTPException(status_code=500, detail="Workflow not initialized (missing GEMINI_API_KEY?)")
    return workflow


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    logger.info("service_start", extra={"fields": {"environment": settings.environment}})
    app.state.http = httpx.AsyncClient(timeout=httpx.Timeout(10.0))
    try:
        content_store = ContentStore.load(settings.wellbeing_content_path)
        if settings.gemini_api_key:
            llm = GeminiLLMClient(
                api_key=settings.gemini_api_key,
                model=settings.gemini_model,
                timeout_s=settings.llm_timeout_s,
                max_retries=settings.llm_max_retries,
            )
            app.state.workflow = WellbeingWorkflow(llm=llm, content_store=content_store)
        else:
            app.state.workflow = None
        yield
    finally:
        await app.state.http.aclose()


app = FastAPI(title="Wellbeing Agent", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_size_limit_middleware(request: Request, call_next):
    settings = get_settings()
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > settings.max_request_bytes:
                return JSONResponse(status_code=413, content={"error": {"message": "Request too large"}})
        except ValueError:
            return JSONResponse(status_code=400, content={"error": {"message": "Invalid Content-Length"}})
    return await call_next(request)


@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or str(uuid4())
    request.state.request_id = request_id
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    return response


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    request_id = getattr(request.state, "request_id", None)
    logger.exception("unhandled_exception", extra={"fields": {"request_id": request_id}})
    return JSONResponse(
        status_code=500,
        content={"error": {"message": "Internal Server Error", "request_id": request_id}},
    )


@app.get("/healthz")
async def healthz():
    return {"status": "ok"}


def _resolve_session_id(incoming: UUID | None) -> UUID:
    return incoming or uuid4()


@app.post("/v1/wellbeing/respond", response_model=WellbeingResponse)
async def respond(
    body: WellbeingRequest,
    request: Request,
    repo: WellbeingEventRepository = Depends(get_event_repository),
    workflow: WellbeingWorkflow = Depends(get_workflow),
):
    request_id: str = request.state.request_id
    session_id = _resolve_session_id(body.session_id)
    run_id = uuid4()

    log_event(logger, "request_received", request_id=request_id, session_id=str(session_id), run_id=str(run_id))
    try:
        return await workflow.run(
            session_id=session_id,
            run_id=run_id,
            request_id=request_id,
            request=body,
            repo=repo,
        )
    except Exception as exc:
        logger.exception(
            "workflow_failed",
            extra={"fields": {"request_id": request_id, "session_id": str(session_id), "run_id": str(run_id)}},
        )
        try:
            await repo.insert_event(
                WellbeingEvent(
                    session_id=session_id,
                    run_id=run_id,
                    request_id=request_id,
                    event_type="run_finished",
                    status="failed",
                    payload={"error_type": exc.__class__.__name__, "error": str(exc)},
                )
            )
        except Exception:
            logger.exception(
                "db_log_failed",
                extra={"fields": {"request_id": request_id, "session_id": str(session_id), "run_id": str(run_id)}},
            )
        raise
