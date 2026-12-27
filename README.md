<div align="center">
  <img src="assets/logo.jpg" alt="Resume Helper Logo" width="200"/>

# Resume Helper

**AI-powered resume builder with multi-provider LLM support**

[![License: BSL 1.1](https://img.shields.io/badge/License-BSL%201.1-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![Tests](https://img.shields.io/badge/tests-574%20passed-brightgreen.svg)]()

[Usage Guide](USAGE_GUIDE.md) | [Changelog](CHANGELOG.md) | [License](LICENSE)

</div>

---

## Why Resume Helper?

**Privacy-first. Local-first. Free forever.**

Resume Helper is an open-source AI resume builder designed for job seekers who value their privacy and want complete control over their data. Unlike cloud-based resume services that charge monthly subscriptions and store your personal information on their servers, Resume Helper runs entirely on your machine.

### Privacy by Design

Your resumes, applications and documents are stored only on your computer. Resume data is sent out only when you use a cloud AI provider.

| Removed before anything goes to an AI | Sent to the AI, because it needs it to help you |
|---|---|
| Name, email, phone, address, citizenship and expected salary | Summary, employers, job titles, schools, dates and locations |
| The LinkedIn, GitHub and portfolio links in Personal Info | Achievements, skills, projects, certifications and other sections, including their links and credential IDs |
| | The job description and your own instructions |

Text is sent as you wrote it. If your summary or an achievement contains your name or phone number, the AI provider receives it.

For maximum privacy, use a local AI such as Ollama, llama.cpp, LM Studio or Lemonade. Your data then stays on your computer. On Windows, the app can download llama.cpp and a model for you: it gets them from GitHub and Hugging Face, and sends none of your data there. If you use Ollama, LM Studio or Lemonade, the app can ask that program to download a model. At startup the app downloads LiteLLM's public list of AI models and prices; that request contains none of your data.

### Complete Job Application Automation

Stop switching between dozens of tabs and tools. Resume Helper handles your entire job search workflow:

- **Job Analysis** - Paste any job description and get instant analysis: required skills, experience level, company culture signals, and potential red flags
- **Salary Estimation** - AI-powered salary range predictions based on role, location, and requirements
- **Match Scoring** - See how well your resume matches each job with detailed skill gap analysis
- **Resume Tailoring** - Generate customized resume versions optimized for specific job postings
- **Cover Letter Generation** - Create targeted cover letters that highlight relevant experience
- **Application Tracking** - Manage all your applications, interviews, notes, and documents in one place

### Free and Open Source

Download once, use forever. No subscriptions. No usage limits. No accounts required. Your data stays on your machine in a local SQLite database that you own and control.

---

## App Demo

### AI Resume Helper

https://github.com/user-attachments/assets/857c7162-8baa-4eda-854a-9f30fff3caf0

### Application Tracking System

https://github.com/user-attachments/assets/ea617f6f-fb20-44fa-9bba-d45a1c36756d

---

## Features

<div align="center">
  <img src="assets/mindmap.svg" alt="Resume Helper Features"/>
</div>

### Core Capabilities

| Feature | Description |
|---------|-------------|
| Resume Builder | Multi-section form with drag-to-reorder, import/export profiles |
| AI Analysis | Job description parsing, skill extraction, match scoring |
| Resume Tailoring | AI-generated resume customization for specific jobs |
| Cover Letters | Context-aware cover letter generation |
| Application Tracker | Status tracking, interview pipeline, document management |
| PDF/DOCX Export | Professional document generation via Playwright |
| Cost Tracking | Estimated AI cost of the current session, across all providers |
| Profile Management | Save multiple resume versions for different roles |

---

## Supported AI Providers

<div align="center">

**Cloud Providers**

[![OpenAI](https://img.shields.io/badge/OpenAI-412991?style=for-the-badge&logo=openai&logoColor=white)](https://openai.com)
[![Anthropic](https://img.shields.io/badge/Anthropic-191919?style=for-the-badge&logo=anthropic&logoColor=white)](https://anthropic.com)
[![Google](https://img.shields.io/badge/Google_Gemini-4285F4?style=for-the-badge&logo=google&logoColor=white)](https://ai.google.dev)
[![Perplexity](https://img.shields.io/badge/Perplexity-1FB8CD?style=for-the-badge&logo=perplexity&logoColor=white)](https://perplexity.ai)
[![xAI](https://img.shields.io/badge/xAI_Grok-000000?style=for-the-badge&logo=x&logoColor=white)](https://x.ai)
[![Groq](https://img.shields.io/badge/Groq-F55036?style=for-the-badge&logoColor=white)](https://groq.com)

**Local Providers (Privacy-First)**

[![Ollama](https://img.shields.io/badge/Ollama-000000?style=for-the-badge&logoColor=white)](https://ollama.com)
[![llama.cpp](https://img.shields.io/badge/llama.cpp-00ADD8?style=for-the-badge&logoColor=white)](https://github.com/ggml-org/llama.cpp)
[![LM Studio](https://img.shields.io/badge/LM_Studio-6366F1?style=for-the-badge&logoColor=white)](https://lmstudio.ai)
[![Lemonade](https://img.shields.io/badge/Lemonade-FBBF24?style=for-the-badge&logoColor=black)](https://github.com/lemonade-sdk/lemonade)

</div>

---

## Quick Start (Windows)

### One-Click Setup

```bash
start_react_ui.bat
```

The script automatically:
1. Checks prerequisites (UV, Node.js)
2. Installs Python dependencies
3. Installs Playwright browsers for PDF generation
4. Installs Node.js dependencies
5. Starts both backend and frontend servers

Access at: `http://localhost:5174`

### Requirements

- Windows 10/11
- Python 3.11+
- Node.js 18+
- [UV](https://github.com/astral-sh/uv) (Python package manager)

For manual setup and configuration options, see [Usage Guide](USAGE_GUIDE.md).

---

## Technical Stack

| Layer | Technologies |
|-------|-------------|
| Frontend | React 18, TypeScript, Vite, Zustand, Tailwind CSS, Radix UI |
| Backend | FastAPI, SQLAlchemy, LiteLLM, Playwright |
| Database | SQLite (local, portable) |
| Testing | Vitest (frontend), Pytest (backend) - 574 automated tests |

---

## Version History

See [CHANGELOG.md](CHANGELOG.md) for detailed release notes.

| Version | Highlights |
|---------|------------|
| v3.2.0 | Local AI models downloaded in the app, privacy and saving fixes, 574 automated tests |
| v3.1.0 | Beta fixes, 198 automated tests, CI integration |
| v3.0.0 | React + TypeScript frontend rewrite |
| v2.0.0 | CLEAN architecture, LiteLLM multi-provider support |
| v1.0.0 | Initial release with Gradio UI |

---

## Contributing

Contributions are welcome. Please open an issue first to discuss proposed changes.

## License

Business Source License 1.1 - See [LICENSE](LICENSE) file for details.

---

<div align="center">

**If Resume Helper helped you land interviews, consider giving it a star.**

</div>
