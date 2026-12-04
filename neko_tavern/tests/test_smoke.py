"""市场 CI 冒烟测试。

市场发布流水线会把本目录挂载到一份 N.E.K.O 源码树的 ``plugin/plugins/neko_tavern``
下再运行 pytest，此时插件包以 ``plugin.plugins.neko_tavern`` 的名字被导入；在本仓库
根目录运行时则以 ``neko_tavern`` 被导入。两种布局都接受；宿主 SDK 不可导入的环境
（未安装 N.E.K.O 的裸检出）下跳过导入类检查，而不是报错。

在本仓库里请通过默认入口运行（``python -m pytest -q``）：仓库采用 importlib 导入模式，
收集本目录时会先导入插件包，依赖根目录 ``tests/conftest.py`` 注入的假 SDK。
"""

from __future__ import annotations

import importlib
import json
import re
import tomllib
from pathlib import Path

import pytest

PLUGIN_ID = "neko_tavern"
ENTRY_CLASS = "NekoTavernPlugin"

ROOT = Path(__file__).resolve().parents[1]


def _load_package():
    """按两种布局依次尝试导入插件包；都找不到时返回 None。"""
    for candidate in (f"plugin.plugins.{PLUGIN_ID}", PLUGIN_ID):
        try:
            return importlib.import_module(candidate)
        except ModuleNotFoundError:
            continue
    return None


def _manifest() -> dict:
    return tomllib.loads((ROOT / "plugin.toml").read_text(encoding="utf-8"))


def test_plugin_manifest_matches_package() -> None:
    plugin = _manifest()["plugin"]
    assert plugin["id"] == PLUGIN_ID
    # 市场要求标签与 plugin.toml 版本一致，版本必须是三段语义化版本号。
    assert re.fullmatch(r"\d+\.\d+\.\d+(-[0-9A-Za-z.-]+)?", plugin["version"])
    assert plugin["entry"] == f"plugin.plugins.{PLUGIN_ID}:{ENTRY_CLASS}"
    assert (ROOT / "__init__.py").is_file()


def test_runtime_resources_are_packaged() -> None:
    """入口在运行时按 __file__ 相对路径读取的资源必须随包存在。"""
    for relative in (
        "ui/panel.tsx",
        "docs/guide.md",
        "config.example.toml",
        "i18n/zh-CN.json",
        "i18n/en.json",
    ):
        assert (ROOT / relative).is_file(), relative
    for relative in ("i18n/zh-CN.json", "i18n/en.json"):
        data = json.loads((ROOT / relative).read_text(encoding="utf-8"))
        assert isinstance(data, dict) and data, relative


def test_entry_class_is_importable() -> None:
    package = _load_package()
    if package is None:
        pytest.skip("宿主 SDK 在当前环境不可导入，跳过插件包导入检查")
    assert getattr(package, ENTRY_CLASS, None) is not None
