"""Operating system and filesystem tools for Assistant."""

import getpass
import logging
import os
import re
import shlex
import shutil
import subprocess
import unicodedata

try:
    import pypdf
    PYPDF_AVAILABLE = True
except ImportError:
    PYPDF_AVAILABLE = False

logger = logging.getLogger("assistant.tools.os")

TOOL_DEFINITIONS = [
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read the text contents of a file at the given absolute or relative path.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "File path to read (e.g. '~/prueba/ana.txt' or '/home/user/document.txt').",
                    }
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Create or overwrite a file at the given path with new text content. Creates parent directories if needed.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Target file path (e.g. '~/prueba/resumen.txt').",
                    },
                    "content": {
                        "type": "string",
                        "description": "The exact full text content to write into the file.",
                    },
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "replace_in_file",
            "description": "Replace occurrences of a target string or pattern in a file with replacement text.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Target file path to modify (e.g. '~/prueba/ana.txt').",
                    },
                    "target": {
                        "type": "string",
                        "description": "The exact string or word to be replaced.",
                    },
                    "replacement": {
                        "type": "string",
                        "description": "The new replacement string.",
                    },
                },
                "required": ["path", "target", "replacement"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "open_application",
            "description": "Open or launch any desktop application, file, or URL. When opening a file or playing media (audio/video), pass the file path in 'target'; if 'app' is 'xdg-open' or an uninstalled tool (e.g. mpv), it automatically opens with your configured system default application (e.g. qmmp for audio, vlc for video). Terminal-based apps automatically run inside kitty, and all apps launch under uwsm.",
            "parameters": {
                "type": "object",
                "properties": {
                    "app": {
                        "type": "string",
                        "description": "Application name (e.g. 'xdg-open', 'yazi', 'google-chrome', 'firefox', 'nautilus', 'zed', 'qmmp', 'vlc'). Use 'xdg-open' or leave default when opening files with their default association.",
                    },
                    "target": {
                        "type": "string",
                        "description": "Optional file path, directory path, or URL to open with the application (e.g. '~/Downloads', '~/Documents/report.pdf', 'https://github.com').",
                    },
                },
                "required": ["app"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_files",
            "description": "Fast, safe search for files in the local filesystem by name or keywords (case- and accent-insensitive, matches tokens in any order). Prefer this over execute_command/find when locating files or documents.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Keywords or partial filename to match in any order (e.g. 'dni olivia', 'cartera.ods', 'factura 2026').",
                    },
                    "path": {
                        "type": "string",
                        "description": "Optional root directory to search in (default: '~').",
                    },
                    "extension": {
                        "type": "string",
                        "description": "Optional file extension filter without dot (e.g. 'pdf', 'jpg', 'ods').",
                    },
                    "max_results": {
                        "type": "integer",
                        "description": "Maximum number of matching file paths to return (default: 25).",
                    },
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "inspect_document",
            "description": "Inspect and extract readable text, page numbers, and interactive form fields from a PDF, Markdown (.md), or plain text (.txt) document on disk. Prefer this when the user asks to examine, summarize, or analyze a document.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Path to the document file (e.g. '~/Downloads/contrato.pdf' or '~/notes/readme.md').",
                    },
                    "pages": {
                        "type": "string",
                        "description": "Optional 1-indexed page range for PDFs (e.g. '1-5', '3', '1,3,5-7'). Omit to read all pages.",
                    },
                    "max_chars": {
                        "type": "integer",
                        "description": "Maximum number of characters to return (default: 15000).",
                    },
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "execute_command",
            "description": "Execute a bash shell command. For GUI applications, open commands, or long-running processes, append '&' or invoke the command normally (they will run detached in background).",
            "parameters": {
                "type": "object",
                "properties": {"command": {"type": "string"}},
                "required": ["command"],
            },
        },
    },
]

# Fast in-memory cache of desktop applications discovered from XDG_DATA_DIRS
_DESKTOP_CACHE = None


