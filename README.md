# TaskPilot AI

**TaskPilot AI** is an intelligent personal productivity agent that converts natural-language goals into structured, realistic execution plans, manages tasks through validated tools, persists state in SQLite, and tracks progress with smart schedule adjustment recommendations.

It supports both **Google Gemini** (via the official `google-genai` SDK with function calling and structured JSON output) and an offline **Demo Mode** with deterministic planning—so every feature works out of the box with zero API credentials or paid services.

---

## Key Features

- **Natural-Language Goal Interpreter**: Extracts objectives, timelines (`30 days`, `2 weeks`, `YYYY-MM-DD`), domain context, and user constraints from plain English.
- **Phased Planning Engine**: Breaks goals into realistic multi-phase tasks with priorities (`low`, `medium`, `high`, `critical`) and evenly paced due dates while avoiding duplicates against existing SQLite tasks.
- **Controlled Tool Registry (`7` Allowlisted Tools)**:
  - `create_task()`
  - `list_tasks()`
  - `update_task()`
  - `complete_task()`
  - `delete_task()` *(approval-gated)*
  - `get_progress()`
  - `get_overdue_tasks()`
- **Bounded Agent Execution Loop**: Enforces a strict maximum of **5 tool iterations** per request, validates all tool arguments before execution, blocks unregistered tools, and requires explicit user approval before deleting tasks.
- **Persistent SQLite Memory**: Automatically initializes `goals`, `tasks`, and `activity_logs` tables using parameterized SQL queries and preserves state across restarts.
- **Modern Streamlit SaaS UI**:
  - **Dashboard**: Dynamic greeting, KPI cards, completion progress bar, weekly productivity chart, priority mix, upcoming deadlines, recent activity, and quick AI plan trigger.
  - **AI Agent**: Chat-inspired goal-to-plan studio with target date & domain selection, 4-phase execution timeline, task review/approval checkboxes + bounded tool-using assistant with tool trace and delete approval prompts.
  - **My Tasks**: Search, status/priority filtering, due-date sorting, one-click Complete / Reopen actions, inline editing, and two-step delete confirmation.
  - **Activity History**: Event summary KPIs and chronological timeline with clear visual distinction between event types.
  - **Settings**: Demo Mode toggle, Gemini model & key status check (without exposing secrets), default task sorting, and SQLite/tool registry overview.
- **Zero-Key Demo Mode**: Fully functional offline deterministic planner and bounded tool loop when `GEMINI_API_KEY` is not set.

---

## Architecture

```mermaid
flowchart TD
    U["User (Streamlit UI)"] --> UI["app.py (Dashboard / AI Agent / My Tasks / History)"]
    UI --> AG["TaskPilotAgent (agent/agent.py)"]
    AG --> PL["Goal Interpreter & Planner (agent/planner.py)"]
    AG --> GM["Google Gemini API (google-genai SDK) or Demo Mode"]
    AG --> TR["Controlled ToolRegistry (agent/tools.py)"]
    TR --> DB["SQLite Database (database/db.py)"]
    DB --> T1["tasks table"]
    DB --> T2["goals table"]
    DB --> T3["activity_logs table"]
```

### Bounded Agent Execution Loop

```mermaid
flowchart LR
    A["User Input"] --> B["Goal Analysis & SQLite Memory Load"]
    B --> C["Planning / Tool Selection"]
    C --> D["Validate Tool & Allowlist"]
    D --> E{"Approval Needed?"}
    E -- "Yes" --> F["Pause & Request User Approval"]
    E -- "No" --> G["Execute Tool on SQLite"]
    G --> H["Observe Result (Max 5 Iterations)"]
    H --> C
    H --> I["Final Grounded Response"]
```

---

## Project Structure

```text
TaskPilot-AI/
├── app.py                  # Streamlit workspace shell & sidebar router
├── .streamlit/
│   └── config.toml         # Light SaaS theme & Indigo primary accent config
├── ui/
│   ├── __init__.py
│   ├── theme.py            # Premium Light SaaS CSS & SVG icon helpers
│   ├── components.py       # KPI cards, 4-phase timeline, activity rows & weekly data
│   └── pages.py            # Dashboard, AI Agent, My Tasks, Activity History & Settings
├── requirements.txt        # Python dependencies
├── README.md               # Project documentation
├── LICENSE                 # MIT License
├── .env.example            # Environment variable template
├── .gitignore              # Git ignore rules (.env, *.db, .venv)
├── agent/
│   ├── __init__.py
│   ├── agent.py            # Bounded agent loop & Gemini SDK integration
│   ├── planner.py          # Goal interpreter, deterministic planner & adjustments
│   └── tools.py            # Allowlisted, argument-validated task tools
├── database/
│   ├── __init__.py
│   └── db.py               # SQLite schema & parameterized CRUD operations
├── tests/
│   ├── __init__.py
│   ├── test_agent.py       # Agent loop, iteration cap, mocked Gemini & Demo Mode tests
│   ├── test_database.py    # Persistence, parameterized queries, progress & overdue tests
│   └── test_tools.py       # Tool validation, allowlist & approval-gate tests
└── assets/
    └── logo.svg            # Application brand icon
```

