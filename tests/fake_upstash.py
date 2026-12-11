"""Upstash REST API simulated over fakeredis (Issue #28).

Answers like the real API: POST of a JSON array command -> {"result": ...},
or {"error": "..."} with HTTP 400. Lets the limiter tests run the REST client
end to end without the network.
"""
import json

import fakeredis
import httpx

from app.core.rate_limit import UpstashRestClient

TOKEN = "test-token"


def _decode(value):
    if isinstance(value, bytes):
        return value.decode()
    if isinstance(value, (list, tuple)):
        return [_decode(v) for v in value]
    return value


def transport(redis=None, calls=None):
    redis = redis if redis is not None else fakeredis.FakeRedis()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.headers.get("authorization") != f"Bearer {TOKEN}":
            return httpx.Response(401, json={"error": "Unauthorized"})
        command = json.loads(request.content)
        if calls is not None:
            calls.append(command)
        try:
            result = redis.execute_command(*command)
        except Exception as exc:  # Redis errors come back as {"error": ...}
            return httpx.Response(400, json={"error": str(exc)})
        if command[0].upper() == "SCAN":
            cursor, keys = result
            result = [str(cursor), keys]
        return httpx.Response(200, json={"result": _decode(result)})

    return httpx.MockTransport(handler)


def client(redis=None, calls=None, token=TOKEN) -> UpstashRestClient:
    return UpstashRestClient("https://fake.upstash.io", token, transport=transport(redis, calls))
