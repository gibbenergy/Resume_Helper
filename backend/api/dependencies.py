"""
Dependencies for FastAPI application.
Provides shared instances like ResumeHelper.
"""

from threading import Lock
from backend.core.services import ResumeService as ResumeHelper

# Global instance
_resume_helper: ResumeHelper = None
_lock = Lock()

def get_resume_helper() -> ResumeHelper:
    """Get or create ResumeHelper instance."""
    global _resume_helper
    # The screen sends several requests at once when it opens
    with _lock:
        if _resume_helper is None:
            _resume_helper = ResumeHelper()
    return _resume_helper

 
