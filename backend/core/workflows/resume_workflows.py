"""
Resume Helper Business Logic - AI-powered workflows and tasks

This module contains all the specialized AI workflows for resume and job application tasks.
It uses the LiteLLM provider as a foundation but focuses on business logic rather than provider management.
"""

import json
import re
import hashlib
from typing import Dict, List, Optional, Any
import logging
from backend.core.infrastructure.adapters.resume_loader import ResumeLoader
from backend.core.infrastructure.providers.local_provider_config import get_max_tokens
from backend.core.workflows.kept_entries import keep_entries, keep_sections

logger = logging.getLogger(__name__)

# A greeting counts only at the very start and only as whole words, so a letter
# that begins with "Highly motivated" or "Hello Fresh is" is left alone.
_GREETING = re.compile(
    r"(?:dear(?:[ \t]+[^\s,:]+){1,8}|to[ \t]+whom[ \t]+it[ \t]+may[ \t]+concern|(?:hello|hi|greetings)(?:[ \t]+(?:there|all|everyone|team|hiring[ \t]+(?:manager|team)))?)"
    r"[ \t]*(?:[,:!]|(?=\n)|\Z)\s*",
    re.IGNORECASE,
)

# A sign-off is a line with nothing on it but the closing words, and possibly a name.
_SIGN_OFF = re.compile(
    r"(?:(?:yours\s+)?(?:very\s+)?(?:sincerely|faithfully|truly|respectfully|cordially|warmly)(?:\s+yours)?"
    r"|respectfully\s+submitted"
    r"|(?:with\s+)?(?:(?:best|kind|kindest|warm|warmest)\s+)?regards"
    r"|(?:with\s+)?(?:best|warm|warmest)\s+wishes)"
    r"\s*(?:[.!]|,(?:\s*\S+){0,4})?",
    re.IGNORECASE,
)


def _remove_sign_off(text: str) -> str:
    """Remove a closing such as "Sincerely," and the name or contact lines under it."""
    lines = text.rstrip().split("\n")
    filled = [i for i, line in enumerate(lines) if line.strip()]
    for position in range(len(filled) - 1, max(len(filled) - 5, -1), -1):
        line = lines[filled[position]].strip().strip("*_").strip()
        if _SIGN_OFF.fullmatch(line):
            return "\n".join(lines[:filled[position]]).rstrip()
        if len(line) > 60 or len(line.split()) > 6:
            break
    return text

UNUSABLE_ANSWER = "The AI's answer was not in the expected format. Please try again or choose another model."


