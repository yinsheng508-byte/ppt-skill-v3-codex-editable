"""Stage 1 user-facing document layout.

New projects confirm two documents:

- ``内容规划.md``: generated from ``content.json`` (page text, image note,
  retained source images, source coverage, manual follow-ups).
- ``风格规范.md``: controller-authored; layout consistency rules and image
  style in one place.

Projects that already carry the legacy four documents (``页面规划.md``,
``每页干净逐字稿.md``, ``PPT一致性.md``, ``图片风格.md``) keep reading them.
The layout is decided only by which style document exists, never by guessing
from generated placeholders.
"""
from __future__ import annotations

from pathlib import Path

STAGE1_DIR = "阶段1_规划确认"
CONTENT_PLAN_RELPATH = f"{STAGE1_DIR}/内容规划.md"
STYLE_SPEC_RELPATH = f"{STAGE1_DIR}/风格规范.md"

LEGACY_PAGE_PLAN_RELPATH = f"{STAGE1_DIR}/页面规划.md"
LEGACY_TRANSCRIPT_RELPATH = f"{STAGE1_DIR}/每页干净逐字稿.md"
LEGACY_CONSISTENCY_RELPATH = f"{STAGE1_DIR}/PPT一致性.md"
LEGACY_STYLE_RELPATH = f"{STAGE1_DIR}/图片风格.md"
LEGACY_OLD_STYLE_RELPATH = f"{STAGE1_DIR}/风格与提示词方案.md"

_LEGACY_STYLE_MARKERS = (LEGACY_STYLE_RELPATH, LEGACY_OLD_STYLE_RELPATH, LEGACY_CONSISTENCY_RELPATH)
_PLACEHOLDER = "待主控大模型"


def uses_merged_layout(run_dir: str | Path) -> bool:
    """True for the two-document layout (default for new projects)."""
    root = Path(run_dir)
    if (root / STYLE_SPEC_RELPATH).exists():
        return True
    return not any((root / rel).exists() for rel in _LEGACY_STYLE_MARKERS)


def content_plan_path(run_dir: str | Path) -> Path:
    return Path(run_dir) / CONTENT_PLAN_RELPATH


def style_spec_path(run_dir: str | Path) -> Path:
    return Path(run_dir) / STYLE_SPEC_RELPATH


def style_spec_template_path() -> Path:
    return Path(__file__).resolve().parents[3] / "assets/templates/阶段1风格规范模板.md"


def stage1_user_documents(run_dir: str | Path) -> list[str]:
    """Relative paths of the Stage 1 documents the user confirms."""
    if uses_merged_layout(run_dir):
        return [CONTENT_PLAN_RELPATH, STYLE_SPEC_RELPATH]
    return [LEGACY_PAGE_PLAN_RELPATH, LEGACY_TRANSCRIPT_RELPATH, LEGACY_CONSISTENCY_RELPATH, LEGACY_STYLE_RELPATH]


def stage1_reading_document(run_dir: str | Path) -> Path:
    """The per-page text document a reader (Canva, Stage 3/4) should use."""
    root = Path(run_dir)
    merged = root / CONTENT_PLAN_RELPATH
    legacy = root / LEGACY_TRANSCRIPT_RELPATH
    if merged.is_file() and _PLACEHOLDER not in merged.read_text(encoding="utf-8"):
        return merged
    if legacy.is_file():
        return legacy
    return merged


def stage1_confirmation_label(run_dir: str | Path) -> str:
    return "阶段1两份规划材料" if uses_merged_layout(run_dir) else "阶段1四份规划材料"


def remove_placeholder_legacy_docs(run_dir: str | Path) -> list[str]:
    """Drop untouched legacy placeholders when a project starts in the merged layout."""
    root = Path(run_dir)
    removed: list[str] = []
    for rel in (LEGACY_PAGE_PLAN_RELPATH, LEGACY_TRANSCRIPT_RELPATH):
        path = root / rel
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        if _PLACEHOLDER in text and len(text) < 400:
            path.unlink()
            removed.append(rel)
    return removed
