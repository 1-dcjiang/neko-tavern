"""剧场 HTTP 客户端单测：CSRF 重试、reason 透出、URL 编码、断连兜底。

用假 opener 替换 urllib opener，不触网；覆盖被 FakeTheater 替身跳过的 ``_request`` 路径。
"""

from __future__ import annotations

import io
import json
import urllib.error
import urllib.parse

import pytest

from neko_tavern import theater_client

_TOKEN_BODY = b'{"autostart_csrf_token":"tok"}'


class _Resp:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> _Resp:
        return self

    def __exit__(self, *_args: object) -> bool:
        return False


class _Opener:
    """记录请求队列：元素为响应体 bytes 或待抛出的异常。"""

    def __init__(self, replies: list[object]) -> None:
        self.replies = list(replies)
        self.requests: list[urllib.request.Request] = []

    def open(self, req: urllib.request.Request, timeout: float | None = None):
        self.requests.append(req)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return _Resp(reply)


def _client(replies: list[object]) -> theater_client.TheaterClient:
    client = theater_client.TheaterClient(base_url="http://127.0.0.1:48911")
    client._opener = _Opener(replies)
    return client


def test_get_returns_parsed_json() -> None:
    client = _client([b'{"ok": true, "stories": []}'])
    assert client.list_stories() == {"ok": True, "stories": []}


def test_non_object_page_config_raises_client_error() -> None:
    """page_config 返回数组 / 字符串（反代或网关错误页）：不能抛 AttributeError，要转成可读的客户端错误。"""
    for body in (b"[1, 2]", b'"oops"', b"null"):
        client = _client([body])
        with pytest.raises(theater_client.TheaterClientError, match="CSRF token"):
            client.import_package({"meta": {}})


def test_post_retries_once_after_csrf_403() -> None:
    # 首次写请求取 token → 403 → 清缓存重取 token → 重试成功，最多重试一次。
    client = _client([_TOKEN_BODY, urllib.error.HTTPError("u", 403, "Forbidden", {}, None),
                      _TOKEN_BODY, b'{"ok": true}'])
    result = client.import_package({"meta": {"story_id": "tv_x"}})
    assert result == {"ok": True}
    # 两次 GET 取 token + 两次 POST（首次 403、重试成功）
    assert len(client._opener.requests) == 4
    assert client._token == "tok"


def test_http_error_surfaces_backend_reason() -> None:
    body = io.BytesIO(b'{"ok": false, "reason": "numeric_story_exists"}')
    err = urllib.error.HTTPError("u", 409, "Conflict", {}, body)
    client = _client([_TOKEN_BODY, err])
    with pytest.raises(theater_client.TheaterClientError, match="numeric_story_exists"):
        client.import_package({"meta": {"story_id": "tv_x"}})


def test_story_id_is_url_encoded_in_path() -> None:
    raw = "tv 汐/目录"
    client = _client([_TOKEN_BODY, b'{"ok": true}'])
    client.delete_package(raw)
    encoded = urllib.parse.quote(raw, safe="")
    assert encoded in client._opener.requests[-1].full_url


def test_cast_endpoints_are_read_only_gets() -> None:
    """登台开关与候选名单只走 GET：不带 CSRF 令牌，也不写宿主配置。"""
    client = _client([b'{"ok": true, "enabled": false, "character_id": ""}',
                      b'{"ok": true, "enabled": true, "characters": []}'])
    assert client.cast_state() == {"ok": True, "enabled": False, "character_id": ""}
    assert client.cast_options() == {"ok": True, "enabled": True, "characters": []}
    first, second = client._opener.requests
    assert first.get_method() == "GET"
    assert second.get_method() == "GET"
    assert first.full_url.endswith("/api/theater-numeric/cast/state")
    assert second.full_url.endswith("/api/theater-numeric/cast/options")
    assert "X-CSRF-Token" not in {key for key in first.headers}
    assert client._token is None


