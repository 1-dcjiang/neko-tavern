"""纯仓库层：在普通 dict 上做角色卡 / 会话档案 / 话术片段 CRUD。

不依赖 SDK；插件入口把这里的结果翻译成 Ok/Err。
"""

from __future__ import annotations

from typing import Any

from . import tavern_model as model


class StoreError(Exception):
    """仓库层业务错误，message 可直接展示给调用方。"""


def _repair_note(note: dict[str, Any]) -> dict[str, Any]:
    """备注条目字段归一：id 缺失时补发，text / tag / pinned / created_at 统一成预期类型。

    面板按 id 渲染与删除备注，text 为非字符串时面板渲染、人设装配都会拼接出脏值或直接抛错。
    """
    note_id = str(note.get("id") or "").strip()
    note["id"] = note_id or model.new_id()
    note["text"] = note["text"] if isinstance(note.get("text"), str) else str(note.get("text") or "")
    note["tag"] = model.sanitize_tag(note.get("tag"))
    note["pinned"] = bool(note.get("pinned"))
    created = note.get("created_at")
    note["created_at"] = created if isinstance(created, int) and not isinstance(created, bool) else model.now_ts()
    return note


def _ensure_card_shape(card: Any, seen_ids: set[str]) -> dict[str, Any] | None:
    """修复单张卡片的最小结构；无法修复（非对象 / 无 id / id 重复）则丢弃。"""
    if not isinstance(card, dict):
        return None
    card_id = str(card.get("id") or "").strip()
    if not card_id or card_id in seen_ids:
        return None
    seen_ids.add(card_id)
    card["id"] = card_id
    for key in ("name", "description", "personality", "scenario", "first_mes",
                "mes_example", "system_prompt", "post_history_instructions"):
        if not isinstance(card.get(key), str):
            card[key] = ""
    for key in ("tags", "greetings", "worldbook"):
        if not isinstance(card.get(key), list):
            card[key] = []
    # 元素类型过滤：tags/greetings 只留字符串，worldbook 只留 dict，
    # 避免旧存档或手改数据里的脏元素在装配 / 搜索时抛 AttributeError / TypeError。
    card["tags"] = [t for t in card["tags"] if isinstance(t, str)]
    card["greetings"] = [g for g in card["greetings"] if isinstance(g, str)]
    # 世界书条目内部字段也要归一（order / keys / constant）：写入路径已归一，
    # 但手改或旧版本写入的状态可能带着 "order": "5" 这类脏值，排序时会抛 TypeError。
    card["worldbook"] = [
        model.repair_world_entry(w) for w in card["worldbook"] if isinstance(w, dict)
    ]
    session = card.get("session")
    if not isinstance(session, dict):
        session = model._empty_session()
    raw_notes = session.get("notes")
    if not isinstance(raw_notes, list):
        raw_notes = []
    session["notes"] = [_repair_note(n) for n in raw_notes if isinstance(n, dict)]
    session["affection"] = model.clamp_affection(session.get("affection", 0))
    # summary 原先只 setdefault 不做类型归一：手改成数字 / 列表后，面板渲染与人设装配都会拼接出脏值。
    if not isinstance(session.get("summary"), str):
        session["summary"] = ""
    session.setdefault("updated_at", model.now_ts())
    card["session"] = session
    return card


def _ensure_snippet_shape(snippet: Any, seen_ids: set[str]) -> dict[str, Any] | None:
    if not isinstance(snippet, dict):
        return None
    snippet_id = str(snippet.get("id") or "").strip()
    if not snippet_id or snippet_id in seen_ids:
        return None
    seen_ids.add(snippet_id)
    snippet["id"] = snippet_id
    snippet["label"] = str(snippet.get("label") or "")
    snippet["snippet"] = str(snippet.get("snippet") or "")
    snippet["card_id"] = snippet.get("card_id") or None
    return snippet


