"""剧场后端 HTTP/CSRF 客户端（标准库 urllib，无第三方依赖）。

只调用宿主 ``theater-numeric`` 既有接口；不读取宿主模型配置，不写本体记忆。
方法为同步实现：插件入口通过 ``asyncio.to_thread`` 调入，避免阻塞事件循环。

CSRF 放行规则（对照宿主 ``_validate_local_mutation_request``）：
- 从 ``GET /api/config/page_config`` 取全局 ``autostart_csrf_token``，缓存复用；
- 写请求带 ``X-CSRF-Token`` 头，并附同源 ``Origin`` / ``Referer`` 头；
- 后端业务拒绝以返回体 ``{"ok": false, "reason": ...}`` 表达，由调用方判读。
"""

from __future__ import annotations

import http.client
import json
import os
import ssl
import threading
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

DEFAULT_BASE_URL = "http://127.0.0.1:48911"


def _env_base_url() -> str:
    """按环境变量取宿主基址：显式剧场地址优先，其次跟随宿主主服务端口。

    宿主的主服务端口可改（``NEKO_MAIN_SERVER_PORT``，默认 48911，官方文档与
    docker 配置都这么写）。只认写死的 48911 时，改过端口的宿主演剧场接口会全部连不上，
    而插件声明的 ``system.env:read`` 本就是为了读这类宿主变量。
    """
    explicit = str(os.environ.get("NEKO_THEATER_BASE_URL") or "").strip()
    if explicit:
        return explicit
    port = str(os.environ.get("NEKO_MAIN_SERVER_PORT") or "").strip()
    if port.isdigit():
        return f"http://127.0.0.1:{port}"
    return ""
_TOKEN_PATH = "/api/config/page_config"


def _character_query(character_id: str) -> str:
    """拼 ``?character_id=``：宿主按角色身份投影剧本列表，留空仍是「跟随当前角色」。"""
    value = str(character_id or "").strip()
    return f"?character_id={urllib.parse.quote(value, safe='')}" if value else ""


