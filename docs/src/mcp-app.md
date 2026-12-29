# MCP App views

rsmx serves three reports and an interactive editor. The tools that open views point to an MCP UI resource. The server reads its view from `public/html/` and inlines the referenced CSS and JavaScript so the host can load the resource with a single read.

The editor lists saved résumé versions in its **Résumés** tab. Selecting **Export** and a format calls the app-only `export_resume` tool. The editor forwards the generated Word or PDF file to hosts that support `ui/download-file`.

Edit `public/css/theme.css` to change the shared brand name (`--brand-name`), palette, typography, and focus styles. The script in `public/js/theme.js` applies the brand name and reads the host's light or dark theme at initialization and when the host theme changes. View-specific files hold the layout and interaction code. Restart the MCP server after editing the assets.
