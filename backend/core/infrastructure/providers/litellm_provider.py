"""
LiteLLM Provider - A unified AI provider using LiteLLM

This module provides a unified interface to multiple AI providers (OpenAI, Claude, Gemini, Ollama, etc.) 
using the LiteLLM library. This is part of Phase 2 of the multi-provider architecture migration.
"""

import os
import json
import logging
import uuid
import re
from typing import Dict, List, Optional, Union, Any, Tuple
from dotenv import load_dotenv

import litellm
from litellm import completion
from litellm.exceptions import APIError, AuthenticationError, RateLimitError, APIConnectionError

from backend.core.infrastructure.config.env_loader import EnvLoader, resolve_env_file_path
from backend.core.infrastructure.providers import cost_tracker, model_catalog
from backend.core.infrastructure.providers.local_ai import local_ai
from backend.core.infrastructure.providers.local_provider_config import get_base_url, is_local_provider
from backend.core.infrastructure.providers.model_downloads import CONTEXT_SIZE

load_dotenv(resolve_env_file_path())

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Local servers ignore the key, but LiteLLM needs one
LOCAL_API_KEY = "sk-no-key-required"

# Thinking is off, because small models can think until the limit is reached, and then give no
# answer. Every program has its own name for this. The llama.cpp of this app is started without it.
LOCAL_OPTIONS = {
    "ollama": {"think": False, "num_ctx": CONTEXT_SIZE},
    "lmstudio": {"extra_body": {"reasoning_effort": "none"}},
}

# LM Studio refuses the usual "json_object", but accepts a description of any JSON object
ANY_JSON_OBJECT = {"type": "json_schema", "json_schema": {"name": "answer", "schema": {"type": "object"}}}

TOO_LONG = re.compile(r"\((\d+) tokens\) exceeds the available context size \((\d+) tokens\)")
MORE_ROOM = {
    "lmstudio": f"In LM Studio, load the model with a context length of {CONTEXT_SIZE} or more.",
}


