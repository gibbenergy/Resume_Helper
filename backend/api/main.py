"""
FastAPI main application entry point.
"""

import logging
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from backend.api.routers import resume, ai, applications, local_ai, pdf, profiles

logger = logging.getLogger(__name__)

# The app's own address. The start script and frontend/vite.config.ts use the same port.
APP_ORIGINS = ["http://localhost:5174", "http://127.0.0.1:5174"]

app = FastAPI(
    title="Resume Helper API",
    description="API for Resume Helper application",
    version="1.0.0"
)

# Custom validation error handler
@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    """Log only which fields failed validation, never the submitted values."""
    sanitized_errors = [
        {
            "loc": err.get("loc"),
            "msg": err.get("msg"),
            "type": err.get("type"),
        }
        for err in exc.errors()
    ]
    failed_fields = [
        ".".join(str(part) for part in (err.get("loc") or ()))
        for err in sanitized_errors
    ]
    logger.error(
        "Validation error on %s %s: fields=%s",
        request.method,
        request.url.path,
        failed_fields,
    )
    return JSONResponse(
        status_code=422,  # the named constant differs between Starlette versions
        content={"detail": sanitized_errors},
    )

# Only the app's own pages may read replies
app.add_middleware(
    CORSMiddleware,
    allow_origins=APP_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def refuse_other_websites(request: Request, call_next):
    """
    Refuse requests sent by pages of any other website.

    The CORS rules above only stop other sites from reading replies. Without
    this check their requests would still run, and could change or delete data.
    """
    origin = request.headers.get("origin")
    if origin is not None and origin not in APP_ORIGINS:
        return JSONResponse(
            status_code=status.HTTP_403_FORBIDDEN,
            content={"detail": "Requests from other websites are not allowed"},
        )
    return await call_next(request)


# Refuse addresses that only pretend to be this computer (DNS rebinding)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

# Include routers
app.include_router(resume.router)
app.include_router(ai.router)
app.include_router(local_ai.router)
app.include_router(applications.router)
app.include_router(pdf.router)
app.include_router(profiles.router)


@app.get("/")
async def root():
    """Root endpoint."""
    return {"message": "Resume Helper API", "version": "1.0.0"}


@app.get("/health")
async def health():
    """Health check endpoint."""
    return {"status": "healthy"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=5000)

 
