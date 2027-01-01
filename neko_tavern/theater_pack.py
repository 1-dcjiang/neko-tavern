"""ST 角色卡 → Numeric v2.2 小剧场剧本包 纯转换层。

本模块不依赖 N.E.K.O SDK，可在无宿主环境下单测；只做字段映射与兜底结构装配，
不访问网络、不写本体记忆。生成的包须满足宿主 ``theater-numeric`` 后端 v2.2 契约。

映射约定（ST 卡 → v2.2 剧本包）：

| ST 卡字段 | v2.2 包字段 |
| --- | --- |
| ``id`` | ``meta.story_id``（派生 ``tv_<id>``，符合后端 id 正则） |
| ``name`` | ``meta.title``、``intro.catgirl_identity`` 前缀、起始幕 ``chapter`` |
| ``creator`` | ``meta.author`` |
| ``scenario`` + 常驻世界书条目 + 话术片段（可选） | ``intro.background``（字节预算内公平分配，场景最多占一半） |
| ``description`` + ``personality`` | ``intro.catgirl_identity`` 主体、``catgirl_binding.role_overlay`` |
| ``first_mes`` / ``greetings[0]`` | 起始幕 ``story_beat.summary``（开场场景） |
| 固定数值 | ``metric_schema.affection``（好感度，0..100，隐藏） |

兜底结构：单个起始幕 + 双宽松结局（亲近 / 距离），两条路线按好感度阈值分流。
"""

from __future__ import annotations

from typing import Any

from . import tavern_model as model

# 与后端 services/theater/numeric_v2.py 常量对齐
STORY_SCHEMA = "neko.story.numeric.v2"
CONTRACT_VERSION = "v2.2"

AFFECTION_ID = "affection"
_WARM_THRESHOLD = 70
_TURN_LIMIT = 3

# 后端 Actor 单字段上限 384 token（MAX_ACTOR_PROMPT_FIELD_TOKENS）。
# 计数口径：tiktoken 可用时按 BPE；不可用时降级为“按 UTF-8 字节加权”的启发式，
# 且 BPE token 数不会超过输入字节数。因此按 UTF-8 字节数设安全预算并留余量，
# 两套计数下都不会超限。must_happen 等列表项后端单项上限 80 token，插件写入的都是固定短句，无需再截断。
_FIELD_MAX_BYTES = 320

# 单段作者文本进入装配前的保守上限，避开 Actor 固定输入预算
_MAX_PACKAGE_FIELD = 2000
_BACKGROUND_SEPARATOR = "\n\n"


def _text(value: Any, limit: int = _MAX_PACKAGE_FIELD) -> str:
    return model.sanitize_text(value, limit, keep_newlines=True)


def _bytes(text: str) -> int:
    return len(text.encode("utf-8", "ignore"))


def _truncate_bytes(text: Any, max_bytes: int) -> str:
    """按 UTF-8 字节预算在完整字符边界处截断，避免切出半个字符。"""
    if text is None or max_bytes <= 0:
        return ""
    text = str(text)
    if _bytes(text) <= max_bytes:
        return text
    out: list[str] = []
    used = 0
    for ch in text:
        weight = _bytes(ch)
        if used + weight > max_bytes:
            break
        out.append(ch)
        used += weight
    return "".join(out).strip()


def _worldbook_constants(card: dict[str, Any]) -> list[dict[str, Any]]:
    entries = card.get("worldbook") or []
    return [e for e in entries if isinstance(e, dict) and e.get("constant")]


