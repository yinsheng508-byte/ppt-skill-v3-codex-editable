"""Source deck inventory and Stage 1 coverage checks.

The inventory lists everything a source PPTX contains — visible text, text
revealed by click animations, speaker notes, tables, images, video and audio —
so that every item can be given an explicit destination in Stage 1.  Images
(from the deck or standalone files such as textbook scans) receive an id the
controller classifies as A (must keep), B (may redraw) or C (drop).

Runtime only extracts and checks coverage.  Deciding destinations and image
classes is the controller's job and the user confirms them in 内容规划.md.
"""
from __future__ import annotations

import hashlib
import posixpath
import re
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from .json_io import read_json, write_json
from .paths import state_dir
from .time_utils import now_iso
from .validation import ValidationError

NS = {
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
}
R_EMBED = f"{{{NS['r']}}}embed"
R_LINK = f"{{{NS['r']}}}link"
R_ID = f"{{{NS['r']}}}id"
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tif", ".tiff"}
TEXT_KINDS = {"text", "click_text", "notes", "table"}
MEDIA_KINDS = {"video", "audio"}
DESTINATIONS = {"keep", "merge", "delete", "manual"}
IMAGE_CATEGORIES = {"A", "B", "C", "pending"}
CATEGORY_LABELS = {"A": "A 必须保留", "B": "B 可以重画", "C": "C 可以删掉", "pending": "待确认"}
DESTINATION_LABELS = {"keep": "保留在本页", "merge": "合并到其他页", "delete": "删掉", "manual": "转人工"}
KIND_LABELS = {
    "text": "页面文字",
    "click_text": "点击后出现的文字",
    "notes": "备注",
    "table": "表格",
    "video": "视频",
    "audio": "音频",
}


def inventory_path(run_dir: str | Path) -> Path:
    return state_dir(run_dir) / "阶段0" / "source_inventory.json"


def media_dir(run_dir: str | Path) -> Path:
    return state_dir(run_dir) / "阶段0" / "source_media"


def load_inventory(run_dir: str | Path) -> dict[str, Any] | None:
    path = inventory_path(run_dir)
    return read_json(path) if path.exists() else None


# ---------------------------------------------------------------- extraction


def build_source_inventory(run_dir: str | Path, sources: list[str | Path]) -> dict[str, Any]:
    root = Path(run_dir)
    if not sources:
        sources = _default_sources(root)
    if not sources:
        raise ValidationError("没有可盘点的原稿：请用 --source 指定 PPTX 或图片文件，或先登记阶段0资料")
    out_dir = media_dir(root)
    out_dir.mkdir(parents=True, exist_ok=True)
    inventory: dict[str, Any] = {
        "schema_version": "1.0",
        "created_at": now_iso(),
        "sources": [],
        "items": [],
        "images": [],
        "overview_sheets": [],
    }
    by_sha: dict[str, dict[str, Any]] = {}
    for source_number, raw in enumerate(sources, start=1):
        path = Path(raw).expanduser()
        if not path.is_absolute():
            path = (root / path) if (root / path).exists() else path.resolve()
        if not path.is_file():
            raise FileNotFoundError(f"原稿不存在：{raw}")
        label = path.name
        inventory["sources"].append({"source_id": f"src{source_number}", "label": label, "sha256": _sha(path.read_bytes())})
        suffix = path.suffix.lower()
        if suffix == ".pptx":
            _inventory_pptx(root, path, f"src{source_number}", label, inventory, by_sha, multi=len(sources) > 1)
        elif suffix in IMAGE_SUFFIXES:
            _add_image(root, path.read_bytes(), suffix, inventory, by_sha, source_label=label, source_slide=None, origin=label)
        else:
            raise ValidationError(f"暂不支持盘点该类型原稿：{label}（支持 .pptx 和图片）")
    inventory["overview_sheets"] = _write_overview_sheets(root, inventory["images"])
    write_json(inventory_path(root), inventory)
    return inventory


def _default_sources(root: Path) -> list[Path]:
    from .materials import load_materials

    result = []
    for item in load_materials(root).get("materials", []):
        stored = item.get("stored_path")
        if isinstance(stored, str) and Path(stored).suffix.lower() == ".pptx" and (root / stored).is_file():
            result.append(root / stored)
    return result


