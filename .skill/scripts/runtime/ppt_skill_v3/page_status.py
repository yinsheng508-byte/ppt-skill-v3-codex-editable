"""Stage 2 page status cards: one card per page, one summary table.

Each card answers "where is this page": 待生成 → 已生成 → 核对未过 → 核对通过 →
用户已确认, plus which model and reference images were used, how many times it
was generated and what is still wrong.  The controller's after-generation
check is deliberately small: tick the page's text list and keep-image list,
record only what is missing or wrong (an empty list means it passed).

Derived facts (results, attempts, confirmations) are recomputed on every
refresh; only the controller's check notes and regeneration reasons persist.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from .json_io import read_json, write_json
from .time_utils import now_iso
from .validation import ValidationError

STATUS_PATH = "_state/阶段2/page_status.json"
SUMMARY_PATH = "_state/阶段2/页面状态总表.md"
ATTEMPTS_DIR = "_state/阶段2/尝试记录"
PENDING, GENERATED, CHECK_FAILED, CHECK_PASSED, USER_CONFIRMED = "待生成", "已生成", "核对未过", "核对通过", "用户已确认"


def status_path(run_dir: str | Path) -> Path:
    return Path(run_dir) / STATUS_PATH


def attempt_round_dir(run_dir: str | Path, round_number: int | None = None) -> Path:
    """Fixed home for retry files: _state/阶段2/尝试记录/第N轮/ (no ad-hoc names)."""
    base = Path(run_dir) / ATTEMPTS_DIR
    if round_number is None:
        existing = [int(p.name[1:-1]) for p in base.glob("第*轮") if p.name[1:-1].isdigit()] if base.exists() else []
        round_number = max(existing, default=0) + 1
    path = base / f"第{round_number}轮"
    path.mkdir(parents=True, exist_ok=True)
    return path


def page_check_list(run_dir: str | Path, slide_index: int) -> dict[str, Any]:
    """What to tick for one page: numbered text segments and must-keep images."""
    from .source_inventory import image_record

    root = Path(run_dir)
    slide = _content_slide(root, slide_index)
    result = _current_result(root, slide_index)
    retained = []
    for record in slide.get("retained_images", []):
        if isinstance(record, dict) and record.get("image_id"):
            image = image_record(root, record["image_id"]) or {}
            retained.append({"image_id": record["image_id"], "keep": record.get("keep", ""), "reference_path": image.get("path")})
    return {
        "slide_index": slide_index,
        "title": slide.get("title", ""),
        "image_path": result.get("image_path") if result else None,
        "texts": [f"第{i}段「{text}」" for i, text in enumerate(slide.get("final_visible_text", []), start=1)],
        "retained_images": retained,
        "how_to_check": "对着图逐条打勾；只把缺了的、错了的写进 record-page-check 的 --issue，没有问题就不写",
    }


def record_page_check(run_dir: str | Path, slide_index: int, issues: list[str]) -> dict[str, Any]:
    """Record the controller's check of the page's current image."""
    root = Path(run_dir)
    result = _current_result(root, slide_index)
    if not result:
        raise ValidationError(f"第{slide_index}页还没有生成结果，不能核对")
    image = root / result["image_path"]
    if not image.is_file():
        raise ValidationError(f"第{slide_index}页图片缺失：{result['image_path']}")
    clean = [str(issue).strip() for issue in issues if str(issue).strip()]
    data = _load(root)
    card = data["pages"].setdefault(str(slide_index), {})
    card["check"] = {"image_sha256": _sha(image), "issues": clean, "checked_at": now_iso()}
    if clean:
        regenerations = card.setdefault("regenerations", [])
        regenerations.append({"after_attempt": _attempt_count(root, slide_index), "reason": "；".join(clean), "recorded_at": now_iso()})
    write_json(status_path(root), data)
    return refresh_page_status(root)["pages"][str(slide_index)]


def refresh_page_status(run_dir: str | Path) -> dict[str, Any]:
    from .state import read_state

    root = Path(run_dir)
    content = _read(root / "_state/阶段1/content.json")
    state = read_state(root)
    confirmed = state.get("confirmed", {})
    trial = set(_read(root / "_state/阶段2/trial_first5/selection.json").get("selected_slide_indices", []))
    data = _load(root)
    for slide in content.get("slides", []):
        index = slide.get("slide_index")
        if not isinstance(index, int):
            continue
        card = data["pages"].setdefault(str(index), {})
        card["slide_index"] = index
        card["title"] = slide.get("title", "")
        result = _current_result(root, index)
        if not result or not (root / result.get("image_path", "__missing__")).is_file():
            card.update(status=PENDING, image_path=None, model=None, reference_images=[])
            card["attempts"] = _attempt_count(root, index)
            continue
        image_sha = _sha(root / result["image_path"])
        packet = _read(root / result.get("packet_path", "__missing__"))
        card["image_path"] = result["image_path"]
        card["model"] = _model(result, packet)
        card["reference_images"] = [
            ref.get("image_id") or ref.get("kind") for ref in packet.get("reference_images", []) if isinstance(ref, dict)
        ]
        card["attempts"] = _attempt_count(root, index)
        check = card.get("check") if isinstance(card.get("check"), dict) else None
        role = (slide.get("page_role") or slide.get("page_type") or "")
        user_ok = (
            confirmed.get("stage2_image_deck")
            or (confirmed.get("stage2_trial_first5") and index in trial)
            or (confirmed.get("stage2_cover_style") and role == "cover" and result.get("promoted_from_cover_option"))
        )
        if user_ok:
            card["status"] = USER_CONFIRMED
        elif check and check.get("image_sha256") == image_sha:
            card["status"] = CHECK_FAILED if check.get("issues") else CHECK_PASSED
        else:
            card["status"] = GENERATED
    data["updated_at"] = now_iso()
    write_json(status_path(root), data)
    _render_summary(root, data)
    return data


def page_status_summary(run_dir: str | Path) -> dict[str, Any] | None:
    """Compact counts for the resume brief; None when Stage 2 has no cards yet."""
    path = status_path(run_dir)
    if not path.exists():
        return None
    data = read_json(path)
    counts: dict[str, int] = {}
    open_issues = []
    for key in sorted(data.get("pages", {}), key=int):
        card = data["pages"][key]
        counts[card.get("status", PENDING)] = counts.get(card.get("status", PENDING), 0) + 1
        if card.get("status") == CHECK_FAILED:
            open_issues.append(f"第{key}页：" + "；".join(card.get("check", {}).get("issues", [])))
    return {"counts": counts, "check_failed": open_issues, "summary": SUMMARY_PATH}


def _render_summary(root: Path, data: dict[str, Any]) -> None:
    lines = [
        "# 页面状态总表",
        "",
        "恢复项目时先读本表。状态：待生成 → 已生成 → 核对未过 → 核对通过 → 用户已确认。",
        "",
        "| 页码 | 标题 | 状态 | 模型 | 参考图 | 生成次数 | 还有什么问题 / 重生原因 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for key in sorted(data.get("pages", {}), key=int):
        card = data["pages"][key]
        problems = card.get("check", {}).get("issues", []) if card.get("status") == CHECK_FAILED else []
        if not problems and card.get("regenerations"):
            problems = [f"上次重生：{card['regenerations'][-1]['reason']}"]
        lines.append(
            f"| {int(key):02d} | {_cell(card.get('title', ''))} | {card.get('status', PENDING)} | {card.get('model') or '—'} | "
            f"{'、'.join(map(str, card.get('reference_images') or [])) or '—'} | {card.get('attempts', 0)} | {_cell('；'.join(problems)) or '—'} |"
        )
    (root / SUMMARY_PATH).parent.mkdir(parents=True, exist_ok=True)
    (root / SUMMARY_PATH).write_text("\n".join(lines) + "\n", encoding="utf-8")


def _current_result(root: Path, slide_index: int) -> dict[str, Any] | None:
    for folder in ("_state/阶段2/results", "_state/阶段2/trial_first5/results"):
        result = _read(root / folder / f"slide_{slide_index:03d}.json")
        if result.get("image_path"):
            return result
    return None


def _attempt_count(root: Path, slide_index: int) -> int:
    ledger = root / "_state/阶段2/prompt_history/requests"
    if not ledger.exists():
        return 0
    count = 0
    for path in ledger.glob("*.json"):
        entry = _read(path)
        if entry.get("slide_index") == slide_index and not entry.get("option_id") and entry.get("results"):
            count += len(entry["results"])
    return count


def _model(result: dict[str, Any], packet: dict[str, Any]) -> str | None:
    if result.get("model"):
        return str(result["model"])
    api = packet.get("image_api_input") if isinstance(packet.get("image_api_input"), dict) else {}
    if api.get("model"):
        return str(api["model"])
    return result.get("image_generation_route")


def _content_slide(root: Path, slide_index: int) -> dict[str, Any]:
    content = _read(root / "_state/阶段1/content.json")
    slide = next((s for s in content.get("slides", []) if s.get("slide_index") == slide_index), None)
    if slide is None:
        raise ValidationError(f"content.json 没有第{slide_index}页")
    return slide


def _load(root: Path) -> dict[str, Any]:
    data = _read(status_path(root))
    if not isinstance(data.get("pages"), dict):
        data = {"schema_version": "1.0", "pages": {}}
    return data


def _read(path: Path) -> dict[str, Any]:
    try:
        value = read_json(path) if path.is_file() else {}
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _sha(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _cell(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")
