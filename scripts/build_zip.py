"""Create a clean, distributable CareerPilot-AI.zip archive excluding secrets and caches."""

from pathlib import Path
import zipfile

ROOT_DIR = Path(__file__).resolve().parent.parent
OUTPUT_ZIP = ROOT_DIR / "CareerPilot-AI.zip"

EXCLUDE_DIRS = {
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".git",
    "logs",
    "credentials",
    "uploads",
    "dist",
    "build",
    "node_modules",
    ".next",
    "out",
}
EXCLUDE_FILES = {".env", ".env.local", "careerpilot.db", "CareerPilot-AI.zip"}
EXCLUDE_EXTS = {".pyc", ".pyo", ".db", ".sqlite", ".zip"}


def build_zip(output_path: Path = OUTPUT_ZIP) -> Path:
    if output_path.exists():
        output_path.unlink()

    added = 0
    with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for item in sorted(ROOT_DIR.rglob("*")):
            if not item.is_file():
                continue
            rel = item.relative_to(ROOT_DIR)
            if any(part in EXCLUDE_DIRS for part in rel.parts):
                continue
            if item.name in EXCLUDE_FILES or item.suffix.lower() in EXCLUDE_EXTS:
                continue
            zf.write(item, arcname=str(Path("careerpilot-ai") / rel))
            added += 1

    print(f"Created {output_path} with {added} files.")
    return output_path


if __name__ == "__main__":
    build_zip()