---

## Installation (Windows PowerShell)

1. **Clone or open the repository**:
   ```powershell
   cd TaskPilot-AI
   ```

2. **Create and activate a Python 3.11+ virtual environment**:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

3. **Install dependencies**:
   ```powershell
   pip install -r requirements.txt
   ```

---

## Environment Configuration (Optional Gemini API)

TaskPilot AI runs immediately in **Demo Mode** without an API key. To enable **Live Gemini Mode** using Google's free tier:

1. Obtain a free API key from [Google AI Studio](https://aistudio.google.com/apikey).
2. Copy `.env.example` to `.env`:
   ```powershell
   Copy-Item .env.example .env
   ```
3. Edit `.env` and set your key and preferred model:
   ```dotenv
   GEMINI_API_KEY=your_actual_api_key
   GEMINI_MODEL=gemini-2.5-flash
   TASKPILOT_DB_PATH=taskpilot.db
   ```

> **Security Note:** Never commit `.env` to version control. TaskPilot AI never logs or displays your API key in the UI or activity logs.

---

## Running the Application

Start the Streamlit dashboard from the project root:

```powershell
.\.venv\Scripts\streamlit.exe run app.py
```

Then open your browser to `http://localhost:8501`.

---

## Example Usage

1. Open the **AI Agent** page.
2. Enter a goal such as:
   > *"Help me prepare for an Amazon SDE interview in 30 days."*
3. Click **Generate Plan** to inspect the structured goal analysis (duration, target date, constraints) and phased task breakdown.
4. Click **Approve & Create Selected Tasks** to create the tasks through `create_task()` and store them in SQLite.
5. Visit **My Tasks** to filter, edit, complete, or safely delete tasks (with confirmation).
6. In the **Tool-Using Agent Assistant** tab, ask:
   > *"Summarize my progress and suggest adjustments for overdue tasks."*
7. Inspect **Dashboard** for progress charts and **Activity History** for the complete audit log.

---

## Running Tests

Run the automated test suite with `pytest`:

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

The test suite verifies:
- SQLite auto-initialization and persistence across restarts
- Parameterized query safety against SQL injection
- Task creation, retrieval, updates, completion, and invalid task ID handling
- All 7 controlled tools, strict argument validation, duplicate prevention, and allowlist enforcement
- Approval gating for destructive operations (`delete_task`)
- Strict 5-iteration limit enforcement on agent loops
- Mocked Gemini function calling, structured JSON planning, error sanitization, and Demo Mode operation

---

## Screenshots

| Page | Preview |
| :--- | :--- |
| **Dashboard** | `![Dashboard Screenshot](assets/screenshot-dashboard.png)` *(Placeholder — add screenshot after running locally)* |
| **AI Agent Planner** | `![AI Agent Screenshot](assets/screenshot-agent.png)` *(Placeholder — add screenshot after running locally)* |
| **My Tasks** | `![My Tasks Screenshot](assets/screenshot-tasks.png)` *(Placeholder — add screenshot after running locally)* |
| **Activity History** | `![Activity History Screenshot](assets/screenshot-history.png)` *(Placeholder — add screenshot after running locally)* |

---

## Technology Stack

- **Language**: Python 3.11+
- **Frontend**: Streamlit
- **AI / LLM**: Google Gemini API (`google-genai` SDK) + Deterministic Demo Mode Fallback
- **Database**: SQLite3 (built-in Python standard library)
- **Data Processing**: Pandas
- **Configuration**: `python-dotenv`
- **Testing**: `pytest`

---

## Future Enhancements

- Recurring task templates and calendar `.ics` export
- Multi-goal dependency tracking and automatic overdue rescheduling proposals
- Subtask checklists and Pomodoro focus timer integration
- Optional encrypted cloud backup or multi-user workspace profiles

---

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE) for details.
