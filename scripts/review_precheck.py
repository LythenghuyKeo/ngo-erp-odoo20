"""Flag known Odoo anti-patterns in changed files. A fast aid for review, not a gate.

Usage: python3 scripts/review_precheck.py [base-ref]   (default: main)
Exit code 1 when any finding is printed.
"""

import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]

SUDO_RULE = re.compile(r"\.sudo\(\)")
PY_RULES = (
    (re.compile(r"\bcr\.commit\(\)|\bcr\.rollback\(\)"), "commit/rollback inside model code"),
    (re.compile(r"\bprint\("), "print() instead of _logger"),
    (SUDO_RULE, "sudo(): needs a narrow, commented justification"),
    (re.compile(r"cr\.execute\(\s*f[\"']"), "f-string SQL"),
    (re.compile(r"cr\.execute\([^,\n]*(%\s*\(|\.format\()"), "string-formatted SQL"),
    (re.compile(r"\b(safe_)?eval\("), "eval on possibly untrusted input"),
    (re.compile(r"except\s+Exception\s*:\s*(pass)?\s*$"), "broad except"),
    (re.compile(r"_\(\s*f[\"']"), "f-string inside _()"),
    (re.compile(r"context\.get\(\s*[\"'](?:skip|bypass|force|no_check)"), "context bypass key"),
)
XML_RULES = (
    (re.compile(r"<tree[\s>]"), "<tree> instead of <list>"),
    (re.compile(r"\battrs\s*="), "deprecated attrs="),
    (re.compile(r"\bt-raw\s*="), "t-raw on content"),
)


def changed_files(base: str) -> list[pathlib.Path]:
    def git(*args: str) -> list[str]:
        out = subprocess.run(
            ["git", *args], cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout
        return [line for line in out.splitlines() if line]

    names = set(git("diff", "--name-only", f"{base}...HEAD"))
    names |= set(git("diff", "--name-only"))
    names |= set(git("ls-files", "--others", "--exclude-standard"))
    return sorted(ROOT / n for n in names if (ROOT / n).is_file())


def _has_justification(lines: list[str], index: int) -> bool:
    """A sudo() is justified by a comment on its line or a sudo comment right above."""
    if re.search(r"\.sudo\(\).*#\s*\S", lines[index]):
        return True
    previous = lines[index - 1].strip() if index > 0 else ""
    return previous.startswith("#") and "sudo" in previous.lower()


def scan(path: pathlib.Path) -> list[str]:
    rel = path.relative_to(ROOT)
    findings = []
    if rel.parts[0] != "addons":
        return findings
    if path.suffix == ".py" and "tests" not in rel.parts:
        rules = PY_RULES
    elif path.suffix == ".xml":
        rules = XML_RULES
    else:
        return findings
    lines = path.read_text(encoding="utf-8").splitlines()
    for number, line in enumerate(lines, 1):
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        for pattern, message in rules:
            if pattern.search(line):
                if pattern is SUDO_RULE and _has_justification(lines, number - 1):
                    continue
                findings.append(f"{rel}:{number}: {message}")
    return findings


def check_new_models(files: list[pathlib.Path]) -> list[str]:
    """Each persistent `_name` needs an access row (AbstractModel is skipped)."""
    findings = []
    for path in files:
        rel = path.relative_to(ROOT)
        if rel.parts[0] != "addons" or path.suffix != ".py" or "models" not in rel.parts:
            continue
        text = path.read_text(encoding="utf-8")
        if "AbstractModel" in text:
            continue
        for match in re.finditer(r"^\s+_name\s*=\s*[\"']([\w.]+)[\"']", text, re.M):
            access = ROOT / "addons" / rel.parts[1] / "security" / "ir.access.csv"
            if not access.is_file() or f",{match.group(1)}," not in access.read_text(
                encoding="utf-8"
            ):
                findings.append(f"{rel}: model {match.group(1)} has no row in ir.access.csv")
    return findings


def main() -> int:
    base = sys.argv[1] if len(sys.argv) > 1 else "main"
    files = changed_files(base)
    findings = [f for path in files for f in scan(path)] + check_new_models(files)
    for finding in findings:
        print(finding)
    print(f"{len(files)} changed files scanned, {len(findings)} findings to triage.")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
