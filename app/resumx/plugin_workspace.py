"""Set up and launch the workspace shared by the two desktop plugins."""

from contextlib import closing, contextmanager
from dataclasses import dataclass, fields
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile

from .migrate import PROFILE_KEY
from .paths import ROOT, workspace_database


@dataclass(frozen=True)
class Workspace:
    root: Path
    database: Path
    uv: Path


def binding_path():
    default = Path.home() / ".rsmx" / "workspace.json"
    return Path(os.environ.get("RSMX_WORKSPACE_CONFIG") or default).expanduser().resolve()


def read_binding(path):
    try:
        values = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except ValueError as error:
        raise RuntimeError(f"Cannot read rsmx workspace settings at {path}: {error}") from error
    names = [field.name for field in fields(Workspace)]
    if not isinstance(values, dict) or any(
        not isinstance(values.get(name), str) or not Path(values[name]).is_absolute() for name in names
    ):
        raise RuntimeError(f"Invalid rsmx workspace settings at {path}. Expected absolute root, database, and uv paths.")
    return Workspace(*(Path(values[name]) for name in names))


def write_binding(path, workspace):
    values = {field.name: str(getattr(workspace, field.name)) for field in fields(workspace)}
    staged = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as output:
            staged = Path(output.name)
            json.dump(values, output, indent=2)
            output.write("\n")
        staged.replace(path)
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)


@contextmanager
def setup_lock(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_name(path.name + ".lock").open("a+b") as lock:
        try:
            if os.name == "nt":
                import msvcrt

                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise RuntimeError(f"Cannot lock {path}. If another rsmx setup is running, try again when it finishes.") from error
        yield


def _provision(root):
    if (root / "rsmx" / "mcp_app.py").is_file() and (root / "pyproject.toml").is_file():
        return
    if root.exists() and (not root.is_dir() or any(root.iterdir())):
        raise RuntimeError(f"{root} is not an rsmx workspace. Choose an existing rsmx workspace or an empty folder.")
    root.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".rsmx-setup-", dir=root.parent) as staging:
        staged = Path(staging) / "workspace"
        staged.mkdir()
        for name in (
            ".agents/skills", ".agents/AGENTS.md", ".agents/README.md", "app", "public", "scripts",
            "resumx", "rsmx", "tests", "data/schema", "data/AGENTS.md", "data/README.md", "docs",
            "README.md", "AGENTS.md", ".gitignore", "pyproject.toml", "uv.lock",
        ):
            source = ROOT / name
            target = staged / name
            target.parent.mkdir(parents=True, exist_ok=True)
            if source.is_dir():
                shutil.copytree(source, target, ignore=shutil.ignore_patterns("__pycache__", ".DS_Store", "book"))
            else:
                shutil.copy2(source, target)
        if root.is_dir():
            root.rmdir()
        staged.rename(root)


def _workspace_env(root):
    return {**os.environ, "UV_PROJECT_ENVIRONMENT": str(root / ".venv")}


def _check_database(workspace):
    if not (workspace.root / "rsmx" / "mcp_app.py").is_file():
        raise RuntimeError(f"rsmx workspace missing at {workspace.root}. Use setup --workspace to select its new location.")
    actual = workspace_database(workspace.root / "data").resolve()
    if actual != workspace.database or not workspace.database.is_file():
        raise RuntimeError(
            f"Expected rsmx database at {workspace.database}. Restore it there or select another workspace with setup --workspace."
        )


def _runtime_available(workspace):
    python = ("Scripts", "python.exe") if os.name == "nt" else ("bin", "python")
    return workspace.uv.is_file() and workspace.root.joinpath(".venv", *python).is_file()


def _require_workspace(path):
    workspace = read_binding(path)
    if workspace is None:
        raise RuntimeError(f"No rsmx workspace is configured at {path}. Run /rsmx setup or select $rsmx and send setup.")
    _check_database(workspace)
    if not _runtime_available(workspace):
        raise RuntimeError(f"The rsmx Python environment at {workspace.root} or uv is missing. Run rsmx setup again.")
    return workspace


def _run(args, root=None):
    result = subprocess.run(args, cwd=root, env=_workspace_env(root) if root else None, check=False)
    if result.returncode:
        raise RuntimeError(f"{Path(args[0]).name} {args[1]} exited with status {result.returncode}. Retry rsmx setup after fixing the error above.")


def _prepare_embedding_model(database, list_models):
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as conn:
        model_name, revision = conn.execute(
            "SELECT model_name, model_revision FROM embedding_profiles WHERE profile_key = ?", (PROFILE_KEY,),
        ).fetchone()
    installed = list_models()
    if model_name not in installed:
        ollama = shutil.which("ollama")
        if not ollama:
            raise RuntimeError(f"Install the Ollama command and run ollama pull {model_name}.")
        _run([ollama, "pull", model_name])
        installed = list_models()
    if installed.get(model_name) != revision:
        raise RuntimeError(f"Ollama model {model_name} must have digest {revision} for this workspace.")


def configure_workspace(path, selected, list_models):
    with setup_lock(path):
        current = read_binding(path)
        root = selected or (current.root if current else Path.home() / "rsmx")
        root = root.expanduser().resolve()
        if any(root.is_relative_to((Path.home() / app / "plugins" / "cache").resolve()) for app in (".claude", ".codex")):
            raise RuntimeError("Choose a workspace outside the plugin caches so it survives plugin updates.")
        if current and root == current.root:
            _check_database(current)
            if _runtime_available(current):
                return current
        uv = shutil.which("uv")
        if not uv:
            raise RuntimeError("Install uv and reopen your desktop app before running rsmx setup.")
        uv = str(Path(uv).absolute())
        _provision(root)
        _run([uv, "sync", "--locked", "--managed-python"], root)
        database = workspace_database(root / "data").resolve()
        _run([uv, "run", "--offline", "--no-sync", "python", "-m", "rsmx", "init"], root)
        _prepare_embedding_model(database, list_models)
        workspace = Workspace(root, database, Path(uv))
        write_binding(path, workspace)
        return workspace


def show_workspace(workspace):
    print(f"Workspace: {workspace.root}")
    print(f"Database:  {workspace.database}")


def _invocation(workspace, module_args):
    return [str(workspace.uv), "--directory", str(workspace.root), "run", "--offline", "--no-sync",
            "python", "-m", *module_args]


def setup(args, list_models):
    path = binding_path()
    if args.status or args.mcp_config:
        workspace = _require_workspace(path)
        if args.mcp_config:
            command, *arguments = _invocation(workspace, ("rsmx", "plugin-mcp"))
            print(json.dumps({"mcpServers": {"rsmx": {
                "command": command, "args": arguments, "env": {
                    "RSMX_WORKSPACE_CONFIG": str(path), "UV_PROJECT_ENVIRONMENT": str(workspace.root / ".venv"),
                },
            }}}, indent=2))
        else:
            show_workspace(workspace)
        return
    show_workspace(configure_workspace(path, args.workspace, list_models))


def launch():
    workspace = _require_workspace(binding_path())
    args = _invocation(workspace, ("rsmx.mcp_app",))
    if os.name == "nt":
        # Inherit the MCP streams and wait for the server process on Windows.
        return subprocess.run(args, env=_workspace_env(workspace.root), check=False).returncode
    os.execve(args[0], args, _workspace_env(workspace.root))
