import redis

from stableguard.schemas import FrameRecord

r = redis.Redis(host="localhost", port=6379, decode_responses=True)
QUEUE_NAME = "frame_queue"


def submit(record: FrameRecord):
    """Push a FrameRecord onto the queue. Called by the server."""
    r.lpush(QUEUE_NAME, record.model_dump_json())


def wait_for_next() -> FrameRecord:
    """Block until the next record is available. Called by the worker."""
    _, data = r.brpop(QUEUE_NAME)
    return FrameRecord.model_validate_json(data)
