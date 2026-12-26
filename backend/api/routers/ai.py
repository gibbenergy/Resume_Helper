"""
AI workflow router - job analysis, resume tailoring, cover letters, etc.
"""

import json
import logging
from typing import Dict, Any, Optional
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse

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
from backend.core.infrastructure.providers import model_catalog

router = APIRouter(prefix="/api/ai", tags=["ai"])


@router.post("/analyze-job")
async def analyze_job(
    request: JobAnalysisRequest,
    resume_helper: ResumeHelper = Depends(get_resume_helper)
) -> Dict[str, Any]:
    """Analyze job description with resume matching."""
    try:
        resume_dict = request.resume_data.dict()
        result = resume_helper.analyze_job_description(
            request.job_description,
            request.model,
            resume_data=resume_dict
        )
        
        if isinstance(result, dict) and result.get("success") == True and "usage" in result:
            try:
                from backend.core.infrastructure.providers.cost_tracker import track_llm_operation
                usage_obj = result.get("usage", {})
                if not isinstance(usage_obj, dict):
                    usage_dict = {}
                    if hasattr(usage_obj, 'prompt_tokens'):
                        usage_dict['prompt_tokens'] = usage_obj.prompt_tokens
                    if hasattr(usage_obj, 'completion_tokens'):
                        usage_dict['completion_tokens'] = usage_obj.completion_tokens
                    if hasattr(usage_obj, 'total_tokens'):
                        usage_dict['total_tokens'] = usage_obj.total_tokens
                    result_with_dict_usage = result.copy()
                    result_with_dict_usage['usage'] = usage_dict
                else:
                    result_with_dict_usage = result
                
                actual_model = result_with_dict_usage.get("model") or request.model or "unknown"
                
                track_llm_operation(
                    resume_helper.resume_gen.temp_dir,
                    result_with_dict_usage,
                    actual_model,
                    "job_analysis"
                )
            except Exception as cost_error:
                logging.warning(f"Cost tracking failed: {cost_error}")
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error analyzing job: {str(e)}")


@router.post("/tailor-resume")
async def tailor_resume(
    request: TailorResumeRequest,
    resume_helper: ResumeHelper = Depends(get_resume_helper)
) -> Dict[str, Any]:
    """Tailor resume to job description."""
    try:
        resume_dict = request.resume_data.dict()
        result = resume_helper.ai_workflows.tailor_resume(
            resume_dict,
            request.job_description,
            request.model,
            request.user_prompt,
            request.job_analysis_data
        )
        
        if isinstance(result, dict) and result.get("success") == True and "usage" in result:
            try:
                from backend.core.infrastructure.providers.cost_tracker import track_llm_operation
                track_llm_operation(
                    resume_helper.resume_gen.temp_dir,
                    result,
                    request.model or "unknown",
                    "tailor_resume"
                )
            except Exception as cost_error:
                logging.warning(f"Cost tracking failed: {cost_error}")
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error tailoring resume: {str(e)}")


@router.post("/generate-cover-letter")
async def generate_cover_letter(
    request: CoverLetterRequest,
    resume_helper: ResumeHelper = Depends(get_resume_helper)
) -> Dict[str, Any]:
    """Generate cover letter."""
    try:
        resume_dict = request.resume_data.dict()
        result = resume_helper.ai_workflows.generate_cover_letter(
            resume_dict,
            request.job_description,
            request.model,
            request.user_prompt,
            request.job_analysis_data
        )
        
        if isinstance(result, dict) and "usage" in result:
            try:
                from backend.core.infrastructure.providers.cost_tracker import track_llm_operation
                track_llm_operation(
                    resume_helper.resume_gen.temp_dir,
                    result,
                    request.model or "unknown",
                    "cover_letter"
                )
            except Exception as cost_error:
                logging.warning(f"Cost tracking failed: {cost_error}")
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error generating cover letter: {str(e)}")


@router.post("/improvement-suggestions")
async def get_improvement_suggestions(
    request: ImprovementSuggestionsRequest,
    resume_helper: ResumeHelper = Depends(get_resume_helper)
) -> Dict[str, Any]:
    """Get improvement suggestions for resume."""
    try:
        logger.info(f"Improvement suggestions request received - model: {request.model}, has_job_analysis: {request.job_analysis_data is not None}")
        resume_dict = request.resume_data.dict()
        result = resume_helper.ai_workflows.get_improvement_suggestions(
            resume_dict,
            request.job_description,
            request.model,
            request.job_analysis_data
        )
        
        if isinstance(result, dict) and "usage" in result:
            try:
                from backend.core.infrastructure.providers.cost_tracker import track_llm_operation
                track_llm_operation(
                    resume_helper.resume_gen.temp_dir,
                    result,
                    request.model or "unknown",
                    "suggestions"
                )
            except Exception as cost_error:
                logging.warning(f"Cost tracking failed: {cost_error}")
        if isinstance(result, dict):
            return result
        else:
            return {"content": result, "success": True}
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
async def get_cost(
    resume_helper: ResumeHelper = Depends(get_resume_helper)
) -> Dict[str, Any]:
    """Get total cost from cost tracking."""
    try:
        from backend.core.infrastructure.providers.cost_tracker import get_cost_display
        cost_display = get_cost_display(resume_helper.resume_gen.temp_dir)
        
        cost_value = 0.0
        if cost_display and "$" in cost_display:
            try:
                cost_str = cost_display.split("$")[1].strip()
                cost_value = float(cost_str)
            except (ValueError, IndexError):
                pass
        return {
            "success": True,
            "cost": cost_value,
            "display": cost_display
        }
    except Exception as e:
        return {
            "success": True,
            "cost": 0.0,
            "display": "Total Cost: $0.000000"
        }


@router.post("/update-litellm")
async def update_litellm() -> Dict[str, Any]:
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
 
