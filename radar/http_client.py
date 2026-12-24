"""Safe HTTP client with SSRF guards, redirect checks, size caps, and retry."""
from __future__ import annotations

import ipaddress
import os
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Mapping

from radar.config import HTTP_TIMEOUT, MAX_HTTP_BYTES, USER_AGENT


@dataclass
class HttpResponse:
    url: str
    status: int
    body: bytes
    content_type: str
    charset: str | None
    headers: dict[str, str]

    def text(self) -> str:
        candidates = [self.charset, "utf-8", "gb18030"]
        for enc in candidates:
            if not enc:
                continue
            try:
                return self.body.decode(enc)
            except (UnicodeDecodeError, LookupError):
                continue
        return self.body.decode("utf-8", errors="replace")


class FetchError(RuntimeError):
    def __init__(self, code: str, message: str, status: int | None = None):
        super().__init__(message)
        self.code = code
        self.status = status


_BENCHMARK_FAKE_IP_NETS = (
    ipaddress.ip_network("198.18.0.0/15"),   # RFC 2544 IPv4 benchmarking / Fake-IP
    ipaddress.ip_network("2001:2::/48"),     # RFC 5180 IPv6 benchmarking / Fake-IP
)


def _is_blocked_ip(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return True
    # Allow RFC 2544 / RFC 5180 Fake-IP pools ONLY when explicitly opted in for TUN/proxy dev environments.
    if os.environ.get("RADAR_ALLOW_BENCHMARK_NET") == "1" and any(ip in net for net in _BENCHMARK_FAKE_IP_NETS):
        return False
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_public_url(url: str) -> str:
    parsed = urllib.parse.urlsplit((url or "").strip())
    if parsed.scheme.lower() not in ("http", "https"):
        raise FetchError("invalid_url", f"不支持的协议: {parsed.scheme}")
    host = parsed.hostname
    if not host:
        raise FetchError("invalid_url", "URL 缺少主机名")
    if os.environ.get("RADAR_ALLOW_PRIVATE_HOSTS") == "1":
        return url
    lower_host = host.lower()
    if lower_host in ("localhost",) or lower_host.endswith(".local"):
        raise FetchError("ssrf_blocked", f"禁止访问本地主机: {host}")
    try:
        _ip = ipaddress.ip_address(host)
        if _is_blocked_ip(host):
            raise FetchError("ssrf_blocked", f"禁止访问非公网地址: {host}")
        return url
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
    except socket.gaierror as exc:
        raise FetchError("network_error", f"DNS 解析失败: {host} ({exc})") from exc
    for info in infos:
        addr = info[4][0]
        if _is_blocked_ip(addr):
            raise FetchError("ssrf_blocked", f"主机解析到受限地址: {host} -> {addr}")
    return url


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_public_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_url(
    url: str,
    *,
    timeout: float = HTTP_TIMEOUT,
    max_bytes: int = MAX_HTTP_BYTES,
    retries: int = 2,
    headers: Mapping[str, str] | None = None,
    backoff_base: float = 0.8,
    data: bytes | None = None,
    method: str | None = None,
) -> HttpResponse:
    """Fetch a public HTTP/HTTPS resource with retries for transient failures."""
    validate_public_url(url)
    req_headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/json,application/xml,text/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }
    if headers:
        req_headers.update(headers)
    opener = urllib.request.build_opener(_SafeRedirectHandler())
    last_err: FetchError | None = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
            with opener.open(req, timeout=timeout) as resp:
                raw = resp.read(max_bytes + 1)
                if len(raw) > max_bytes:
                    raise FetchError("response_too_large", f"响应超过上限 {max_bytes} bytes")
                hdrs = {k.lower(): v for k, v in resp.headers.items()}
                return HttpResponse(
                    url=resp.geturl(),
                    status=resp.status,
                    body=raw,
                    content_type=resp.headers.get_content_type(),
                    charset=resp.headers.get_content_charset(),
                    headers=hdrs,
                )
        except urllib.error.HTTPError as exc:
            code = exc.code
            if code in (401, 403):
                raise FetchError("access_denied", f"HTTP {code}: 访问被拒绝或触发反爬限制", status=code) from exc
            if code == 429:
                last_err = FetchError("rate_limited", f"HTTP 429: 请求过于频繁", status=429)
            elif 500 <= code < 600:
                last_err = FetchError("http_error", f"HTTP {code}: 源站服务端错误", status=code)
            elif code == 404:
                raise FetchError("not_found", f"HTTP 404: 页面不存在", status=404) from exc
            else:
                raise FetchError("http_error", f"HTTP {code}: {exc.reason}", status=code) from exc
        except (TimeoutError, socket.timeout) as exc:
            last_err = FetchError("timeout", f"请求超时 ({timeout}s)")
        except FetchError:
            raise
        except urllib.error.URLError as exc:
            reason = str(exc.reason)
            if "timed out" in reason.lower():
                last_err = FetchError("timeout", f"连接/读取超时: {reason}")
            else:
                last_err = FetchError("network_error", f"网络错误: {reason}")
        if attempt < retries:
            time.sleep(backoff_base * (2**attempt))
    assert last_err is not None
    raise last_err