class ResumeAIWorkflows:
    """
    Business logic class for AI-powered resume and job application workflows.
    
    This class handles the high-level business operations while delegating
    LLM calls to the LiteLLMProvider for clean separation of concerns.
    """
    
    def __init__(self, llm_provider, job_analysis_cache: Optional[Dict[str, Any]] = None):
        """Initialize with an LLM provider instance."""
        self.llm_provider = llm_provider
        # Finished analyses, so asking for the same one again is free. The service passes
        # the same dict again when the AI provider changes.
        self._job_analysis_cache = {} if job_analysis_cache is None else job_analysis_cache
        
    # ===== JOB ANALYSIS WORKFLOWS =====
    
    def _create_cache_key(self, job_description: str, resume_data: Optional[Dict] = None) -> str:
        """Create a cache key for job description and optionally resume data."""
        content = job_description
        if resume_data:
            content += json.dumps(resume_data, sort_keys=True)
        return hashlib.md5(content.encode()).hexdigest()
    
    def _extract_json_from_response(self, content: str) -> str:
        """Extract JSON from response, handling markdown code blocks if present."""
        if not content:
            return content
        
        content = content.strip()
        
        # Remove markdown code block markers if present
        if content.startswith("```"):
            lines = content.split("\n")
            # Remove first line if it's a code block marker
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            # Remove last line if it's a code block marker
            if lines and lines[-1].strip().startswith("```"):
                lines = lines[:-1]
            content = "\n".join(lines).strip()
        
        return content
    
    def analyze_job_description(self, job_description: str, model: Optional[str] = None, resume_data: Dict[str, Any] = None) -> Dict[str, Any]:
        """Analyze a job description comprehensively with insights and recommendations, 
        including match score calculation against the candidate's resume.
        Uses caching to avoid duplicate API calls."""
        
        if not resume_data:
            logger.error("❌ Resume data is required for job analysis")
            return {"success": False, "error": "Resume data is required for job analysis"}
        
        from utils.privacy_manager import PrivacyManager
        sanitized_resume, _ = PrivacyManager.sanitize_resume_data(resume_data)
        # Another model gives another analysis
        model_used = model or getattr(self.llm_provider, "current_model", None)
        cache_key = self._create_cache_key(json.dumps(
            [self.llm_provider.provider, model_used, job_description, sanitized_resume]))
        
        if cache_key in self._job_analysis_cache:
            logger.info("🚀 Using cached job analysis - NO API call needed!")
            return self._job_analysis_cache[cache_key]
        
        logger.info("🤖 Making API call for comprehensive job analysis + match score")
        
        prompt = f"""
        Perform a COMPREHENSIVE ANALYSIS of this job description and calculate how well the candidate's resume matches.
        
        Job Description:
        {job_description}
        
        CANDIDATE RESUME:
        {json.dumps(sanitized_resume, indent=2)}
        
        Return JSON with these keys (use snake_case):
        
        1. "position_title": The job title/position
        2. "company_name": The company name (or "Not Specified" if unclear)
        3. "location": Location/remote status
        4. "employment_type": Full-time/Contract/etc
        5. "experience_level": Junior/Mid/Senior level
        
        6. "required_skills": List of must-have technical and soft skills
        7. "preferred_skills": Nice-to-have skills and qualifications
        8. "education_requirements": Degree requirements and certifications
        
        9. "responsibilities": Main duties and accountabilities
        10. "role_insights": What this role really entails (2-3 sentences analyzing the actual day-to-day work, level of autonomy, collaboration requirements)
        
        11. "company_culture_indicators": What the job posting reveals about company culture, values, and work environment (2-3 sentences)
        12. "growth_opportunities": Career progression potential and learning opportunities mentioned or implied (2-3 sentences)
        
        13. "red_flags_or_considerations": Any concerns or things to investigate further (e.g., unrealistic expectations, vague descriptions, excessive requirements). List 2-3 items or "None apparent"
        14. "unique_selling_points": What makes this opportunity attractive or distinctive (2-3 points)
        
        15. "strategic_application_tips": Specific advice for applying to THIS role (3-4 actionable tips based on what they emphasize)
        16. "keywords_for_ats": Critical keywords to include in resume/cover letter for ATS screening
        
        17. "estimated_salary_range": Educated guess based on role, skills, and seniority (include reasoning)
        18. "interview_preparation_focus": Key areas to prepare for interviews based on requirements
        
        RESUME MATCH SCORING:
        Calculate how well the candidate's resume matches this job description.
        
        19. "match_score": Overall match score (integer 0-100)
        20. "skills_match": Skills alignment percentage (0-100)
        21. "experience_match": Experience relevance percentage (0-100)
        22. "education_match": Education requirements match percentage (0-100)
        23. "match_summary": Brief explanation of the match score (2-3 sentences analyzing strengths and gaps)
        
        Analyze how well the resume aligns with: required_skills, experience_level, education_requirements, responsibilities.
        
        Provide thorough, insightful analysis - not just data extraction. Be specific and actionable.
        """
        
        # Get appropriate max_tokens for this provider and operation
        provider_name = self.llm_provider.provider
        max_tokens = get_max_tokens(provider_name, "job_analysis")
        
        messages = [{"role": "user", "content": prompt}]
        result = self.llm_provider.prompt_function(
            messages, 
            model=model, 
            response_format={"type": "json_object"},
            max_tokens=max_tokens
        )
        
        if result["success"]:
            try:
                # Extract JSON from response (handles markdown code blocks)
                json_content = self._extract_json_from_response(result["content"])
                analysis = json.loads(json_content)
                
                if not isinstance(analysis, dict):
                    logger.error(f"❌ LLM returned non-dict: {type(analysis)}")
                    return {"success": False, "error": f"Invalid response format: expected dict, got {type(analysis).__name__}"}
                
                required_fields = [
                    "position_title", "company_name", "required_skills", 
                    "keywords_for_ats", "strategic_application_tips",
                    "match_score", "skills_match", "experience_match", 
                    "education_match", "match_summary"
                ]
                
                missing_fields = [f for f in required_fields if f not in analysis]
                if missing_fields:
                    logger.error(f"❌ LLM response missing required fields: {missing_fields}")
                    return {
                        "success": False, 
                        "error": f"Invalid job analysis: missing required fields: {', '.join(missing_fields)}"
                    }
                
                response = {"success": True, "analysis": analysis, "usage": result.get("usage", {})}
                self._job_analysis_cache[cache_key] = response
                logger.info(f"✅ Validated and cached job analysis with key: {cache_key[:8]}...")
                
                return response
            except json.JSONDecodeError as e:
                logger.error(f"❌ JSON parsing failed for job analysis")
                logger.error(f"Response length: {len(result['content'])} chars")
                logger.error(f"JSON decode error: {e}")
                
                return {"success": False, "error": UNUSABLE_ANSWER}
        return {"success": False, "error": result["error"]}
    
    # ===== COVER LETTER WORKFLOWS =====
    
    def generate_cover_letter(self, resume_data: Dict[str, Any], job_description: str, 
                            model: Optional[str] = None, user_prompt: Optional[str] = None,
                            job_analysis_data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Generate a cover letter."""
        from utils.privacy_manager import PrivacyManager
        sanitized_resume, personal_info = PrivacyManager.sanitize_resume_data(resume_data)
        
        if not job_analysis_data:
            logger.error("❌ Cover letter generation requires job analysis data")
            return {"success": False, "error": "Please analyze the job first before generating a cover letter.", "usage": {}}
        
        name = personal_info.get("personal_info", {}).get("name", "the candidate")
        job_info = json.dumps(job_analysis_data, indent=2)
        
        base_requirements = """
        Resume: {resume}
        
        Job Analysis (Structured):
        {job_data}
        
        REQUIREMENTS:
        - Write 5-6 natural, flowing paragraphs with substantial detail
        - Connect the candidate's specific experience to required_skills and responsibilities
        - Be professional yet engaging, matching the company_culture_indicators
        - 500-700 words total (significantly longer and more comprehensive)
        - Start with expressing interest in the specific position_title at company_name
        - Include detailed examples of relevant projects, achievements, and experiences
        - Highlight relevant skills from keywords_for_ats with specific context
        - Apply strategic_application_tips to demonstrate fit with concrete examples
        - Show deep understanding of the role and company
        - End with enthusiasm for next steps
        - Use "I" perspective but avoid mentioning specific personal details
        
        IMPORTANT: Generate ONLY the body paragraphs of the cover letter, not the header, greeting, or closing.
        The template already includes the header (name, contact info), greeting (Dear Hiring Manager), and footer (Sincerely, signature).
        
        Generate actual paragraph content, not structural descriptions. Write the complete cover letter body that would impress a hiring manager with its depth and detail.
        """
        
        if user_prompt:
            prompt = f"""
            ⚠️ ADDITIONAL USER REQUIREMENTS - MUST FOLLOW THESE INSTRUCTIONS:
            {user_prompt}
            ⚠️ END OF ADDITIONAL REQUIREMENTS
            
            {base_requirements.format(resume=json.dumps(sanitized_resume), job_data=job_info)}
            
            REMEMBER: Follow ALL requirements above, INCLUDING the additional user requirements.
            """
        else:
            prompt = base_requirements.format(resume=json.dumps(sanitized_resume), job_data=job_info)
        
        messages = [{"role": "user", "content": prompt}]
        
        # Set appropriate max_tokens based on provider
        # Ollama: Lower limit for local resource constraints, with room for a model that always thinks
        # API providers: High limit for reasoning models (GPT-5, o1, o3) that use tokens for internal reasoning
        provider = getattr(self.llm_provider, 'provider', '').lower()
        max_tokens = get_max_tokens(provider, "cover_letter") if provider == 'ollama' else 25000
        
        result = self.llm_provider.prompt_function(messages, model=model, max_tokens=max_tokens)
        
        if not result["success"]:
            return {"success": False, "error": result["error"], "usage": {}}
        
        cover_letter_content = self.post_process_cover_letter(result["content"] or "", result["request_id"])
        if not cover_letter_content:
            return {
                "success": False,
                "error": "The AI returned an empty letter. Please try again or choose another model.",
                "usage": result.get("usage", {})
            }
        
        return {
            "success": True,
            "body_content": cover_letter_content,
            "company_name": job_analysis_data.get("company_name", ""),
            "job_position": job_analysis_data.get("position_title", ""),
            "letter_title": "",  # Let template generate proper title based on job_position and company_name
            "recipient_greeting": "Dear Hiring Manager,",
            "request_id": result.get("request_id", ""),
            "usage": result.get("usage", {})
        }
    
    def post_process_cover_letter(self, cover_letter: str, request_id: str) -> str:
        """Fix common issues in generated cover letters and ensure it's body content only."""
        processed = cover_letter.strip()
        
        greeting = _GREETING.match(processed)
        if greeting:
            processed = processed[greeting.end():]
        processed = _remove_sign_off(processed)
        
        processed = re.sub(r'\u2014', '; ', processed)
        processed = re.sub(r'\n\s*\n\s*\n+', '\n\n', processed)
        processed = re.sub(r' +', ' ', processed)
        processed = re.sub(r'^\s+', '', processed)
        processed = re.sub(r'\s+$', '', processed)
        processed = re.sub(r'\n\n+', '\n\n', processed)
        
        return processed
    
    # ===== RESUME OPTIMIZATION WORKFLOWS =====
    
    def tailor_resume(self, resume_data: Dict, job_description: str, model: Optional[str] = None, user_prompt: Optional[str] = None, job_analysis_data: Optional[Dict[str, Any]] = None) -> Dict:
        """Tailor a resume to better match a job description."""
        from utils.privacy_manager import PrivacyManager
        sanitized_resume, personal_info = PrivacyManager.sanitize_resume_data(resume_data)
        
        if not job_analysis_data:
            logger.error("❌ Resume tailoring requires job analysis data")
            return {
                "success": False,
                "error": "Please analyze the job first before tailoring the resume.",
                "tailored_resume": {},
                "request_id": "",
                "usage": {}
            }
        
        job_requirements = json.dumps(job_analysis_data, indent=2)
        
        prompt = f"""
        GOAL: Maximize ATS score by optimizing how EXISTING qualifications are presented.
        
        INPUT RESUME:
        {json.dumps(sanitized_resume, indent=2)}
        
        JOB REQUIREMENTS (Structured Analysis):
        {job_requirements}
        
        LEGAL CONSTRAINTS (CRITICAL - DO NOT VIOLATE):
        - DO NOT add skills, certifications, or technologies not in the original resume
        - DO NOT fabricate experience, achievements, or responsibilities
        - DO NOT invent job titles, companies, projects, or education
        - ONLY rephrase and optimize EXISTING content
        
        OPTIMIZATION STRATEGY:
        1. Rephrase existing skills/experience using keywords from required_skills and keywords_for_ats
        2. Reorder and emphasize content most relevant to this role based on responsibilities
        3. Rewrite existing achievements to highlight measurable impact
        4. **CRITICAL: Optimize the summary field** - The input resume has a "professional_summary" field containing a "summary" key. 
           You MUST tailor this summary to align with the position requirements using existing qualifications.
           Return the optimized summary in the same structure (either as "summary" at top level, or within "professional_summary").
        5. Use industry-standard terminology for existing skills
        6. Apply strategic_application_tips to highlight relevant experience
        
        OUTPUT REQUIREMENTS:
        - Return same JSON structure with optimized wording of EXISTING content only
        - **MUST include an optimized/tailored summary field** that matches the job requirements
        - The summary should be rephrased to emphasize relevant qualifications from the original resume
        - You can return summary either as a top-level "summary" field OR within "professional_summary" structure
        """
        
        if user_prompt and user_prompt.strip():
            prompt += f"""
        
        ADDITIONAL USER REQUIREMENTS:
        {user_prompt.strip()}
        """
        
        prompt += "\n\nReturn ONLY valid JSON."
        
        # Get appropriate max_tokens for this provider and operation
        provider_name = self.llm_provider.provider
        max_tokens = get_max_tokens(provider_name, "resume_tailoring")
        
        messages = [{"role": "user", "content": prompt}]
        result = self.llm_provider.prompt_function(
            messages, 
            model=model, 
            response_format={"type": "json_object"},
            max_tokens=max_tokens
        )
        
        if result["success"]:
            try:
                # Extract JSON from response (handles markdown code blocks)
                tailored_professional_content = json.loads(self._extract_json_from_response(result["content"]))
                if not isinstance(tailored_professional_content, dict):
                    return {"success": False, "error": UNUSABLE_ANSWER}
                
                # Log AI response structure for debugging
                logger.info(f"🔍 AI Response Structure: keys = {list(tailored_professional_content.keys())}")
                if 'professional_summary' in tailored_professional_content:
                    ps = tailored_professional_content['professional_summary']
                    logger.debug(f"🔍 AI professional_summary type: {type(ps).__name__}, is_dict: {isinstance(ps, dict)}")
                    if isinstance(ps, dict):
                        logger.debug(f"🔍 AI professional_summary keys: {list(ps.keys())}")
                if 'summary' in tailored_professional_content:
                    logger.debug(f"🔍 AI has top-level summary (length: {len(str(tailored_professional_content['summary']))})")
                
                # 🔧 NORMALIZE & VALIDATE: Use schema to fix structure issues
                from models.resume import ResumeSchema
                
                normalized_content = {}
                put_back = []  # What the AI left out
                logger.debug(f"🔍 Starting normalization, sanitized_resume keys: {list(sanitized_resume.keys())}")
                
                for section_name, section_schema in [
                    ('education', ResumeSchema.EDUCATION),
                    ('experience', ResumeSchema.EXPERIENCE),
                    ('skills', ResumeSchema.SKILLS),
                    ('projects', ResumeSchema.PROJECTS),
                    ('certifications', ResumeSchema.CERTIFICATIONS)
                ]:
                    if section_name in sanitized_resume:
                        ai_data = tailored_professional_content.get(section_name)
                        if ai_data is None:
                            ai_data = tailored_professional_content.get(section_name + 's')
                        if ai_data is None:
                            ai_data = tailored_professional_content.get(section_name[:-1]) if section_name.endswith('s') else None
                        
                        if not isinstance(ai_data, list):
                            logger.warning(f"AI output missing or invalid '{section_name}', using original")
                            ai_data = []

                        original_items = self._normalize_entries(section_name, sanitized_resume[section_name], section_schema)
                        ai_items = self._normalize_entries(section_name, ai_data, section_schema)
                        if section_name == 'skills':  # Choosing and grouping skills is part of tailoring
                            normalized_content[section_name] = ai_items or original_items
                        else:
                            normalized_content[section_name] = keep_entries(section_name, original_items, ai_items, put_back)
                
                # Check for summary in sanitized_resume - it's in professional_summary after sanitization
                if 'professional_summary' in sanitized_resume or 'summary' in sanitized_resume:
                    logger.debug(f"🔍 Summary extraction: sanitized_resume keys = {list(sanitized_resume.keys())}")
                    logger.debug(f"🔍 Summary extraction: professional_summary exists = {'professional_summary' in sanitized_resume}")
                    
                    ai_summary = None
                    
                    # Try multiple extraction strategies to handle different AI response formats
                    # Strategy 1: Check top-level 'summary' field
                    if 'summary' in tailored_professional_content:
                        ai_summary = tailored_professional_content['summary']
                        logger.debug(f"✅ Found summary at top level in AI response")
                    
                    # Strategy 2: Check 'professional_summary' as dict with 'summary' key
                    if ai_summary is None and 'professional_summary' in tailored_professional_content:
                        professional_summary = tailored_professional_content['professional_summary']
                        if isinstance(professional_summary, dict) and 'summary' in professional_summary:
                            ai_summary = professional_summary['summary']
                            logger.debug(f"✅ Found summary in professional_summary dict")
                        elif isinstance(professional_summary, str):
                            # professional_summary is a string directly
                            ai_summary = professional_summary
                            logger.debug(f"✅ Found summary as professional_summary string")
                    
                    # Validate and use the extracted summary
                    if ai_summary and isinstance(ai_summary, str) and ai_summary.strip():
                        normalized_content['summary'] = ai_summary.strip()
                        logger.info(f"✅ Successfully extracted AI-tailored summary (length: {len(ai_summary)})")
                    else:
                        # Get original summary from correct location (professional_summary.summary after sanitization)
                        if 'professional_summary' in sanitized_resume:
                            prof_summary = sanitized_resume['professional_summary']
                            original_summary = prof_summary.get('summary', '') if isinstance(prof_summary, dict) else ''
                        else:
                            original_summary = sanitized_resume.get('summary', '')
                        
                        normalized_content['summary'] = original_summary
                        if original_summary:
                            logger.warning(f"⚠️ AI output missing or invalid 'summary' (got type: {type(ai_summary).__name__}), using original summary (length: {len(original_summary)})")
                        else:
                            logger.warning(f"⚠️ AI output missing or invalid 'summary', and no original summary found")
                
                if 'others' in sanitized_resume:
                    ai_others = tailored_professional_content.get('others')
                    normalized_content['others'] = keep_sections(
                        sanitized_resume.get('others') or {}, ai_others if isinstance(ai_others, dict) else {}, put_back)

                if put_back:
                    logger.warning(f"The AI left out {len(put_back)} entries of the resume. They were put back.")
                
                logger.info(f"✅ AI output normalized using schema - all sections validated")
                logger.debug(f"🔍 Normalized content keys: {list(normalized_content.keys())}")
                if 'summary' in normalized_content:
                    logger.info(f"🔍 Normalized content has summary (length: {len(normalized_content['summary'])})")
                else:
                    logger.warning(f"🔍 Normalized content does NOT have summary field")
                
                logger.debug(f"🔍 About to merge: normalized_content has summary = {'summary' in normalized_content}")
                complete_tailored_resume = PrivacyManager.merge_personal_info_for_documents(
                    normalized_content, personal_info
                )
                logger.debug(f"🔍 After merge: complete_tailored_resume keys = {list(complete_tailored_resume.keys())}")
                if 'personal_info' in complete_tailored_resume and 'summary' in complete_tailored_resume.get('personal_info', {}):
                    logger.info(f"🔍 Final resume has personal_info.summary (length: {len(complete_tailored_resume['personal_info']['summary'])})")
                elif 'summary' in complete_tailored_resume:
                    logger.info(f"🔍 Final resume has top-level summary (length: {len(complete_tailored_resume['summary'])})")
                else:
                    logger.warning(f"🔍 Final resume does NOT have summary in expected locations")
                
                if complete_tailored_resume.get('email') and '@' in str(complete_tailored_resume.get('full_name', '')):
                    logger.error(f"Personal info corrupted! full_name contains '@': {complete_tailored_resume.get('full_name')}")
                    complete_tailored_resume = PrivacyManager.merge_personal_info_for_documents(
                        sanitized_resume, personal_info
                    )
                
                original_metadata = resume_data.get("metadata", {})
                if original_metadata and "metadata" not in complete_tailored_resume:
                    complete_tailored_resume["metadata"] = original_metadata.copy()
                
                return {
                    "success": True, 
                    "tailored_resume": complete_tailored_resume, 
                    "put_back": put_back,
                    "usage": result.get("usage", {}),
                    "privacy_protected": True
                }
            except json.JSONDecodeError:
                return {"success": False, "error": UNUSABLE_ANSWER}
        return {"success": False, "error": result["error"]}
    
    @staticmethod
    def _normalize_entries(section_name: str, entries: Optional[List[Any]], schema: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Bring entries of a resume into the form that the rest of the app uses."""
        from infrastructure.frameworks.schema_engine import SchemaEngine
        entries = [dict(entry) for entry in entries or [] if isinstance(entry, dict)]
        for entry in entries:
            if section_name == 'experience' and 'achievements' in entry:
                achievements = entry['achievements']
                # ["item1", "• item2"] → "- item1\n- item2"
                entry['achievements'] = ResumeLoader.achievements_to_text(achievements if isinstance(achievements, (list, str)) else [])
        return SchemaEngine.extract_list_fields(entries, schema)

    def get_improvement_suggestions(self, resume_data: Dict, job_description: str, 
                                  model: Optional[str] = None, job_analysis_data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Get suggestions for improving a resume."""
        from utils.privacy_manager import PrivacyManager
        sanitized_resume, personal_info = PrivacyManager.sanitize_resume_data(resume_data)
        
        if not job_analysis_data:
            logger.error("❌ Improvement suggestions require job analysis data")
            return {"success": False, "error": "Please analyze the job first before requesting improvement suggestions.", "usage": {}}
        
        job_info = json.dumps(job_analysis_data, indent=2)
        
        prompt = f"""
        Analyze this resume against the job requirements and provide specific, actionable improvement suggestions.
        
        Resume: {json.dumps(sanitized_resume)}
        
        Job Analysis (Structured):
        {job_info}
        
        Return a JSON object with the following structure:
        {{
            "skills_enhancement": ["suggestion 1", "suggestion 2", ...],
            "experience_optimization": ["suggestion 1", "suggestion 2", ...],
            "content_improvements": ["suggestion 1", "suggestion 2", ...],
            "formatting_presentation": ["suggestion 1", "suggestion 2", ...],
            "keyword_optimization": ["suggestion 1", "suggestion 2", ...],
            "cultural_fit": ["suggestion 1", "suggestion 2", ...]
        }}
        
        CRITICAL FORMATTING REQUIREMENTS:
        - Each suggestion MUST be a single, concise bullet point (1-2 sentences maximum)
        - Do NOT combine multiple suggestions into one long paragraph
        - Do NOT use semicolons, colons, or dashes to separate ideas within a suggestion
        - Each distinct idea should be its own array element
        - Start each suggestion with an action verb (e.g., "Enroll in", "Add", "Rewrite", "Include", "Highlight")
        - Be specific with course names, tools, metrics, and examples
        - Aim for 3-5 suggestions per category
        
        Guidelines:
        - skills_enhancement: Compare against required_skills and preferred_skills, provide specific skill recommendations based on gaps
        - experience_optimization: How to better align with responsibilities and role_insights, keywords from keywords_for_ats to incorporate
        - content_improvements: Apply strategic_application_tips, quantifiable achievements to highlight based on experience_level
        - formatting_presentation: Layout and organization suggestions
        - keyword_optimization: Industry-specific terms from keywords_for_ats, ATS-friendly improvements
        - cultural_fit: Suggestions based on company_culture_indicators, how to demonstrate alignment with company values
        
        Make each suggestion specific and actionable. Focus on improvements that will increase the match score with this particular job.
        """
        
        # Get appropriate max_tokens for this provider and operation
        provider_name = self.llm_provider.provider
        max_tokens = get_max_tokens(provider_name, "suggestions")
        
        messages = [{"role": "user", "content": prompt}]
        result = self.llm_provider.prompt_function(
            messages, 
            model=model, 
            response_format={"type": "json_object"},
            max_tokens=max_tokens
        )
        
        if not result["success"]:
            return {"success": False, "error": result["error"], "usage": {}}
        
        usage = result.get("usage", {})
        try:
            suggestions = json.loads(self._extract_json_from_response(result["content"] or ""))
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse improvement suggestions JSON: {e}")
            logger.error(f"Response length: {len(result['content'] or '')} chars")
            suggestions = None
        
        content = self._format_suggestions(suggestions) if isinstance(suggestions, dict) else ""
        if not content:
            return {"success": False, "error": UNUSABLE_ANSWER, "usage": usage}
        return {"success": True, "content": content, "usage": usage}
    
    @staticmethod
    def _format_suggestions(suggestions: Dict[str, Any]) -> str:
        """Turn the AI's suggestions into text with a bold header for each group."""
        section_headers = {
            "skills_enhancement": "SKILLS ENHANCEMENT",
            "experience_optimization": "EXPERIENCE OPTIMIZATION",
            "content_improvements": "CONTENT IMPROVEMENTS",
            "formatting_presentation": "FORMATTING & PRESENTATION",
            "keyword_optimization": "KEYWORD OPTIMIZATION",
            "cultural_fit": "CULTURAL FIT"
        }
        lines = []
        for key, header in section_headers.items():
            items = suggestions.get(key)
            items = [item for item in items if item] if isinstance(items, list) else []
            if items:
                # The blank line after the header is needed for a Markdown list
                lines += [f"**{header}:**", "", *(f"- {item}" for item in items), ""]
        return "\n".join(lines).strip()
  