class TheaterClientError(Exception):
    """网络 / 协议层不可用；后端业务拒绝通过返回体 ``ok=False + reason`` 表达。

    ``status`` 保留 HTTP 状态码（连接失败 / 读超时等协议层异常时为 ``None``）：
    调用方据此区分「该宿主版本还没有这个接口」（404）与真正的请求失败。
    """

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class TheaterClient:
    """对 theater-numeric 既有接口的薄封装。"""

    def __init__(self, base_url: str | None = None, timeout: float = 15.0) -> None:
        self._base = (base_url or _env_base_url() or DEFAULT_BASE_URL).rstrip("/")
        self._timeout = timeout
        self._token: str | None = None
        # 并发取 / 清 token 时串行化，避免重复取 token 或多重试。
        self._token_lock = threading.Lock()
        # 回环地址不走系统代理；显式空 ProxyHandler 绕过 getproxies()。
        self._opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            urllib.request.HTTPSHandler(context=ssl.create_default_context()),
        )

    @property
    def base_url(self) -> str:
        """剧场后端基址（供面板拼直达页面地址）。"""
        return self._base

    # ── 底层请求 ──────────────────────────────────────────────────────────

    def _ensure_token(self) -> str:
        if self._token:
            return self._token
        with self._token_lock:
            if self._token:
                return self._token
            data = self._request("GET", _TOKEN_PATH)
            # page_config 返回体不是对象（反代返回数组 / 字符串 / 网关错误页 JSON）时，
            # (data or {}).get 会抛 AttributeError；统一按"取不到 token"处理，给出可读错误。
            token = str(data.get("autostart_csrf_token") or "") if isinstance(data, dict) else ""
            if not token:
                raise TheaterClientError("未能从 page_config 获取 CSRF token")
            self._token = token
            return token

    def _request(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
        csrf_retried: bool = False,
    ) -> dict[str, Any]:
        url = self._base + path
        headers: dict[str, str] = {"Accept": "application/json"}
        data: bytes | None = None
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        # 同源校验：Origin/Referer 与本地回环主机匹配
        headers["Origin"] = self._base
        headers["Referer"] = self._base + "/theater"
        if method != "GET":
            headers["X-CSRF-Token"] = self._ensure_token()

        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with self._opener.open(req, timeout=self._timeout) as resp:
                body = resp.read()
        except urllib.error.HTTPError as exc:
            # 宿主重启后进程级 CSRF token 会失效：写请求遇 403 清缓存重取，最多重试一次。
            if exc.code == 403 and method != "GET" and not csrf_retried:
                self._token = None
                return self._request(method, path, payload, csrf_retried=True)
            detail = ""
            try:
                body = exc.read()
                if body:
                    data = json.loads(body.decode("utf-8"))
                    reason = str(data.get("reason") or "")
                    if reason:
                        detail = f"：{reason}"
            except (ValueError, UnicodeDecodeError, AttributeError, OSError):
                detail = ""
            raise TheaterClientError(
                f"HTTP {exc.code}{detail}：剧场请求被拒绝", exc.code
            ) from exc
        except urllib.error.URLError as exc:
            raise TheaterClientError(f"剧场后端不可达：{exc.reason}") from exc
        except (OSError, http.client.HTTPException) as exc:
            # 读超时、连接重置、远端断开等网络层异常统一转成客户端错误，
            # 避免裸异常冒泡到面板显示成不友好的堆栈。
            raise TheaterClientError(f"剧场后端连接中断：{exc}") from exc

        if not body:
            return {}
        try:
            return json.loads(body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise TheaterClientError("剧场返回了无法解析的响应") from exc

    # ── 剧本 / 包 ─────────────────────────────────────────────────────────

    def list_stories(self, character_id: str = "") -> dict[str, Any]:
        return self._request("GET", "/api/theater-numeric/stories" + _character_query(character_id))

    def list_memory_stories(self, character_id: str = "") -> dict[str, Any]:
        return self._request(
            "GET", "/api/theater-numeric/memory/stories" + _character_query(character_id)
        )

    # ── 登台角色（宿主「指定已安装角色登台」开关：读状态 + 写选择） ─────────

    def cast_state(self) -> dict[str, Any]:
        """只读开关状态：宿主在该开关关闭时不读角色名单，因此这条请求永不涉及卡面内容。"""
        return self._request("GET", "/api/theater-numeric/cast/state")

    def cast_options(self) -> dict[str, Any]:
        """只读开关 + 可登台的已安装角色名单（``character_id`` / ``name``）。"""
        return self._request("GET", "/api/theater-numeric/cast/options")

    def set_cast_options(self, enabled: bool, character_id: str = "") -> dict[str, Any]:
        """写登台开关与所选角色（宿主唯一一处由插件改动的剧场设置）。

        宿主在关闭开关时会把 ``cast_character_id`` 一律写成空串（见 POST /cast/options
        的 ``character_id.strip() if enabled else ""``），这里提前对齐同一语义：
        关闭时不再发所选 id，避免本地以为「记住了角色」而宿主其实已清空。
        """
        payload = {
            "enabled": bool(enabled),
            "character_id": str(character_id or "").strip() if enabled else "",
        }
        return self._request("POST", "/api/theater-numeric/cast/options", payload)

    def import_package(self, package: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", "/api/theater-numeric/packages/import", package)

    def delete_package(self, story_id: str) -> dict[str, Any]:
        path = f"/api/theater-numeric/packages/{urllib.parse.quote(str(story_id), safe='')}"
        return self._request("DELETE", path)

    # ── 会话 ──────────────────────────────────────────────────────────────

    def start_session(
        self,
        story_id: str,
        session_id: str,
        character_id: str,
        replace_existing: bool = False,
        actor_budget_profile: str | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "story_id": story_id,
            "session_id": session_id,
            "character_id": character_id,
            "replace_existing": bool(replace_existing),
        }
        if actor_budget_profile:
            payload["actor_budget_profile"] = actor_budget_profile
        return self._request("POST", "/api/theater-numeric/session/start", payload)

    def resume_session(
        self,
        story_id: str,
        session_id: str,
        character_id: str,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/api/theater-numeric/session/resume",
            {"story_id": story_id, "session_id": session_id, "character_id": character_id},
        )

    def submit_input(
        self,
        story_id: str,
        session_id: str,
        message: str,
        client_turn_id: str,
        base_revision: int = 0,
        input_source: str = "freeform",
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "story_id": story_id,
            "session_id": session_id,
            "message": message,
            "client_turn_id": client_turn_id,
            "base_revision": int(base_revision),
            "input_source": input_source,
        }
        return self._request("POST", "/api/theater-numeric/session/input", payload)

    def end_session(
        self,
        story_id: str,
        session_id: str,
        base_revision: int = 0,
        base_lifecycle_revision: int = 0,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "story_id": story_id,
            "session_id": session_id,
            "base_revision": int(base_revision),
            "base_lifecycle_revision": int(base_lifecycle_revision),
        }
        return self._request("POST", "/api/theater-numeric/session/end", payload)

    def get_active(self, story_id: str) -> dict[str, Any]:
        return self._request(
            "GET",
            f"/api/theater-numeric/session/active?story_id={urllib.parse.quote(str(story_id), safe='')}",
        )

    def get_session(self, session_id: str, story_id: str) -> dict[str, Any]:
        return self._request(
            "GET",
            f"/api/theater-numeric/session/{urllib.parse.quote(str(session_id), safe='')}"
            f"?story_id={urllib.parse.quote(str(story_id), safe='')}",
        )
