from abc import ABC, abstractmethod

import open_clip
import timm
import torch
import torch.nn.functional as F
from PIL import Image
from timm.data import create_transform, resolve_data_config
from transformers import Owlv2ForObjectDetection, Owlv2Processor
from ultralytics import YOLO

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


class DetectHorse(Step):
    """Detect horses in the frame using YOLOv8."""
    HORSE_CLASS_ID = 17  # COCO class for horse

    def __init__(self):
        self.model = YOLO("yolov8n.pt")

    def run(self, record: FrameRecord) -> FrameRecord:
        results = self.model(record.frame_path, verbose=False)
        for box in results[0].boxes:
            if int(box.cls) == self.HORSE_CLASS_ID:
                x1, y1, x2, y2 = box.xyxy[0].tolist()
                record.horse_detected = True
                record.horse_bounding_box = [int(x1), int(y1), int(x2), int(y2)]
                print(f"[DetectHorse] Found horse at {record.horse_bounding_box}")
                return record

        print("[DetectHorse] No horse found")
        return record


class DetectHorseHead(Step):
    """Detect horse head using OWLv2 zero-shot detection."""

    def __init__(self):
        model_id = "google/owlv2-base-patch16-ensemble"
        self.processor = Owlv2Processor.from_pretrained(model_id)
        self.model = Owlv2ForObjectDetection.from_pretrained(model_id)
        self.model.eval()

    def run(self, record: FrameRecord) -> FrameRecord:
        img = Image.open(record.frame_path).convert("RGB")
        if record.horse_bounding_box:
            img = img.crop(record.horse_bounding_box)

        inputs = self.processor(
            text=[["horse head"]], images=img, return_tensors="pt",
        )
        with torch.no_grad():
            outputs = self.model(**inputs)

        target_sizes = torch.tensor([img.size[::-1]])
        results = self.processor.post_process_grounded_object_detection(
            outputs, threshold=0.1, target_sizes=target_sizes,
        )[0]

        if len(results["boxes"]) > 0:
            best = results["scores"].argmax().item()
            x1, y1, x2, y2 = results["boxes"][best].tolist()

            # Offset back to full image coordinates if cropped
            if record.horse_bounding_box:
                ox, oy = record.horse_bounding_box[0], record.horse_bounding_box[1]
                x1, y1, x2, y2 = x1 + ox, y1 + oy, x2 + ox, y2 + oy

            record.head_bounding_box = [int(x1), int(y1), int(x2), int(y2)]
            print(f"[DetectHorseHead] Found head at {record.head_bounding_box}")
        else:
            print("[DetectHorseHead] No head found")

        return record


class IdentifyHorse(Step):
    """Match detected horse crop against known profiles using MegaDescriptor embeddings."""

    def __init__(self):
        self.model = timm.create_model(
            "hf-hub:BVRA/MegaDescriptor-L-384", pretrained=True, num_classes=0,
        )
        self.model.eval()
        data_config = resolve_data_config(self.model.pretrained_cfg)
        self.transform = create_transform(**data_config, is_training=False)

        self.profiles: list[HorseProfile] | None = None
        self.gallery_embeddings: torch.Tensor | None = None

    def _embed(self, img: Image.Image) -> torch.Tensor:
        """Compute a normalised embedding for a PIL image."""
        tensor = self.transform(img).unsqueeze(0)
        with torch.no_grad():
            emb = self.model(tensor)
        return F.normalize(emb, dim=-1).squeeze(0)

    def reload_profiles(self):
        """Refresh the in-memory gallery and precompute embeddings."""
        self.profiles = get_profiles()
        if self.profiles:
            imgs = [Image.open(p.photo_path).convert("RGB") for p in self.profiles if p.photo_path]
            self.gallery_embeddings = torch.stack([self._embed(img) for img in imgs])
        else:
            self.gallery_embeddings = None

    def run(self, record: FrameRecord) -> FrameRecord:
        if self.profiles is None:
            self.reload_profiles()
        if not self.profiles or self.gallery_embeddings is None:
            return record

        img = Image.open(record.frame_path).convert("RGB")
        if record.head_bounding_box:
            img = img.crop(record.head_bounding_box)
        elif record.horse_bounding_box:
            img = img.crop(record.horse_bounding_box)

        query = self._embed(img)
        similarities = query @ self.gallery_embeddings.T
        best_idx = similarities.argmax().item()
        best_score = similarities[best_idx].item()

        if best_score >= 0.0:
            record.horse_id = self.profiles[best_idx].horse_id
            print(f"[IdentifyHorse] Matched: {record.horse_id} (score={best_score:.3f})")
        else:
            print(f"[IdentifyHorse] No match (best score={best_score:.3f})")

        return record


class ClassifyBehaviour(Step):
    """Classify horse behaviour using CLIP zero-shot classification."""

    PROMPTS = {
        Behaviour.EATING: "a horse eating grass or hay",
        Behaviour.STANDING: "a horse standing still",
        Behaviour.WALKING: "a horse walking",
        Behaviour.TROTTING: "a horse trotting or running",
        Behaviour.LYING_DOWN: "a horse lying down on the ground",
        Behaviour.ROLLING: "a horse rolling on its back",
        Behaviour.DRINKING: "a horse drinking water",
    }

    def __init__(self):
        self.model, _, self.preprocess = open_clip.create_model_and_transforms(
            "ViT-B-32", pretrained="laion2b_s34b_b79k",
        )
        self.model.eval()
        self.tokenizer = open_clip.get_tokenizer("ViT-B-32")

        self.behaviours = list(self.PROMPTS.keys())
        tokens = self.tokenizer(list(self.PROMPTS.values()))
        with torch.no_grad():
            self.text_embeddings = self.model.encode_text(tokens)
            self.text_embeddings = F.normalize(self.text_embeddings, dim=-1)

    def run(self, record: FrameRecord) -> FrameRecord:
        img = Image.open(record.frame_path).convert("RGB")
        if record.horse_bounding_box:
            img = img.crop(record.horse_bounding_box)

        tensor = self.preprocess(img).unsqueeze(0)
        with torch.no_grad():
            image_emb = self.model.encode_image(tensor)
            image_emb = F.normalize(image_emb, dim=-1)

        similarities = (image_emb @ self.text_embeddings.T).squeeze(0)
        best_idx = similarities.argmax().item()
        record.behaviour = self.behaviours[best_idx]
        print(f"[ClassifyBehaviour] {record.behaviour} (score={similarities[best_idx].item():.3f})")
        return record


# Ordered list of stages — add, remove, or reorder here
STAGES = [DetectHorse(), DetectHorseHead(), IdentifyHorse(), ClassifyBehaviour()]


def process(record: FrameRecord):
    """Run a record through all pipeline stages, then write to DB."""
    for stage in STAGES:
        record = stage(record)
        if not record.horse_detected:
            return  # no horse found, discard
    write_record(record)
