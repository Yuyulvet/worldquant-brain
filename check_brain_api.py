"""One-time, read-only BRAIN API capability check.

Credentials are entered interactively, sent only to api.worldquantbrain.com over
HTTPS, and never written to disk. This script does not run simulations or submit
alphas. A successful operator read does not prove simulation permission.
"""

from __future__ import annotations

import base64
import getpass
import http.cookiejar
import urllib.error
import urllib.request


BASE_URL = "https://api.worldquantbrain.com"
ACCEPT = "application/json;version=2.0"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        return None


def request_status(opener: urllib.request.OpenerDirector, request: urllib.request.Request) -> int:
    try:
        with opener.open(request, timeout=20) as response:
            return response.status
    except urllib.error.HTTPError as error:
        return error.code


def main() -> None:
    print("BRAIN API 一次性权限检测：仅登录并读取运算符列表；不会回测或提交 Alpha。")
    email = input("BRAIN 邮箱：").strip()
    if not email:
        raise SystemExit("邮箱为空，检测已取消。")
    password = getpass.getpass("BRAIN 密码（输入不显示）：")
    if not password:
        raise SystemExit("密码为空，检测已取消。")

    basic = base64.b64encode(f"{email}:{password}".encode("utf-8")).decode("ascii")
    del password
    cookies = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookies), NoRedirect())
    auth_request = urllib.request.Request(
        f"{BASE_URL}/authentication",
        data=b"",
        method="POST",
        headers={"Authorization": f"Basic {basic}", "Accept": ACCEPT},
    )
    del basic

    try:
        auth_status = request_status(opener, auth_request)
        print(f"登录接口状态：{auth_status}")
        if auth_status not in (200, 201, 204):
            print("无法完成登录；可能需要额外验证，或该认证方式不适用于你的账户。无法判断 API 权限。")
            return

        operators_request = urllib.request.Request(
            f"{BASE_URL}/operators",
            method="GET",
            headers={"Accept": ACCEPT},
        )
        operators_status = request_status(opener, operators_request)
        print(f"运算符读取状态：{operators_status}")
        if operators_status == 200:
            print("结论：此账户可读取 API 运算符。回测接口权限仍需单独验证。")
        elif operators_status in (401, 403):
            print("结论：当前登录会话无法读取 API 运算符；不能据此确认回测接口可用。")
        else:
            print("结论：状态未能明确说明账户权限，需要进一步核对平台文档。")
    except (urllib.error.URLError, TimeoutError) as error:
        print(f"网络连接失败：{error.reason if isinstance(error, urllib.error.URLError) else error}")


if __name__ == "__main__":
    main()
