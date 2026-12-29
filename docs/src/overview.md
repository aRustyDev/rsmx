# Workspace overview

rsmx stores job postings and career history in a local SQLite database. It uses local embeddings to match job requirements against saved experience and presents the evidence in an MCP App.

| Location | Contents |
| --- | --- |
| `app/resumx/` | Python CLI, MCP server, job and career intake, editor, matching, and embedding worker |
| `data/schema/` | Base schema and numbered migrations |
| `public/` | MCP App HTML, CSS, and JavaScript |
| `docs/` | mdBook sources and standalone schema diagrams |

Follow the workspace `README.md` for installation and desktop host setup.
