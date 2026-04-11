from dotenv import load_dotenv
load_dotenv()

from stableguard.database import init_db
from stableguard.pipeline import process
from stableguard.task_queue import wait_for_next


if __name__ == "__main__":
    init_db()
    print("Pipeline worker running, waiting for frames...")

    while True:
        record = wait_for_next()
        process(record)
        print(f"Processed: {record.horse_id} — {record.behaviour}")