def _inventory_pptx(root: Path, path: Path, source_id: str, label: str, inventory: dict, by_sha: dict, *, multi: bool) -> None:
    with zipfile.ZipFile(path) as package:
        names = set(package.namelist())
        for number, slide_part in enumerate(_slide_parts(package), start=1):
            prefix = f"{source_id}-" if multi else ""
            item_prefix = f"{prefix}s{number:02d}"
            origin = f"{label} 第{number}页" if multi else f"原课件第{number}页"
            xml = ET.fromstring(package.read(slide_part))
            rels = _relationships(package, slide_part)
            revealed = _entrance_shape_ids(xml)
            counter = {"n": 0}

            def add(kind: str, text: str | None = None, **extra: Any) -> None:
                counter["n"] += 1
                item = {"item_id": f"{item_prefix}-{counter['n']:02d}", "source_slide": number, "origin": origin, "kind": kind}
                if text is not None:
                    item["text"] = text
                item.update(extra)
                inventory["items"].append(item)

            tree = xml.find("p:cSld/p:spTree", NS)
            if tree is None:
                continue
            for group in tree.iter(f"{{{NS['p']}}}grpSp"):
                if _shape_id(group) in revealed:
                    revealed.update(n.get("id", "") for n in group.iter(f"{{{NS['p']}}}cNvPr"))
            for element in tree.iter():
                tag = element.tag.rsplit("}", 1)[-1]
                if tag == "sp":
                    text = _shape_text(element)
                    if not text:
                        continue
                    shape_id = _shape_id(element)
                    add("click_text" if shape_id in revealed else "text", text)
                elif tag == "graphicFrame":
                    table = element.find(".//a:tbl", NS)
                    if table is not None:
                        rows = []
                        for row in table.findall("a:tr", NS):
                            cells = [_paragraphs_text(cell) for cell in row.findall("a:tc", NS)]
                            rows.append(" | ".join(cells))
                        text = "\n".join(r for r in rows if r.strip(" |"))
                        if text:
                            add("table", text)
                elif tag == "pic":
                    media = _pic_media(element, rels)
                    if media:
                        add(media["kind"], None, media=media["target"])
                        continue
                    blip = element.find(".//a:blip", NS)
                    target = rels.get(blip.get(R_EMBED, "")) if blip is not None else None
                    if target and target in names:
                        data = package.read(target)
                        _add_image(root, data, Path(target).suffix.lower(), inventory, by_sha,
                                   source_label=label, source_slide=number, origin=origin)
            notes = _notes_text(package, slide_part, rels)
            if notes:
                add("notes", notes)


def _slide_parts(package: zipfile.ZipFile) -> list[str]:
    presentation = ET.fromstring(package.read("ppt/presentation.xml"))
    rels = _relationships(package, "ppt/presentation.xml")
    parts = []
    for slide_id in presentation.findall("p:sldIdLst/p:sldId", NS):
        target = rels.get(slide_id.get(R_ID, ""))
        if target:
            parts.append(target)
    return parts


def _relationships(package: zipfile.ZipFile, part: str) -> dict[str, str]:
    folder, name = posixpath.split(part)
    rel_part = posixpath.join(folder, "_rels", name + ".rels")
    if rel_part not in package.namelist():
        return {}
    result = {}
    for rel in ET.fromstring(package.read(rel_part)).findall("rel:Relationship", NS):
        target = rel.get("Target", "")
        if rel.get("TargetMode") == "External":
            result[rel.get("Id", "")] = target
            continue
        result[rel.get("Id", "")] = posixpath.normpath(posixpath.join(folder, target))
    return result


def _entrance_shape_ids(slide: ET.Element) -> set[str]:
    ids: set[str] = set()
    for node in slide.iter(f"{{{NS['p']}}}cTn"):
        if node.get("presetClass") == "entr":
            for target in node.iter(f"{{{NS['p']}}}spTgt"):
                if target.get("spid"):
                    ids.add(target.get("spid"))
    return ids


def _shape_id(shape: ET.Element) -> str:
    for c_nv in shape.iter(f"{{{NS['p']}}}cNvPr"):
        return c_nv.get("id", "")
    return ""


def _paragraphs_text(element: ET.Element) -> str:
    lines = []
    for paragraph in element.iter(f"{{{NS['a']}}}p"):
        text = "".join(run.text or "" for run in paragraph.iter(f"{{{NS['a']}}}t")).strip()
        if text:
            lines.append(text)
    return "\n".join(lines)


def _shape_text(shape: ET.Element) -> str:
    body = shape.find("p:txBody", NS)
    return _paragraphs_text(body) if body is not None else ""


def _pic_media(pic: ET.Element, rels: dict[str, str]) -> dict[str, str] | None:
    for tag, kind in (("videoFile", "video"), ("audioFile", "audio")):
        node = pic.find(f".//a:{tag}", NS)
        if node is not None:
            target = rels.get(node.get(R_LINK, "") or node.get(R_EMBED, ""), "")
            return {"kind": kind, "target": target}
    for node in pic.iter():
        if node.tag.endswith("}media") and (node.get(R_EMBED) or node.get(R_LINK)):
            target = rels.get(node.get(R_EMBED) or node.get(R_LINK), "")
            kind = "audio" if Path(target).suffix.lower() in {".mp3", ".wav", ".m4a", ".wma"} else "video"
            return {"kind": kind, "target": target}
    return None


