#!/usr/bin/env python3
"""Static anti-mock and secret hygiene gate for Ellanga CI.

Fails if production source files contain:
- `Math.random` (JS/TS) or `random.*` calls (Python) in runtime code paths
- Committed Google API keys (`AIza...`) or private key blocks
- Tracked `.env` files (excluding `.env.example`)
"""

from __future__ import annotations

import ast
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY_PROD_DIRS = [
    ROOT / "packages",
    ROOT / "apps" / "api" / "ellanga_api",
]
WEB_PROD_DIR = ROOT / "apps" / "web" / "src"

SECRET_PATTERNS = [
    (re.compile(r"AIza[0-9A-Za-z_\-]{30,}"), "Google API key literal detected"),
    (re.compile(r"-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----"), "Private key block detected"),
]


def check_tracked_env_files() -> list[str]:
    errors: list[str] = []
    res = subprocess.run(
        ["git", "ls-files"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        return errors
    for rel in res.stdout.splitlines():
        name = Path(rel).name
        if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
            errors.append(f"SECRET HYGIENE: tracked env file '{rel}'")
    return errors


def check_python_file(path: Path) -> list[str]:
    errors: list[str] = []
    text = path.read_text(encoding="utf-8", errors="ignore")
    for rx, msg in SECRET_PATTERNS:
        if rx.search(text):
            errors.append(f"{path.relative_to(ROOT)}: {msg}")
    try:
        tree = ast.parse(text, filename=str(path))
    except SyntaxError as exc:
        errors.append(f"{path.relative_to(ROOT)}: SyntaxError: {exc}")
        return errors

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "random":
                    errors.append(
                        f"{path.relative_to(ROOT)}:{node.lineno}: "
                        "disallowed `import random` in production code (zero-fake gate)"
                    )
        elif isinstance(node, ast.ImportFrom) and node.module == "random":
            errors.append(
                f"{path.relative_to(ROOT)}:{node.lineno}: "
                "disallowed `from random import ...` in production code (zero-fake gate)"
            )
    return errors


def check_web_file(path: Path) -> list[str]:
    errors: list[str] = []
    text = path.read_text(encoding="utf-8", errors="ignore")
    for rx, msg in SECRET_PATTERNS:
        if rx.search(text):
            errors.append(f"{path.relative_to(ROOT)}: {msg}")
    if "Math.random(" in text:
        errors.append(f"{path.relative_to(ROOT)}: disallowed `Math.random(` in production UI code")
    return errors


def main() -> int:
    errors = check_tracked_env_files()
    for base in PY_PROD_DIRS:
        if not base.exists():
            continue
        for py_file in base.rglob("*.py"):
            if "tests" in py_file.parts:
                continue
            errors.extend(check_python_file(py_file))

    if WEB_PROD_DIR.exists():
        for ext in ("*.ts", "*.tsx", "*.js", "*.jsx"):
            for web_file in WEB_PROD_DIR.rglob(ext):
                if ".test." in web_file.name or ".spec." in web_file.name:
                    continue
                errors.extend(check_web_file(web_file))

    if errors:
        print("ANTI-MOCK / SECRET GATE FAILED:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    print("verify_no_mocks.py: OK (0 secrets, 0 tracked .env, 0 random/mock stubs)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