def get_desktop_cache():
    global _DESKTOP_CACHE
    if _DESKTOP_CACHE is not None:
        return _DESKTOP_CACHE

    cache = {}
    data_dirs = os.environ.get("XDG_DATA_DIRS", "").split(":")
    # Add standard NixOS profile paths if not in XDG_DATA_DIRS
    current_user = os.environ.get("USER") or getpass.getuser()
    extra_dirs = [
        os.path.expanduser("~/.nix-profile/share"),
        f"/etc/profiles/per-user/{current_user}/share",
        "/run/current-system/sw/share",
    ]
    for ed in extra_dirs:
        if ed not in data_dirs:
            data_dirs.append(ed)

    for d in data_dirs:
        apps_dir = os.path.join(d, "applications")
        if not os.path.isdir(apps_dir):
            continue
        try:
            for entry in os.listdir(apps_dir):
                if entry.endswith(".desktop"):
                    full_p = os.path.join(apps_dir, entry)
                    base_name = entry[:-8].lower()
                    try:
                        with open(full_p, "r", encoding="utf-8", errors="ignore") as fp:
                            content = fp.read()
                            is_terminal = "Terminal=true" in content
                            cache[base_name] = {"is_terminal": is_terminal, "path": full_p}
                    except OSError:
                        pass
        except OSError:
            pass

    _DESKTOP_CACHE = cache
    return _DESKTOP_CACHE


def resolve_fuzzy_target_path(raw_target):
    """Clean and resolve file paths even if the LLM hallucinated tildes or abbreviated intermediate folders."""
    if not raw_target:
        return ""
    target_clean = raw_target.strip().strip("'\"`")
    if target_clean.startswith(("http://", "https://")):
        return target_clean

    home = os.path.expanduser("~")
    # Fix broken concatenation like /home/egarcia~/ or /home/username/~/
    if target_clean.startswith(f"{home}~"):
        target_clean = home + target_clean[len(home) + 1:]
    elif target_clean.startswith(f"{home}/~"):
        target_clean = home + target_clean[len(home) + 2:]

    expanded = os.path.expanduser(target_clean)
    if os.path.exists(expanded):
        return expanded

    # If Gemma or another LLM abbreviated the path or simplified the filename (e.g. Mardom.mp3 instead of 'Mardom ft... .mp3')
    filename = os.path.basename(expanded).strip("_*` \t")
    name_stem, ext = os.path.splitext(filename)

    # Determine smartest search root: if path provided a valid folder hint (like ~/Downloads), search there first!
    parent_hint = os.path.dirname(expanded)
    search_root = parent_hint if (parent_hint and os.path.exists(parent_hint) and parent_hint != home) else home

    candidates = []
    # 1. First pass: exact filename match
    for root, dirs, files in os.walk(search_root):
        dirs[:] = [
            d for d in dirs
            if not d.startswith(".") and d not in (
                "node_modules", "target", "build", "dist", ".cache", ".git"
            )
        ]
        if filename in files:
            candidates.append(os.path.join(root, filename))
            if len(candidates) >= 5:
                break

    # If not found in parent hint, scan home for exact filename
    if not candidates and search_root != home:
        for root, dirs, files in os.walk(home):
            dirs[:] = [
                d for d in dirs
                if not d.startswith(".") and d not in (
                    "node_modules", "target", "build", "dist", ".cache", ".git"
                )
            ]
            if filename in files:
                candidates.append(os.path.join(root, filename))
                if len(candidates) >= 5:
                    break

    # 2. Second pass: Substring / stem matching (e.g. user/LLM says 'Mardom.mp3' for 'Mardom ft Miss Blanche... .mp3')
    if not candidates and name_stem and len(name_stem) >= 3:
        for scan_dir in ([search_root] if search_root == home else [search_root, home]):
            for root, dirs, files in os.walk(scan_dir):
                dirs[:] = [
                    d for d in dirs
                    if not d.startswith(".") and d not in (
                        "node_modules", "target", "build", "dist", ".cache", ".git"
                    )
                ]
                for f in files:
                    f_stem, f_ext = os.path.splitext(f)
                    if ext and f_ext.lower() != ext.lower():
                        continue
                    if name_stem.lower() in f_stem.lower():
                        candidates.append(os.path.join(root, f))
                        if len(candidates) >= 10:
                            break
                if candidates:
                    break
            if candidates:
                break

    if len(candidates) == 1:
        return candidates[0]
    elif len(candidates) > 1:
        # Score candidates based on folder/name tokens mentioned in the prompt path
        tokens = [t.strip("_*` \t").lower() for t in target_clean.replace("...", "/").split("/") if len(t) > 2]
        best_cand = candidates[0]
        max_score = -1
        for cand in candidates:
            cand_lower = cand.lower()
            score = sum(1 for tok in tokens if tok in cand_lower)
            if score > max_score:
                max_score = score
                best_cand = cand
        return best_cand

    return expanded


