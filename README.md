# rsmx workspace setup

rsmx is a Python workspace for organizing résumés and job descriptions. It stores reviewed job and career information in a local SQLite database, generates local text embeddings with EmbeddingGemma 2, and produces evidence-backed job match reports. The MCP App can export saved résumé versions to Word and PDF. ATS checks are planned.

These instructions cover macOS and 64-bit Windows on Intel or AMD. You need an internet connection for setup, enough storage for Ollama and its approximately 304 MB text model, and access to ChatGPT with Codex or Claude Desktop with the Code tab. The assistant may ask you to approve commands or downloads. Read the request before approving it.

If you already ran the rsmx demo, skip to [the local MCP App setup](#8-use-the-local-mcp-app).

## Project layout

| Location | Contents |
| --- | --- |
| [`.agents/`](.agents/README.md) | Workspace agent resources |
| [`app/`](app/README.md) | Python CLI, MCP server, intake, editor, and matching |
| [`data/`](data/README.md) | SQLite database, schema, and migrations |
| [`docs/`](docs/README.md) | mdBook and schema diagrams |
| [`public/`](public/README.md) | MCP App views and their shared theme |

## Install the plugin

Use the same GitHub repository in either local coding app. The plugin includes the rsmx entry skill, MCP workflow, architecture, and development skills.

- **Claude Code**. In a local session, run `/plugin install rsmx --marketplace aRustyDev/rsmx`. Run `/rsmx setup`, then reload the plugin or reopen the session to connect the server. [Claude Code plugin installation](https://code.claude.com/docs/en/plugins/install#add-a-marketplace-and-install-in-one-command)
- **Codex**. Run `codex plugin marketplace add aRustyDev/rsmx`, then install **rsmx** from the Plugins directory. In a **This computer** chat, select `$rsmx`, add `setup`, and send. Open a new local chat to connect the server. [Codex marketplace setup](https://developers.openai.com/plugins/build/plugins#add-a-marketplace-from-the-cli)

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and start [Ollama](https://ollama.com/download) before setup. The first setup uses an existing rsmx workspace you select or creates one at `~/rsmx`. Both plugins read `~/.rsmx/workspace.json` and use the same SQLite file on this computer. Setup reports the workspace and database paths. Installing the second plugin reuses that binding.

If you prefer to run setup from a checked-out repository, use these commands from its root. Supply the existing workspace folder with `--workspace` if you want setup to use it.

```sh
uv run --no-project --python 3.12 python -m rsmx setup --workspace .
uv run --no-project --python 3.12 python -m rsmx setup --status
```

If the desktop app cannot start `uv`, restart the app after installing it. If its launcher still cannot find `uv`, run `uv run --no-project --python 3.12 python -m rsmx setup --mcp-config` to print a server entry with the absolute executable path. Use that entry in the host's manual MCP settings and disable the plugin's bundled **rsmx** server in that host to keep one connection. See the [manual setup](#8-use-the-local-mcp-app).

If you move a workspace, run setup with `--workspace` and the new path, then restart both MCP connections. An existing `data/resumx.sqlite3` remains the active database when `data/sqlite.db` is absent.

## 1. Open the workspace with your assistant

Keep the entire rsmx folder together. If you received it as a ZIP file, extract it first.

- **ChatGPT**. Open the ChatGPT desktop app, select Codex, choose **This computer**, and open the rsmx folder as your project. See the [Codex local environment guide](https://learn.chatgpt.com/docs/environments/modes).
- **Claude**. Open Claude Desktop, sign in, select the **Code** tab, choose a local session, and open the rsmx folder. See the [Claude Code desktop guide](https://code.claude.com/docs/en/desktop-quickstart). Claude's Code tab requires an eligible account.

Paste this message into the assistant, then follow its instructions and approve the setup commands you understand.

> Help me set up the rsmx workspace on this computer. I am not a developer. Read README.md, follow the steps for my operating system, and explain each action in plain language. Install the listed prerequisites if needed, download the text-only model with `ollama pull embeddinggemma-2:270m-q8_0-text`, initialize the database, and run the demo. Tell me what worked and help me resolve errors. Keep the existing schema and diagrams. Use fictional data for the setup check.

You can also complete the following steps yourself. On macOS, open **Terminal**. On Windows, open **PowerShell**. Commands go in that window, one line at a time. If the assistant runs them for you, keep Ollama open while the demo runs.

## 2. Install the prerequisites

1. Install and open [Ollama](https://ollama.com/download). On macOS, move it to Applications and open it. On Windows, run the installer and open it from the Start menu. Follow any installation prompts.
2. Install [uv](https://docs.astral.sh/uv/getting-started/installation/), which sets up Python and the project dependencies. The official installer commands are below. Close and reopen Terminal or PowerShell after installation so the `uv` command is available.

   macOS

   ```sh
   curl -LsSf https://astral.sh/uv/install.sh | sh
   ```

   Windows PowerShell

   ```powershell
   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
   ```

3. Download the model. This may take several minutes.

   ```text
   ollama pull embeddinggemma-2:270m-q8_0-text
   ```

EmbeddingGemma 2 creates numeric representations of text used for search. Ollama runs the text-only model on your computer. Each vector has 768 values and occupies 3,072 bytes in the database. See the [model page](https://ollama.com/library/embeddinggemma-2:270m-q8_0-text).

## 3. Set up the project

In Terminal or PowerShell, change to the rsmx folder. Type `cd `, including the space, drag the folder into the window, and press Enter. Your assistant can help if the folder path is difficult to find.

Run these commands from that folder. The first downloads a managed Python 3.12 and installs the locked dependencies. The second initializes `data/sqlite.db` and prepares the embedding queue. If you already have `data/resumx.sqlite3`, rsmx uses it when `data/sqlite.db` is absent.

```text
uv sync --locked --managed-python
uv run --locked python -m rsmx init
```

You should see `Database ready at` followed by a path. The database is stored in the `data` folder and is excluded from Git. Keep a backup of that folder if it contains information you want to retain.

## 4. Check embeddings and search

With Ollama open, run the following from the rsmx folder.

```text
uv run --locked python -m rsmx demo
```

The demo creates a temporary database with one job requirement and two fictional résumés. It reports three queued records and three generated embeddings, then shows the data analyst résumé above the chef résumé. A lower cosine distance means a closer match. `Demo passed` confirms the sample completed. The temporary database is removed afterward, and your main database is untouched.

The experience demo matches one job criterion against three fictional experience entries.

```text
uv run --locked python -m rsmx demo-experience
```

This demo uses the default EmbeddingGemma 2 profile for both the criterion and the experience entries. It stores the embeddings in a temporary SQLite database, computes exact cosine distance for each entry, and prints every rank with the matching text. Lower distances rank first.

The first run may take longer while Ollama loads the model. To process pending records in the main database later, run `uv run --locked python -m rsmx embed-pending`. Database triggers queue job criteria and résumé versions when they are added or their text changes. Failed jobs remain queued for a retry. The default profile `embeddinggemma-2-text-768-v1` records the model digest and text recipes. Existing profiles and their stored vectors remain available. Existing records are processed when queued or changed.

The expected model manifest digest is `c21dd30c1e38444d3b4faa091407b6fa97221447b4965d74931d43d7f09bbbfd`. The profile uses `task: search result | query: {text}` for job criteria and `title: none | text: {text}` for documents, including experience and résumé text.

The assistant can help investigate errors. Copy the error message into your conversation and ask it to explain the next step. These checks often help.

- **Command not found**. Restart Terminal or PowerShell after installing uv or Ollama. Check that the installer finished successfully.
- **Cannot connect to Ollama**. Open Ollama and wait for it to start, then retry the command.
- **Model missing**. Run `ollama pull embeddinggemma-2:270m-q8_0-text` and wait for the download to finish.
- **Model digest differs**. The downloaded tag must match the model revision in the default profile in `data/schema/schema.sql`. Ask your assistant to check the local model and the profile before processing queued records.
- **Ollama cannot load the model**. Check that Ollama is current and that you pulled `embeddinggemma-2:270m-q8_0-text`. Copy the full error into your assistant conversation for help.
- **SQLite Vector cannot load**. Run `uv sync --locked --managed-python` again and ask the assistant to check the complete error. On Windows, use 64-bit Python on an Intel or AMD computer.
- **Input exceeds the model context**. The embedding command reports an error and retains the queue item. Shorten the source or implement chunking before retrying.

Only fictional text is used by the demo. If you share real résumés or job postings with an online assistant, they are sent to that provider according to its settings and terms. The local embedding command sends its text to Ollama on this computer.

## 5. Explore the database diagrams

Open the schema overview in a browser, then select a table or a topic to navigate to its details. In Finder or File Explorer, open `docs/diagrams` and double-click `rsmx-er.html`. Keep the companion files in the same folder so their links work. The diagrams may use online fonts and will use fallback fonts when offline. [Schema overview](docs/diagrams/rsmx-er.html)

- [Job postings](docs/diagrams/rsmx-er-postings.html)
- [Ownership and sources](docs/diagrams/rsmx-er-ownership.html)
- [Applicant history](docs/diagrams/rsmx-er-experience.html)
- [Skill vocabulary](docs/diagrams/rsmx-er-skills.html)
- [Résumé versions](docs/diagrams/rsmx-er-resumes.html)
- [Résumé bullet provenance](docs/diagrams/rsmx-er-bullet-sources.html)
- [Embedding storage](docs/diagrams/rsmx-er-embeddings.html)
- [Criterion matching](docs/diagrams/rsmx-er-matches.html)

The database starts empty. The schema describes how the application can store source text, job criteria, résumé versions, embeddings, and evidence for matching. Use the schema and diagrams when asking your assistant to implement a planned feature. The feature list is recorded in `app/resumx/features.py`. [Base schema](data/schema/schema.sql)

`uv run --locked python -m rsmx init` refreshes the diagrams after it commits new migrations, including the initial setup. When the database is already current, `init` skips diagram generation. To refresh the diagrams manually, run this from the workspace folder:

```text
uv run --locked python scripts/generate_er_diagrams.py
```

The generator opens the active database read-only and refreshes the overview and eight detail pages in `docs/diagrams/`. It reads the pinned embedding profile for the profile card and leaves applicant records out of the diagrams. New tables automatically appear on the overview and in a detail view. Their relationships to existing tables guide which view they join.

Use `--database path/to/copy.sqlite3 --output-dir path/to/diagrams` to generate from a different migrated database or preview the results in another folder.

Add `--check` to report stale or missing diagrams without writing any diagram files. The check exits with status 0 when all nine pages are current and status 1 when any are stale or missing.

If automatic diagram generation fails, `init` reports the error and the database migration stays committed. Use the standalone command to retry the diagram refresh.

## 6. Upgrade an existing database

Close the app and any embedding worker. Make a separate copy using SQLite's backup API or the SQLite CLI's `.backup` command and run `PRAGMA integrity_check` on the copy. The Python entry point `resumx.migrate.initialize(path)` can upgrade a backup copy for a rehearsal before you run `uv run --locked python -m rsmx init` on the workspace database.

The initializer uses `data/schema/schema.sql` as the base and applies the numbered migrations in order. The `schema_migrations` table records the installed versions and UTC application times. Existing pending jobs retain their IDs, and a database without a queue gets pending jobs for its existing criteria and résumé versions. If a legacy queue job points to a missing target or another user’s record, the upgrade rolls back and reports the affected job IDs. Resolve those rows before retrying. [Base schema](data/schema/schema.sql) · [Migrations](data/schema/migrations/)

## 7. Save and replay a completed match

The replay module provides `save_completed_run(conn, inputs, scorer)` and `replay_run(conn, user_id, run_id, scorers)`. A matcher supplies `MatchInputs` captured in one consistent read, then closes that read transaction before saving. Include every eligible experience vector before applying the result limit, the per-criterion experience and credential IDs, the facts the scorer reads, the as-of date, and the scoring settings. Supply little-endian Float32 vectors from the selected embedding profile. [Replay module](app/resumx/match_replay.py)

The scorer takes the captured facts and exact-cosine rankings, then returns a `MatchOutcome` with one outcome per criterion. A scorer must use only its arguments and produce deterministic results. Retain its implementation under the same revision key in the replay registry. The tests include a deterministic example scorer.

The archive stores one copy of each distinct vector alongside the captured facts and results. Replay verifies the archived inputs and checks whether recomputed rankings, scores, and evidence match the completed run. It needs the original scorer revision and works offline without the current embedding cache. Earlier runs remain readable and report that replay is unavailable. The archive disappears with a deleted run, posting version, or user.

Run the migration and replay tests with `uv run --locked python -m unittest discover -s tests -v`.

## 8. Use the local MCP App

Complete [the project setup](#3-set-up-the-project) and [run the demo](#4-check-embeddings-and-search) first. Leave Ollama running. The MCP App offers both fictional demos and tools for reviewed job and career data. Each demo creates a temporary SQLite database, calls Ollama on this computer at `127.0.0.1:11434`, and removes the database after ranking. The desktop assistant receives the fictional report and its evidence.

For either app, find the full path to `uv` and to the rsmx folder. Run these commands from the rsmx folder and save the two paths they print.

On macOS, use Terminal.

```sh
command -v uv
pwd
```

On Windows, use PowerShell.

```powershell
(Get-Command uv.exe -CommandType Application).Source
(Get-Location).Path
```

### Claude Desktop

Open **Settings → Developer → Edit Config**. If the file already has an `mcpServers` section, add the `rsmx` entry inside it and keep the existing entries. If the file is empty, use the full example below. Replace both example paths with the ones you saved. In JSON on Windows, double each backslash, as in `C:\\Users\\YourName\\rsmx`. Save the file, then quit and reopen Claude Desktop. [Claude MCP Apps setup](https://claude.com/docs/connectors/building/mcp-apps/getting-started#try-an-example-mcp-app-in-claude-desktop)

```json
{
  "mcpServers": {
    "rsmx": {
      "command": "/absolute/path/to/uv",
      "args": ["--directory", "/absolute/path/to/rsmx", "run", "--offline", "--no-sync", "python", "-m", "rsmx.mcp_app"]
    }
  }
}
```

### ChatGPT Desktop

1. Open **Settings → MCP servers → Add server**. Enter `rsmx` as the name and select **STDIO**, which starts rsmx on your computer.
2. Paste the full path to `uv` into **Command to launch**. Under **Arguments**, select **Add argument** for each line below. Replace `/absolute/path/to/rsmx` with the folder path you saved. Paste the full path into one argument field even if it contains spaces.

   ```text
   --directory
   /absolute/path/to/rsmx
   run
   --offline
   --no-sync
   python
   -m
   rsmx.mcp_app
   ```

3. Save, select **Restart**, then open a new **Codex → This computer** chat in the rsmx folder. Type `/mcp` in the composer to check for `rsmx`. [ChatGPT Desktop MCP setup](https://learn.chatgpt.com/docs/extend/mcp#configure-in-the-chatgpt-desktop-app)

If you already have the Codex CLI, you can register the server from Terminal or PowerShell with the same two paths.

```text
codex mcp add rsmx -- "/absolute/path/to/uv" --directory "/absolute/path/to/rsmx" run --offline --no-sync python -m rsmx.mcp_app
```

### Check the report

Start a new chat in Claude Desktop or a local Codex chat in ChatGPT Desktop, then send this prompt.

> Use the rsmx tool `show_fictional_match_report` to display the fictional résumé match report.

Approve the widget if the app asks. Check that the report ranks **Data analyst** above **Chef** and shows the job requirement and cosine distances. In the widget, expand the Chef row to see its evidence.

For the criterion-to-experience demo, send this prompt.

> Use the rsmx tool `show_fictional_experience_report` to display the fictional experience rankings for the job criterion.

The report shows all three fictional experience entries and their exact cosine distances, with lower distances ranked first. It uses the default 768-dimensional EmbeddingGemma 2 profile. If you already connected `rsmx`, restart the MCP server or the desktop app and open a new local chat so the new tool is discovered.

- **The report appears as text.** The local tool ran. Inline widgets in ChatGPT Desktop depend on the desktop rollout. The experimental `features.enable_mcp_apps` setting controls the Codex backend, and the desktop renderer checks rollout access separately. The text report includes the same ranking and evidence. [OpenAI’s experimental feature flag](https://github.com/openai/codex/pull/19884)
- **The tool is missing.** Check that `rsmx` is enabled in the desktop app, verify the two full paths, and restart the app. In Claude, you can check the **Connectors** menu in the chat composer. [Claude Desktop connector troubleshooting](https://support.claude.com/en/articles/10949351-getting-started-with-local-mcp-servers-on-claude-desktop)
- **The report fails to generate.** Keep Ollama open and rerun `uv run --locked python -m rsmx demo` from the rsmx folder to check the model and local SQLite setup.

### Match your own experience

To edit your workspace in a window, ask the assistant to call `open_resumx_editor` once. Use the Jobs, Positions, Experience, and Credentials tabs to select or add an entry. Edit its fields and select **Save changes** or **Save entry**. Job changes create a new posting version. Experience changes are queued for indexing. The window reports save and indexing errors. Availability of interactive MCP Apps and write approvals depends on the host.

In the **Jobs** tab, select **Import Job Description**. Paste the posting or choose a UTF-8 text or Markdown file, then enter the title and criteria in the review form. For a URL, select **Ask assistant to import**. A host with chat messaging and a browser tool can read the posting and open it with proposed criteria in rsmx. If the host cannot send the request from the editor, the editor shows a request you can copy into a chat with browser access. Review the posting and select **Save job posting** to add it.

After connecting the local MCP server, paste a job posting into the chat and ask the assistant to use `preview_job_posting` to prepare it for review. Review the extracted criteria and their source excerpts, ask for corrections if needed, and confirm before the assistant calls `save_job_posting`. Multiple postings can be previewed together. A single posting is indexed during save when possible, and batches are indexed in the background.

Paste résumé text or career notes and ask the assistant to use `preview_career_history`. Review the proposed positions, achievements, projects, and credentials, then confirm before `save_career_history` saves them. Confirmed experiences are indexed in the background. To add an achievement later, provide its text and the existing position ID, if applicable.

Ask the assistant to call `run_job_match` with the saved job version ID. If indexing is still pending, retry after it completes. The report shows each criterion, a conservative status, and relevant evidence or suggested experience. `get_match_report` reopens a saved report using its run ID. Source text and embeddings are saved in the local workspace database. Pasted text and excerpts returned by tools are visible to the assistant and its host.

### Import a résumé

Open the rsmx editor, choose **Resume**, then select **Import résumé**. Choose a text-based PDF, Word (.docx), or UTF-8 text (.txt) file up to 5 MiB. Review the contact information, summary, skills, and selected bullets before saving. The preview flags sections and excerpts it could not place, and the supported material can still be imported. A PDF with scanned pages may need a text or Word copy for those pages.

The import fills empty **Me → About → Contact info** fields and keeps the reviewed contact details on the saved résumé. Reopening the same source takes you to its saved résumé. An updated source creates a separate résumé and reuses matching bullets where their context agrees.

In **Me → Bullets**, open a bullet to see its source. Link it to existing Experience or enter a description of what you did and confirm a new Experience entry. Confirmed Experience is queued for job-match indexing.

From chat, use `preview_resume_import` with the uploaded filename and base64 file bytes. Hosts that can read attachments as text can supply that text with the filename. After review and confirmation, use `save_resume_import` with the returned draft ID. Use `get_resume_bullet` to review sources and `review_resume_bullet` to confirm the Experience links.

### Export a résumé

Open the rsmx editor, choose **Résumés**, and select the version you want. Click **Export**, then choose **Word (.docx)** or **PDF (.pdf)**. Your MCP host handles the download and chooses the save location. Export requires a host with MCP Apps file downloads.

Imported versions export their saved contact information, résumé sections, and formatted bullets in order. Earlier versions export their saved sections, linked records, or stored text.

### Customize the MCP App theme

Edit `public/css/theme.css` to change the displayed brand name (`--brand-name`), palette, and typography across the reports and editor. Restart the MCP server to load the edited assets. [UI source guide](public/README.md)

### Run the browser regression test

Install Chromium for Playwright once, then run the browser suite from the repo root.

```sh
uv run --locked --with playwright==1.58.0 python -m playwright install chromium
uv run --locked --with playwright==1.58.0 python -m unittest discover -s tests/browser -v
```

The test runs the MCP editor in Chromium against a temporary SQLite database with fictional job postings and a simulated import host. Embedding work is stubbed.
