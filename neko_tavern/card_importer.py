"""SillyTavern 角色卡导入：解析 V1 扁平 JSON、V2/V3 data 包裹 JSON、PNG 内嵌卡。

仅做字段映射与定界；不做提示词注入。不兼容字段记录到 meta.skipped，不报错。
"""

from __future__ import annotations

import base64
import json
import struct
from typing import Any

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

# V2/V3 已知字段；其余进 skipped 清单便于审计
_V2_FIELDS = {
    "name", "description", "personality", "scenario", "first_mes", "mes_example",
    "creator_notes", "system_prompt", "post_history_instructions",
    "alternate_greetings", "character_book", "tags", "creator",
    "character_version", "extensions",
}


class CardImportError(Exception):
    """角色卡无法解析或结构不被识别。"""


def _parse_png_text_chunks(data: bytes) -> dict[str, bytes]:
    chunks: dict[str, bytes] = {}
    if not data.startswith(PNG_SIGNATURE):
        return chunks
    pos = 8
    size = len(data)
    while pos + 12 <= size:
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        ctype = data[pos + 4:pos + 8].decode("latin1")
        body = data[pos + 8:pos + 8 + length]
        if ctype == "tEXt":
            key, _, text = body.partition(b"\x00")
            chunks[key.decode("latin1")] = text
        pos += 12 + length
        if ctype == "IEND":
            break
    return chunks


def _decode_chara(raw: bytes) -> dict[str, Any]:
    text = raw.decode("utf-8", errors="replace").strip()
    candidates: list[bytes] = [raw]
    # 部分导出工具会在 base64 中插入换行；去空白后再解码
    compact = "".join(text.split()).encode("ascii", errors="ignore")
    try:
        candidates.append(base64.b64decode(compact, validate=True))
    except Exception:
        pass
    candidates.append(text.encode("utf-8"))
    for candidate in candidates:
        try:
            loaded = json.loads(candidate.decode("utf-8-sig"))
            if isinstance(loaded, dict):
                return loaded
        except Exception:
            continue
    raise CardImportError("内嵌角色卡不是合法 JSON")


def _entry_disabled(entry: dict[str, Any]) -> bool:
    """V2 character_book 用 enabled=false，ST 原生世界书用 disable=true。"""
    if entry.get("enabled") is False:
        return True
    return bool(entry.get("disable"))


def _decode_worldbook(book: Any) -> tuple[list[dict[str, Any]], int, int]:
    """返回 (条目列表, 原始条目数, 跳过的禁用条目数)。"""
    if not isinstance(book, dict):
        return [], 0, 0
    entries = book.get("entries")
    if isinstance(entries, dict):
        iterator = list(entries.values())
    elif isinstance(entries, list):
        iterator = list(entries)
    else:
        return [], 0, 0
    worldbook: list[dict[str, Any]] = []
    disabled = 0
    for entry in iterator:
        if not isinstance(entry, dict):
            continue
        if _entry_disabled(entry):
            disabled += 1
            continue
        keys = entry.get("keys") or entry.get("key") or []
        worldbook.append({
            "keys": keys,
            "content": entry.get("content", ""),
            "comment": entry.get("comment", ""),
            "constant": bool(entry.get("constant") or entry.get("constant_for", False)),
            "order": entry.get("order") or entry.get("insertion_order") or 0,
        })
    return worldbook, len(iterator), disabled


def _map_card(raw: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    spec = str(raw.get("spec") or raw.get("spec_version") or "chara_card_v1")
    data = raw.get("data") if isinstance(raw.get("data"), dict) else raw

    if not isinstance(data, dict):
        raise CardImportError("角色卡 data 段不是对象")

    worldbook, book_count, book_disabled = _decode_worldbook(data.get("character_book"))

    card_fields: dict[str, Any] = {
        "name": data.get("name", ""),
        "description": data.get("description", ""),
        "personality": data.get("personality", ""),
        "scenario": data.get("scenario", ""),
        "first_mes": data.get("first_mes", ""),
        "mes_example": data.get("mes_example", ""),
        "system_prompt": data.get("system_prompt", ""),
        "post_history_instructions": data.get("post_history_instructions", ""),
        "greetings": data.get("alternate_greetings") or [],
        "tags": data.get("tags") or [],
        "creator": data.get("creator", ""),
        "character_version": data.get("character_version", ""),
        "worldbook": worldbook,
    }

    skipped = sorted(k for k in data.keys() if k not in _V2_FIELDS)
    warnings: list[str] = []
    if not str(card_fields["name"] or "").strip():
        warnings.append("角色名为空，导入后需在面板补填")
    if book_count and not worldbook:
        warnings.append("世界书条目结构无法识别或均已禁用，已跳过")
    elif book_disabled:
        warnings.append(f"已跳过 {book_disabled} 条禁用的世界书条目")

    meta = {
        "spec": spec,
        "source": "st_import",
        "worldbook_entries": len(worldbook),
        "worldbook_disabled": book_disabled,
        "skipped_fields": skipped,
        "warnings": warnings,
    }
    return card_fields, meta


def parse_st_card(source: str | bytes | dict[str, Any]) -> dict[str, Any]:
    """解析 ST 角色卡，返回 {"card": 字段字典, "meta": 导入元信息}。"""
    if isinstance(source, dict):
        raw = source
    elif isinstance(source, (bytes, bytearray)):
        data = bytes(source)
        if data.startswith(PNG_SIGNATURE):
            chunks = _parse_png_text_chunks(data)
            # V3 规范的 PNG 同时写入 ccv3（V3 原文）与 chara（向下兼容的 V2 副本）；
            # 优先读 ccv3 以保留 V3 字段，缺失时回退 chara / chara_char（部分导出工具的别名）。
            raw_bytes = chunks.get("ccv3") or chunks.get("chara") or chunks.get("chara_char")
            if raw_bytes is None:
                raise CardImportError("PNG 中未找到 chara / ccv3 角色卡数据")
            # 逐个候选块解码：V3 规范的 PNG 会同时写入 ccv3 与向下兼容的 chara 副本，
            # 某个块损坏（截断 / 非 base64）时回退到下一个块，而不是整张卡导入失败。
            raw: dict[str, Any] | None = None
            last_error: CardImportError | None = None
            for key in ("ccv3", "chara", "chara_char"):
                candidate = chunks.get(key)
                if candidate is None:
                    continue
                try:
                    raw = _decode_chara(candidate)
                    break
                except CardImportError as exc:
                    last_error = exc
            if raw is None:
                raise last_error or CardImportError("PNG 中未找到 chara / ccv3 角色卡数据")
        else:
            try:
                # utf-8-sig：Windows 记事本等工具保存的 JSON 常带 BOM，strict utf-8 解码会把 BOM 当成非法前导字符
                raw = json.loads(data.decode("utf-8-sig"))
            except Exception as exc:
                raise CardImportError(f"文件既不是 PNG 也不是合法 JSON：{exc}") from exc
    elif isinstance(source, str):
        text = source.strip()
        if not text:
            raise CardImportError("角色卡内容为空")
        try:
            # 粘贴的 JSON 文本同样可能带 BOM（U+FEFF），json.loads 会直接报错，先剥掉
            raw = json.loads(text.lstrip("\ufeff"))
        except Exception as exc:
            raise CardImportError(f"角色卡不是合法 JSON：{exc}") from exc
    else:
        raise CardImportError("不支持的角色卡来源类型")

    if not isinstance(raw, dict):
        raise CardImportError("角色卡根节点不是对象")

    card_fields, meta = _map_card(raw)
    return {"card": card_fields, "meta": meta}
