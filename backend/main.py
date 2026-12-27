import os
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

load_dotenv()

app = FastAPI(
    title="DentFlow AI API",
    description="Voice-to-FDI charting, LKR quoting, and follow-up backend for Team ShadeX (SparkX '26).",
    version="0.1.0",
)

# Parse comma-separated origins from ALLOWED_ORIGINS (default: local Next.js dev server)
raw_origins = os.getenv("ALLOWED_ORIGINS", "http://localhost:3000")
allowed_origins = [origin.strip() for origin in raw_origins.split(",") if origin.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    # FastAPI requires regex (not wildcards inside allow_origins) for Vercel preview/prod URLs
    allow_origin_regex=r"^https://.*\.vercel\.app$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def get_db_mode() -> str:
    if os.getenv("SUPABASE_URL") and os.getenv("SUPABASE_KEY"):
        return "supabase"
    return "memory"


@app.get("/")
def root():
    return {
        "service": "DentFlow AI API",
        "status": "ok",
        "docs": "/docs",
        "health": "/health",
    }


@app.get("/health")
def health():
    return {
        "status": "ok",
        "db_mode": get_db_mode(),
    }


# Track A will register module routers here (M1 & M2):
# from app.api.v1 import queue, fees, voice, quotes, followups
# app.include_router(queue.router, prefix="/api/v1")
# app.include_router(fees.router, prefix="/api/v1")
# app.include_router(voice.router, prefix="/api/v1")
# app.include_router(quotes.router, prefix="/api/v1")
# app.include_router(followups.router, prefix="/api/v1")
