"""
AI workflow router - job analysis, resume tailoring, cover letters, etc.
"""

import logging
from typing import Dict, Any
from fastapi import APIRouter, Depends, HTTPException

logger = logging.getLogger(__name__)

from backend.api.dependencies import get_resume_helper
from backend.api.models import (
    JobAnalysisRequest,
    TailorResumeRequest,
    CoverLetterRequest,
    ImprovementSuggestionsRequest,
    TestAPIKeyRequest,
    AISettingsRequest
)
from backend.core.services import ResumeService as ResumeHelper
from backend.core.infrastructure.config.env_loader import EnvLoader
from backend.core.infrastructure.providers import cost_tracker, model_catalog

router = APIRouter(prefix="/api/ai", tags=["ai"])

# Routes that wait for an AI are plain "def": FastAPI then runs them in the background,
# so the rest of the app keeps working meanwhile.


@router.post("/analyze-job")
def analyze_job(
    request: JobAnalysisRequest,
    resume_helper: ResumeHelper = Depends(get_resume_helper)
) -> Dict[str, Any]:
    """Analyze job description with resume matching."""
    try:
        resume_dict = request.resume_data.dict()
        return resume_helper.analyze_job_description(
            request.job_description,
            request.model,
            resume_data=resume_dict
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error analyzing job: {str(e)}")


@router.post("/tailor-resume")
def tailor_resume(
    request: TailorResumeRequest,
    resume_helper: ResumeHelper = Depends(get_resume_helper)
) -> Dict[str, Any]:
    """Tailor resume to job description."""
    try:
        resume_dict = request.resume_data.dict()
        return resume_helper.ai_workflows.tailor_resume(
            resume_dict,
            request.job_description,
            request.model,
            request.user_prompt,
            request.job_analysis_data
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error tailoring resume: {str(e)}")


@router.post("/generate-cover-letter")
def generate_cover_letter(
    request: CoverLetterRequest,
    resume_helper: ResumeHelper = Depends(get_resume_helper)
) -> Dict[str, Any]:
    """Generate cover letter."""
    try:
        resume_dict = request.resume_data.dict()
        return resume_helper.ai_workflows.generate_cover_letter(
            resume_dict,
            request.job_description,
            request.model,
            request.user_prompt,
            request.job_analysis_data
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error generating cover letter: {str(e)}")


@router.post("/improvement-suggestions")
def get_improvement_suggestions(
    request: ImprovementSuggestionsRequest,
    resume_helper: ResumeHelper = Depends(get_resume_helper)
) -> Dict[str, Any]:
    """Get improvement suggestions for resume."""
    try:
        logger.info(f"Improvement suggestions request received - model: {request.model}, has_job_analysis: {request.job_analysis_data is not None}")
        resume_dict = request.resume_data.dict()
        return resume_helper.ai_workflows.get_improvement_suggestions(
            resume_dict,
            request.job_description,
            request.model,
            request.job_analysis_data
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error getting suggestions: {str(e)}")


@router.post("/test-api-key")
def test_api_key(
    request: TestAPIKeyRequest,
    resume_helper: ResumeHelper = Depends(get_resume_helper)
) -> Dict[str, Any]:
    """Test an AI provider. The key and the choice are saved only if it works."""
    if request.provider not in EnvLoader.PROVIDER_MAPPING:
        raise HTTPException(status_code=400, detail="Unknown AI provider")
    
    # A copied key can contain spaces or line breaks
    api_key = "".join(request.api_key.split())
    success, message = resume_helper.connect_provider(request.provider, request.model or None, api_key or None)
    return {
        "success": success,
        "message": message,
        "provider": EnvLoader.PROVIDER_MAPPING[request.provider]
    }


@router.get("/settings")
def get_settings(resume_helper: ResumeHelper = Depends(get_resume_helper)) -> Dict[str, Any]:
    """Get the chosen AI provider and model, and whether a key is saved."""
    return {"success": True, **resume_helper.get_ai_settings()}


@router.post("/settings")
def save_settings(
    request: AISettingsRequest,
    resume_helper: ResumeHelper = Depends(get_resume_helper)
) -> Dict[str, Any]:
    """Switch to an AI provider and model, and remember them for the next start."""
    if request.provider not in EnvLoader.PROVIDER_MAPPING:
        raise HTTPException(status_code=400, detail="Unknown AI provider")
    
    resume_helper.choose_provider(request.provider, request.model or None)
    return {"success": True, **resume_helper.get_ai_settings()}


@router.get("/providers")
async def get_providers() -> Dict[str, Any]:
    """Get available AI providers."""
    return {"success": True, "providers": list(EnvLoader.PROVIDER_MAPPING)}


@router.get("/models")
def get_models(provider: str) -> Dict[str, Any]:
    """Get available models for a provider."""
    mapped_provider = EnvLoader.PROVIDER_MAPPING.get(provider, provider.lower())
    try:
        models = model_catalog.list_models(mapped_provider)
    except Exception as e:
        logger.warning(f"Could not fetch models from {mapped_provider}: {type(e).__name__}")
        models = []
    
    return {
        "success": True,
        "models": models,
        "default": model_catalog.default_model(mapped_provider, models)
    }


@router.get("/cost")
def get_cost() -> Dict[str, Any]:
    """Get the estimated AI cost of this session."""
    return {"success": True, **cost_tracker.session_cost.summary()}


@router.post("/update-litellm")
def update_litellm() -> Dict[str, Any]:
    """Update LiteLLM package to get current market pricing for cost estimation."""
    try:
        from backend.core.infrastructure.providers.auto_updater import force_update_litellm
        result = force_update_litellm()
        return {
            "success": True,
            "message": result
        }
    except ImportError:
        return {
            "success": False,
            "message": "Auto-updater module not found"
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error updating LiteLLM: {str(e)}")
 
