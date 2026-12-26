"""
Local AI router - download AI models and llama.cpp, which runs them on this computer.
"""

import logging
from typing import Any, Dict

import psutil
import requests
from fastapi import APIRouter, HTTPException

from backend.api.models import LocalModelRequest
from backend.core.infrastructure.providers.local_ai import LocalAIError, local_ai
from backend.core.infrastructure.providers.model_catalog import full_name

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/local-ai", tags=["local-ai"])


@router.get("/models")
def get_models() -> Dict[str, Any]:
    """List the models that can be downloaded and fit in this computer's memory."""
    if not local_ai.is_supported:
        return {"success": True, "supported": False, "models": []}
    try:
        models = local_ai.available_models()
        downloaded = local_ai.downloaded_models() if local_ai.is_installed else []
    except LocalAIError as e:
        raise HTTPException(status_code=500, detail=str(e))
    except requests.RequestException as e:
        logger.warning(f"Could not load the list of local models: {type(e).__name__}")
        raise HTTPException(status_code=502, detail="The model list could not be loaded. Check your internet connection.")
    models = [{**model, "id": full_name("llamacpp", model["name"]), "downloaded": model["name"] in downloaded}
              for model in models]
    return {
        "success": True,
        "supported": True,
        "memory_gb": round(psutil.virtual_memory().total / 2**30),
        "models": sorted(models, key=lambda model: (not model["downloaded"], model["size"])),
    }


@router.delete("/models")
def delete_model(name: str) -> Dict[str, Any]:
    """Delete a downloaded model."""
    try:
        local_ai.delete_model(name)
    except (LocalAIError, requests.RequestException) as e:
        logger.warning(f"Could not delete a local model: {type(e).__name__}")
        raise HTTPException(status_code=400, detail="The model could not be deleted.")
    return {"success": True}


@router.get("/download")
def get_download() -> Dict[str, Any]:
    """Tell how far the current or last download is."""
    return {"success": True, **local_ai.download_state()}


@router.post("/download")
def start_download(request: LocalModelRequest) -> Dict[str, Any]:
    """Start downloading a model, and llama.cpp first if needed."""
    if not local_ai.is_supported:
        raise HTTPException(status_code=400, detail="Downloading local models works only on Windows for now.")
    try:
        local_ai.start_download(request.name)
    except LocalAIError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except requests.RequestException:
        raise HTTPException(status_code=502, detail="The model list could not be loaded. Check your internet connection.")
    return {"success": True, **local_ai.download_state()}


@router.delete("/download")
def cancel_download() -> Dict[str, Any]:
    """Stop the running download and delete its unfinished files."""
    local_ai.cancel_download()
    return {"success": True, **local_ai.download_state()}
