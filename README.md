# CV Tailoring Agent

**SE423 Final Project**

A web app that runs on your own computer. It adapts a CV to a specific job ad, writes a cover letter, and then **checks every line against the original CV to catch made-up information**. Three AI agents do the work, and the user approves the text before anything can be downloaded.

> **No API key is needed to try it.** The repository includes 8 recorded results, so the main flow can be explored in demo mode for free.

The interface is in Turkish. The [demo walkthrough](#try-the-demo-no-api-key) below translates every button you need.

![Result page: scores and matched requirements](docs/2-result.png)

## Quick start

You need [Python](https://www.python.org/downloads/) 3.11 or newer (tested with 3.14).

**1. Download the project.** Click **Code → Download ZIP** on this page and extract it, or use `git clone`.

**2. Open a terminal in the project folder** (the one that contains `app.py`) and run:

Windows (PowerShell):

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

macOS / Linux:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m streamlit run app.py
```

**3. Use the app** at <http://localhost:8501>. The browser normally opens by itself. Press `Ctrl+C` in the terminal to stop the app.

## Try the demo (no API key)

The demo shows real Gemini outputs that were recorded for a fictional CV and 8 fictional job ads.

| Step | What to do | What you see |
|---|---|---|
| 1. **Yükle** (Upload) | In the box **"Önce bir örnek gör"** (See an example first), choose a job ad and click **"Örneği aç"** (Open example) | The recorded result opens immediately |
| 2. **Sonuç** (Result) | Read the scores, then click **"Metni kontrol et"** (Check the text) | ATS score, requirement match, fact-check result, and which requirements the CV meets |
| 3. **Kontrol et** (Review) | Decide what to do with any flagged lines, then click **"Şablon seç ve indir"** (Choose template and download) | New CV, side-by-side comparison with the original, and the cover letter |
| 4. **İndir** (Download) | Pick a template and colour, then tick the approval box | Download buttons for the CV and cover letter, as PDF and Word |

For a flagged line, the choices are **Çıkar** (remove), **Düzenle** (edit) and **Olduğu gibi tut** (keep as is).

<details>
<summary>Screenshots of the other steps</summary>

**1. Upload**

![Upload page](docs/1-upload.png)

**3. Review: original and new CV side by side**

![Review page](docs/3-review.png)

**4. Download: four templates**

![Download page](docs/4-download.png)

</details>

## Use it with your own CV

This runs the agents live and needs a free Gemini API key.

1. Get a key from [Google AI Studio](https://aistudio.google.com/apikey).
2. Copy `.env.example` to a new file named `.env`:
   - Windows: `Copy-Item .env.example .env`
   - macOS / Linux: `cp .env.example .env`
3. Open `.env` and write the key after `GEMINI_API_KEY=`.
4. Restart the app, upload a PDF or Word CV, paste the full job ad, and click **"CV'mi hazırla"** (Prepare my CV).

A run usually takes between 30 seconds and 2 minutes. `.env` is listed in `.gitignore`, so the key is not uploaded to GitHub.

> **Privacy:** the CV and job ad are sent to Google's Gemini API. On the free tier, Google may use this text to improve its products. Please use a fictional CV or replace personal details first.

## How it works

```mermaid
flowchart TD
    A[CV + job ad] --> B[Agent 1: Job analysis<br/>requirements and keywords]
    B --> C[Agent 2: CV writer<br/>tailored CV and cover letter]
    C --> D[Agent 3: Fact checker<br/>compares each line with the original CV]
    D -->|problems found: one revision| C
    D --> E[Scores before and after]
    E --> F[User reviews and approves]
    F --> G[PDF / Word download]
```

Python code controls the order of the agents. Each agent is a separate Gemini call with its own instructions, and it returns JSON that follows a fixed schema. One more call compares both CVs with the job requirements for the match score.

### Preventing made-up information

The fact checker labels each line as supported, exaggerated or not found in the original. Its answer is not trusted blindly; ordinary code also checks that:

- numbers in the new text exist in the original CV,
- the fact checker gave a verdict for every line (skipped lines are flagged),
- the quotes it gives as evidence really appear in the original CV.

If problems remain after one revision, those lines are shown to the user and are **removed by default**.

### The two scores

| Score (0–100) | What it measures | How it is calculated |
|---|---|---|
| **ATS compatibility** | How easily applicant tracking software can read the CV | Entirely by code: contact details, standard headings, single-column layout, dates, bullet points, length and relevant terms |
| **Requirement match** | How well the candidate fits the ad | 70% requirements met + 30% keywords found. Required items count twice as much as preferred ones. The AI judges whether each requirement is met |

The requirement match changes very little after tailoring, **and this is intentional**: the app does not add skills the candidate does not have. Tailoring mainly improves the ATS score. Both scores are indicators, not the scores of a real hiring system.

## Evaluation results

Measured on 2026-12-21 with `gemini-3.5-flash-lite`, using one fictional CV and 8 fictional job ads.

| Average over 8 ads | Original CV | Tailored CV |
|---|---|---|
| ATS compatibility | 88.2 | **99.8** |
| Requirement match | 48.8 | 50.4 |

| Fact checking | Result |
|---|---|
| Unsupported lines flagged in the first drafts, all 8 ads | 4 |
| Still flagged after the automatic revision | 1 |
| Average processing time per ad | 44 seconds |

The same CV in a two-column layout scored 77.9 for ATS compatibility.

The fact checker was also tested separately with lines whose correct answer was known:

| Test lines | Result |
|---|---|
| Clearly made-up lines | 8 of 8 caught |
| Subtle exaggerations | 8 of 8 caught |
| True lines wrongly flagged | 0 of 44 |

This is a small test set, so it does not prove that every error will be caught. Reading the outputs by hand showed two problems the system missed: one cover letter claimed that all core requirements were met although HTML/CSS was not in the CV, and another contained an unfinished sentence. This is why user approval is required.

Results for each ad are in [`benchmark/sonuclar/sonuclar.md`](benchmark/sonuclar/sonuclar.md) (in Turkish).

## Tests

The 73 automated tests use a fake AI model, so they need no API key:

```powershell
.\.venv\Scripts\python.exe -m pytest
```

To repeat the evaluation with real Gemini calls (API key required):

```powershell
.\.venv\Scripts\python.exe -m benchmark.run_benchmark --yeniden
```

`--yeniden` starts again from zero and replaces the recorded results. Without it, only missing ads are measured, which is useful if the free daily quota runs out. On macOS / Linux, use `.venv/bin/python` instead of `.\.venv\Scripts\python.exe`.

## Project structure

| Path | Contents |
|---|---|
| `app.py` | Streamlit interface with the four steps |
| `cv_agent/agents.py` | Agent instructions and calls |
| `cv_agent/pipeline.py` | Order of the agents and the revision step |
| `cv_agent/checks.py` | Fact checks done by code |
| `cv_agent/ats.py`, `scoring.py` | ATS score and requirement match score |
| `cv_agent/documents.py` | Reading CVs, templates, PDF and Word output |
| `cv_agent/llm.py` | Gemini connection, quota and error handling |
| `cv_agent/schemas.py`, `config.py` | Data formats and settings |
| `cv_agent/ui.py` | Score cards and other visual parts |
| `cv_agent/tracker.py` | Simple application list, saved locally as a CSV file |
| `cv_agent/demo.py`, `demo/` | Demo mode and the recorded results |
| `benchmark/` | Fictional CV, 8 job ads, evaluation script and results |
| `tests/` | Automated tests |

**Built with:** Python, Streamlit, Google Gemini API, Pydantic, pdfplumber, python-docx, ReportLab.

## Limitations

- Scanned (image-only) PDFs cannot be read.
- The AI can make mistakes, so the text should be read before it is used.
- The match score can change by a few points between runs of the same ad.
- The free Gemini tier has a daily request limit. The model can be changed with `CV_AGENT_MODEL` in `.env`.
- Out of scope: LinkedIn automation, automatic applications, user accounts and a database server.
