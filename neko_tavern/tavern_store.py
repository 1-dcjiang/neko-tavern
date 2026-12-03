"""纯仓库层：在普通 dict 上做角色卡 / 会话档案 / 话术片段 CRUD。

不依赖 SDK；插件入口把这里的结果翻译成 Ok/Err。
"""

from __future__ import annotations

from typing import Any

from . import tavern_model as model


class StoreError(Exception):
    """仓库层业务错误，message 可直接展示给调用方。"""


class TavernStore:
    def __init__(self, data: dict[str, Any] | None = None) -> None:
        self._d: dict[str, Any] = self._repair(data or {})

    # ── 基础 ──────────────────────────────────────────────────────────────

    @staticmethod
    def empty() -> dict[str, Any]:
        return {"active_card_id": None, "cards": [], "snippets": []}

    @classmethod
    def _repair(cls, data: dict[str, Any]) -> dict[str, Any]:
        state = cls.empty()
        if not isinstance(data, dict):
            return state
        state["active_card_id"] = data.get("active_card_id") or None
        cards = data.get("cards")
        state["cards"] = cards if isinstance(cards, list) else []
        snippets = data.get("snippets")
        state["snippets"] = snippets if isinstance(snippets, list) else []
        return state

    def dump(self) -> dict[str, Any]:
        return self._d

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
        card = self.get_card(card_id)
        self._d["cards"].remove(card)
        if self._d.get("active_card_id") == card_id:
            remaining = self._d["cards"]
            self._d["active_card_id"] = remaining[0]["id"] if remaining else None
        # 解绑挂在该卡上的话术
        self._d["snippets"] = [
            s for s in self._d["snippets"] if s.get("card_id") != card_id
        ]

    def activate(self, card_id: str) -> dict[str, Any]:
        card = self.get_card(card_id)
        self._d["active_card_id"] = card["id"]
        return card

    # ── 会话档案 ──────────────────────────────────────────────────────────

    def _session(self, card: dict[str, Any]) -> dict[str, Any]:
        sess = card.setdefault("session", model._empty_session())
        if not isinstance(sess, dict):
            sess = model._empty_session()
            card["session"] = sess
        sess.setdefault("notes", [])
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
        for note in sess["notes"]:
            if note.get("id") == note_id:
                sess["notes"].remove(note)
                sess["updated_at"] = model.now_ts()
                return
        raise StoreError(f"备注不存在：{note_id}")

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
        for snippet in self._d["snippets"]:
            if snippet.get("id") == snippet_id:
                self._d["snippets"].remove(snippet)
                return
        raise StoreError(f"话术片段不存在：{snippet_id}")
