"""
Resume Service - Core orchestration for resume operations.

This service coordinates between:
- AI workflows (job analysis, resume tailoring, cover letters)
- Resume generation (PDF/DOCX output)
- Provider management (LLM switching)

It does NOT handle:
- File I/O (delegated to adapters)
- Configuration (delegated to EnvLoader)
- Table/form conversion (delegated to ProfileBuilder)
"""

import logging
from typing import Optional, Dict, Any, List, Tuple

from backend.core.infrastructure.config.env_loader import EnvLoader
from backend.core.infrastructure.providers.litellm_provider import LiteLLMProvider
from backend.core.infrastructure.providers.model_catalog import full_name
from backend.core.infrastructure.generators.resume_generator import ResumeGenerator
from backend.core.workflows.resume_workflows import ResumeAIWorkflows
from backend.core.infrastructure.adapters.resume_loader import ResumeLoader
from backend.core.infrastructure.adapters.profile_builder import ProfileBuilder
from backend.core.services.fixture_service import FixtureService

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[logging.StreamHandler()]
)
logger = logging.getLogger(__name__)


class ResumeService:
    """Core orchestration service for resume operations."""
    
    def __init__(self):
        """Initialize the resume service with all dependencies."""
        self.resume_gen = ResumeGenerator()
        self.env_loader = EnvLoader()
        self.fixture_service = FixtureService()
        self._job_analysis_cache = {}
        
        self._initialize_provider()
    
    def _initialize_provider(self):
        """Initialize the LLM provider from saved configuration."""
        try:
            provider, model, api_key = self.env_loader.get_saved_provider_config()
            
            self.litellm_provider = LiteLLMProvider(
                provider=provider,
                model=model,
                api_key=api_key
            )
            self.ai_workflows = ResumeAIWorkflows(self.litellm_provider, self._job_analysis_cache)
            logger.info(f"LiteLLM Provider initialized with {provider}")
        except Exception as e:
            logger.error(f"LiteLLM Provider initialization failed: {e}")
            raise RuntimeError(f"AI provider initialization failed: {e}")
    
    # ========== Provider Management ==========
    
    def connect_provider(self, provider_name: str, model: Optional[str], api_key: Optional[str]) -> Tuple[bool, str]:
        """
        Test an AI provider, and switch to it only if it answers.
        
        Without an API key, the saved one is tested. A new key is saved only if it works.
        """
        provider = EnvLoader.PROVIDER_MAPPING[provider_name]
        candidate = LiteLLMProvider(provider, model, api_key)
        if not candidate.api_key:
            return False, "Please enter an API key first."
        
        success, message = candidate.check_connection()
        if success:
            if api_key and not candidate.is_local:
                self.env_loader.save_env_var(EnvLoader.KEY_NAMES[provider][0], api_key)
            self._use_provider(candidate, provider_name)
        return success, message
    
    def choose_provider(self, provider_name: str, model: Optional[str]) -> None:
        """Switch to an AI provider with its saved key, without testing it."""
        self._use_provider(LiteLLMProvider(EnvLoader.PROVIDER_MAPPING[provider_name], model), provider_name)
    
    def get_ai_settings(self) -> Dict[str, Any]:
        """Return the current AI choice. The key itself is never included."""
        current = self.litellm_provider
        names = {provider: name for name, provider in EnvLoader.PROVIDER_MAPPING.items()}
        return {
            "provider": names[current.provider],
            "model": full_name(current.provider, current.current_model) if current.current_model else None,
            "has_key": bool(current.api_key)
        }
    
    def _use_provider(self, provider: LiteLLMProvider, provider_name: str) -> None:
        """Make this the current AI provider and remember it for the next start."""
        self.litellm_provider = provider
        self.ai_workflows = ResumeAIWorkflows(provider, self._job_analysis_cache)
        self.env_loader.save_env_var("RESUME_HELPER_LAST_PROVIDER", provider_name)
        self.env_loader.save_env_var("RESUME_HELPER_LAST_MODEL", provider.current_model or "")
    
    # ========== AI Workflow Delegation ==========
    
    def analyze_job_description(
        self,
        job_description: str,
        model: Optional[str] = None,
        resume_data: Optional[dict] = None
    ) -> dict:
        """Analyze a job description using AI."""
        return self.ai_workflows.analyze_job_description(job_description, model, resume_data)
    
    # ========== Data Loading (Delegated) ==========
    
    def load_from_json(self, file_path: str) -> List[Any]:
        """Load resume data from JSON file."""
        return ResumeLoader.load_from_json(file_path)
    
    def load_software_developer_example(self) -> List[Any]:
        """Load Software Developer example."""
        return self.fixture_service.load_software_developer_example()
    
    def load_process_engineer_example(self) -> List[Any]:
        """Load Process Engineer example."""
        return self.fixture_service.load_process_engineer_example()
    
    # ========== Profile Building (Delegated) ==========
    
    def build_profile_dict(
        self,
        name_prefix: str,
        email: str,
        full_name: str,
        phone: str,
        current_address: str,
        location: str,
        citizenship: str,
        linkedin_url: str,
        github_url: str,
        portfolio_url: str,
        summary: str,
        education_table: Any,
        experience_table: Any,
        skills_table: Any,
        projects_table: Any,
        certifications_table: Any,
        others_sections_data: Optional[Dict] = None
    ) -> Dict[str, Any]:
        """Build profile dictionary from form values."""
        return ProfileBuilder.build_profile_dict(
            name_prefix, email, full_name, phone, current_address,
            location, citizenship, linkedin_url, github_url, portfolio_url,
            summary, education_table, experience_table, skills_table,
            projects_table, certifications_table, others_sections_data
        )
 
