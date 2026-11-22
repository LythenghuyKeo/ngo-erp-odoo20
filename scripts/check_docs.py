"""Check that development docs match the actual change on this branch.

Rules, applied to the changes between the merge base with --base and the working tree:
1. Every changed code file must be mentioned (as a backticked path) in a changed
   daily log (docs/daily/) or task record (docs/tasks/).
2. Every backticked repo path in a changed daily log or task record must exist,
   or be a file deleted on this branch.
3. Newly listed files in a changed daily log's generated block must actually be
   changed on this branch; entries inherited from the merge base remain valid.
4. A changed daily log or task record must not contain unfilled `TODO:` placeholders.
"""

import argparse
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
START = "<!-- devlog:generated:start -->"
END = "<!-- devlog:generated:end -->"
LOG_DIRS = ("docs/daily/", "docs/tasks/")
CODE_PREFIXES = ("addons/", "scripts/", "docker/", ".github/")
CODE_FILES = {
    "Dockerfile",
    "Makefile",
    "compose.yaml",
    "compose.override.yaml",
    "ruff.toml",
    ".env.example",
    ".dockerignore",
    ".gitignore",
}
ROOT_DOCS = {"README.md", "AGENTS.md", "CLAUDE.md"}
PATH_PATTERN = re.compile(r"`([A-Za-z0-9_.\-/]+)`")
REPO_ROOTS = ("addons/", "scripts/", "docker/", "docs/", ".github/")


def git(*args: str) -> str:
    result = subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True)
    return result.stdout


def changed_files(base: str) -> tuple[set[str], set[str]]:
    """Return (all changed paths, deleted paths) versus the merge base with `base`."""
    merge_base = git("merge-base", base, "HEAD").strip()
    changed: set[str] = set()
    deleted: set[str] = set()
    for line in git("diff", "--name-status", merge_base).splitlines():
        status, *paths = line.split("\t")
        changed.add(paths[-1])
        if status.startswith("D"):
            deleted.add(paths[-1])
    changed.update(git("ls-files", "--others", "--exclude-standard").splitlines())
    return changed, deleted


def is_code(path: str) -> bool:
    return path.startswith(CODE_PREFIXES) or path in CODE_FILES


def is_repo_path(path: str) -> bool:
    return path.startswith(REPO_ROOTS) or path in CODE_FILES or path in ROOT_DOCS


def generated_paths(text: str) -> set[str]:
    if START not in text:
        return set()
    block = text.split(START, 1)[1].split(END, 1)[0]
    section = block.split("### Changed files", 1)[-1]
    return {p for p in PATH_PATTERN.findall(section) if is_repo_path(p)}


def inherited_generated_paths(base: str, doc: str) -> set[str]:
    """Keep same-day history already documented in the PR's merge base."""
    try:
        return generated_paths(git("show", f"{base}:{doc}"))
    except subprocess.CalledProcessError:
        # New logs have no inherited entries; all their paths must be in this diff.
        return set()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", default="origin/main", help="Ref to compare against")
    args = parser.parse_args()

    changed, deleted = changed_files(args.base)
    merge_base = git("merge-base", args.base, "HEAD").strip()
    docs = sorted(
        p for p in changed if p.startswith(LOG_DIRS) and p.endswith(".md") and p not in deleted
    )
    code = sorted(p for p in changed if is_code(p) and "__pycache__" not in p)
    errors: list[str] = []

    mentioned: set[str] = set()
    for doc in docs:
        text = (ROOT / doc).read_text(encoding="utf-8")
        if "TODO:" in text:
            errors.append(f"{doc}: narrative still contains TODO: placeholders")
        for path in PATH_PATTERN.findall(text):
            if not is_repo_path(path):
                continue
            mentioned.add(path)
            if not (ROOT / path).exists() and path not in deleted:
                errors.append(f"{doc}: references `{path}`, which does not exist")
        for path in generated_paths(text) - changed - inherited_generated_paths(merge_base, doc):
            errors.append(f"{doc}: generated block lists `{path}`, which is not changed here")

    for path in code:
        if path not in mentioned:
            errors.append(f"`{path}` changed but no daily log or task record mentions it")

    if errors:
        print("Documentation drift detected:", file=sys.stderr)
        for error in errors:
            print(f"  - {error}", file=sys.stderr)
        print("Fix: run `make devlog`, then update the narrative to match.", file=sys.stderr)
        return 1
    print(f"Docs match the change: {len(code)} code file(s), {len(docs)} doc(s) checked.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except subprocess.CalledProcessError as exc:
        print(f"check_docs failed: {exc.stderr.strip() or exc}", file=sys.stderr)
        sys.exit(1)
