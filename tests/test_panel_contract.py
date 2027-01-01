"""面板源码级契约守卫。

``panel.tsx`` 没有 jsdom / React harness，行为测不起来；但 0.2.18 复审发现的四处回归
（动作按钮成功后不刷新、忙碌态所有行共用一槽、关闭登台后仍按失效角色重读、未读名单就发空角色）
都是**删掉/改坏一行源码就会重现**的，用文本断言守住这几条，比没有守卫强：
断言失败即说明有人动了这条契约。
"""

from __future__ import annotations

from pathlib import Path

PANEL = Path(__file__).resolve().parents[1] / "neko_tavern" / "ui" / "panel.tsx"


def _panel_text() -> str:
    return PANEL.read_text(encoding="utf-8")


def _action_btn_body() -> str:
    text = _panel_text()
    start = text.index("const actionBtn = (")
    end = text.index("const [tab, setTab]", start)
    return text[start:end]


def test_action_button_refreshes_host_state_before_on_result() -> None:
    """自绘按钮必须自己 api.refresh()，否则后端已落库、界面还是旧的。"""
    body = _action_btn_body()
    assert "props.api.refresh()" in body
    assert body.index("await callAction(") < body.index("props.api.refresh()")
    # 刷新要在 onResult 之前：onResult 里有读列表/回填表单的回调
    assert body.index("props.api.refresh()") < body.index("opts.onResult?.(res)")


def test_action_button_busy_state_is_per_slot_collection() -> None:
    body = _action_btn_body()
    assert "btnBusy.includes(slot)" in body
    assert "prev.filter((item: string) => item !== slot)" in body


def test_row_action_slots_carry_row_id() -> None:
    """列表行的按钮各占一槽，否则删一张卡所有行一起「处理中…」。"""
    text = _panel_text()
    for slot, key in (
        ("cards.activate", "c.id"),
        ("cards.delete", "c.id"),
        ("session.note_del", "n.id"),
        ("snippets.delete", "s.id"),
    ):
        assert f"`{slot}:${{{key}}}`" in text, slot


def test_close_cast_reloads_as_current_character() -> None:
    """关闭登台后重读必须显式传空串；沿用旧闭包里的 readValue 会按失效角色读，直接 409。"""
    assert 'loadTheaterStories(enabled ? undefined : "")' in _panel_text()


def test_apply_cast_refuses_empty_pick_from_apply_button() -> None:
    """「应用」在没读到名单时不能发空角色：宿主开关若本来开着并选了人，会被这一发清空。"""
    text = _panel_text()
    assert "pick === undefined && !castPickValue" in text
    # 「开启开关」只在确认开关是关的之后才出现
    assert "{castInfo && castInfo.supported !== false && !castInfo.enabled && (" in text
