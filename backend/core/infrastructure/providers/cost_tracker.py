"""
AI cost of this session, from starting the app until closing it.

Every answer from a hosted AI is added once, whatever the model, resume or job. Answers
that turn out to be unusable count too, because the provider charges for them.
LiteLLM calculates the cost. It is an estimate; the provider's bill is the real number.
"""

import logging
from threading import Lock
from typing import Any, Dict, Optional

import litellm

from backend.core.infrastructure.providers import model_catalog

logger = logging.getLogger(__name__)


class SessionCost:
    """A running total that several requests can add to at the same time."""
    
    def __init__(self):
        self._lock = Lock()
        self._total = 0.0
        self._without_price = 0
    
    def add(self, provider: str, model: str, answer: Any) -> None:
        """Add the cost of one answer. Local AI is free, whatever the model is called."""
        if model_catalog.is_local_provider(provider):
            return
        cost = self._calculate(provider, model, answer)
        with self._lock:
            if cost is None:
                self._without_price += 1
            else:
                self._total += cost
    
    def summary(self) -> Dict[str, Any]:
        with self._lock:
            display = f"${self._total:.6f}"
            if self._without_price:
                answers = "answer" if self._without_price == 1 else "answers"
                display += f" + {self._without_price} {answers} with unknown price"
            return {"cost": self._total, "display": display}
    
    @staticmethod
    def _calculate(provider: str, model: str, answer: Any) -> Optional[float]:
        # Without a price in its list, LiteLLM can return 0, which would look free
        if not model_catalog.has_price(provider, model):
            return None
        try:
            return litellm.completion_cost(completion_response=answer, model=model,
                                           custom_llm_provider=model_catalog.PREFIXES.get(provider, provider))
        except Exception as e:
            logger.warning(f"Could not calculate the cost for {model}: {type(e).__name__}")
            return None


session_cost = SessionCost()
