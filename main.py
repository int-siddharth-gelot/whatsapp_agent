import os
import httpx
from urllib.parse import parse_qs
from fastapi import FastAPI, Request, BackgroundTasks
from fastapi.responses import Response, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware
from dotenv import load_dotenv
from app.core.database import db_manager
from app.routes.twillio_routes import router as whatsapp_router
from app.routes.pdf_ingestion import router as faq_ingestion_router
from app.pipeline_vector.hybrid_search import get_hybrid_search
from app.core.logger import logger
from contextlib import asynccontextmanager
from app.services.scheduler import start_scheduler
from app.pipeline_vector.reranker import get_reranker_service


load_dotenv()
@asynccontextmanager
async def lifespan(app: FastAPI):
    start_scheduler()
    yield

app = FastAPI(
    title="Solar Reporting Service",
    version="1.0.0"
)

# ── Ngrok bypass — must be added BEFORE static mount ──
class NgrokSkipBrowserWarning(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers["ngrok-skip-browser-warning"] = "true"
        return response

app.add_middleware(NgrokSkipBrowserWarning)

# ── Static files ──
os.makedirs("reports", exist_ok=True)
app.mount("/reports", StaticFiles(directory="reports"), name="reports")


def _parse_form_bytes(raw: bytes) -> dict:
    try:
        parsed = parse_qs(raw.decode("utf-8"), keep_blank_values=True)
        return {k: v[0] for k, v in parsed.items()}
    except Exception:
        return {}


def _is_empty_twilio_payload(form: dict) -> bool:
    body      = (form.get("Body") or "").strip()
    media_url = (form.get("MediaUrl0") or "").strip()
    num_media = (form.get("NumMedia") or "0").strip()
    has_media = num_media.isdigit() and int(num_media) > 0
    return not body and not media_url and not has_media


async def _forward_to_n8n(path: str, method: str, query: str, headers: dict, raw_body: bytes):
    target_url = f"http://localhost:5680/webhook/{path}"
    if query:
        target_url += f"?{query}"
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            await client.request(
                method=method,
                url=target_url,
                headers=headers,
                content=raw_body,
            )
    except Exception as e:
        print(f"[proxy] Error forwarding /webhook/{path} to n8n: {e}")


@app.api_route("/webhook/{path:path}", methods=["GET", "POST", "PUT", "DELETE"])
async def proxy_to_n8n(path: str, request: Request, background_tasks: BackgroundTasks):
    raw_body = await request.body()

    if request.method == "POST":
        content_type = request.headers.get("content-type", "")
        if "application/x-www-form-urlencoded" in content_type:
            form = _parse_form_bytes(raw_body)
            if form and _is_empty_twilio_payload(form):
                from_number = (form.get("From") or "unknown").strip()
                print(
                    f"[proxy] Empty Twilio payload from {from_number!r} "
                    f"on /webhook/{path} — dropped silently."
                )
                return Response(content="OK", status_code=200)

    # Snapshot before handing off — request object is invalid after response
    headers = {
        k: v for k, v in request.headers.items()
        if k.lower() not in ("host", "content-length")
    }
    query = request.url.query

    # Forward to n8n in background — Twilio gets 200 instantly
    background_tasks.add_task(_forward_to_n8n, path, request.method, query, headers, raw_body)

    return Response(
        content="<Response></Response>",
        status_code=200,
        media_type="application/xml"
    )


@app.get("/")
async def health_check():
    return {
        "status": "running",
        "service": "solar-reporting"
    }


@app.on_event("startup")
async def startup():
    await db_manager.initialize()
    print("Database initialized successfully")
    await build_bm25_on_startup()
    get_reranker_service()
   # start_scheduler()
   # print("Scheduler started successfully")

async def build_bm25_on_startup():
    try:
        hybrid = get_hybrid_search()
        count = hybrid.bm25.build()
        logger.info("startup: BM25 INDEX BUILT WITH %d entries", count)
    except Exception:
        logger.exception(
            "Startup: BM25 build failed — FAQ hybrid search will use "
            "vector-only until next ingest rebuilds the index"
        )


app.include_router(
    whatsapp_router,
    prefix="",
    tags=["WhatsApp"]
)

app.include_router(
    faq_ingestion_router
)