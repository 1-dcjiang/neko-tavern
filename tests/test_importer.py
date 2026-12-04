"""SillyTavern 角色卡导入测试：V1/V2/V3 JSON 与 PNG 内嵌卡。"""

from __future__ import annotations

import base64
import json
import struct
import zlib

import pytest

from neko_tavern.card_importer import CardImportError, parse_st_card

V1_CARD = {
    "name": "露娜",
    "description": "月之少女",
    "personality": "温柔",
    "scenario": "学院",
    "first_mes": "晚上好",
    "mes_example": "{{user}}: 你好\n{{char}}: 你好",
    "system_prompt": "保持角色",
    "tags": ["猫", "夜"],
}

V2_CARD = {
    "spec": "chara_card_v2",
    "data": {
        "name": "赛琳娜",
        "description": "阳光少女",
        "personality": "开朗",
        "scenario": "操场",
        "first_mes": "嗨！",
        "mes_example": "示例",
        "system_prompt": "系统提示",
        "post_history_instructions": "历史后指令",
        "alternate_greetings": ["备选一", "备选二"],
        "tags": ["昼"],
        "creator": "作者",
        "character_version": "1.0",
        "nickname": "小赛",
        "character_book": {
            "entries": {
                "0": {
                    "keys": ["太阳"],
                    "content": "太阳条目",
                    "comment": "备注",
                    "constant": True,
                    "order": 2,
                },
                "1": {
                    "key": ["风"],
                    "content": "风条目",
                    "constant_for": True,
                    "insertion_order": 1,
                },
            }
        },
    },
}


def test_import_v1_flat_card() -> None:
    result = parse_st_card(V1_CARD)
    card, meta = result["card"], result["meta"]
    assert card["name"] == "露娜"
    assert card["description"] == "月之少女"
    assert card["greetings"] == []
    assert card["tags"] == ["猫", "夜"]
    assert meta["spec"] == "chara_card_v1"
    assert meta["worldbook_entries"] == 0


def test_import_v2_wraps_data_and_maps_fields() -> None:
    result = parse_st_card(V2_CARD)
    card, meta = result["card"], result["meta"]
    assert card["name"] == "赛琳娜"
    assert card["system_prompt"] == "系统提示"
    assert card["post_history_instructions"] == "历史后指令"
    assert card["greetings"] == ["备选一", "备选二"]
    assert card["tags"] == ["昼"]
    assert card["creator"] == "作者"
    assert card["character_version"] == "1.0"
    assert meta["spec"] == "chara_card_v2"
    assert meta["worldbook_entries"] == 2
    # V3 额外字段进 skipped，不报错
    assert "nickname" in meta["skipped_fields"]
    contents = [e["content"] for e in card["worldbook"]]
    assert "太阳条目" in contents and "风条目" in contents
    first = next(e for e in card["worldbook"] if e["content"] == "风条目")
    assert first["keys"] == ["风"]
    assert first["constant"] is True
    assert first["order"] == 1


def test_import_v3_list_entries() -> None:
    v3 = {
        "spec": "chara_card_v3",
        "data": {
            "name": "三号",
            "character_book": {
                "entries": [
                    {"keys": ["星"], "content": "星条目", "constant": True},
                ]
            },
        },
    }
    result = parse_st_card(v3)
    assert result["meta"]["spec"] == "chara_card_v3"
    assert result["card"]["worldbook"][0]["keys"] == ["星"]


def _png_chunk(ctype: bytes, body: bytes) -> bytes:
    return (
        struct.pack(">I", len(body))
        + ctype
        + body
        + struct.pack(">I", zlib.crc32(ctype + body) & 0xFFFFFFFF)
    )


def _make_png(card: dict) -> bytes:
    raw = base64.b64encode(json.dumps(card, ensure_ascii=False).encode("utf-8"))
    text = b"chara\x00" + raw
    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"tEXt", text)
        + _png_chunk(b"IEND", b"")
    )


def test_import_png_embedded_card() -> None:
    png = _make_png(V2_CARD)
    result = parse_st_card(png)
    assert result["card"]["name"] == "赛琳娜"
    assert result["meta"]["worldbook_entries"] == 2


def test_import_rejects_empty_and_invalid() -> None:
    with pytest.raises(CardImportError, match="为空"):
        parse_st_card("   ")
    with pytest.raises(CardImportError, match="合法 JSON"):
        parse_st_card("{not json")
    with pytest.raises(CardImportError, match="chara"):
        parse_st_card(b"\x89PNG\r\n\x1a\nno chara here")


