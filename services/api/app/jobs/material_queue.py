from redis import Redis
from redis.exceptions import ResponseError


class RedisMaterialQueue:
    stream = "term-practice:material-parse"
    group = "material-parsers"

    def __init__(self, redis_url: str) -> None:
        self.client = Redis.from_url(redis_url, socket_connect_timeout=2, decode_responses=True)

    def enqueue(self, material_id: str) -> bool:
        dispatch_key = f"{self.stream}:queued:{material_id}"
        if not self.client.set(dispatch_key, "1", nx=True, ex=86_400):
            return False
        try:
            self.client.xadd(self.stream, {"material_id": material_id})
        except Exception:
            self.client.delete(dispatch_key)
            raise
        return True

    def clear_dispatch(self, material_id: str) -> None:
        self.client.delete(f"{self.stream}:queued:{material_id}")

    def ensure_group(self) -> None:
        try:
            self.client.xgroup_create(self.stream, self.group, id="0", mkstream=True)
        except ResponseError as error:
            if "BUSYGROUP" not in str(error):
                raise

    def claim_pending(self, consumer: str, idle_ms: int = 300_000):
        _next_id, messages, _deleted = self.client.xautoclaim(
            self.stream,
            self.group,
            consumer,
            min_idle_time=idle_ms,
            start_id="0-0",
            count=1,
        )
        return messages

    def reclaim_pending(self, consumer: str, count: int = 100):
        """Take over pending jobs left behind by a previous worker that exited or crashed."""
        _next_id, messages, _deleted = self.client.xautoclaim(
            self.stream,
            self.group,
            consumer,
            min_idle_time=0,
            start_id="0-0",
            count=count,
        )
        return messages

    def read_own_pending(self, consumer: str):
        result = self.client.xreadgroup(self.group, consumer, {self.stream: "0"}, count=1)
        if not result:
            return None
        _stream, messages = result[0]
        return messages[0] if messages else None

    def read_one(self, consumer: str, block_ms: int = 1000):
        result = self.client.xreadgroup(
            self.group,
            consumer,
            {self.stream: ">"},
            count=1,
            block=block_ms,
        )
        if not result:
            return None
        _stream, messages = result[0]
        return messages[0] if messages else None

    def acknowledge(self, message_id: str, material_id: str) -> None:
        self.client.xack(self.stream, self.group, message_id)
        self.clear_dispatch(material_id)

    def close(self) -> None:
        self.client.close()
