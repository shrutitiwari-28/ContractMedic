import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import router
from app.core.logging_config import setup_logging
from backend.app.api.repair_routes import router as repair_router
from backend.app.api.agent_routes import router as agent_router

setup_logging()
logger = logging.getLogger("contractmedic")

app = FastAPI(
    title="ContractMedic API",
    description="Autonomous AI Software Integration Engineer",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    logger.info("Request started: %s %s", request.method, request.url.path)

    response = await call_next(request)

    logger.info(
        "Request completed: %s %s | Status: %s",
        request.method,
        request.url.path,
        response.status_code,
    )

    return response


@app.exception_handler(Exception)
async def handle_unexpected_errors(request: Request, exc: Exception):
    logger.exception(
        "Unexpected error while processing %s %s",
        request.method,
        request.url.path,
    )

    return JSONResponse(
        status_code=500,
        content={"detail": "An internal server error occurred."},
    )


app.include_router(router)

logger.info("ContractMedic API initialized successfully")

app.include_router(repair_router)
app.include_router(agent_router)
