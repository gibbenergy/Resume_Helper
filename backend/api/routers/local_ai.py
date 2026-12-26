"""
Local AI router - download AI models for the local AI programs. This app can also install
one of these programs itself: llama.cpp.
"""

import logging
from typing import Any, Dict

import psutil
import requests
from fastapi import APIRouter, HTTPException

from backend.api.models import LocalModelRequest
from backend.core.infrastructure.config.env_loader import EnvLoader
from backend.core.infrastructure.providers.local_programs import LOCAL_PROGRAMS
from backend.core.infrastructure.providers.model_catalog import PREFIXES
from backend.core.infrastructure.providers.model_downloads import LocalAIError, ModelDownloads

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/local-ai", tags=["local-ai"])


def _find(provider: str) -> ModelDownloads:
    key = EnvLoader.PROVIDER_MAPPING.get(provider)
    if key not in LOCAL_PROGRAMS:
        raise HTTPException(status_code=400, detail="Unknown local AI program")
    return LOCAL_PROGRAMS[key]


@router.get("/models")
def get_models(provider: str = "llama.cpp") -> Dict[str, Any]:
    """List the models that can be downloaded and fit in this computer's memory."""
    program = _find(provider)
    if not program.is_supported:
        return {"success": True, "supported": False, "models": []}
    try:
        downloaded = program.downloaded()  # First, because this fails fast if the program is not running
        models = program.available_models()
    except LocalAIError as e:
        raise HTTPException(status_code=500, detail=str(e))
    except requests.RequestException as e:
        logger.warning(f"Could not load the list of local models: {type(e).__name__}")
        raise HTTPException(status_code=502, detail="The model list could not be loaded. Check your internet connection.")
    key = EnvLoader.PROVIDER_MAPPING[provider]
    # The program can use another name than our list. The prefix is the one of the model box.
    models = [{**model, "id": f"{PREFIXES.get(key, key)}/{downloaded.get(model['name'], model['name'])}",
               "downloaded": model["name"] in downloaded} for model in models]
    return {
        "success": True,
        "supported": True,
        "program": program.program,
        "can_cancel": program.can_cancel,
        "can_delete": program.can_delete,
        "memory_gb": round(psutil.virtual_memory().total / 2**30),
        "models": sorted(models, key=lambda model: (not model["downloaded"], model["size"])),
    }


@router.delete("/models")
def delete_model(name: str, provider: str = "llama.cpp") -> Dict[str, Any]:
    """Delete a downloaded model."""
    program = _find(provider)
    if not program.can_delete:
        raise HTTPException(status_code=400, detail=f"Please delete this model in {program.program}.")
    try:
        program.delete_model(name)
    except (LocalAIError, requests.RequestException) as e:
        logger.warning(f"Could not delete a local model: {type(e).__name__}")
        raise HTTPException(status_code=400, detail="The model could not be deleted.")
    return {"success": True}


@router.get("/download")
def get_download(provider: str = "llama.cpp") -> Dict[str, Any]:
    """Tell how far the current or last download is."""
    return {"success": True, **_find(provider).download_state()}


@router.post("/download")
def start_download(request: LocalModelRequest) -> Dict[str, Any]:
    """Start downloading a model, and llama.cpp first if needed."""
    program = _find(request.provider)
    if not program.is_supported:
        raise HTTPException(status_code=400, detail="Downloading local models works only on Windows for now.")
    try:
        program.start_download(request.name)
    except LocalAIError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except requests.RequestException:
        raise HTTPException(status_code=502, detail="The model list could not be loaded. Check your internet connection.")
    return {"success": True, **program.download_state()}


@router.delete("/download")
def cancel_download(provider: str = "llama.cpp") -> Dict[str, Any]:
    """Stop the running download. Its unfinished files are deleted, but Ollama keeps them to continue later."""
    program = _find(provider)
    if not program.can_cancel:
        raise HTTPException(status_code=400, detail=f"Please stop this download in {program.program}.")
    program.cancel_download()
    return {"success": True, **program.download_state()}
