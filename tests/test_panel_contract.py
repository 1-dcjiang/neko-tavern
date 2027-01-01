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
    """自绘按钮必须自己刷新宿主上下文，否则后端已落库、界面还是旧的。"""
    body = _action_btn_body()
    assert "await refreshPanel()" in body
    assert "props.api.refresh()" not in body
    assert body.index("await callAction(") < body.index("await refreshPanel()")
    # 刷新要在 onResult 之前：onResult 里有读列表/回填表单的回调
    assert body.index("await refreshPanel()") < body.index("opts.onResult?.(res)")


def test_host_refresh_is_best_effort_not_fatal() -> None:
    """刷新失败不能把「动作成功」判成失败：宿主桥接抛异常（postMessage 无法克隆对象）时
    动作其实已经落库，旧代码会把这段英文 DOMException 直接显示成保存失败。"""
    text = _panel_text()
    # 全文件只有一处直连 api.refresh()，且被 refreshPanel 的 try/catch 包住
    assert text.count("props.api.refresh()") == 1
    start = text.index("const refreshPanel = async")
    end = text.index("const retryAction = (action: HostedAction)", start)
    body = text[start:end]
    assert "await props.api.refresh()" in body
    assert body.index("try {") < body.index("await props.api.refresh()") < body.index("} catch (err)")
    assert 'return ""' in body and "describeBridgeError(err)" in body
    # 刷新告警单独提一句，不覆盖动作结果
    assert "if (refreshWarn) setBtnError(() => ({ slot, msg: refreshWarn }))" in text


def test_saved_message_survives_refresh_failure() -> None:
    """摘要/导入都已落库：刷新失败只能追加一句告警，不能把成功文案换成报错。"""
    text = _panel_text()
    assert "const refreshWarn = await refreshPanel()" in text
    assert "`关系摘要已保存到私有档案。（${refreshWarn}）`" in text
    assert "`${done}（${refreshWarn}）`" in text
    # 不再把宿主异常原样摊在面板上
    assert "err instanceof Error ? err.message" not in text


def test_bridge_errors_are_translated() -> None:
    """宿主桥接的英文异常要翻成可读中文，并提示「动作可能已保存」。"""
    text = _panel_text()
    start = text.index("const describeBridgeError = (err: unknown): string =>")
    end = text.index("const refreshPanel = async", start)
    body = text[start:end]
    assert "/could not be cloned/i.test(raw)" in body
    assert "/Hosted surface request timed out/i.test(raw)" in body
    assert "动作可能已经保存" in body
    # 面板里所有 catch 都走这个翻译层
    assert text.count("describeBridgeError(") >= 8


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
