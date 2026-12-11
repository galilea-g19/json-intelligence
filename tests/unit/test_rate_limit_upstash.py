"""Cliente REST de Upstash (Issue #28): en Vercel no se pudo abrir la conexión
TCP a Upstash, así que los contadores van por HTTPS."""
import fakeredis
import httpx
import pytest
from pydantic import SecretStr

from app.core.config import Settings, settings
from app.core.exceptions import RateLimiterUnavailableError
from app.core.rate_limit import (
    ExplainRateLimiter,
    MemoryStore,
    RedisStore,
    UpstashRestClient,
    UpstashRestError,
    build_store,
)
from tests import fake_upstash


class FakeClock:
    def __init__(self, start: float = 1_800_000_000.0):
        self.now = start

    def __call__(self) -> float:
        return self.now


@pytest.fixture(autouse=True)
def project_limits(monkeypatch):
    monkeypatch.setattr(settings, "explain_rate_per_minute", 4)
    monkeypatch.setattr(settings, "explain_rate_per_day", 40)
    monkeypatch.setattr(settings, "explain_global_per_day", 500)


def test_one_https_request_per_check_with_the_lua_script():
    calls = []
    limiter = ExplainRateLimiter(store=RedisStore(fake_upstash.client(calls=calls)), clock=FakeClock())

    limiter.check("1.1.1.1")

    assert len(calls) == 1
    assert calls[0][0] == "EVAL"
    assert calls[0][2] == "3"  # tres ventanas: global, minuto y día


def test_instances_share_the_limit_through_rest():
    server = fakeredis.FakeServer()
    clock = FakeClock()
    a, b = (
        ExplainRateLimiter(store=RedisStore(fake_upstash.client(fakeredis.FakeRedis(server=server))), clock=clock)
        for _ in range(2)
    )
    for limiter in (a, b, a, b):
        limiter.check("1.1.1.1")

    from app.core.exceptions import RateLimitError
    with pytest.raises(RateLimitError):
        a.check("1.1.1.1")


def test_reset_and_tracked_keys_over_rest():
    store = RedisStore(fake_upstash.client())
    ExplainRateLimiter(store=store, clock=FakeClock()).check("1.1.1.1")
    assert store.tracked_keys == 3

    store.reset()

    assert store.tracked_keys == 0


def test_scan_follows_the_cursor():
    redis = fakeredis.FakeRedis()
    for i in range(250):
        redis.set(f"k:{i}", 1)
    client = fake_upstash.client(redis)

    assert len(list(client.scan_iter(match="k:*"))) == 250


def test_wrong_token_raises_503(caplog):
    store = RedisStore(fake_upstash.client(token="wrong"))
    limiter = ExplainRateLimiter(store=store, clock=FakeClock())

    with pytest.raises(RateLimiterUnavailableError):
        limiter.check("1.1.1.1")
    assert "Unauthorized" in caplog.text


def test_redis_error_is_raised():
    with pytest.raises(UpstashRestError, match="unknown command"):
        fake_upstash.client().execute("NOTACOMMAND")


def test_non_json_error_response_raises():
    transport = httpx.MockTransport(lambda request: httpx.Response(502, text="Bad Gateway"))
    client = UpstashRestClient("https://fake.upstash.io", "t", transport=transport)

    with pytest.raises(httpx.HTTPStatusError):
        client.execute("PING")


def test_non_json_success_response_raises():
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text="ok"))
    client = UpstashRestClient("https://fake.upstash.io", "t", transport=transport)

    with pytest.raises(UpstashRestError, match="non-JSON"):
        client.execute("PING")


def test_network_failure_raises_503():
    def fail(request):
        raise httpx.ConnectError("no route")

    client = UpstashRestClient("https://fake.upstash.io", "t", transport=httpx.MockTransport(fail))
    limiter = ExplainRateLimiter(store=RedisStore(client), clock=FakeClock())

    with pytest.raises(RateLimiterUnavailableError):
        limiter.check("1.1.1.1")


# --- Selección del almacén ------------------------------------------------------

def test_rest_is_preferred_over_redis_url(monkeypatch):
    monkeypatch.setattr(settings, "upstash_rest_url", "https://example.upstash.io")
    monkeypatch.setattr(settings, "upstash_rest_token", SecretStr("token"))
    monkeypatch.setattr(settings, "redis_url", SecretStr("rediss://default:x@example.upstash.io:6379"))

    store = build_store()

    assert isinstance(store, RedisStore)
    assert isinstance(store._client, UpstashRestClient)


@pytest.mark.parametrize("url, token", [(None, "t"), ("https://x", None), ("  ", "t"), ("https://x", " ")])
def test_incomplete_rest_config_is_ignored(monkeypatch, url, token):
    monkeypatch.setattr(settings, "upstash_rest_url", url)
    monkeypatch.setattr(settings, "upstash_rest_token", SecretStr(token) if token is not None else None)
    monkeypatch.setattr(settings, "redis_url", None)

    assert isinstance(build_store(), MemoryStore)


@pytest.mark.parametrize("prefix", ["KV_REST_API", "UPSTASH_REDIS_REST"])
def test_both_env_var_names_are_read(monkeypatch, prefix):
    # conftest blanks both URL variables so tests never reach a real Upstash
    for other in ("KV_REST_API", "UPSTASH_REDIS_REST"):
        monkeypatch.delenv(f"{other}_URL", raising=False)
        monkeypatch.delenv(f"{other}_TOKEN", raising=False)
    monkeypatch.setenv(f"{prefix}_URL", "https://example.upstash.io")
    monkeypatch.setenv(f"{prefix}_TOKEN", "token")

    assert Settings(_env_file=None).upstash_rest_configured is True
