"""
prompt_parser.py
Parses the YAML prompt file into typed dataclasses.
"""

from __future__ import annotations
import yaml
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional


@dataclass
class ImagePrompt:
    id: str
    label: str
    prompt: str


@dataclass
class VideoClipPrompt:
    id: str
    label: str
    prompt: str
    duration_seconds: int
    reference_images: List[str] = field(default_factory=list)


@dataclass
class PipelineConfig:
    project: str
    output_dir: Path
    images: List[ImagePrompt]
    video_clips: List[VideoClipPrompt]

    def image_output_dir(self) -> Path:
        return self.output_dir / "images"

    def video_output_dir(self) -> Path:
        return self.output_dir / "video"

    def final_output_dir(self) -> Path:
        return self.output_dir / "final"

    def get_image_path(self, image_id: str) -> Path:
        return self.image_output_dir() / f"{image_id}.png"

    def get_clip_path(self, clip_id: str) -> Path:
        return self.video_output_dir() / f"{clip_id}.mp4"

    def get_final_path(self) -> Path:
        safe_name = self.project.replace(" ", "_")
        return self.final_output_dir() / f"{safe_name}_final.mp4"


class PromptParseError(Exception):
    pass


def parse_prompt_file(filepath: str | Path) -> PipelineConfig:
    """Parse a YAML prompt file and return a validated PipelineConfig."""
    path = Path(filepath)
    if not path.exists():
        raise PromptParseError(f"Prompt file not found: {filepath}")

    with open(path, "r") as f:
        data = yaml.safe_load(f)

    if not isinstance(data, dict):
        raise PromptParseError("Prompt file must be a YAML mapping at the top level.")

    # Required top-level fields
    for required in ("project", "output_dir", "images", "video_clips"):
        if required not in data:
            raise PromptParseError(f"Missing required field: '{required}'")

    # Parse images
    images = []
    seen_image_ids = set()
    for i, img in enumerate(data["images"]):
        for field_name in ("id", "label", "prompt"):
            if field_name not in img:
                raise PromptParseError(f"Image #{i+1} is missing required field: '{field_name}'")
        if img["id"] in seen_image_ids:
            raise PromptParseError(f"Duplicate image id: '{img['id']}'")
        seen_image_ids.add(img["id"])
        images.append(ImagePrompt(
            id=img["id"],
            label=img["label"],
            prompt=img["prompt"].strip(),
        ))

    # Parse video clips
    clips = []
    seen_clip_ids = set()
    for i, clip in enumerate(data["video_clips"]):
        for field_name in ("id", "label", "prompt", "duration_seconds"):
            if field_name not in clip:
                raise PromptParseError(f"Clip #{i+1} is missing required field: '{field_name}'")
        if clip["id"] in seen_clip_ids:
            raise PromptParseError(f"Duplicate clip id: '{clip['id']}'")
        seen_clip_ids.add(clip["id"])

        # Validate reference image IDs exist
        ref_images = clip.get("reference_images", [])
        for ref_id in ref_images:
            if ref_id not in seen_image_ids:
                raise PromptParseError(
                    f"Clip '{clip['id']}' references unknown image id: '{ref_id}'"
                )

        clips.append(VideoClipPrompt(
            id=clip["id"],
            label=clip["label"],
            prompt=clip["prompt"].strip(),
            duration_seconds=int(clip["duration_seconds"]),
            reference_images=ref_images,
        ))

    output_dir = Path(data["output_dir"])

    return PipelineConfig(
        project=data["project"],
        output_dir=output_dir,
        images=images,
        video_clips=clips,
    )