def _notes_text(package: zipfile.ZipFile, slide_part: str, rels: dict[str, str]) -> str:
    notes_part = next((t for t in rels.values() if "notesSlide" in t), None)
    if not notes_part or notes_part not in package.namelist():
        return ""
    xml = ET.fromstring(package.read(notes_part))
    texts = []
    for shape in xml.iter(f"{{{NS['p']}}}sp"):
        placeholder = shape.find(".//p:nvPr/p:ph", NS)
        if placeholder is not None and placeholder.get("type") in {"sldNum", "sldImg", "dt", "ftr", "hdr"}:
            continue
        text = _shape_text(shape)
        if text:
            texts.append(text)
    return "\n".join(texts)


def _add_image(root: Path, data: bytes, suffix: str, inventory: dict, by_sha: dict, *, source_label: str,
               source_slide: int | None, origin: str) -> dict[str, Any] | None:
    digest = _sha(data)
    existing = by_sha.get(digest)
    if existing is not None:
        if source_slide is not None and source_slide not in existing["source_slides"]:
            existing["source_slides"].append(source_slide)
        if origin not in existing["origins"]:
            existing["origins"].append(origin)
        return existing
    image_id = f"img{len(inventory['images']) + 1:02d}"
    target = media_dir(root) / f"{image_id}{suffix or '.bin'}"
    target.write_bytes(data)
    record: dict[str, Any] = {
        "image_id": image_id,
        "path": target.relative_to(root).as_posix(),
        "sha256": digest,
        "source_label": source_label,
        "source_slides": [source_slide] if source_slide is not None else [],
        "origins": [origin],
    }
    size = _image_size(target)
    if size:
        record["width"], record["height"] = size
        record["small_icon_like"] = max(size) < 96
    inventory["images"].append(record)
    by_sha[digest] = record
    return record


def _image_size(path: Path) -> tuple[int, int] | None:
    try:
        from PIL import Image  # optional
    except ImportError:
        return None
    try:
        with Image.open(path) as image:
            return image.size
    except Exception:
        return None