class TavernStore:
    def __init__(self, data: dict[str, Any] | None = None) -> None:
        self._d: dict[str, Any] = self._repair(data)

    # ── 基础 ──────────────────────────────────────────────────────────────

    @staticmethod
    def empty() -> dict[str, Any]:
        return {"active_card_id": None, "cards": [], "snippets": [], "theater_links": {}}

    @classmethod
    def _repair(cls, data: dict[str, Any] | None) -> dict[str, Any]:
        """容错修复持久化状态：丢弃损坏条目、修正字段类型、清理失效引用。"""
        state = cls.empty()
        if not isinstance(data, dict):
            return state
        seen_card_ids: set[str] = set()
        cards = data.get("cards")
        state["cards"] = [
            card for card in (
                _ensure_card_shape(c, seen_card_ids) for c in (cards if isinstance(cards, list) else [])
            ) if card is not None
        ]
        seen_snippet_ids: set[str] = set()
        snippets = data.get("snippets")
        state["snippets"] = [
            snippet for snippet in (
                _ensure_snippet_shape(s, seen_snippet_ids)
                for s in (snippets if isinstance(snippets, list) else [])
            ) if snippet is not None
        ]
        # 激活引用必须指向存在的卡片；话术绑定必须指向存在的卡片，否则降级为全局话术
        valid_ids = {c["id"] for c in state["cards"]}
        active_id = data.get("active_card_id")
        state["active_card_id"] = active_id if active_id in valid_ids else None
        for snippet in state["snippets"]:
            if snippet["card_id"] is not None and snippet["card_id"] not in valid_ids:
                snippet["card_id"] = None
        # 剧场映射：只保留挂在现存卡片上、且值为合法对象（含 story_id）的条目。
        # 值若是字符串等脏数据，面板上下文每次刷新都会在 .get("story_id") 处崩溃，整个面板不可用。
        raw_links = data.get("theater_links")
        # 一张卡可以先后挂多个剧本（导入后再送入别的剧本不该顶掉旧映射）：
        # 值统一收成「映射列表」，旧的单条 dict 就地迁移成单元素列表，重复 story_id 去重。
        links: dict[str, list[dict[str, Any]]] = {}
        for key, value in (raw_links.items() if isinstance(raw_links, dict) else []):
            kept: list[dict[str, Any]] = []
            seen_stories: set[str] = set()
            for row in (value if isinstance(value, list) else [value]):
                story_id = str(row.get("story_id") or "").strip() if isinstance(row, dict) else ""
                if key not in valid_ids or not story_id or story_id in seen_stories:
                    continue
                seen_stories.add(story_id)
                raw_ts = row.get("updated_at")
                kept.append({
                    "card_id": key,
                    "story_id": story_id,
                    "title": str(row.get("title") or "").strip(),
                    "updated_at": raw_ts if isinstance(raw_ts, int) and not isinstance(raw_ts, bool)
                    else model.now_ts(),
                })
            if kept:
                links[key] = kept
        state["theater_links"] = links
        return state

    def dump(self) -> dict[str, Any]:
        return self._d

    def active_card_id(self) -> str | None:
        return self._d.get("active_card_id")

    # ── 角色卡 ────────────────────────────────────────────────────────────

    def list_cards(self) -> list[dict[str, Any]]:
        return list(self._d["cards"])

    def get_card(self, card_id: str) -> dict[str, Any]:
        for card in self._d["cards"]:
            if card.get("id") == card_id:
                return card
        raise StoreError(f"角色卡不存在：{card_id}")

    def active_card(self) -> dict[str, Any] | None:
        active_id = self._d.get("active_card_id")
        if not active_id:
            return None
        for card in self._d["cards"]:
            if card.get("id") == active_id:
                return card
        return None

    def add_card(self, card: dict[str, Any], max_cards: int) -> dict[str, Any]:
        if len(self._d["cards"]) >= max_cards:
            raise StoreError(f"角色卡数量已达上限 {max_cards}，请先删除不需要的卡片")
        self._d["cards"].append(card)
        if not self._d.get("active_card_id"):
            self._d["active_card_id"] = card["id"]
        return card

    def update_card(self, card_id: str, fields: dict[str, Any]) -> dict[str, Any]:
        card = self.get_card(card_id)
        model.update_card_fields(card, fields)
        return card

    def delete_card(self, card_id: str) -> None:
        self.get_card(card_id)  # 不存在时抛 StoreError
        self._d["cards"] = [c for c in self._d["cards"] if c.get("id") != card_id]
        if self._d.get("active_card_id") == card_id:
            remaining = self._d["cards"]
            self._d["active_card_id"] = remaining[0]["id"] if remaining else None
        # 解绑挂在该卡上的话术：降级为全局话术，不静默丢失内容
        for snippet in self._d["snippets"]:
            if snippet.get("card_id") == card_id:
                snippet["card_id"] = None
        # 清理该卡的剧场映射（剧场剧本包由后端独立保管，不在此删除）
        self._d.setdefault("theater_links", {}).pop(card_id, None)

    def activate(self, card_id: str) -> dict[str, Any]:
        card = self.get_card(card_id)
        self._d["active_card_id"] = card["id"]
        return card

    # ── 会话档案 ──────────────────────────────────────────────────────────

    @staticmethod
    def _session(card: dict[str, Any]) -> dict[str, Any]:
        sess = card.setdefault("session", model._empty_session())
        if not isinstance(sess, dict):
            sess = model._empty_session()
            card["session"] = sess
        if not isinstance(sess.get("notes"), list):
            sess["notes"] = []
        sess.setdefault("affection", 0)
        sess.setdefault("summary", "")
        return sess

    def add_note(self, card_id: str, note: dict[str, Any], max_notes: int) -> dict[str, Any]:
        card = self.get_card(card_id)
        sess = self._session(card)
        if len(sess["notes"]) >= max_notes:
            raise StoreError(f"该角色档案备注已达上限 {max_notes} 条")
        sess["notes"].append(note)
        sess["updated_at"] = model.now_ts()
        return note

    def delete_note(self, card_id: str, note_id: str) -> None:
        card = self.get_card(card_id)
        sess = self._session(card)
        before = len(sess["notes"])
        sess["notes"] = [n for n in sess["notes"] if n.get("id") != note_id]
        if len(sess["notes"]) == before:
            raise StoreError(f"备注不存在：{note_id}")
        sess["updated_at"] = model.now_ts()

    def set_affection(self, card_id: str, value: int) -> dict[str, Any]:
        card = self.get_card(card_id)
        sess = self._session(card)
        sess["affection"] = model.clamp_affection(value)
        sess["updated_at"] = model.now_ts()
        return sess

    def set_summary(self, card_id: str, summary: str) -> dict[str, Any]:
        card = self.get_card(card_id)
        sess = self._session(card)
        sess["summary"] = model.sanitize_text(summary, model.MAX_DESCRIPTION)
        sess["updated_at"] = model.now_ts()
        return sess

    # ── 话术片段 ──────────────────────────────────────────────────────────

    def list_snippets(self, card_id: str | None = None) -> list[dict[str, Any]]:
        if card_id is None:
            return list(self._d["snippets"])
        return [s for s in self._d["snippets"] if s.get("card_id") == card_id]

    def add_snippet(self, snippet: dict[str, Any], max_snippets: int) -> dict[str, Any]:
        if len(self._d["snippets"]) >= max_snippets:
            raise StoreError(f"话术片段数量已达上限 {max_snippets}")
        self._d["snippets"].append(snippet)
        return snippet

    def delete_snippet(self, snippet_id: str) -> None:
        before = len(self._d["snippets"])
        self._d["snippets"] = [s for s in self._d["snippets"] if s.get("id") != snippet_id]
        if len(self._d["snippets"]) == before:
            raise StoreError(f"话术片段不存在：{snippet_id}")

    # ── 剧场映射 ──────────────────────────────────────────────────────────

    def theater_links(self) -> dict[str, list[dict[str, Any]]]:
        """卡片 id → 该卡挂过的剧本映射列表（按送入先后排列，最后一条是最近送入的）。"""
        return {
            card_id: [dict(row) for row in rows]
            for card_id, rows in (self._d.get("theater_links") or {}).items()
            if isinstance(rows, list) and rows
        }

    def iter_theater_links(self) -> list[dict[str, Any]]:
        """扁平化全部映射（每条都带 card_id），供反导入按 story_id 反查。"""
        rows: list[dict[str, Any]] = []
        for card_id, links in self.theater_links().items():
            for link in links:
                link["card_id"] = card_id
                rows.append(link)
        return rows

    def theater_link(self, card_id: str) -> dict[str, Any] | None:
        """该卡最近一次送入的剧本映射；面板直达链接与导入回显都用它。"""
        links = (self._d.get("theater_links") or {}).get(card_id) or []
        return dict(links[-1]) if isinstance(links, list) and links else None

    def clear_theater_link(self, card_id: str, story_id: str = "") -> None:
        """清剧场映射：给了 story_id 只删这条，否则删该卡全部映射。

        剧本包由后端独立保管，这里只清插件侧映射。
        """
        links = self._d.get("theater_links") or {}
        if not story_id:
            links.pop(card_id, None)
            return
        kept = [row for row in (links.get(card_id) or []) if row.get("story_id") != story_id]
        if kept:
            links[card_id] = kept
        else:
            links.pop(card_id, None)

    def upsert_theater_link(self, card_id: str, story_id: str, title: str) -> dict[str, Any]:
        """按 story_id 追加或刷新映射，不顶掉该卡之前的其它剧本。"""
        links = self._d.setdefault("theater_links", {})
        rows = links.get(card_id)
        if not isinstance(rows, list):
            rows = []
        link = {
            "card_id": card_id,
            "story_id": story_id,
            "title": title,
            "updated_at": model.now_ts(),
        }
        for index, row in enumerate(rows):
            if row.get("story_id") == story_id:
                rows[index] = link
                break
        else:
            rows.append(link)
        links[card_id] = rows
        return link