class LiteLLMProvider:
    """
    A unified AI provider using LiteLLM that supports 100+ LLM providers.
    
    This provider can switch between different AI services (OpenAI, Claude, Gemini, Ollama, etc.)
    through a single unified interface powered by LiteLLM.
    """
    
    def __init__(self, provider: str = "openai", model: Optional[str] = None, api_key: Optional[str] = None, base_url: Optional[str] = None):
        """Initialize the LiteLLM Provider."""
        self.provider = provider.lower()
        self.current_model = model  # None means the suggested model
        self.is_local = is_local_provider(self.provider)
        # The key and address go with each request, so providers cannot overwrite each other's
        self.api_key = LOCAL_API_KEY if self.is_local else api_key or self._find_saved_key()
        self.custom_base_url = base_url or (get_base_url(self.provider) if self.is_local else None)
        
        litellm.drop_params = True
        
        logger.info(f"LiteLLM Provider initialized with {self.provider} using model {self.current_model or 'default'}")
    
    def _find_saved_key(self) -> Optional[str]:
        """Get the saved API key for the current provider."""
        names = EnvLoader.KEY_NAMES.get(self.provider, ())
        return next((os.environ[name] for name in names if os.getenv(name)), None)
    
    def _call_litellm_completion(self, messages: List[Dict[str, str]], model: Optional[str] = None, **kwargs) -> Tuple[Optional[Dict], Optional[str]]:
        """Call LiteLLM completion API with error handling."""
        try:
            model_to_use = model or self.current_model or model_catalog.default_model(self.provider)
            if not model_to_use:
                return None, "No AI model is available. Please choose a model first."
            model_to_use = model_catalog.full_name(self.provider, model_to_use)
            
            limit = model_catalog.max_output_tokens(self.provider, model_to_use)
            if limit and kwargs.get("max_tokens", 0) > limit:
                kwargs["max_tokens"] = limit
            
            if self.provider == "ollama":
                # Ollama's chat address keeps the thinking of a model such as gpt-oss out of the answer
                model_to_use = model_to_use.replace("ollama/", "ollama_chat/", 1)
            
            if self.api_key:
                kwargs["api_key"] = self.api_key
            if self.is_local:
                kwargs["api_base"] = self.custom_base_url
            if self.provider == "llamacpp" and local_ai.is_installed:
                kwargs["api_base"] = local_ai.start() + "/v1"
                kwargs["api_key"] = local_ai.key
            
            kwargs.update(LOCAL_OPTIONS.get(self.provider, {}))
            
            # Local models also need to be told in the prompt
            if self.is_local and "response_format" in kwargs:
                logger.info(f"{self.provider} detected - adding JSON instruction to prompt")
                if self.provider == "lmstudio":
                    kwargs["response_format"] = ANY_JSON_OBJECT
                elif self.provider == "lemonade":
                    kwargs.pop("response_format")
                if messages and len(messages) > 0:
                    last_msg = messages[-1]["content"]
                    if "JSON" in last_msg or "json" in last_msg:
                        messages[-1]["content"] = last_msg + "\n\nIMPORTANT: Return ONLY valid JSON, no other text or explanation."
            
            # Use raw HTTP client for Lemonade to bypass LiteLLM response parsing issues
            if self.provider == "lemonade" and self.custom_base_url:
                import requests
                url = f"{self.custom_base_url}/chat/completions"
                # Strip any provider prefix (openai/, ollama/, etc.) from model name for actual API call
                api_model = model_to_use
                for prefix in ["openai/", "ollama/", "lemonade/"]:
                    if api_model.startswith(prefix):
                        api_model = api_model[len(prefix):]
                        break
                payload = {
                    "model": api_model,
                    "messages": messages,
                    **{k: v for k, v in kwargs.items() if k not in ["api_base", "api_key", "custom_llm_provider"]}
                }
                
                logger.info(f"Direct API call to Lemonade: {url} with model {api_model}")
                logger.info(f"Payload: {len(messages)} messages, max_tokens: {payload.get('max_tokens', 'not set')}")
                resp = requests.post(url, json=payload, timeout=300)
                resp.raise_for_status()
                data = resp.json()
                logger.info(f"Lemonade response status: {resp.status_code}")
                
                # Check for error in response body (Lemonade returns 200 with error in body)
                if "error" in data:
                    error_info = data["error"]
                    error_msg = error_info.get("message", str(error_info))
                    error_details = error_info.get("details", {}).get("response", {}).get("error", {})
                    if error_details.get("type") == "exceed_context_size_error":
                        n_ctx = error_details.get("n_ctx", "unknown")
                        n_prompt = error_details.get("n_prompt_tokens", "unknown")
                        error_msg = (
                            f"❌ CONTEXT SIZE ERROR: Model has {n_ctx} tokens but your prompt needs {n_prompt} tokens.\n\n"
                            f"📋 TO FIX: Run this command in your terminal:\n\n"
                            f"    lemonade-server serve --ctx-size 8192\n\n"
                            f"This will restart Lemonade with 8192 token context (enough for Resume Helper)."
                        )
                    logger.error("Lemonade returned an error")
                    return None, error_msg
                
                # Extract content, handling reasoning_content for DeepSeek-R1 models
                content = ""
                finish_reason = None
                if "choices" in data and len(data["choices"]) > 0:
                    choice = data["choices"][0]
                    message_data = choice.get("message", {})
                    content = message_data.get("content", "")
                    finish_reason = choice.get("finish_reason")
                    
                    # Handle reasoning models - use reasoning_content if content is empty
                    if not content and "reasoning_content" in message_data and message_data["reasoning_content"]:
                        content = message_data["reasoning_content"]
                        logger.info(f"Using reasoning_content as fallback (content was empty), length: {len(content)}")
                    elif "reasoning_content" in message_data and message_data["reasoning_content"]:
                        # Reasoning is separate, just use final content
                        logger.info("DeepSeek-R1 reasoning model detected with separate reasoning")
                    
                    logger.info(f"Extracted content length: {len(content)}")
                else:
                    logger.error(f"No choices in response! Fields received: {list(data)}")
                    return None, f"Lemonade returned empty response. Check server logs."
                
                # Check if hit token limit
                if finish_reason == "length":
                    usage = data.get("usage", {})
                    prompt_tokens = usage.get("prompt_tokens", 0)
                    total_tokens = usage.get("total_tokens", 0)
                    
                    # If we got some content despite hitting limit, use it
                    if content and len(content) > 0:
                        logger.warning(f"⚠️ Token limit reached but got partial response ({len(content)} chars). Prompt: {prompt_tokens} tokens, Total: {total_tokens} tokens")
                    else:
                        # No content at all - this is a real error
                        error_msg = f"❌ Token limit reached with no usable response. Model context: {total_tokens} tokens (prompt: {prompt_tokens}). Try a model with larger context or reduce prompt size."
                        logger.error(error_msg)
                        return None, error_msg
                
                result = {
                    "choices": [{"message": {"content": content}}],
                    "model": data.get("model", model_to_use),
                    "usage": data.get("usage", {})
                }
                return result, None
            
            response = completion(model=model_to_use, messages=messages, **kwargs)
            cost_tracker.session_cost.add(self.provider, model_to_use, response)
            
            content = ""
            model_used = model_to_use
            usage_info = {}
            
            choices = getattr(response, 'choices', [])
            if choices and len(choices) > 0:
                first_choice = choices[0]
                finish_reason = getattr(first_choice, 'finish_reason', None)
                message = getattr(first_choice, 'message', None)
                if message:
                    content = getattr(message, 'content', None) or ""
                    
                    # Check for truncation (finish_reason='length' or very short content)
                    if finish_reason == 'length':
                        logger.warning(f"⚠️ LLM response was truncated (finish_reason=length). Content length: {len(content)}")
                    elif len(content) > 0 and len(content) < 50:
                        logger.warning(f"⚠️ LLM response is very short ({len(content)} chars), might be truncated")
                    
                    if len(content) == 0:
                        # Check for refusal or finish_reason
                        refusal = None
                        if hasattr(message, '__dict__'):
                            provider_fields = message.__dict__.get('provider_specific_fields')
                            if provider_fields and isinstance(provider_fields, dict):
                                refusal = provider_fields.get('refusal')
                        
                        if refusal:
                            logger.error("LLM refused to generate content")
                        elif finish_reason == 'length':
                            logger.error(f"LLM hit token limit (finish_reason=length). Consider increasing max_tokens.")
                        
                        # Try alternative access methods
                        if hasattr(message, 'text'):
                            content = message.text or ""
                        elif isinstance(message, dict):
                            content = message.get('content', '')
                    
                    # Store finish_reason in result for caller to check
                    if finish_reason == 'length' and len(content) < 100:
                        # Response was truncated and is too short
                        logger.error(f"❌ LLM response truncated and incomplete ({len(content)} chars)")
                        return None, f"Response was truncated (finish_reason=length). Only received {len(content)} characters. Please increase max_tokens or reduce input size."
            
            model_used = getattr(response, 'model', model_to_use)
                
            usage_info = getattr(response, 'usage', {})
            
            result = {
                "choices": [{"message": {"content": content}}],
                "model": model_used,
                "usage": usage_info
            }
            
            return result, None
        except Exception as e:
            error_msg = f"LiteLLM completion failed: {str(e)}"
            # The full message can quote the key or the prompt, so it is returned but not logged
            logger.error(f"LiteLLM completion failed: {type(e).__name__} (status: {getattr(e, 'status_code', 'none')})")
            return None, self._explain(error_msg)
    
    def _explain(self, error: str) -> str:
        """Say in plain words what to do if the text is too long for a local model."""
        sizes = TOO_LONG.search(error)
        if not sizes:
            return error
        return (f"The resume and the job description are too long for this local AI: they need {sizes[1]} tokens, "
                f"and it has room for {sizes[2]}. {MORE_ROOM.get(self.provider, 'Please shorten them.')}")
    
    def prompt_function(self, messages: List[Dict[str, str]], request_id: Optional[str] = None, 
                       model: Optional[str] = None, **kwargs) -> Dict:
        """Universal prompt function using LiteLLM."""
        if not request_id:
            request_id = str(uuid.uuid4())
        
        response, error = self._call_litellm_completion(messages, model, **kwargs)
        
        if response:
            content = response["choices"][0]["message"]["content"]
            
            current_model = model or self.current_model
            if current_model and ('deepseek-r1' in current_model.lower() or 'r1' in current_model.lower()):
                content = self._parse_reasoning_response(content)
            elif self.is_local and "</think>" in content:
                # Some small models print this mark without an opening one
                content = content.rsplit("</think>", 1)[1].strip()
            
            return {
                "success": True,
                "content": content,
                "usage": response.get("usage", {}),
                "request_id": request_id
            }
        else:
            return {
                "success": False,
                "error": error,
                "request_id": request_id
            }
    
    def check_connection(self) -> Tuple[bool, str]:
        """Ask for a very short answer to see whether the key, model and address work."""
        response, error = self._call_litellm_completion([{"role": "user", "content": "Hello"}], max_tokens=16)
        # An answer cut off by our own small limit still proves that the provider accepted us
        cut_off = error and any(text in error for text in (
            "Response was truncated", "Token limit reached", "output limit was reached"))
        if response or cut_off:
            return True, "✅ Connection successful" if self.is_local else "✅ API key is valid"
        return False, error or "The AI did not answer."
    
    def _parse_reasoning_response(self, content: str) -> str:
        """Parse DeepSeek R1 reasoning response to extract final answer from thinking tags."""
        
        if '<think>' in content:
            pattern = r'<think>.*?</think>\s*'
            final_answer = re.sub(pattern, '', content, flags=re.DOTALL | re.IGNORECASE).strip()
            
            if final_answer:
                logger.debug(f"Removed <think> tags, extracted final answer: '{final_answer[:100]}...'")
                return final_answer
        
        if '<thinking>' in content:
            pattern = r'<thinking>.*?</thinking>\s*'
            final_answer = re.sub(pattern, '', content, flags=re.DOTALL | re.IGNORECASE).strip()
            
            if final_answer:
                logger.debug(f"Removed <thinking> tags, extracted final answer: '{final_answer[:100]}...'")
                return final_answer
        
        return content 

 
