from abc import ABC, abstractmethod
import base64
import json
import io
import os

import open_clip
import timm
import torch
import torch.nn.functional as F
from PIL import Image
from langchain_core.messages import HumanMessage
from langchain_openai import ChatOpenAI
from timm.data import create_transform, resolve_data_config
from transformers import Owlv2ForObjectDetection, Owlv2Processor
from ultralytics import YOLO
from pydantic import BaseModel, Field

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



class BehaviourResult(BaseModel):
    behaviour: Behaviour = Field(
        description=(
            "One of: eating, drinking, standing, walking, trotting, "
            "lying_down, rolling, unknown"
        )
    )
    confidence: float = Field(ge=0.0, le=1.0)
    reasoning: str = Field(
        description="Brief visual evidence for the classification."
    )


class ClassifyBehaviourLLM(Step):
    """Classify horse behaviour using a local vision LLM via LM Studio."""

    def __init__(self):
        self.llm = ChatOpenAI(
            model=os.environ["LM_STUDIO_MODEL"],
            base_url=os.environ["LM_STUDIO_URL"],
            api_key="lm-studio",
            temperature=0,
        )

    def _image_to_data_url(self, img: Image.Image) -> str:
        buf = io.BytesIO()
        img.save(buf, format="JPEG")
        b64 = base64.b64encode(buf.getvalue()).decode("utf-8")
        return f"data:image/jpeg;base64,{b64}"

    def _parse_result(self, response) -> BehaviourResult | None:
        """Best-effort parse for OpenAI-compatible local models.

        LangChain's native structured-output path depends on backend-specific
        metadata (`parsed` / `refusal`) that LM Studio does not always provide.
        This fallback accepts either a parsed payload in `additional_kwargs` or
        a JSON object in the message content.
        """

        parsed = response.additional_kwargs.get("parsed")
        if parsed is not None:
            if isinstance(parsed, BehaviourResult):
                return parsed
            if isinstance(parsed, dict):
                return BehaviourResult.model_validate(parsed)

        content = response.content
        if isinstance(content, list):
            content = "".join(
                part.get("text", "") for part in content if isinstance(part, dict)
            )
        if not isinstance(content, str):
            return None

        content = content.strip()
        if not content:
            return None

        try:
            return BehaviourResult.model_validate_json(content)
        except Exception:
            start = content.find("{")
            end = content.rfind("}")
            if start == -1 or end == -1 or end <= start:
                return None
            try:
                return BehaviourResult.model_validate(
                    json.loads(content[start : end + 1])
                )
            except Exception:
                return None

    def run(self, record: FrameRecord) -> FrameRecord:
        img = Image.open(record.frame_path).convert("RGB")

        if record.horse_bounding_box:
            img = img.crop(record.horse_bounding_box)

        data_url = self._image_to_data_url(img)

        msg = HumanMessage(
            content=[
                {
                    "type": "text",
                    "text": (
                        "Classify the horse's behaviour in this image.\n\n"
                        "You must choose exactly one of these values:\n"
                        "- eating: a horse eating grass or hay\n"
                        "- standing: a horse standing still\n"
                        "- walking: a horse walking\n"
                        "- trotting: a horse trotting or running\n"
                        "- lying_down: a horse lying down on the ground\n"
                        "- rolling: a horse rolling on its back\n"
                        "- drinking: a horse drinking water\n"
                        "Return a JSON object with keys behaviour, confidence, and reasoning. "
                        "Do not include any extra text."
                    ),
                },
                {
                    "type": "image_url",
                    "image_url": {"url": data_url},
                },
            ]
        )

        try:
            response = self.llm.invoke([msg])
            result = self._parse_result(response)
            if result is None:
                raise ValueError(f"Could not parse behaviour result from: {response!r}")

            record.behaviour = result.behaviour

            print(
                f"[ClassifyBehaviourLLM] {record.behaviour} "
                f"(confidence={result.confidence:.2f}) — {result.reasoning}"
            )

        except Exception as e:
            print(f"[ClassifyBehaviourLLM] Failed to classify behaviour: {e}")
            record.behaviour = Behaviour.UNKNOWN

        return record



# Ordered list of stages — add, remove, or reorder here
STAGES = [DetectHorse(), DetectHorseHead(), IdentifyHorse(), ClassifyBehaviourLLM()]


def process(record: FrameRecord):
    """Run a record through all pipeline stages, then write to DB."""
    for stage in STAGES:
        record = stage(record)
        if not record.horse_detected:
            return  # no horse found, discard
    write_record(record)
