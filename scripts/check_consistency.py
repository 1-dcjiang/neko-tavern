"""仓库一致性校验：清单字段、产物路径、i18n 键、版本与设置键对齐。

仅用 Python 标准库；CI 与本地均可执行：

    python scripts/check_consistency.py
"""

from __future__ import annotations

import ast
import json
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "neko_tavern"

failures: list[str] = []


def check(cond: bool, message: str) -> None:
    if not cond:
        failures.append(message)


def flatten(prefix: str, node: object, out: set[str]) -> None:
    if isinstance(node, dict):
        for key, value in node.items():
            flatten(f"{prefix}.{key}" if prefix else str(key), value, out)
    else:
        out.add(prefix)
        if isinstance(node, str) and not node.strip():
            failures.append(f"i18n 键为空文案：{prefix}")


def main() -> int:
    manifest = tomllib.loads((PKG / "plugin.toml").read_text(encoding="utf-8"))
    plugin = manifest.get("plugin", {})
    settings = manifest.get("settings", {})

    # 版本对齐
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    check(
        pyproject.get("project", {}).get("version") == plugin.get("version"),
        f"版本不一致：plugin.toml={plugin.get('version')} "
        f"pyproject={pyproject.get('project', {}).get('version')}",
    )

    # entry 形态：plugin.plugins.<id>:<Class>
    plugin_id = plugin.get("id", "")
    entry = plugin.get("entry", "")
    m = re.fullmatch(r"plugin\.plugins\.([a-z0-9_]+):([A-Za-z0-9_]+)", entry)
    check(bool(m), f"entry 形态非法：{entry}")
    if m:
        check(m.group(1) == plugin_id, f"entry 包名 {m.group(1)} 与 id {plugin_id} 不一致")
    check((PKG / "__init__.py").is_file(), "缺少 neko_tavern/__init__.py")

    # UI / 指南产物路径
    for panel in plugin.get("ui", {}).get("panel", []):
        entry_path = panel.get("entry", "")
        check((PKG / entry_path).is_file(), f"面板产物缺失：{entry_path}")
    for guide in plugin.get("ui", {}).get("guide", []):
        guide_path = guide.get("entry", "")
        check((PKG / guide_path).is_file(), f"指南产物缺失：{guide_path}")

    # i18n 双语键一致
    locale_dir = PKG / plugin.get("i18n", {}).get("locales_dir", "i18n")
    locales: dict[str, set[str]] = {}
    for locale_file in sorted(locale_dir.glob("*.json")):
        data = json.loads(locale_file.read_text(encoding="utf-8"))
        keys: set[str] = set()
        flatten("", data, keys)
        locales[locale_file.stem] = keys
    check(len(locales) >= 2, "i18n 至少需要两个语言文件")
    if len(locales) >= 2:
        base = next(iter(locales.values()))
        for name, keys in locales.items():
            check(keys == base, f"i18n 键与基准不一致：{name} 缺 {base - keys}，多 {keys - base}")

    # 代码中 tr("...") 引用的键必须在每个语言文件里存在（否则运行时静默回退到 default）
    init_text = (PKG / "__init__.py").read_text(encoding="utf-8")
    referenced = set(re.findall(r'\btr\(\s*"([^"]+)"', init_text))
    for name, keys in locales.items():
        missing = sorted(referenced - keys)
        check(not missing, f"{name} 缺少代码引用的 i18n 键：{missing}")

    # 每个 @plugin_entry(id=...) 都应有对应的 entry.<id>.name / .description 键
    entry_ids = re.findall(r'@plugin_entry\(\s*id="([^"]+)"', init_text)
    for entry_id in entry_ids:
        for suffix in ("name", "description"):
            check(f"entry.{entry_id}.{suffix}" in referenced,
                  f"入口 {entry_id} 未通过 tr() 引用 entry.{entry_id}.{suffix}")

    # 装饰器契约（AST）：@ui.action 必须叠 @plugin_entry 且 id 一致；入口 id 唯一且形态合法
    seen_ids: set[str] = set()
    for node in ast.walk(ast.parse(init_text)):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        decs: dict[str, ast.Call] = {}
        for dec in node.decorator_list:
            if not isinstance(dec, ast.Call):
                continue
            if isinstance(dec.func, ast.Attribute) and dec.func.attr in ("action", "context"):
                decs[dec.func.attr] = dec
            elif isinstance(dec.func, ast.Name) and dec.func.id == "plugin_entry":
                decs["plugin_entry"] = dec

        def _dec_id(call: ast.Call) -> str | None:
            for kw in call.keywords:
                if kw.arg == "id" and isinstance(kw.value, ast.Constant):
                    return str(kw.value.value)
            return None

        if "action" in decs and "plugin_entry" not in decs:
            failures.append(f"{node.name}: @ui.action 未叠加 @plugin_entry，宿主不会注册该入口")
        if "context" in decs and "plugin_entry" not in decs:
            # context 由 @ui.context 单独注册，属正常形态；但 id 必须在面板声明里
            ctx_id = _dec_id(decs["context"])
            panels = plugin.get("ui", {}).get("panel", [])
            check(any(p.get("context") == ctx_id for p in panels),
                  f"{node.name}: @ui.context id={ctx_id} 未被任何 [[plugin.ui.panel]] 引用")
        if "action" in decs and "plugin_entry" in decs:
            action_id = _dec_id(decs["action"])
            entry_id = _dec_id(decs["plugin_entry"])
            check(action_id is not None, f"{node.name}: @ui.action 缺少显式 id")
            check(action_id == entry_id,
                  f"{node.name}: @ui.action id={action_id} 与 @plugin_entry id={entry_id} 不一致")
        if "plugin_entry" in decs:
            entry_id = _dec_id(decs["plugin_entry"])
            check(bool(entry_id) and re.fullmatch(r"[a-z][a-z0-9_]*", entry_id or "") is not None,
                  f"{node.name}: 入口 id 非法：{entry_id}")
            check(entry_id not in seen_ids, f"入口 id 重复：{entry_id}")
            seen_ids.add(entry_id or "")

    # 设置键对齐：plugin.toml [settings] 与 __init__.py DEFAULT_SETTINGS
    match = re.search(r"DEFAULT_SETTINGS:\s*dict\[str, Any\]\s*=\s*\{(.*?)\}", init_text, re.S)
    check(bool(match), "未能从 __init__.py 解析 DEFAULT_SETTINGS")
    default_keys: set[str] = set()
    if match:
        default_keys = set(re.findall(r'"([^"]+)":', match.group(1)))
    check(set(settings) == default_keys,
          f"设置键不一致：plugin.toml={sorted(settings)} 源码={sorted(default_keys)}")

    if failures:
        print("一致性校验失败：")
        for item in failures:
            print(f"  - {item}")
        return 1
    print("一致性校验通过。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
