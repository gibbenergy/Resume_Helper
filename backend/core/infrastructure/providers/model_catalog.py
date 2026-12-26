"""
Model lists for every AI provider, so this app does not contain any model names.

Hosted providers: LiteLLM's public list. LiteLLM downloads the current list each
time the app starts, and uses the copy in its package when offline.
Local providers: the models that the running server reports.
"""

import re
import time
from datetime import date
from typing import Dict, List, Optional

import litellm
import requests
from litellm.litellm_core_utils.get_model_cost_map import get_model_cost_map_source_info

from backend.core.infrastructure.providers.local_ai import local_ai
from backend.core.infrastructure.providers.local_provider_config import get_base_url, is_local_provider

# The name LiteLLM expects before the model, where it differs from our provider name
PREFIXES = {"google": "gemini", "llamacpp": "openai", "lmstudio": "openai", "lemonade": "openai"}

# Trial versions, moving names, and models for special purposes or approved customers only
NOT_FOR_RESUMES = re.compile(
    r"^ft:|-latest|-exp-|beta|experimental|robotics|safeguard|-search|customtools|learnlm"
    r"|cyber|daybreak|rosalind|mythos|-law$"
)
DATE = re.compile(r"-\d{4}(-\d\d-\d\d|\d{4})?(?=-|$)")
VERSION = re.compile(r"(\d+)(?:[.-](\d{1,2}))?(?![\w.])")

# The suggested model is the newest one up to this price (US dollars per input token)
MAX_DEFAULT_PRICE = 5 / 1_000_000

# LiteLLM downloads the current list in the background, normally in under a second
_DOWNLOAD_DEADLINE = time.monotonic() + 5


def full_name(provider: str, model: str) -> str:
    """Add the provider in front of the model name, which LiteLLM needs to reach the right one."""
    prefix = PREFIXES.get(provider, provider) + "/"
    return model if model.startswith(prefix) else prefix + model


def list_models(provider: str) -> List[str]:
    """Return the models that can be used, newest first. Fails if a local server is not running."""
    if is_local_provider(provider):
        return _local_models(provider)
    
    models = _hosted_models(provider)
    return sorted(models, key=lambda name: (_version(name), _price(models[name])), reverse=True)


def default_model(provider: str, models: Optional[List[str]] = None) -> Optional[str]:
    """Suggest a model: the newest one at a moderate price, or the first one a local server has."""
    models = list_models(provider) if models is None else models
    if not is_local_provider(provider):
        known = _hosted_models(provider)
        moderate = [name for name in models if "preview" not in name and _price(known.get(name, {})) <= MAX_DEFAULT_PRICE]
        models = moderate or models
    return models[0] if models else None


def max_output_tokens(provider: str, model: str) -> Optional[int]:
    """Return the longest answer a hosted model can give, if known."""
    if is_local_provider(provider):
        return None
    return _info(provider, model).get("max_output_tokens")


def has_price(provider: str, model: str) -> bool:
    """Tell whether LiteLLM's list has a price for a hosted model. A price of 0 means free."""
    return "input_cost_per_token" in _info(provider, model)


def _info(provider: str, model: str) -> dict:
    name = full_name(provider, model)
    return litellm.model_cost.get(name) or litellm.model_cost.get(name.split("/", 1)[1]) or {}


def _wait_for_current_list() -> None:
    """Just after the app starts, give LiteLLM a moment to download the current list."""
    while time.monotonic() < _DOWNLOAD_DEADLINE:
        source = get_model_cost_map_source_info()
        if source["source"] == "remote" or source["is_env_forced"] or source["fallback_reason"]:
            return
        time.sleep(0.1)


def _hosted_models(provider: str) -> Dict[str, dict]:
    _wait_for_current_list()
    prefix = PREFIXES.get(provider, provider)
    models = {
        full_name(provider, name): info
        for name, info in litellm.model_cost.items()
        if info.get("litellm_provider") == prefix and _is_usable(name, info)
    }
    # Leave out dated copies such as "model-2026-01-31" when "model" is there too
    return {name: info for name, info in models.items() if DATE.sub("", name) == name or DATE.sub("", name) not in models}


def _is_usable(name: str, info: dict) -> bool:
    # The app needs JSON answers. The list does not say this for Perplexity, where only
    # the current models are marked for web search.
    gives_json = info.get("supports_response_schema") or (
        info["litellm_provider"] == "perplexity" and info.get("supports_web_search"))
    return bool(
        info.get("mode") == "chat"
        and gives_json
        and (info.get("supported_output_modalities") or ["text"]) == ["text"]
        and not info.get("supports_audio_output")
        and (info.get("deprecation_date") or "9999") > date.today().isoformat()
        and not NOT_FOR_RESUMES.search(name)
    )


def _version(name: str) -> float:
    match = VERSION.search(name.rsplit("/", 1)[-1])
    return float(f"{match[1]}.{match[2] or 0}") if match else 0.0


def _price(info: dict) -> float:
    return info.get("input_cost_per_token") or 0.0


def _local_models(provider: str) -> List[str]:
    if provider == "llamacpp" and local_ai.is_installed:
        names = local_ai.downloaded_models()
    else:
        path = "/api/tags" if provider == "ollama" else "/models"
        response = requests.get(get_base_url(provider) + path, timeout=5)
        response.raise_for_status()
        data = response.json()
        names = [m["name"] for m in data.get("models", [])] if provider == "ollama" else [m["id"] for m in data.get("data", [])]
    # The prefix is always added here: some servers have names that already start with "openai/"
    prefix = PREFIXES.get(provider, provider)
    return [f"{prefix}/{name}" for name in names if "embed" not in name.lower() and "whisper" not in name.lower()]