def _intro_background(card: dict[str, Any], snippets: list[dict[str, Any]] | None = None) -> str:
    """装配 ``intro.background``：场景 + 常驻世界书 + 话术，在字节预算内公平分配。

    场景最多占一半预算；剩余预算在其余素材块之间均分，短块用不完的余额自动流向后续块。
    这样 scenario 较长时世界书 / 话术仍能进入背景，而不是被先到先得的场景全部挤出。
    """
    scenario = _text(card.get("scenario", ""), 1200)
    rest: list[str] = []
    for entry in sorted(_worldbook_constants(card), key=lambda e: model.safe_order(e.get("order", 0))):
        content = _text(entry.get("content", ""), 1200)
        if content:
            rest.append(content)
    for snippet in snippets or []:
        if isinstance(snippet, dict):
            text = _text(snippet.get("snippet", ""), 400)
            if text:
                rest.append(text)

    budget = _FIELD_MAX_BYTES
    sep_bytes = _bytes(_BACKGROUND_SEPARATOR)
    kept: list[str] = []
    used = 0

    def _push(block: str, max_piece: int) -> None:
        nonlocal used
        piece = _truncate_bytes(block, max_piece)
        if not piece:
            return
        used += _bytes(piece) + (sep_bytes if kept else 0)
        kept.append(piece)

    if scenario:
        _push(scenario, budget // 2)
    for index, block in enumerate(rest):
        sep_cost = sep_bytes if kept else 0
        room = budget - used
        if room - sep_cost <= 0:
            break
        # 每块均分剩余预算；本块若没用完，差额会在下一轮重新均分给后续块
        _push(block, (room - sep_cost) // (len(rest) - index))
    return _BACKGROUND_SEPARATOR.join(kept) or "一段尚未展开的相遇。"


def _identity_text(card: dict[str, Any]) -> str:
    parts = [_text(card.get("personality", ""), 800), _text(card.get("description", ""), 1200)]
    joined = "；".join(p for p in parts if p) or "性格与背景待补充。"
    return _truncate_bytes(joined, _FIELD_MAX_BYTES)


def _opening_scene(card: dict[str, Any]) -> str:
    greeting = _text(
        card.get("first_mes", "") or (card.get("greetings") or [""])[0] or "",
        1200,
    )
    return _truncate_bytes(greeting or "初次见面，气氛安静而自然。", _FIELD_MAX_BYTES)


def _metric_schema() -> dict[str, Any]:
    return {
        AFFECTION_ID: {
            "name": "好感度",
            "description": "角色对玩家的好感与亲近程度。",
            "min": 0,
            "max": 100,
            "initial": 50,
            "visibility": "hidden",
            "relationship_effect": "positive",
            "per_turn_limit": {"increase": _TURN_LIMIT, "decrease": _TURN_LIMIT},
            "increase_criteria": ["玩家真诚回应、信守承诺"],
            "decrease_criteria": ["玩家冷落、敷衍或故意说谎"],
            "bands": [
                {"min": 0, "max": 39, "label": "生疏"},
                {"min": 40, "max": 69, "label": "熟悉"},
                {"min": 70, "max": 100, "label": "信赖"},
            ],
        }
    }


def _route_gate(
    gate_id: str,
    target: str,
    op: str,
    value: int,
    priority: int,
    reason: str,
) -> dict[str, Any]:
    return {
        "id": gate_id,
        "target_node_id": target,
        "priority": priority,
        "conditions": {
            "all": [
                {
                    "type": "metric_compare",
                    "metric": AFFECTION_ID,
                    "op": op,
                    "value": value,
                }
            ]
        },
        "transition_contract": {
            "reason": reason,
            "must_deliver": ["自然交代当前关系走向"],
            "must_preserve": ["保留此前已经发生的互动与约定"],
            "tone": "克制",
        },
    }


def _ending_beat(title: str, situation: str) -> dict[str, Any]:
    return {
        "summary": f"{title}的一幕落下。",
        "must_happen": ["收束当前关系走向，给出明确结局落点"],
        "must_not_happen": [],
        "catgirl_situation": situation,
        "transition_goal": "自然收束这段演绎，不强行开启新情节。",
    }


def story_id_for_card(card_id: str) -> str:
    """送入剧场时由角色卡 id 派生的剧本 id：``tv_<card_id>``，并按后端 id 上限截断。

    反导入需要反查「这条剧本是不是某张卡自己送出去的」，派生口径只能有一处，
    两边各写一份 ``f"tv_..."[:128]`` 早晚会漂。
    """
    return f"tv_{str(card_id or '').strip()}"[:128]


def build_numeric_package(
    card: dict[str, Any],
    snippets: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """把一张 ST 角色卡装配为可导入剧场的 Numeric v2.2 剧本包。

    :param card: 插件私有库中的角色卡 dict（见 ``tavern_model.make_card``）。
    :param snippets: 可选话术片段列表，汇入背景作为身份/开场素材。
    :raises ValueError: 入参不是对象。
    """
    if not isinstance(card, dict):
        raise ValueError("card 必须是对象")

    name = _text(card.get("name", ""), model.MAX_NAME) or "无名角色"
    card_id = str(card.get("id") or "").strip() or model.new_id()
    story_id = story_id_for_card(card_id)

    identity = _identity_text(card)
    background = _intro_background(card, snippets)
    opening = _opening_scene(card)

    # 猫娘身份需带“角色名，”前缀，身份主体要为前缀预留字节预算。
    prefix = f"{name}，"
    prefix_bytes = len(prefix.encode("utf-8", "ignore"))
    identity_body = _truncate_bytes(identity, _FIELD_MAX_BYTES - prefix_bytes)
    catgirl_identity = prefix + identity_body

    return {
        "schema": STORY_SCHEMA,
        "meta": {
            "story_id": story_id,
            "title": name,
            "author": _text(card.get("creator", ""), model.MAX_LABEL) or "neko_tavern",
            "revision": "draft_1",
            "language": "zh-CN",
            "contract_version": CONTRACT_VERSION,
        },
        "intro": {
            "background": background,
            "player_identity": "玩家，与角色初次相遇的另一方。",
            "catgirl_identity": catgirl_identity,
        },
        "characters": {},
        "catgirl_binding": {
            "source": "runtime.current_catgirl",
            "role_overlay": identity,
        },
        "metric_schema": _metric_schema(),
        "initial_state": {"metrics": {AFFECTION_ID: 50}, "player_address_known": False},
        "start_node_id": "start",
        "nodes": [
            {
                "id": "start",
                "type": "start",
                "chapter": name,
                "min_turns": 2,
                "recommended_turns": 4,
                "story_beat": {
                    "summary": opening,
                    "must_happen": ["以第一人称自然回应玩家，保持角色身份一致"],
                    "must_not_happen": [],
                    "catgirl_situation": "她正在与玩家初次相处，逐步了解对方。",
                    "transition_goal": "让关系在互动中自然推进，落到相应结局。",
                },
                "route_gates": [
                    _route_gate(
                        "to_warm", "ending_warm", ">=", _WARM_THRESHOLD, 20,
                        "好感度达到较高水平，关系走向亲近。",
                    ),
                    _route_gate(
                        "to_cool", "ending_cool", "<", _WARM_THRESHOLD, 10,
                        "好感度仍偏低，关系保持距离。",
                    ),
                ],
            },
            {
                "id": "ending_warm",
                "type": "ending",
                "chapter": "结局",
                "story_beat": _ending_beat("关系升温", "她愿意为未来继续与玩家相处留出位置。"),
                "route_gates": [],
                "terminal": True,
                "ending_id": "warm",
            },
            {
                "id": "ending_cool",
                "type": "ending",
                "chapter": "结局",
                "story_beat": _ending_beat("保持距离", "她接受暂时保持距离的安排。"),
                "route_gates": [],
                "terminal": True,
                "ending_id": "cool",
            },
        ],
        "endings": [
            {"id": "warm", "title": "关系升温", "summary": "角色与玩家的关系走向亲近。", "terminal": True},
            {"id": "cool", "title": "保持距离", "summary": "角色与玩家保持适当距离。", "terminal": True},
        ],
    }


def summarize_story(story: dict[str, Any]) -> dict[str, Any]:
    """从剧场 stories 列表项抽取面板展示所需的标题与角色身份（反向读取用）。"""
    if not isinstance(story, dict):
        return {}
    intro = story.get("intro") or {}
    display = story.get("display_intro") or {}
    return {
        "story_id": str(story.get("story_id") or ""),
        "title": str(story.get("title") or ""),
        "author": str(story.get("author") or ""),
        "memory_only": bool(story.get("memory_only")),
        "background": display.get("background") or intro.get("background") or "",
        "catgirl_identity": display.get("catgirl_identity") or intro.get("catgirl_identity") or "",
        "player_identity": display.get("player_identity") or intro.get("player_identity") or "",
    }


def story_to_card_fields(summary: dict[str, Any]) -> dict[str, Any]:
    """剧场剧本摘要 → 内部卡字段（反向导入到插件角色卡用）。

    映射约定：``title``→name、``background``→description、
    ``catgirl_identity``→personality、``player_identity``→scenario、``author``→creator；
    开场白 / 示例对话剧场侧没有对应内容，留空由面板补填。
    """
    if not isinstance(summary, dict):
        return {}
    return {
        "name": str(summary.get("title") or ""),
        "description": str(summary.get("background") or ""),
        "personality": str(summary.get("catgirl_identity") or ""),
        "scenario": str(summary.get("player_identity") or ""),
        "creator": str(summary.get("author") or ""),
        "tags": ["剧场导入"],
    }
