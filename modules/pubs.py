import os
import time
from collections.abc import Iterator

import redis
from redis.client import PubSub

redis_host = os.environ.get("REDIS_HOST", "localhost")
r = redis.Redis(host=redis_host, port=6379, decode_responses=True)

PROGRESS_MSG = "progress"
COMPLETED_MSG = "completed"

# A stream holds a server thread, so it ends after STREAM_TIMEOUT seconds even if judging has not finished,
# and one user may hold at most MAX_STREAMS_PER_USER at a time.
STREAM_TIMEOUT = 60
MAX_STREAMS_PER_USER = 3
# An SSE comment sent when idle: writing is how the server notices a client that has gone away (freeing its slot
# and thread early), and it keeps proxies from closing a quiet connection.
HEARTBEAT_SECONDS = 5.0
_POLL_SECONDS = 1.0


def _channel(submission_id: int) -> str:
    return f"submission_info:{submission_id}"


def _stream_counter(user_key: str) -> str:
    return f"sse_streams:{user_key}"


def pub_submission_info(submission_id: int, info: str):
    r.publish(_channel(submission_id), info)


def open_submission_stream(submission_id: int, user_key: str) -> PubSub | None:
    """
    Reserve one of the user's stream slots and subscribe to the submission's updates.

    Subscribe before checking whether the submission has completed, so that a completion in between is not missed.
    Returns None when the user already holds MAX_STREAMS_PER_USER streams. The slot and subscription are released
    when the generator from submission_stream() finishes; the counter also expires in case it never runs.
    """
    counter = _stream_counter(user_key)
    pipe = r.pipeline()
    pipe.incr(counter)
    pipe.expire(counter, STREAM_TIMEOUT * 2)
    count, _ = pipe.execute()
    if count > MAX_STREAMS_PER_USER:
        r.decr(counter)
        return None
    pubsub = r.pubsub(ignore_subscribe_messages=True)
    pubsub.subscribe(_channel(submission_id))
    return pubsub


def submission_stream(pubsub: PubSub, user_key: str, completed: bool,
                      timeout: float = STREAM_TIMEOUT) -> Iterator[str]:
    """Server-sent events for a stream opened by open_submission_stream(); ends on completion or after `timeout`."""
    try:
        yield "info: connected\n\n"
        if completed:
            yield f"data: {COMPLETED_MSG}\n\n"
            return
        deadline = time.monotonic() + timeout
        last_sent = time.monotonic()
        while (remaining := deadline - time.monotonic()) > 0:
            message = pubsub.get_message(timeout=min(remaining, _POLL_SECONDS))
            if message is None or message["type"] != "message":
                if time.monotonic() - last_sent >= HEARTBEAT_SECONDS:
                    yield ": ping\n\n"
                    last_sent = time.monotonic()
                continue
            last_sent = time.monotonic()
            payload = message["data"]
            yield f"data: {payload}\n\n"
            if COMPLETED_MSG in payload:
                return
        yield "info: timeout\n\n"
    finally:
        pubsub.close()
        r.decr(_stream_counter(user_key))
