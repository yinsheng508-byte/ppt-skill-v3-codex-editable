"""Reference images that travel with each Stage 2 image request.

Three kinds, in this order:

1. ``retained`` — the page's A-class source images (textbook characters,
   illustrations a task depends on).  The model must keep them recognisably.
2. ``cover`` — the selected cover, so every page shares its palette/texture.
3. ``same_type`` — a user-confirmed trial page of the same role, so the
   layout skeleton (title position, spacing) stays consistent.

Each reference carries a one-line ``use`` that the prompt states explicitly.
Runtime only collects files that exist; it never composites images itself.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .json_io import read_json
from .validation import ValidationError

MAX_REFERENCES = 4
COVER_USE = "是已选定的封面，只参考它的配色、质感和字体气质，不复制它的构图和文字"
SAME_TYPE_USE = "是已确认的同类页面，参考它的标题位置和版式骨架，不复制它的文字和图片"


def page_reference_images(run_dir: str | Path, slide_index: int, *, purpose: str = "full_slide") -> list[dict[str, Any]]:
    root = Path(run_dir)
    content = _read(root / "_state/阶段1/content.json")
    slide = next((s for s in content.get("slides", []) if s.get("slide_index") == slide_index), {})
    refs: list[dict[str, Any]] = []
    refs.extend(_retained_refs(root, slide))
    role = _role(slide)
    if purpose != "cover_option" and role != "cover":
        cover = _cover_ref(root, content)
        if cover:
            refs.append(cover)
        same = _same_type_ref(root, content, slide_index, role)
        if same:
            refs.append(same)
    return refs[:MAX_REFERENCES]


def _retained_refs(root: Path, slide: dict[str, Any]) -> list[dict[str, Any]]:
    from .source_inventory import load_inventory

    retained = [r for r in slide.get("retained_images", []) if isinstance(r, dict) and r.get("image_id")]
    if not retained:
        return []
    images = {img["image_id"]: img for img in (load_inventory(root) or {}).get("images", [])}
    refs = []
    for record in retained:
        image = images.get(record["image_id"])
        if not image or not (root / image["path"]).is_file():
            raise ValidationError(
                f"第{slide.get('slide_index')}页要保留的原图 {record['image_id']} 找不到文件；请重新运行 source-inventory 或修正 content.json"
            )
        use = f"是原课件里必须保留的图（{record['image_id']}），保留{str(record['keep']).rstrip('。；; ')}"
        position = str(record.get("position", "")).strip()
        if position:
            use += f"，放在{position.rstrip('。；; ')}"
        use += "，人物样貌、服装和关键细节保持原样，不换成别的人物或场景"
        refs.append({"kind": "retained", "image_id": record["image_id"], "path": image["path"], "use": use})
    return refs


def _cover_ref(root: Path, content: dict[str, Any]) -> dict[str, Any] | None:
    cover_index = next((s["slide_index"] for s in content.get("slides", []) if _role(s) == "cover"), None)
    if cover_index is None:
        return None
    result = _read(root / "_state/阶段2/results" / f"slide_{cover_index:03d}.json")
    path = result.get("image_path")
    if isinstance(path, str) and (root / path).is_file():
        return {"kind": "cover", "slide_index": cover_index, "path": path, "use": COVER_USE}
    return None


def _same_type_ref(root: Path, content: dict[str, Any], slide_index: int, role: str) -> dict[str, Any] | None:
    from .state import read_state

    if not read_state(root).get("confirmed", {}).get("stage2_trial_first5"):
        return None
    selection = _read(root / "_state/阶段2/trial_first5/selection.json")
    trial = [i for i in selection.get("selected_slide_indices", []) if isinstance(i, int) and i != slide_index]
    roles = {s.get("slide_index"): _role(s) for s in content.get("slides", [])}
    for index in trial:
        if roles.get(index) != role:
            continue
        for folder in ("_state/阶段2/results", "_state/阶段2/trial_first5/results"):
            result = _read(root / folder / f"slide_{index:03d}.json")
            path = result.get("image_path")
            if isinstance(path, str) and (root / path).is_file():
                return {"kind": "same_type", "slide_index": index, "path": path, "use": SAME_TYPE_USE}
    return None


def attach_reference_images(packet: dict[str, Any], refs: list[dict[str, Any]]) -> None:
    """Switch the request to the reference-image (edit) endpoint when refs exist."""
    if not refs:
        return
    from .image_api_defaults import DEFAULT_IMAGE_API_EDITS_ENDPOINT
    from .image_routes import IMAGE_ROUTE_CODEX_IMAGE_GEN, route_tool_function

    packet["reference_images"] = refs
    paths = [ref["path"] for ref in refs]
    route = packet.get("image_generation_route")
    if route == IMAGE_ROUTE_CODEX_IMAGE_GEN:
        packet.setdefault("image_gen_input", {}).update(mode="edit", referenced_image_paths=paths)
    else:
        packet.setdefault("image_api_input", {}).update(endpoint=DEFAULT_IMAGE_API_EDITS_ENDPOINT, referenced_image_paths=paths)
    packet["execution_tool_function"] = route_tool_function(route, edit=True)


def _role(slide: dict[str, Any]) -> str:
    from .image_prompt_plan import normalize_role

    return normalize_role(slide.get("page_role") or slide.get("page_type") or "content")


def _read(path: Path) -> dict[str, Any]:
    try:
        return read_json(path) if path.exists() else {}
    except (OSError, ValueError):
        return {}