def test_import_reports_empty_name_warning() -> None:
    result = parse_st_card({"description": "没有名字"})
    assert any("角色名为空" in w for w in result["meta"]["warnings"])


def test_import_png_with_line_wrapped_base64() -> None:
    raw = base64.b64encode(json.dumps(V2_CARD, ensure_ascii=False).encode("utf-8"))
    wrapped = b"\n".join(raw[i:i + 76] for i in range(0, len(raw), 76))
    text = b"chara\x00" + wrapped
    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"tEXt", text)
        + _png_chunk(b"IEND", b"")
    )
    result = parse_st_card(png)
    assert result["card"]["name"] == "赛琳娜"


def test_import_skips_disabled_worldbook_entries() -> None:
    card = {
        "spec": "chara_card_v2",
        "data": {
            "name": "带世界书",
            "character_book": {
                "entries": [
                    {"keys": ["on"], "content": "启用条目", "enabled": True},
                    {"keys": ["off"], "content": "V2 禁用条目", "enabled": False},
                    {"keys": ["off2"], "content": "ST 原生禁用条目", "disable": True},
                ]
            },
        },
    }
    result = parse_st_card(card)
    assert [e["content"] for e in result["card"]["worldbook"]] == ["启用条目"]
    assert result["meta"]["worldbook_entries"] == 1
    assert result["meta"]["worldbook_disabled"] == 2
    assert any("2 条禁用" in w for w in result["meta"]["warnings"])


def _make_png_with_chunks(pairs: list[tuple[str, dict]]) -> bytes:
    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", ihdr)
    for key, card in pairs:
        raw = base64.b64encode(json.dumps(card, ensure_ascii=False).encode("utf-8"))
        png += _png_chunk(b"tEXt", key.encode("latin1") + b"\x00" + raw)
    return png + _png_chunk(b"IEND", b"")


def test_import_png_prefers_ccv3_block() -> None:
    """V3 规范的 PNG 同时写 ccv3 与向下兼容的 chara：优先读 ccv3；只有 ccv3 的 PNG 也能导入。"""
    v3 = {"spec": "chara_card_v3", "data": {**V2_CARD["data"], "name": "V3 名字"}}
    v2 = {"spec": "chara_card_v2", "data": {**V2_CARD["data"], "name": "V2 名字"}}
    assert parse_st_card(_make_png_with_chunks([("chara", v2), ("ccv3", v3)]))["card"]["name"] == "V3 名字"
    assert parse_st_card(_make_png_with_chunks([("ccv3", v3)]))["card"]["name"] == "V3 名字"
    assert parse_st_card(_make_png_with_chunks([("chara", v2)]))["card"]["name"] == "V2 名字"
    with pytest.raises(CardImportError):
        parse_st_card(_make_png_with_chunks([]))


def test_import_png_falls_back_when_ccv3_block_is_corrupt() -> None:
    """ccv3 块损坏（非 base64 / 非 JSON）时回退到 chara 副本；所有候选块都损坏才报错。"""
    v2 = {"spec": "chara_card_v2", "data": {**V2_CARD["data"], "name": "V2 名字"}}
    corrupt = _png_chunk(b"tEXt", b"ccv3\x00" + b"!!!not-base64!!!")
    good = _make_png_with_chunks([("chara", v2)])
    # 把损坏的 ccv3 插在 IHDR 之后（签名 8 字节 + IHDR 块 25 字节）、chara 之前
    png = good[:33] + corrupt + good[33:]
    assert parse_st_card(png)["card"]["name"] == "V2 名字"
    with pytest.raises(CardImportError, match="角色卡"):
        parse_st_card(b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", b"\x00" * 13) + corrupt
                      + _png_chunk(b"IEND", b""))


def test_import_json_with_bom() -> None:
    """带 BOM 的 JSON（Windows 记事本常见）：文件字节与粘贴文本两条路径都能导入。"""
    body = json.dumps(V1_CARD, ensure_ascii=False).encode("utf-8")
    assert parse_st_card(b"\xef\xbb\xbf" + body)["card"]["name"] == "露娜"
    assert parse_st_card("\ufeff" + body.decode("utf-8"))["card"]["name"] == "露娜"
