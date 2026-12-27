"""
Environment configuration loader.
Handles .env file parsing and provider configuration.
"""

import os
import logging
from threading import Lock
from typing import Dict, Optional, Tuple

logger = logging.getLogger(__name__)

ENV_FILE_ENV_VAR = "RESUME_HELPER_ENV_FILE"

# Saving reads the whole file and writes it again, so only one save may run at a time
_save_lock = Lock()


def resolve_env_file_path(project_root: Optional[str] = None) -> str:
    """Return the .env path, honoring the RESUME_HELPER_ENV_FILE override."""
    override = os.environ.get(ENV_FILE_ENV_VAR)
    if override:
        return override
    if project_root is None:
        current_dir = os.path.dirname(os.path.abspath(__file__))
        project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(current_dir))))
    return os.path.join(project_root, '.env')


class EnvLoader:
    """Loads and manages environment configuration."""
    
    PROVIDER_MAPPING = {
        "OpenAI": "openai",
        "Anthropic (Claude)": "anthropic",
        "Google (Gemini)": "google",
        "Ollama (Local)": "ollama",
        "llama.cpp": "llamacpp",
        "LM Studio": "lmstudio",
        "Lemonade": "lemonade",
        "Groq (High-Speed)": "groq",
        "Perplexity (Search)": "perplexity",
        "xAI (Grok)": "xai"
    }
    
    LOCAL_PROVIDERS = ["ollama", "llamacpp", "lmstudio", "lemonade"]
    
    # Names an API key can be saved under. New keys use the first one.
    KEY_NAMES = {
        "openai": ("OPENAI_API_KEY",),
        "anthropic": ("ANTHROPIC_API_KEY",),
        "google": ("GOOGLE_API_KEY", "GEMINI_API_KEY"),
        "groq": ("GROQ_API_KEY",),
        "perplexity": ("PERPLEXITY_API_KEY",),
        "xai": ("XAI_API_KEY",),
    }
    
    def __init__(self, project_root: Optional[str] = None):
        """Initialize with optional project root path."""
        self.env_file_path = resolve_env_file_path(project_root)
        self.project_root = os.path.dirname(self.env_file_path)
    
    def load_env_vars(self) -> Dict[str, str]:
        """Load all environment variables from .env file."""
        try:
            return self._read_env_file()
        except Exception as e:
            logger.warning(f"Could not load .env file: {e}")
            return {}
    
    def _read_env_file(self) -> Dict[str, str]:
        env_vars = {}
        if os.path.exists(self.env_file_path):
            with open(self.env_file_path, 'r', encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith('#') and '=' in line:
                        key, value = line.split('=', 1)
                        env_vars[key.strip()] = value.strip().strip('"').strip("'")
        return env_vars
    
    def get_saved_provider_config(self) -> Tuple[str, Optional[str], Optional[str]]:
        """
        Get saved provider configuration from .env file.
        
        Returns:
            Tuple of (provider, model, api_key)
        """
        env_vars = self.load_env_vars()
        
        ui_provider = env_vars.get("RESUME_HELPER_LAST_PROVIDER")
        saved_provider = self.PROVIDER_MAPPING.get(ui_provider, "ollama")
        saved_model = env_vars.get("RESUME_HELPER_LAST_MODEL") or None
        
        if saved_provider in self.LOCAL_PROVIDERS:
            saved_api_key = "sk-no-key-required"
        else:
            names = self.KEY_NAMES[saved_provider]
            saved_api_key = next((env_vars[name] for name in names if env_vars.get(name)), None)
        
        return saved_provider, saved_model, saved_api_key
    
    def save_env_var(self, key: str, value: str) -> bool:
        """
        Save an environment variable to .env file.
        
        Returns:
            True if successful, False otherwise
        """
        try:
            with _save_lock:
                # If the file cannot be read, this stops here instead of losing the other settings
                env_vars = self._read_env_file()
                env_vars[key] = value
                
                with open(self.env_file_path, 'w', encoding='utf-8') as f:
                    for env_key, env_value in env_vars.items():
                        f.write(f'{env_key}={env_value}\n')
            
            os.environ[key] = value
            return True
        except Exception as e:
            logger.warning(f"Failed to save {key} to .env file: {e}")
            return False
 