def test_set_cast_options_posts_with_csrf_and_clears_id_when_disabled() -> None:
    """写登台设置走 POST 且带 CSRF 头；关闭开关时不把所选角色发给宿主。"""
    client = _client([
        _TOKEN_BODY,
        b'{"ok": true, "enabled": true, "character_id": "character_2"}',
        b'{"ok": true, "enabled": false, "character_id": ""}',
    ])
    assert client.set_cast_options(True, " character_2 ") == {
        "ok": True, "enabled": True, "character_id": "character_2",
    }
    client.set_cast_options(False, "character_2")

    token_request, opened, closed = client._opener.requests
    assert token_request.full_url.endswith("/api/config/page_config")
    assert opened.get_method() == "POST"
    assert closed.get_method() == "POST"
    assert opened.full_url.endswith("/api/theater-numeric/cast/options")
    # urllib 把 header 键规整成 "X-csrf-token"，按大小写无关比对取值。
    assert ("x-csrf-token", "tok") in {(k.lower(), v) for k, v in opened.headers.items()}
    # 两端空白在发出前被裁掉；关闭时宿主语义是「清空所选角色」，请求体里也不再带 id。
    assert json.loads(opened.data.decode("utf-8")) == {
        "enabled": True, "character_id": "character_2",
    }
    assert json.loads(closed.data.decode("utf-8")) == {"enabled": False, "character_id": ""}


def test_list_stories_appends_encoded_character_id() -> None:
    """按角色读剧本时把 character_id 放查询串并编码；留空保持原来的无参路径。"""
    client = _client([b'{"ok": true, "stories": []}', b'{"ok": true, "stories": []}',
                      b'{"ok": true, "stories": []}'])
    client.list_stories()
    client.list_stories("character_1 2")
    client.list_memory_stories("character_1 2")
    plain, stories, memory = client._opener.requests
    assert plain.full_url.endswith("/api/theater-numeric/stories")
    assert stories.full_url.endswith(
        "/api/theater-numeric/stories?character_id=character_1%202"
    )
    assert memory.full_url.endswith(
        "/api/theater-numeric/memory/stories?character_id=character_1%202"
    )


def test_http_error_keeps_status_code() -> None:
    """HTTP 状态码要透出，调用方据此区分「该版本没有这个接口」(404) 与真正的失败。"""
    body = io.BytesIO(b'{"ok": false, "reason": "catgirl_changed_requires_new_session"}')
    err = urllib.error.HTTPError("u", 409, "Conflict", {}, body)
    client = _client([err])
    with pytest.raises(theater_client.TheaterClientError) as excinfo:
        client.list_stories("character_2")
    assert excinfo.value.status == 409
    assert "catgirl_changed_requires_new_session" in str(excinfo.value)

    missing = _client([urllib.error.HTTPError("u", 404, "Not Found", {}, None)])
    with pytest.raises(theater_client.TheaterClientError) as not_found:
        missing.cast_options()
    assert not_found.value.status == 404


def test_connection_reset_wraps_into_client_error() -> None:
    client = _client([ConnectionResetError("connection reset")])
    with pytest.raises(theater_client.TheaterClientError, match="连接中断"):
        client.list_stories()


def test_http_exception_wraps_into_client_error() -> None:
    # http.client.HTTPException 子类（远端断开）也应兜底转成客户端错误。
    client = _client([theater_client.http.client.RemoteDisconnected("remote closed")])
    with pytest.raises(theater_client.TheaterClientError):
        client.list_stories()


def test_base_url_follows_host_main_server_port(monkeypatch: pytest.MonkeyPatch) -> None:
    """宿主主服务端口可改（NEKO_MAIN_SERVER_PORT）：写死 48911 会导致全量连不上。"""
    monkeypatch.delenv("NEKO_THEATER_BASE_URL", raising=False)
    monkeypatch.setenv("NEKO_MAIN_SERVER_PORT", "50011")
    assert theater_client.TheaterClient().base_url == "http://127.0.0.1:50011"


def test_explicit_theater_base_url_env_wins(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NEKO_MAIN_SERVER_PORT", "50011")
    monkeypatch.setenv("NEKO_THEATER_BASE_URL", " http://127.0.0.1:49999/ ")
    assert theater_client.TheaterClient().base_url == "http://127.0.0.1:49999"


def test_non_numeric_port_env_falls_back_to_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NEKO_THEATER_BASE_URL", raising=False)
    monkeypatch.setenv("NEKO_MAIN_SERVER_PORT", "not-a-port")
    assert theater_client.TheaterClient().base_url == theater_client.DEFAULT_BASE_URL
