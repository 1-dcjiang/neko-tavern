"""测试夹具：注入假 SDK，让插件包在无宿主环境下可导入。

插件入口依赖 plugin.sdk.plugin，真实 SDK 只存在于 N.E.K.O 进程内；
这里在导入包之前把三个模块塞进 sys.modules，并把源码根目录注册成固定包名
`neko_tavern`，不要求检出目录与包名同名。
"""

from __future__ import annotations

import sys
import types
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PLUGIN_DIR = PROJECT_ROOT / "neko_tavern"


class _SdkError(Exception):
    def __init__(self, message: str = "") -> None:
        self.message = message
        super().__init__(message)


class _Result:
    def __init__(self, value=None, error=None) -> None:
        self.value = value
        self.error = error

    @property
    def ok(self) -> bool:
        return self.error is None

    def __repr__(self) -> str:
        return f"_Result(ok={self.ok}, value={self.value!r}, error={self.error!r})"


def _decorator_factory(**_kwargs):
    def wrap(func):
        return func

    return wrap


class _Ui:
    action = staticmethod(_decorator_factory)
    context = staticmethod(_decorator_factory)


class _FakePluginBase:
    def __init__(self, ctx=None) -> None:
        self.ctx = ctx
        self.list_actions: list[dict] = []

    def set_list_actions(self, actions) -> None:
        self.list_actions = list(actions or [])


def _host_plugin_package_dirs() -> list[str]:
    """挂进宿主 plugin/plugins 后测试会被导入成 plugin.plugins.neko_tavern.*；
    独立源码树找不到宿主 plugin 包时返回空表保持隔离。"""
    for base in Path(__file__).resolve().parents[:4]:
        if (base / "plugins").is_dir() and (base / "sdk").is_dir():
            return [str(base)]
    return []


def _install_fake_sdk() -> None:
    if "plugin.sdk.plugin" in sys.modules:
        return
    sdk = types.ModuleType("plugin.sdk.plugin")
    sdk.NekoPluginBase = _FakePluginBase
    sdk.neko_plugin = lambda cls: cls
    sdk.lifecycle = _decorator_factory
    sdk.plugin_entry = _decorator_factory
    sdk.llm_tool = _decorator_factory
    sdk.ui = _Ui
    sdk.Ok = lambda value=None: _Result(value=value)
    sdk.Err = lambda error: _Result(error=error)
    sdk.SdkError = _SdkError
    sdk.tr = lambda key, default=None, **_kw: default if default is not None else key

    package = types.ModuleType("plugin")
    package.__path__ = _host_plugin_package_dirs()
    sdk_pkg = types.ModuleType("plugin.sdk")
    sdk_pkg.__path__ = []
    package.sdk = sdk_pkg
    sdk_pkg.plugin = sdk

    sys.modules["plugin"] = package
    sys.modules["plugin.sdk"] = sdk_pkg
    sys.modules["plugin.sdk.plugin"] = sdk


_install_fake_sdk()


def _ensure_importable_package_name() -> None:
    import importlib.util

    if "neko_tavern" in sys.modules:
        return
    spec = importlib.util.spec_from_file_location(
        "neko_tavern",
        PLUGIN_DIR / "__init__.py",
        submodule_search_locations=[str(PLUGIN_DIR)],
    )
    if spec is None or spec.loader is None:
        return
    module = importlib.util.module_from_spec(spec)
    sys.modules["neko_tavern"] = module
    spec.loader.exec_module(module)


_ensure_importable_package_name()