def read_file(path):
    try:
        resolved = resolve_fuzzy_target_path(path) or os.path.expanduser(path.strip())
        if not os.path.exists(resolved):
            return f"Error: File '{resolved}' does not exist."
        if not os.path.isfile(resolved):
            return f"Error: '{resolved}' is not a regular file."
        if resolved.lower().endswith(".pdf"):
            return inspect_document(resolved)
        with open(resolved, "r", encoding="utf-8", errors="replace") as f:
            content = f.read(50000)
        return f"--- File: {resolved} ---\n{content}"
    except Exception as e:
        return f"Error reading file '{path}': {e}"


def write_file(path, content):
    try:
        resolved = os.path.expanduser(path.strip())
        parent_dir = os.path.dirname(resolved)
        if parent_dir:
            os.makedirs(parent_dir, exist_ok=True)
        with open(resolved, "w", encoding="utf-8") as f:
            f.write(content)
        return f"Success: File '{resolved}' written successfully ({len(content)} characters)."
    except Exception as e:
        return f"Error writing file '{path}': {e}"


def replace_in_file(path, target, replacement):
    try:
        resolved = os.path.expanduser(path.strip())
        if not os.path.exists(resolved):
            return f"Error: File '{resolved}' does not exist."
        with open(resolved, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
        if target not in text:
            return f"Warning: Target text '{target}' was not found in '{resolved}'."
        count = text.count(target)
        new_text = text.replace(target, replacement)
        with open(resolved, "w", encoding="utf-8") as f:
            f.write(new_text)
        return f"Success: Replaced {count} occurrence(s) of '{target}' in '{resolved}'."
    except Exception as e:
        return f"Error replacing text in '{path}': {e}"


def open_application(app, target=""):
    """Universally launch any application with optional target (file, directory, URL).
    Prioritizes xdg-open for files when the specified app is not installed or when opening files/URLs.
    """
    try:
        app_clean = (app or "").strip().lower()
        target_str = (target or "").strip()

        # Resolve target argument (cleaning tildes, markdown ellipses, or truncated paths)
        target_arg = ""
        resolved_target = ""
        is_url = False
        if target_str:
            if target_str.startswith(("http://", "https://", "mailto:", "file://")):
                is_url = True
                resolved_target = target_str
            else:
                resolved_target = resolve_fuzzy_target_path(target_str)
                # If opening a file/directory (not a URL), verify it exists on disk
                browser_apps = {"firefox", "google-chrome", "google-chrome-stable", "chromium", "browser"}
                looks_like_domain = (
                    app_clean in browser_apps
                    and " " not in target_str
                    and "." in target_str
                    and not target_str.startswith(("~", "/", "."))
                )
                if looks_like_domain:
                    is_url = True
                    resolved_target = f"https://{target_str}"
                elif not os.path.exists(resolved_target):
                    return f"Error: Target path '{resolved_target}' does not exist."
            target_arg = shlex.quote(resolved_target)

        # Map common aliases to real binary names
        aliases = {
            "chrome": "google-chrome-stable",
            "google-chrome": "google-chrome-stable",
            "zed": "zeditor",
            "code": "code",
            "terminal": "kitty",
            "files": "nautilus",
            "browser": "firefox",
        }
        binary = aliases.get(app_clean, app_clean)

        # Generic requests or missing specific player (e.g. mpv not installed)
        generic_app_names = {
            "", "default", "xdg-open", "open", "media", "player", "media_player",
            "reproductor", "reproduce", "audio", "video", "music", "musica"
        }

        # Check if the requested binary is actually available on the system PATH or in desktop cache
        desktop_cache = get_desktop_cache()
        is_binary_available = bool(shutil.which(binary)) or (binary in desktop_cache)

        # 1. PRIMARY ROUTE: If opening a file/URL and either the requested app is generic,
        # or the requested binary does NOT exist on the system (e.g. mpv), route directly via xdg-open.
        # This respects NixOS xdg.mimeApps.defaultApplications (e.g. qmmp for audio, vlc for video, zed, papers).
        if target_str and (binary in generic_app_names or not is_binary_available):
            if shutil.which("xdg-open"):
                cmd = f"uwsm app -- xdg-open {target_arg}".strip()
                subprocess.Popen(
                    cmd,
                    shell=True,
                    start_new_session=True,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    stdin=subprocess.DEVNULL,
                )
                return f"Application launched in background (via xdg-open): {cmd}"

        # 2. If no target was given and the app is not installed, report clearly
        if not is_binary_available:
            return f"Error: Application '{app}' is not installed on this system."

        # Check if the app is a TUI app (via desktop entry Terminal=true or common list)
        known_tui = {"yazi", "btop", "htop", "lazygit", "lazyssh", "herdr", "nvtop", "ranger", "neovim", "nvim"}
        is_terminal_app = binary in known_tui
        if not is_terminal_app:
            for name, meta in desktop_cache.items():
                if binary == name or binary in name:
                    if meta.get("is_terminal"):
                        is_terminal_app = True
                    break

        # Build final execution command
        if is_terminal_app:
            cmd = f"uwsm app -- kitty {binary} {target_arg}".strip()
        else:
            cmd = f"uwsm app -- {binary} {target_arg}".strip()

        subprocess.Popen(
            cmd,
            shell=True,
            start_new_session=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
        )
        return f"Application launched in background: {cmd}"
    except Exception as e:
        return f"Error launching application '{app}': {e}"


def execute_command(command):
    try:
        cmd_str = command.strip().rstrip("&").strip()

        # Terminal UI (TUI) applications that require a terminal emulator (Kitty) to display
        tui_apps = [
            "yazi",
            "btop",
            "htop",
            "lazygit",
            "lazyssh",
            "herdr",
            "nvtop",
            "ranger",
            "neovim",
            "nvim",
        ]

        # Common GUI applications intended to run as detached desktop processes
        gui_launchers = [
            "google-chrome",
            "google-chrome-stable",
            "chromium",
            "firefox",
            "nautilus",
            "kitty",
            "vlc",
            "mpv",
            "xdg-open",
            "gtk-launch",
            "code",
            "zed",
            "zeditor",
            "spotify",
            "steam",
            "discord",
            "telegram-desktop",
        ]

        # 1. Check if it's a TUI app that needs to be launched inside Kitty
        # Also clean invalid flags invented by LLMs (e.g. yazi does not have '-d', it takes paths positionally)
        if "yazi -d " in cmd_str:
            cmd_str = cmd_str.replace("yazi -d ", "yazi ")

        is_tui = any(
            cmd_str == app or cmd_str.startswith(f"{app} ")
            for app in tui_apps
        )
        if is_tui:
            cmd_str = f"kitty {cmd_str}"

        # 2. Check if it is a desktop app (GUI or wrapped TUI) that should launch under uwsm app
        is_desktop_app = (
            cmd_str.startswith("uwsm app --")
            or is_tui
            or any(
                cmd_str == app
                or cmd_str.startswith(f"{app} ")
                or f" {app} " in cmd_str
                for app in gui_launchers
            )
        )

        if is_desktop_app:
            # Wrap with 'uwsm app --' if on Hyprland/Wayland and not already prefixed
            if not cmd_str.startswith("uwsm app --"):
                cmd_str = f"uwsm app -- {cmd_str}"

            # Launch detached in a new session and redirect std streams
            subprocess.Popen(
                cmd_str,
                shell=True,
                start_new_session=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
            )
            return f"Application launched in background: {cmd_str}"

        # 3. Regular non-GUI command execution
        res = subprocess.run(
            command, shell=True, capture_output=True, text=True, timeout=10
        )
        combined = (res.stdout + res.stderr).strip()
        if not combined:
            if res.returncode == 0:
                return "Command executed successfully with no errors (exit code 0)."
            else:
                return f"Command finished with exit code {res.returncode}."
        return combined[:3000]
    except subprocess.TimeoutExpired:
        return f"Error: Command timed out after 10 seconds. If launching a GUI app, please specify running it in the background."
    except Exception as e:
        return f"Error: {e}"


_SEARCH_EXCLUDED_DIRS = frozenset({
    ".git",
    ".hg",
    ".svn",
    "node_modules",
    ".cache",
    ".npm",
    ".cargo",
    ".rustup",
    ".venv",
    "venv",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".tox",
    "Trash",
    ".mozilla",
    "Steam",
})


def _normalize_text(text: str) -> str:
    """Lowercase and strip diacritics for accent-insensitive matching."""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _walk_scandir(root_path: str, ext: str = "", include_hidden: bool = False):
    """Iterative os.scandir walker that prunes heavy/hidden directories early."""
    stack = [root_path]
    ext_suffix = f".{ext}" if ext else ""
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    name = entry.name
                    if not include_hidden and name.startswith("."):
                        continue
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            if name not in _SEARCH_EXCLUDED_DIRS:
                                stack.append(entry.path)
                        elif entry.is_file(follow_symlinks=False):
                            if not ext_suffix or name.lower().endswith(ext_suffix):
                                yield entry.path
                    except OSError:
                        continue
        except OSError:
            continue


def _collect_files(root_path: str, ext: str = ""):
    """Collect candidate files using fd when available, falling back to os.scandir."""
    fd_bin = shutil.which("fd")
    if fd_bin:
        cmd = [fd_bin, "--type", "f", "--color", "never"]
        for excluded in sorted(_SEARCH_EXCLUDED_DIRS):
            cmd.extend(["-E", excluded])
        if ext:
            cmd.extend(["-e", ext])
        cmd.extend([".", root_path])
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
            if res.returncode in (0, 1):
                return [line for line in res.stdout.splitlines() if line]
        except (subprocess.SubprocessError, OSError):
            pass

    include_hidden = os.path.basename(root_path).startswith(".")
    return list(_walk_scandir(root_path, ext=ext, include_hidden=include_hidden))


def search_files(query: str = "", path: str = "~", extension: str = "", max_results: int = 25) -> str:
    """Fast filesystem search matching all query tokens in any order."""
    raw_path = (path or "~").strip()
    resolved = resolve_fuzzy_target_path(raw_path) or os.path.expanduser(raw_path)
    root_path = os.path.abspath(os.path.expanduser(resolved))

    if not os.path.isdir(root_path):
        return f"Error: Directory not found: {root_path}"

    ext = (extension or "").strip().lstrip(".").lower()
    raw_query = (query or "").strip()
    is_wildcard = raw_query in ("", "*", ".")
    tokens = [] if is_wildcard else [t for t in re.split(r"[\s/\\]+", _normalize_text(raw_query)) if t]
    if not tokens and not ext:
        # Allow wildcard listing when scoped to a specific subfolder (e.g. ~/Downloads)
        if is_wildcard and root_path != os.path.abspath(os.path.expanduser("~")):
            pass
        else:
            return "Error: Please provide a search query or file extension."

    try:
        limit = max(1, min(int(max_results or 25), 100))
    except (TypeError, ValueError):
        limit = 25

    candidates = _collect_files(root_path, ext=ext)
    scored = []
    joined_query = " ".join(tokens)

    for file_path in candidates:
        norm_path = _normalize_text(file_path)
        if tokens and not all(tok in norm_path for tok in tokens):
            continue
        basename = _normalize_text(os.path.basename(file_path))
        stem = os.path.splitext(basename)[0]
        exact_stem = 1 if (tokens and stem == joined_query) else 0
        name_hits = sum(1 for tok in tokens if tok in basename)
        scored.append((exact_stem, name_hits, -len(file_path), file_path))

    if not scored:
        desc = f"'{query}'" if query else f"*.{ext}"
        return f"No files found matching {desc} in {raw_path}."

    # Rank preliminary top slice, then stat only those few to tie-break by mtime.
    # For wildcard listings (no tokens), stat a wider window so recent files aren't missed.
    scored.sort(reverse=True)
    slice_cap = 500 if not tokens else max(limit * 3, 60)
    top_slice = scored[:slice_cap]

    def _mtime(p: str) -> float:
        try:
            return os.stat(p).st_mtime
        except OSError:
            return 0.0

    ranked = sorted(
        top_slice,
        key=lambda item: (item[0], item[1], _mtime(item[3]), item[2]),
        reverse=True,
    )[:limit]

    home = os.path.expanduser("~")
    formatted = []
    for _, _, _, fp in ranked:
        display = f"~{fp[len(home):]}" if fp.startswith(home + os.sep) else fp
        formatted.append(f"- {display}")

    total = len(scored)
    header = (
        f"Found {total} matching file(s) (showing top {len(formatted)}):"
        if total > len(formatted)
        else f"Found {total} matching file(s):"
    )
    return header + "\n" + "\n".join(formatted)


def _parse_page_range(pages: str, total_pages: int):
    """Parse a 1-indexed page range string (e.g. '1-5,7') into sorted 0-indexed page indices."""
    if not pages or not pages.strip():
        return list(range(total_pages))

    indices = set()
    for part in pages.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            bounds = part.split("-", 1)
            try:
                start = max(1, int(bounds[0].strip()))
                end = min(total_pages, int(bounds[1].strip()))
                for p in range(start, end + 1):
                    indices.add(p - 1)
            except ValueError:
                continue
        else:
            try:
                p = int(part)
                if 1 <= p <= total_pages:
                    indices.add(p - 1)
            except ValueError:
                continue
    return sorted(indices)


def extract_pdf_text_and_forms(file_path: str, pages: str = ""):
    """Extract readable text and interactive form fields from a PDF file using pypdf.

    Returns ``(content_text, error_message)``.
    """
    if not PYPDF_AVAILABLE:
        return "", "pypdf library is not installed in the environment."

    try:
        reader = pypdf.PdfReader(file_path)
        total_pages = len(reader.pages)
        target_indices = _parse_page_range(pages, total_pages)
        if pages and not target_indices:
            return "", f"Invalid or out-of-range page specification '{pages}' (PDF has {total_pages} pages)."

        sections = []
        page_chunks = []
        for idx in target_indices:
            text = (reader.pages[idx].extract_text() or "").strip()
            if text:
                page_chunks.append(f"--- Page {idx + 1}/{total_pages} ---\n{text}")

        if page_chunks:
            sections.append("\n\n".join(page_chunks))

        # Extract interactive form fields if present
        form_entries = []
        try:
            fields = reader.get_fields()
            if fields:
                for field_name, field_data in fields.items():
                    val = getattr(field_data, "value", None)
                    if val is not None:
                        val_str = str(val).strip()
                        if hasattr(val, "name") or (isinstance(val_str, str) and val_str.startswith("/")):
                            val_str = val_str.lstrip("/")
                        if val_str:
                            alt = getattr(field_data, "alternate_name", None)
                            label = f"{alt} ({field_name})" if alt and alt != field_name else field_name
                            form_entries.append(f"- {label}: {val_str}")
        except (AttributeError, KeyError, TypeError, ValueError) as fe:
            logger.debug(f"Failed extracting form fields from {file_path}: {fe}")

        if form_entries:
            sections.append("--- PDF Form Fields & Inputs ---\n" + "\n".join(form_entries))

        extracted_body = "\n\n".join(sections).strip()
        return extracted_body, None
    except Exception as e:
        logger.warning(f"Failed to read PDF {file_path}: {e}")
        return "", str(e)


def extract_text_file(file_path: str):
    """Extract text from a plain text or Markdown document with encoding fallbacks.

    Returns ``(content_text, error_message)``.
    """
    for enc in ("utf-8", "latin-1", "cp1252"):
        try:
            with open(file_path, "r", encoding=enc) as f:
                return f.read(), None
        except UnicodeDecodeError:
            continue
        except OSError as e:
            return "", str(e)
    return "", "Could not decode text file with supported encodings."


def inspect_document(path: str, pages: str = "", max_chars: int = 15000) -> str:
    """Inspect and extract text from a PDF, Markdown, or plain text document."""
    if not path or not path.strip():
        return "Error: Please provide a document path."

    resolved = resolve_fuzzy_target_path(path) or os.path.expanduser(path.strip())
    if not os.path.exists(resolved):
        return f"Error: File '{resolved}' does not exist."
    if not os.path.isfile(resolved):
        return f"Error: '{resolved}' is not a regular file."

    try:
        limit = max(1000, min(int(max_chars or 15000), 50000))
    except (TypeError, ValueError):
        limit = 15000

    ext = os.path.splitext(resolved)[1].lower()
    if ext == ".pdf":
        content, err = extract_pdf_text_and_forms(resolved, pages=pages)
        doc_label = "PDF"
    else:
        content, err = extract_text_file(resolved)
        doc_label = "Markdown" if ext in (".md", ".markdown") else "Text"

    if err:
        return f"Error inspecting {doc_label} document '{resolved}': {err}"
    if not content:
        return f"Document '{resolved}' ({doc_label}) contains no extractable text."

    total_len = len(content)
    if total_len > limit:
        content = (
            content[:limit]
            + f"\n\n[Truncated at {limit} of {total_len} chars. Pass 'pages' (for PDFs) or a higher 'max_chars' to read more.]"
        )

    return f"--- Document: {resolved} ({doc_label}) ---\n{content}"
