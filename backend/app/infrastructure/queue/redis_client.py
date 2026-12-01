"""Redis connectivity utilities and health probes."""

from redis import Redis

from app.core.config import get_settings


def check_redis_health(timeout_seconds: float = 1.5) -> tuple[bool, str]:
    """Probe Redis connectivity using PING with short timeouts."""
    settings = get_settings()
    client = Redis.from_url(
        settings.redis_url,
        socket_connect_timeout=timeout_seconds,
        socket_timeout=timeout_seconds,
    )
    try:
        pong = client.ping()
        return (True, "connected") if pong else (False, "unexpected_response")
    except Exception as exc:
        return False, f"unavailable: {type(exc).__name__}"
    finally:
        client.close()

