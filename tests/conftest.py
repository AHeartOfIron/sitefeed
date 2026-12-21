# SPDX-License-Identifier: Apache-2.0
import httpx
import pytest

from sitefeed.http import PoliteClient


def make_client(routes: dict, ua="test-agent/1.0"):
    """routes: url -> (status, content_type, body). Unknown URLs give 404. No network."""
    def handler(request: httpx.Request) -> httpx.Response:
        hit = routes.get(str(request.url))
        if hit is None:
            return httpx.Response(404, text="not found")
        status, ctype, body = hit
        return httpx.Response(status, headers={"content-type": ctype}, content=body if isinstance(body, bytes) else body.encode())
    return PoliteClient(user_agent=ua, request_delay=0, transport=httpx.MockTransport(handler))


@pytest.fixture
def mk():
    return make_client