def _write_overview_sheets(root: Path, images: list[dict[str, Any]]) -> list[str]:
    """Numbered contact sheets so the controller can classify images at a glance."""
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return []
    sheets: list[str] = []
    per_sheet, columns, cell, label_h = 20, 5, 260, 28
    for start in range(0, len(images), per_sheet):
        chunk = images[start:start + per_sheet]
        rows = (len(chunk) + columns - 1) // columns
        sheet = Image.new("RGB", (columns * cell, rows * (cell + label_h)), "white")
        draw = ImageDraw.Draw(sheet)
        for offset, image in enumerate(chunk):
            x, y = (offset % columns) * cell, (offset // columns) * (cell + label_h)
            try:
                with Image.open(root / image["path"]) as thumb:
                    thumb = thumb.convert("RGB")
                    thumb.thumbnail((cell - 16, cell - 16))
                    sheet.paste(thumb, (x + (cell - thumb.width) // 2, y + 8))
            except Exception:
                draw.rectangle([x + 8, y + 8, x + cell - 8, y + cell - 8], outline="gray")
            pages = image.get("source_slides", [])
            slides = ",".join(str(s) for s in pages[:4]) + (f"+{len(pages) - 4}" if len(pages) > 4 else "") or "ext"
            draw.text((x + 8, y + cell + 4), f"{image['image_id']}  p{slides}", fill="black")
        target = media_dir(root) / f"overview_{start // per_sheet + 1:02d}.png"
        sheet.save(target)
        sheets.append(target.relative_to(root).as_posix())
    return sheets


def _sha(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


# ------------------------------------------------------------------ coverage


def source_coverage_issues(run_dir: str | Path, content: dict[str, Any]) -> list[str]:
    """Every inventory item needs a destination; every A image must be placed."""
    inventory = load_inventory(run_dir)
    issues: list[str] = []
    slide_indices = {s.get("slide_index") for s in content.get("slides", []) if isinstance(s, dict)}
    image_ids = {img["image_id"] for img in (inventory or {}).get("images", [])}
    classes = _image_classes(content, issues)
    retained = _retained_images(content, issues)
    for image_id, slides in retained.items():
        if image_ids and image_id not in image_ids:
            issues.append(f"保留原图 {image_id} 不在原稿盘点里")
        if classes.get(image_id, {}).get("category") == "C":
            issues.append(f"原图 {image_id} 已分为 C 类（删掉），不能再出现在第{'、'.join(map(str, slides))}页的保留原图里")
    if inventory is None:
        return issues
    dispositions = _dispositions(content, slide_indices, issues)
    for item in inventory.get("items", []):
        item_id = item["item_id"]
        record = dispositions.get(item_id)
        if record is None:
            issues.append(f"原稿 {item_id}（{item.get('origin')}，{KIND_LABELS.get(item['kind'], item['kind'])}）还没有去向")
            continue
        if item["kind"] in MEDIA_KINDS and record["destination"] not in {"manual", "delete"}:
            issues.append(f"原稿 {item_id} 是{KIND_LABELS[item['kind']]}，图片版放不进去，去向只能是转人工或删掉")
    for image in inventory.get("images", []):
        image_id = image["image_id"]
        if image_id not in classes:
            issues.append(f"原图 {image_id}（{'、'.join(image.get('origins', []))}）还没有分类")
            continue
        if classes[image_id]["category"] == "A" and image_id not in retained:
            issues.append(f"原图 {image_id} 是 A 类（必须保留），但没有出现在任何一页的保留原图里")
    return issues


def require_source_coverage(run_dir: str | Path, content: dict[str, Any]) -> None:
    issues = source_coverage_issues(run_dir, content)
    if issues:
        shown = issues[:12]
        more = f"；另有 {len(issues) - len(shown)} 条" if len(issues) > len(shown) else ""
        raise ValidationError("原稿内容盘点未闭合：" + "；".join(shown) + more)


def _dispositions(content: dict[str, Any], slide_indices: set, issues: list[str]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    records = content.get("source_disposition", [])
    if not isinstance(records, list):
        issues.append("content.source_disposition 必须是列表")
        return result
    for record in records:
        if not isinstance(record, dict) or not isinstance(record.get("item_id"), str):
            issues.append("content.source_disposition 每条都要有 item_id")
            continue
        destination = record.get("destination")
        if destination not in DESTINATIONS:
            issues.append(f"原稿 {record['item_id']} 的去向必须是 keep / merge / delete / manual")
            continue
        if destination in {"keep", "merge"} and record.get("target_slide") not in slide_indices:
            issues.append(f"原稿 {record['item_id']} 保留或合并时要写清 target_slide（新 PPT 的页码）")
        if destination == "delete" and not str(record.get("reason", "")).strip():
            issues.append(f"原稿 {record['item_id']} 删掉时要写理由 reason")
        if destination == "manual" and not str(record.get("note", "")).strip():
            issues.append(f"原稿 {record['item_id']} 转人工时要写清怎么处理 note")
        result[record["item_id"]] = record
    return result


def _image_classes(content: dict[str, Any], issues: list[str]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    records = content.get("source_images", [])
    if not isinstance(records, list):
        issues.append("content.source_images 必须是列表")
        return result
    for record in records:
        if not isinstance(record, dict) or not isinstance(record.get("image_id"), str):
            issues.append("content.source_images 每条都要有 image_id")
            continue
        if record.get("category") not in IMAGE_CATEGORIES:
            issues.append(f"原图 {record['image_id']} 的分类必须是 A / B / C / pending")
            continue
        result[record["image_id"]] = record
    return result


def _retained_images(content: dict[str, Any], issues: list[str]) -> dict[str, list[int]]:
    result: dict[str, list[int]] = {}
    for slide in content.get("slides", []):
        if not isinstance(slide, dict):
            continue
        values = slide.get("retained_images", [])
        if not isinstance(values, list):
            issues.append(f"第{slide.get('slide_index')}页 retained_images 必须是列表")
            continue
        for value in values:
            if not isinstance(value, dict) or not isinstance(value.get("image_id"), str) or not str(value.get("keep", "")).strip():
                issues.append(f"第{slide.get('slide_index')}页的保留原图每条都要写 image_id 和要保留什么 keep")
                continue
            result.setdefault(value["image_id"], []).append(slide.get("slide_index"))
    return result


def pending_image_ids(content: dict[str, Any]) -> list[str]:
    return [r["image_id"] for r in content.get("source_images", []) if isinstance(r, dict) and r.get("category") == "pending"]


def image_record(run_dir: str | Path, image_id: str) -> dict[str, Any] | None:
    inventory = load_inventory(run_dir) or {}
    return next((img for img in inventory.get("images", []) if img.get("image_id") == image_id), None)


def summarize_inventory(inventory: dict[str, Any]) -> dict[str, Any]:
    counts: dict[str, int] = {}
    for item in inventory.get("items", []):
        counts[item["kind"]] = counts.get(item["kind"], 0) + 1
    return {
        "inventory": "_state/阶段0/source_inventory.json",
        "items": counts,
        "images": len(inventory.get("images", [])),
        "overview_sheets": inventory.get("overview_sheets", []),
        "next": "主控看总览图给每张原图分 A/B/C，并在 content.json 写 source_disposition、source_images 和每页 retained_images",
    }


def compact_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()
