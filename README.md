# Jobpilot

A personal job search and application tracker that runs on Windows. Search Indian job portals and employer boards, see why a listing matched, and use your original resume to fill supported application forms.

**[Quick start](#quick-start) · [Search](#search-for-jobs) · [Portal support](#portal-support) · [Applications](#apply-and-track) · [Privacy](#privacy-and-github) · [Troubleshooting](#troubleshooting)**

## Quick start

### Windows x64 package

1. Extract the entire Jobpilot ZIP to a folder you can write to.
2. Double-click **Start Jobpilot.cmd** and leave the command window open.
3. Open [127.0.0.1:8741](http://127.0.0.1:8741/) if the browser doesn't open automatically.
4. Enter a role and location, then select **Search jobs**. The starter listings are a saved example.

Press **Ctrl+C** in the command window to stop the server. The full Windows package includes Python and its dependencies. The Lite package needs Python 3.12 x64 and an internet connection on first launch.

### Run from source

Install Python 3.12 x64. From the folder containing `app.py`, run these commands in Windows PowerShell.

    py -3.12 -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    .\.venv\Scripts\python.exe app.py

Microsoft Edge is used for browser automation. Search and tracking work without a Codex account. Live searches require internet access.

## Search for jobs

| Field | Example | How it works |
| --- | --- | --- |
| Role | Performance marketer | Searches related titles and checks available descriptions and skills |
| Location | Chennai | Matches the listed location. Leave blank to search across locations |
| Experience | 2 years | Checks whether your experience fits the listed range or minimum |
| Minimum salary | ₹4.5 LPA | Enter `4.5` or `450000` for INR. The top of the advertised range must meet the minimum |

A search for **Performance marketer** can match **Paid Media Executive** by title or **Digital Marketer** when the listing mentions PPC, Google Ads or another paid acquisition skill. A digital marketing title alone won’t match this search. Separate multiple roles with commas to match any of them.

- Enable **Include jobs with missing experience or pay** to keep otherwise relevant listings that omit these details.
- Open **Search report** to see expanded keywords, unavailable sources and exclusion counts.
- Use **Filters** to narrow results by source, company, work mode or posting date. Bookmark jobs to review them in **Saved**.

Salary and experience estimates depend on what the source publishes. Jobpilot does not convert currencies. Check the original posting before applying.

## Portal support

| Source | Discovery | Application |
| --- | --- | --- |
| Greenhouse, Lever, Ashby | Configured employer boards | **Fill & apply** on supported forms |
| Indeed India, Naukri, Job Hai | Public search pages when accessible | Apply on the portal |
| Apna, Cutshort, Foundit, Internshala, Shine | Public search pages and selected job descriptions | Apply on the portal |
| LinkedIn | Browser search and local imports | Apply on LinkedIn or the employer site |
| Remote OK, Remotive, Jobicy, Arbeitnow | Public feeds | Follow the original listing |
| Glassdoor, Wellfound, Instahyre and others | External search links under **More portals** | Follow the original listing |

Coverage is partial. Some sites require sign-in, render results with JavaScript or restrict automated access. Job Hai needs a city. A source can return a limited set of results even when more jobs are visible on its website.

To add employer boards, open the settings gear and enter one board identifier per line under **Additional employer boards**.

    gh:stripe
    ash:notion
    lever:fampay

### Import listings and alerts

1. Open LinkedIn, Naukri or Indeed from the row below the search box.
2. Copy job cards with linked titles, companies and locations.
3. Select **Import jobs**, paste the cards and choose **Import & search**. You can also select saved HTML pages or HTML email alerts in `.eml` format.

For recurring imports, save alerts in `private/job-alerts/`. Each search reads the newest 20 supported files from the past 30 days. Jobpilot does not connect to your inbox. Plain text and tracking links may lack the direct job URL needed for import.

## Apply and track

1. Open your profile and enter your contact details, saved answers and an original PDF or DOCX resume up to 10 MB.
2. Open a job or use **Select jobs** to prepare a batch. Check the supported and manual counts.
3. Choose **Fill & apply** where available. Review the answers and attachment in Edge before submitting. Automatic submission is optional on supported forms.
4. Check **Applications** for status and any steps that need attention. Confirm receipt on the employer site before retrying an interrupted application.

> **Track manually** records a job in your tracker. It does not send an application. Use **View original** to apply, then update the status yourself.

Jobpilot uses your original resume without rewriting it. Sign-in, verification codes, CAPTCHAs and unfamiliar form fields may require your input. Use automation only where the provider permits it.

### Optional Codex assistance

Local autofill uses profile information and saved answers. Codex CLI can draft answers to additional screening questions using your career notes.

If you already have Codex CLI installed, verify the connection in a new terminal.

    codex --version
    codex login status

If needed, run `codex login`, restart Jobpilot and open **Agent settings** to test the connection. Enable Codex for a batch only when you want drafting assistance.

Codex sends relevant question and career information to OpenAI. The connection test also uses your account allowance. Keep Codex disabled to avoid model usage. Core search, tracking and local autofill need no paid API key or hosting plan.

## Privacy and GitHub

Jobpilot listens on the loopback address `127.0.0.1`. Keep it private. There is no separate app login or application-level database encryption.

- `private/local.db` can contain your profile, resume, saved answers, applications, imports and cached listings.
- Search providers receive search terms and location. Application sites receive information you enter or upload.
- Keep private data, job alerts and local backups out of version control. Before your first commit, add these entries to `.gitignore`.

    private/
    Jobpilot-backup-*/
    .venv/
    __pycache__/
    *.py[cod]
    *.db
    *.db-*
    *.eml
    .env
    .env.*

Check `git status` and `git ls-files private/` before pushing. Ignore rules do not remove files that Git already tracks. If private files were committed, remove them from the history before publishing.

## Development

| File | Responsibility |
| --- | --- |
| `app.py` | FastAPI server, SQLite storage, search and application queues |
| `sources.py` | Employer feeds, keyword expansion, ranking and filters |
| `india.py` | Indian portal searches and listing extraction |
| `portal_jobs.py` | Portal result parsing and local HTML or email imports |
| `agent.py` | Playwright form filling and submission |
| `codex_bridge.py` | Optional Codex CLI integration |
| `web/` | HTML, CSS, JavaScript and bundled assets |

Run the offline tests from the project folder with Edge installed.

    .\.venv\Scripts\python.exe -m unittest -v

The tests use sample listings and intercepted browser requests. They do not submit real applications.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| The app won't open | Keep the launcher running, check the terminal for errors and open [the local app](http://127.0.0.1:8741/) directly. |
| The search shows zero matches | Check **Search report**, allow missing pay or experience and try a broader location. |
| A portal shows no readable listings | Open the portal in your browser. Use **Import jobs** for supported job links. |
| Only **Track manually** appears | This listing has no supported application form. Use **View original** to apply. |
| Results look old | Public results can be cached for 30 minutes and some remote feeds for six hours. Verify availability on the source site. |
| Codex is unavailable | Check CLI sign-in and restart Jobpilot so it picks up changes to your Windows PATH. |

## Third-party notices

The project includes license notices for [Inter](INTER-LICENSE.txt) and [Lucide](LUCIDE-LICENSE.txt). Brand symbols, job listings and trademarks belong to their respective owners. Jobpilot is independent of the listed employers and job portals.
