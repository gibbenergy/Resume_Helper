# Changelog

All notable changes to Resume Helper will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [3.2.0] - 2026-12-26

**Local AI models you can download in the app, and many fixes for privacy, saving and AI answers**

### Added
- **Local AI without setup (Windows)** - Choose llama.cpp in the AI settings and click Download. The app installs llama.cpp, downloads a model from Hugging Face, and starts and stops it for you
- **New models for Ollama, LM Studio and Lemonade** - The AI settings now list models you do not have yet, and the program you installed downloads them
- **Nothing gets lost when tailoring** - If the AI leaves out a job, degree, project, certification or other entry, the app puts it back with your original text and tells you which one. The AI still chooses which skills to show. To leave out an entry on purpose, delete it from the tailored resume
- **Unfinished text is kept** - Text you typed in a form stays there when you open another tab, until you save or clear it

### Fixed

**Resume forms, import and PDF**
- **Save ignored what you typed** - Save stored the profile without the text in the form and still said "Profile updated". It now saves that text too, in all six sections
- **Achievements lost on import** - Importing a JSON resume lost all job achievements
- **Achievements without a dash** - Lines that did not start with a dash disappeared. Every line is now kept
- **Minus signs in achievements** - "-5% scrap rate" became "5% scrap rate" on import and in PDFs
- **Clear in Others** - The button said that everything was cleared, but the entries stayed

**AI features**
- **Failures shown as successes** - Tailoring, cover letters and suggestions now report a clear reason when they fail, and keep your earlier result
- **Tailoring failed on some answers** - Answers wrapped in a code block are now accepted
- **Damaged cover letters** - "Highly motivated" became "ghly motivated", and some last paragraphs were deleted
- **Outdated model names** - The built-in model names for several cloud providers no longer matched the real ones
- **Bad API keys** - A key is now saved only after the provider accepts it. Before, a wrong key could replace one that worked
- **OpenAI stopped working after using a local AI** - Choosing llama.cpp, LM Studio or Lemonade replaced the OpenAI key until the next start
- **AI provider forgotten** - The app went back to Ollama on every page load
- **Wrong AI cost** - Local AI is always $0, repeated analyses are not charged twice, and an unknown price is shown as unknown
- **App blocked by a long AI answer** - The rest of the app keeps working while an AI is busy
- **Lemonade 10.1 and newer** - The app now finds these versions, which use a new port

### Security
- **Hidden label in tailored PDFs** - Tailored PDFs contained a hidden `AIGenerated` tag and a full copy of the resume data. Both are gone. PDFs you made with an earlier version still contain them, so create those again before you send them
- **Access from other websites** - The server now accepts requests only from the app's own address, and the manual setup in the guide no longer opens it to your network
- **Private data in the log** - Resume text, company names, AI answers and API keys are no longer written to the log
- **API keys stay separate** - Each AI provider receives only its own key
- **Deleted applications** - Deleting an application now also deletes its uploaded documents and saved job description
- **Uploaded documents and git** - Git now ignores the folders with your documents and app data

### Changed
- **Model lists** - Cloud models come from LiteLLM's current list, and local models from the program that runs them
- **AI cost** - One total per session, across all providers. It starts at $0 when you start the app
- **Tailored PDFs** - They can no longer be loaded back into the app, because the hidden copy is gone. Normal PDF and JSON exports still can
- **Fixed port** - If port 5174 is in use, the app stops with an error instead of moving to another port
- **LiteLLM 1.115.1 or newer is needed** - The start script updates it for you. If you set the app up by hand, run `pip install -r requirements.txt` again
- **README** - Says exactly which resume data is sent to an AI and which is removed first

### Removed
- **pandas** - The app did not use it

### Developer Notes
- 574 automated tests (396 backend, 178 frontend)
- Tests use their own settings, database and folders, and no longer overwrite your `.env`
- ESLint has a working configuration, and CI no longer hides its errors or type errors

---

## [3.1.0] - 2026-01-30

