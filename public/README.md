# MCP App views

| Path | Contents |
| --- | --- |
| [`html/`](html/) | Templates for the editor, two demos, and the job-match report |
| [`css/theme.css`](css/theme.css) | Display name (`--brand-name`), light and dark palettes, typography, surfaces, and focus styles |
| [`js/theme.js`](js/theme.js) | Applies the display name and responds to host theme changes |
| [`css/`](css/) and [`js/`](js/) | Per-view layout and interaction files |

The HTML templates reference local assets for direct browser inspection. When serving an MCP UI resource, the Python server inlines those assets. Restart the MCP server after editing a template, stylesheet, or script.
