"""Small dependency-free checks; Odoo runtime integration is tested separately."""

import ast
import csv
import pathlib
import re
import sys
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parents[1]
ADDONS = ROOT / "addons"
TEST_FILE = re.compile(r"^test_[a-z0-9]+(_[a-z0-9]+)*\.py$")


def check_tests(addon: pathlib.Path) -> None:
    """Odoo only runs test modules that tests/__init__.py imports."""
    tests_dir = addon / "tests"
    if not tests_dir.is_dir():
        return
    init_source = (tests_dir / "__init__.py").read_text(encoding="utf-8")
    imported = {
        alias.name
        for node in ast.walk(ast.parse(init_source))
        if isinstance(node, ast.ImportFrom)
        for alias in node.names
    }
    for path in sorted(tests_dir.glob("*.py")):
        if path.name == "__init__.py" or path.name.startswith("common"):
            continue
        if not TEST_FILE.match(path.name):
            raise RuntimeError(f"Test file must be named test_<feature>.py: {path}")
        if path.stem not in imported:
            raise RuntimeError(f"{path.name} is not imported in {tests_dir / '__init__.py'}")


def main() -> None:
    addon_dirs = sorted(d for d in ADDONS.iterdir() if d.is_dir())
    if not addon_dirs:
        raise RuntimeError("Expected at least one addon")
    for addon in addon_dirs:
        manifest_path = addon / "__manifest__.py"
        manifest = ast.literal_eval(manifest_path.read_text(encoding="utf-8"))
        assert manifest["installable"] and manifest["depends"], addon
        for relative_path in manifest.get("data", []):
            file_path = addon / relative_path
            if not file_path.is_file():
                raise FileNotFoundError(file_path)
            if file_path.suffix == ".xml":
                ET.parse(file_path)
            if file_path.suffix == ".csv":
                with file_path.open(newline="", encoding="utf-8") as source:
                    rows = list(csv.DictReader(source))
                    if not rows:
                        raise RuntimeError(f"Empty security CSV: {file_path}")
        check_tests(addon)
        print(f"OK: {addon.name} manifest, declared assets, test modules")
    print("Static checks passed (does not replace Odoo installation/tests).")


if __name__ == "__main__":
    try:
        main()
    except (Exception, AssertionError) as exc:
        print(f"Validation failed: {exc}", file=sys.stderr)
        sys.exit(1)