### Added
- **Reorder functionality** - Up/down move buttons on all form sections (Education, Experience, Skills, Projects, Certifications, Others)
- **Custom profile names** - SaveProfileDialog component allowing users to name multiple resume versions with duplicate detection
- **Test infrastructure** - 198 automated tests with CI integration
- **Playwright auto-install** - Start script now automatically installs browser dependencies for PDF generation

### Fixed
- **PersonalInfo auto-sync** - Form changes no longer lost when switching tabs; all field changes now sync to store automatically
- **PDF contact separators** - Fixed missing separators between citizenship, phone, and email when address fields are empty
- **Application tracker validation** - Fixed import paths, URL validation, error handling, and AI response parsing
- **Salary parsing** - Added support for `base` property and made parsing LLM-agnostic (works regardless of AI response format)
- **Settings endpoint 404** - Fixed FastAPI route ordering so `/api/applications/settings` resolves correctly
- **UV hardlink error** - Added `--link-mode copy` to support cloud-synced folders (OneDrive, Dropbox, etc.)

### Changed
- **Start script** - Now 5-step automated setup (UV check, Python deps, Playwright browsers, Node deps, server start)
- **Test isolation** - Tests now use separate SQLite database in temp directory to prevent production data pollution

### Developer Notes
- CI workflows updated: `frontend-ci.yml` and `code-quality.yml` now execute vitest and pytest
- Test fixtures include profile cleanup to prevent ghost data

---

## [3.0.0] - 2026-01-01

**Frontend rewrite: Migrated from Gradio to React + TypeScript**

### Changed
- **Complete frontend rewrite** - Migrated from Gradio to React 18 + TypeScript
- **Modern state management** - Zustand replacing Gradio's built-in state
- **Component library** - Tailwind CSS + Radix UI for accessible, polished UI
- **Build tooling** - Vite for fast development and builds

### Added
- **Additional local LLM support** - llama.cpp, LM Studio, Lemonade

### Technical Stack (v3)
- Frontend: React 18, TypeScript, Vite, Zustand, Tailwind CSS, Radix UI
- Backend: FastAPI, SQLAlchemy, LiteLLM, Playwright (unchanged from v2)

---

## [2.0.0] - 2025-11-01

**Major architecture rewrite: CLEAN architecture + Multi-provider LLM support**

### Added
- **Multi-provider LLM support** via LiteLLM - OpenAI, Anthropic Claude, Google Gemini, Groq, Perplexity, xAI
- **Local-first LLM support** - Ollama integration for privacy-focused users
- **Application tracker** - Track job applications with status and interview pipeline
- **Cost tracking** - Monitor API usage costs across all LLM providers
- **SQLite database** - Persistent storage replacing JSON files

### Changed
- **Complete code rewrite** - Restructured using CLEAN architecture principles
- **Backend architecture** - FastAPI with SQLAlchemy ORM
- **LLM abstraction** - Unified interface via LiteLLM replacing individual SDKs

### Technical Stack (v2)
- Frontend: Gradio (Python)
- Backend: FastAPI, SQLAlchemy, LiteLLM, Playwright
- Database: SQLite

---

## [1.0.0] - 2025-06-01

**Initial Release**

### Added
- **AI-powered resume analysis** - Job description analysis with match scoring
- **Resume tailoring** - AI-generated resume customization for specific jobs
- **Cover letter generation** - AI-powered cover letter creation
- **PDF generation** - Export resumes to PDF format
- **Profile management** - Save and load resume profiles

### Technical Stack (v1)
- Frontend: Gradio (Python)
- Backend: Python with OpenAI SDK, Google Gemini SDK
- Storage: JSON files

---

[3.2.0]: https://github.com/gibbenergy/Resume_Helper/compare/v3.1.0...v3.2.0
[3.1.0]: https://github.com/gibbenergy/Resume_Helper/compare/v3.0.0...v3.1.0
[3.0.0]: https://github.com/gibbenergy/Resume_Helper/compare/v2.0.0...v3.0.0
[2.0.0]: https://github.com/gibbenergy/Resume_Helper/compare/v1.0.0...v2.0.0
[1.0.0]: https://github.com/gibbenergy/Resume_Helper/releases/tag/v1.0.0
