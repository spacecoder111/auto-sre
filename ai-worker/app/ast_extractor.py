"""Surgical AST context extractor with 1-hop repo call graph resolution.

Given a raw stack trace and a repository root path:
1. Parses stack frames belonging to the repository.
2. For Python files, uses `ast` to extract:
   - Module-level imports and global constants.
   - Complete enclosing class header/body (if method crash) and crashing function.
   - Direct helper functions called inside the crashing function (1-hop resolution within the repo).
3. For non-Python files (or syntax-error files), falls back to clean line-window extraction.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Optional

from app.schemas import ExtractedContext, FileContextSlice, HelperDefinition, StackFrame

_PYTHON_FRAME_RE = re.compile(r'File "([^"]+)", line (\d+), in ([^\s]+)')
_GENERIC_FRAME_RE = re.compile(r"at\s+[\w.$<>]+\s*\(([^():]+):(\d+)(?::\d+)?\)")
_EXTERNAL_MARKERS = (
    "/site-packages/",
    "/dist-packages/",
    "/usr/lib/python",
    "/usr/local/lib/python",
    "<frozen",
)


def _is_external_path(raw_path: str) -> bool:
    normalized = raw_path.replace("\\", "/").lower()
    return any(marker in normalized for marker in _EXTERNAL_MARKERS)


def resolve_repo_file(raw_path: str, repo_root: Path) -> Optional[Path]:
    """Map an absolute container path or relative stack-trace path to a file inside repo_root."""
    if _is_external_path(raw_path):
        return None
    repo_root = repo_root.resolve()
    norm = raw_path.replace("\\", "/")

    # Direct match if already valid under repo_root
    raw_candidate = Path(norm)
    if raw_candidate.is_file():
        try:
            raw_candidate.resolve().relative_to(repo_root)
            return raw_candidate.resolve()
        except ValueError:
            pass

    # Match suffixes (e.g. /app/app/orders.py -> <repo_root>/app/orders.py)
    parts = [p for p in norm.split("/") if p and p != "."]
    for i in range(len(parts)):
        suffix = Path(*parts[i:])
        candidate = (repo_root / suffix).resolve()
        try:
            candidate.relative_to(repo_root)
        except ValueError:
            continue
        if candidate.is_file():
            return candidate
    return None


def parse_stack_trace_frames(raw_stack_trace: str, repo_root: Path) -> list[StackFrame]:
    """Parse stack trace frames, deepest repo frames first."""
    frames: list[StackFrame] = []
    for line in raw_stack_trace.splitlines():
        match = _PYTHON_FRAME_RE.search(line)
        if match:
            file_path, line_str, func_name = match.group(1), match.group(2), match.group(3)
            resolved = resolve_repo_file(file_path, repo_root)
            rel = str(resolved.relative_to(repo_root.resolve())).replace("\\", "/") if resolved else None
            frames.append(
                StackFrame(
                    file_path=file_path,
                    repo_relative_path=rel,
                    line_number=int(line_str),
                    function_name=func_name,
                )
            )
            continue

        generic = _GENERIC_FRAME_RE.search(line)
        if generic:
            file_path, line_str = generic.group(1), generic.group(2)
            resolved = resolve_repo_file(file_path, repo_root)
            rel = str(resolved.relative_to(repo_root.resolve())).replace("\\", "/") if resolved else None
            frames.append(
                StackFrame(
                    file_path=file_path,
                    repo_relative_path=rel,
                    line_number=int(line_str),
                    function_name="<unknown>",
                )
            )

    repo_frames = [f for f in frames if f.repo_relative_path is not None]
    repo_frames.reverse()  # Deepest (crash site) first
    return repo_frames


def _slice_lines(lines: list[str], start_line: int, end_line: int) -> str:
    lo = max(1, start_line)
    hi = min(len(lines), end_line)
    return "\n".join(f"{idx}: {lines[idx - 1]}" for idx in range(lo, hi + 1))


def _is_constant_assign(node: ast.stmt) -> bool:
    if isinstance(node, ast.Assign):
        return any(isinstance(t, ast.Name) for t in node.targets)
    if isinstance(node, ast.AnnAssign):
        return isinstance(node.target, ast.Name)
    return False


def _extract_imports_and_constants(tree: ast.Module, lines: list[str]) -> str:
    snippets: list[str] = []
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)) or _is_constant_assign(node):
            start = node.lineno
            end = getattr(node, "end_lineno", start) or start
            snippets.append(_slice_lines(lines, start, end))
    return "\n".join(snippets)


def _find_enclosing_nodes(
    tree: ast.Module, target_line: int
) -> tuple[Optional[ast.ClassDef], Optional[ast.FunctionDef | ast.AsyncFunctionDef]]:
    enclosing_class: Optional[ast.ClassDef] = None
    enclosing_func: Optional[ast.FunctionDef | ast.AsyncFunctionDef] = None

    def visit(node: ast.AST, current_class: Optional[ast.ClassDef]) -> None:
        nonlocal enclosing_class, enclosing_func
        if isinstance(node, ast.ClassDef):
            end = getattr(node, "end_lineno", node.lineno) or node.lineno
            if node.lineno <= target_line <= end:
                enclosing_class = node
                for child in node.body:
                    visit(child, node)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            end = getattr(node, "end_lineno", node.lineno) or node.lineno
            if node.lineno <= target_line <= end:
                enclosing_func = node
                enclosing_class = current_class
                for child in node.body:
                    visit(child, current_class)

    for top in tree.body:
        visit(top, None)
    return enclosing_class, enclosing_func


def _collect_called_names(func_node: ast.AST) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(func_node):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                names.add(node.func.id)
            elif isinstance(node.func, ast.Attribute):
                names.add(node.func.attr)
    return names


def _build_local_import_map(tree: ast.Module, file_path: Path, repo_root: Path) -> dict[str, Path]:
    """Map imported symbol names to local Python files inside the repository."""
    import_map: dict[str, Path] = {}
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module:
            module_rel = Path(*node.module.split("."))
            candidates = [
                (file_path.parent / module_rel).with_suffix(".py") if node.level > 0 else repo_root / module_rel.with_suffix(".py"),
                (file_path.parent / module_rel / "__init__.py") if node.level > 0 else repo_root / module_rel / "__init__.py",
            ]
            if node.level > 1:
                base = file_path.parent
                for _ in range(node.level - 1):
                    base = base.parent
                candidates.insert(0, (base / module_rel).with_suffix(".py"))
            resolved_mod: Optional[Path] = None
            for cand in candidates:
                try:
                    c_res = cand.resolve()
                    c_res.relative_to(repo_root.resolve())
                except ValueError:
                    continue
                if c_res.is_file():
                    resolved_mod = c_res
                    break
            if resolved_mod:
                for alias in node.names:
                    if alias.name != "*":
                        local_name = alias.asname or alias.name
                        import_map[local_name] = resolved_mod
    return import_map


def _find_function_in_tree(
    tree: ast.Module, name: str
) -> Optional[ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef]:
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == name:
            return node
    return None


def _resolve_one_hop_helpers(
    tree: ast.Module,
    lines: list[str],
    enclosing_func: ast.FunctionDef | ast.AsyncFunctionDef,
    enclosing_class: Optional[ast.ClassDef],
    file_path: Path,
    repo_root: Path,
    max_helpers: int = 8,
) -> list[HelperDefinition]:
    called_names = _collect_called_names(enclosing_func)
    called_names.discard(enclosing_func.name)
    import_map = _build_local_import_map(tree, file_path, repo_root)

    helpers: list[HelperDefinition] = []
    seen: set[tuple[str, str]] = set()
    rel_self = str(file_path.resolve().relative_to(repo_root.resolve())).replace("\\", "/")

    # 1. Check same-class helper methods
    if enclosing_class is not None:
        for member in enclosing_class.body:
            if (
                isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef))
                and member.name in called_names
                and member.name != enclosing_func.name
            ):
                key = (rel_self, member.name)
                if key not in seen:
                    end = getattr(member, "end_lineno", member.lineno) or member.lineno
                    helpers.append(
                        HelperDefinition(
                            name=f"{enclosing_class.name}.{member.name}",
                            file_path=rel_self,
                            start_line=member.lineno,
                            end_line=end,
                            source=_slice_lines(lines, member.lineno, end),
                        )
                    )
                    seen.add(key)

    # 2. Check same-module helper functions
    for name in sorted(called_names):
        if len(helpers) >= max_helpers:
            break
        node = _find_function_in_tree(tree, name)
        if node is not None:
            key = (rel_self, name)
            if key not in seen:
                end = getattr(node, "end_lineno", node.lineno) or node.lineno
                helpers.append(
                    HelperDefinition(
                        name=name,
                        file_path=rel_self,
                        start_line=node.lineno,
                        end_line=end,
                        source=_slice_lines(lines, node.lineno, end),
                    )
                )
                seen.add(key)
            continue

        # 3. Check 1-hop imported helpers inside repo
        imported_file = import_map.get(name)
        if imported_file is not None:
            try:
                other_src = imported_file.read_text(encoding="utf-8", errors="replace")
                other_tree = ast.parse(other_src, filename=str(imported_file))
                other_node = _find_function_in_tree(other_tree, name)
                if other_node is not None:
                    other_rel = str(imported_file.resolve().relative_to(repo_root.resolve())).replace("\\", "/")
                    key = (other_rel, name)
                    if key not in seen:
                        other_lines = other_src.splitlines()
                        end = getattr(other_node, "end_lineno", other_node.lineno) or other_node.lineno
                        helpers.append(
                            HelperDefinition(
                                name=name,
                                file_path=other_rel,
                                start_line=other_node.lineno,
                                end_line=end,
                                source=_slice_lines(other_lines, other_node.lineno, end),
                            )
                        )
                        seen.add(key)
            except (OSError, SyntaxError):
                continue

    return helpers[:max_helpers]


def _extract_python_slice(file_path: Path, rel_path: str, crash_line: int, repo_root: Path) -> FileContextSlice:
    source = file_path.read_text(encoding="utf-8", errors="replace")
    lines = source.splitlines()
    try:
        tree = ast.parse(source, filename=rel_path)
    except SyntaxError:
        return _extract_window_slice(rel_path, lines, crash_line, language="python", window=25)

    imports_and_constants = _extract_imports_and_constants(tree, lines)
    enclosing_class, enclosing_func = _find_enclosing_nodes(tree, crash_line)

    class_source: Optional[str] = None
    helpers: list[HelperDefinition] = []

    if enclosing_func is not None:
        func_end = getattr(enclosing_func, "end_lineno", enclosing_func.lineno) or enclosing_func.lineno
        func_source = _slice_lines(lines, enclosing_func.lineno, func_end)
        helpers = _resolve_one_hop_helpers(tree, lines, enclosing_func, enclosing_class, file_path, repo_root)
    else:
        func_source = _slice_lines(lines, crash_line - 20, crash_line + 20)

    if enclosing_class is not None:
        cls_end = getattr(enclosing_class, "end_lineno", enclosing_class.lineno) or enclosing_class.lineno
        class_source = _slice_lines(lines, enclosing_class.lineno, cls_end)

    return FileContextSlice(
        file_path=rel_path,
        crash_line=crash_line,
        language="python",
        imports_and_constants=imports_and_constants,
        enclosing_class=class_source,
        enclosing_function=func_source,
        helper_definitions=helpers,
    )


def _extract_window_slice(
    rel_path: str, lines: list[str], crash_line: int, language: str = "text", window: int = 25
) -> FileContextSlice:
    return FileContextSlice(
        file_path=rel_path,
        crash_line=crash_line,
        language=language,
        imports_and_constants="",
        enclosing_class=None,
        enclosing_function=_slice_lines(lines, crash_line - window, crash_line + window),
        helper_definitions=[],
    )


def _extract_test_conventions(repo_root: Path, max_chars: int = 2500) -> str:
    tests_dir = repo_root / "tests"
    if not tests_dir.is_dir():
        return ""
    for test_file in sorted(tests_dir.glob("test_*.py")):
        try:
            content = test_file.read_text(encoding="utf-8", errors="replace")
            return f"# {test_file.relative_to(repo_root).as_posix()}\n" + content[:max_chars]
        except OSError:
            continue
    return ""


def extract_context(
    raw_stack_trace: str,
    repo_root: str | Path,
    max_files: int = 3,
    baseline_pytest_output: str = "",
) -> ExtractedContext:
    """Extract surgical AST context slices for the top failing repository files."""
    root = Path(repo_root).resolve()
    frames = parse_stack_trace_frames(raw_stack_trace, root)
    slices: list[FileContextSlice] = []
    seen_files: set[tuple[str, int]] = set()

    for frame in frames:
        if not frame.repo_relative_path:
            continue
        key = (frame.repo_relative_path, frame.line_number)
        if key in seen_files:
            continue
        seen_files.add(key)

        full_path = root / frame.repo_relative_path
        if not full_path.is_file():
            continue

        if full_path.suffix == ".py":
            slices.append(_extract_python_slice(full_path, frame.repo_relative_path, frame.line_number, root))
        else:
            lines = full_path.read_text(encoding="utf-8", errors="replace").splitlines()
            lang = full_path.suffix.lstrip(".") or "text"
            slices.append(_extract_window_slice(frame.repo_relative_path, lines, frame.line_number, language=lang))

        if len(slices) >= max_files:
            break

    return ExtractedContext(
        frames=frames,
        slices=slices,
        baseline_pytest_output=baseline_pytest_output,
        test_conventions=_extract_test_conventions(root),
    )
