# SPDX-License-Identifier: Apache-2.0
import pytest
from sitefeed.http import Blocked, detect_block

ROBOTS = "User-agent: *\nDisallow: /private/\n"


def test_robots_disallow(mk):
    c = mk({"https://a.test/robots.txt": (200, "text/plain", ROBOTS),
            "https://a.test/private/x": (200, "text/html", "<p>secret</p>")})
    with pytest.raises(Blocked) as e:
        c.get("https://a.test/private/x")
    assert "robots" in e.value.reason


def test_robots_allow_and_missing(mk):
    c = mk({"https://a.test/ok": (200, "text/html", "<p>hello</p>")})  # robots 404 means allowed
    assert c.get("https://a.test/ok").status_code == 200


def test_robots_server_error_is_disallow(mk):
    c = mk({"https://a.test/robots.txt": (503, "text/plain", "x"), "https://a.test/ok": (200, "text/html", "hi")})
    with pytest.raises(Blocked):
        c.get("https://a.test/ok")


def test_captcha_page_refused(mk):
    page = "<html><title>Just a moment...</title><div class='cf-turnstile'></div></html>"
    c = mk({"https://a.test/n": (403, "text/html", page)})
    with pytest.raises(Blocked) as e:
        c.get("https://a.test/n")
    assert "challenge" in e.value.reason


def test_login_wall_refused(mk):
    c = mk({"https://a.test/n": (200, "text/html", '<form><input type="password"><button>Sign in</button></form>')})
    with pytest.raises(Blocked) as e:
        c.get("https://a.test/n")
    assert "login" in e.value.reason


def test_401_and_429():
    assert "login" in detect_block(401, "")
    assert "rate" in detect_block(429, "")


def test_normal_article_with_recaptcha_widget_is_fine():
    body = "<p>" + "word " * 1200 + "</p><div class='g-recaptcha'></div>"
    assert detect_block(200, body) is None
