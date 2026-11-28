"""Architecture tests enforcing layering and Streamlit isolation rules."""

from __future__ import annotations

import ast
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROTECTED_PACKAGES = ("backend", "repositories", "database")


def _iter_python_files(*packages: str) -> list[Path]:
    files: list[Path] = []
    for pkg in packages:
        pkg_dir = PROJECT_ROOT / pkg
        if pkg_dir.exists():
            files.extend(sorted(pkg_dir.rglob("*.py")))
    return files


def _imported_roots(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                roots.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            roots.add(node.module.split(".")[0])
    return roots


def test_no_streamlit_imports_in_backend_layers() -> None:
    py_files = _iter_python_files(*PROTECTED_PACKAGES)
    assert py_files, "Expected backend/database Python modules to exist."

    offenders = [
        str(path.relative_to(PROJECT_ROOT))
        for path in py_files
        if "streamlit" in _imported_roots(path)
    ]
    assert not offenders, f"Streamlit imported in restricted layers: {offenders}"


def test_database_layer_does_not_import_higher_layers() -> None:
    db_files = _iter_python_files("database")
    assert db_files, "Expected database Python modules to exist."

    forbidden = {"backend", "repositories", "streamlit"}
    offenders = [
        str(path.relative_to(PROJECT_ROOT))
        for path in db_files
        if _imported_roots(path) & forbidden
    ]
    assert not offenders, f"database/ must not import higher layers: {offenders}"


def test_repositories_layer_does_not_import_higher_layers() -> None:
    repo_files = _iter_python_files("repositories")
    assert repo_files, "Expected repositories Python modules to exist."

    forbidden = {"backend", "streamlit"}
    offenders = [
        str(path.relative_to(PROJECT_ROOT))
        for path in repo_files
        if _imported_roots(path) & forbidden
    ]
    assert not offenders, f"repositories/ must not import higher layers: {offenders}"


def test_pandas_imported_only_in_report_service() -> None:
    py_files = _iter_python_files(*PROTECTED_PACKAGES)
    assert py_files

    pandas_importers = [
        path.relative_to(PROJECT_ROOT).as_posix()
        for path in py_files
        if "pandas" in _imported_roots(path)
    ]
    assert pandas_importers == ["backend/report_service.py"]
