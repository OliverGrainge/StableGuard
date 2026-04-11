import random
from abc import ABC, abstractmethod

from stableguard.database import get_profiles, write_record
from stableguard.schemas import Behaviour, FrameRecord, HorseProfile


class Step(ABC):
    """Base class for a pipeline step. Subclasses can hold state (models,
    config, caches) and must implement ``run``."""

    @abstractmethod
    def run(self, record: FrameRecord) -> FrameRecord: ...

    def __call__(self, record: FrameRecord) -> FrameRecord:
        return self.run(record)


# --- Pipeline stages ---
# Each step is a class that can hold its own state (loaded models, config, etc.).
# Replace the stub logic with real model inference.


class IdentifyHorse(Step):
    """Match detected horse crop against known profiles."""

    def __init__(self):
        # TODO: load embedding model here
        self.profiles: list[HorseProfile] | None = None

    def reload_profiles(self):
        """Refresh the in-memory gallery from the database."""
        self.profiles = get_profiles()
        # TODO: precompute embeddings for each profile photo

    def run(self, record: FrameRecord) -> FrameRecord:
        if self.profiles is None:
            self.reload_profiles()
        # TODO: extract embedding from crop, compare against self.profiles
        if self.profiles:
            best = self.profiles[0]  # stub: pick first profile
            record.horse_id = best.horse_id
        return record


class ClassifyBehaviour(Step):
    """Classify what the horse is doing."""

    # TODO: load behaviour classifier in __init__

    def run(self, record: FrameRecord) -> FrameRecord:
        # TODO: run behaviour classifier on crop / pose
        record.behaviour = random.choice(list(Behaviour))
        return record


# Ordered list of stages — add, remove, or reorder here
STAGES = [IdentifyHorse(), ClassifyBehaviour()]


def process(record: FrameRecord):
    """Run a record through all pipeline stages, then write to DB."""
    for stage in STAGES:
        record = stage(record)
    write_record(record)
