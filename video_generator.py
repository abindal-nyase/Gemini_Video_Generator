"""
video_generator.py
Generates video clips via Veo 3 (veo-3.0-generate-preview).
Polls until complete with exponential backoff. Highest quality landscape output.
"""

from __future__ import annotations
import os
import time
import logging
from pathlib import Path

from google import genai
from google.genai import types

from prompt_parser import VideoClipPrompt, PipelineConfig

logger = logging.getLogger(__name__)

VIDEO_MODEL = "veo-3.0-generate-preview"

# Quality suffix for all video prompts
VIDEO_QUALITY_SUFFIX = (
    " 16:9 landscape aspect ratio. Cinematic 24fps, 180-degree shutter angle. "
    "4K resolution. Photorealistic ray-traced rendering. "
    "Fluid motorized camera movement only — no handheld shake, no jitter. "
    "No speed ramps. No rack focus mid-shot. No lens flare. No HDR halos. "
    "No vignetting. Neutral warm color grade, slightly desaturated. "
    "No people unless specified. No fantasy geometry."
)

# Poll interval and timeout settings
POLL_INTERVAL_SECONDS = 15
MAX_WAIT_SECONDS = 600  # 10 minutes per clip


class VideoGenerationError(Exception):
    pass


def _get_client() -> genai.Client:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise VideoGenerationError(
            "GEMINI_API_KEY not set. Add it to your .env file."
        )
    return genai.Client(api_key=api_key)


def generate_clip(
    clip_prompt: VideoClipPrompt,
    config: PipelineConfig,
    approved_image_paths: dict[str, Path],
) -> Path:
    """
    Submit a video generation job to Veo 3, poll until complete, save to disk.
    Returns the path to the saved MP4 file.
    """
    client = _get_client()
    output_path = config.get_clip_path(clip_prompt.id)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    full_prompt = clip_prompt.prompt + VIDEO_QUALITY_SUFFIX

    # Build reference image list for this clip
    reference_image_paths = [
        approved_image_paths[ref_id]
        for ref_id in clip_prompt.reference_images
        if ref_id in approved_image_paths and approved_image_paths[ref_id].exists()
    ]

    logger.info(f"\n  Submitting video job: '{clip_prompt.label}'")
    if reference_image_paths:
        logger.info(f"  Reference images: {[p.name for p in reference_image_paths]}")

    # Build image inputs for Veo 3
    # Veo 3 accepts a first_frame_image for visual grounding
    image_input = None
    if reference_image_paths:
        first_ref = reference_image_paths[0]
        with open(first_ref, "rb") as f:
            image_bytes = f.read()
        image_input = types.Image(
            image_bytes=image_bytes,
            mime_type="image/png",
        )

    try:
        # Submit the generation job
        operation = client.models.generate_videos(
            model=VIDEO_MODEL,
            prompt=full_prompt,
            image=image_input,
            config=types.GenerateVideosConfig(
                aspect_ratio="16:9",
                duration_seconds=clip_prompt.duration_seconds,
                number_of_videos=1,
                enhance_prompt=True,
            ),
        )

        logger.info(f"  Job submitted. Polling every {POLL_INTERVAL_SECONDS}s (max {MAX_WAIT_SECONDS}s)...")

        # Poll until done
        elapsed = 0
        while not operation.done:
            time.sleep(POLL_INTERVAL_SECONDS)
            elapsed += POLL_INTERVAL_SECONDS
            operation = client.operations.get(operation)

            status_str = "processing"
            if hasattr(operation, "metadata") and operation.metadata:
                pct = getattr(operation.metadata, "progress_percent", None)
                if pct is not None:
                    status_str = f"{pct:.0f}% complete"

            logger.info(f"  [{elapsed}s elapsed] Status: {status_str}")

            if elapsed >= MAX_WAIT_SECONDS:
                raise VideoGenerationError(
                    f"Clip '{clip_prompt.id}' timed out after {MAX_WAIT_SECONDS}s."
                )

        # Extract video from completed operation
        if not operation.response or not operation.response.generated_videos:
            raise VideoGenerationError(
                f"Veo 3 returned no video for clip '{clip_prompt.id}'."
            )

        generated_video = operation.response.generated_videos[0]

        # Download video bytes
        video_bytes = client.files.download(file=generated_video.video)

        with open(output_path, "wb") as f:
            f.write(video_bytes)

        logger.info(f"  ✓ Saved clip: {output_path}")
        return output_path

    except VideoGenerationError:
        raise
    except Exception as e:
        raise VideoGenerationError(
            f"Failed to generate clip '{clip_prompt.id}': {e}"
        ) from e


def generate_all_clips(
    config: PipelineConfig,
    approved_image_paths: dict[str, Path],
    skip_existing: bool = False,
) -> dict[str, Path]:
    """
    Generate all video clips sequentially.
    Returns dict mapping clip_id -> output path.
    """
    results: dict[str, Path] = {}
    total = len(config.video_clips)

    for i, clip in enumerate(config.video_clips, 1):
        output_path = config.get_clip_path(clip.id)

        if skip_existing and output_path.exists():
            logger.info(f"  [{i}/{total}] Skipping '{clip.label}' — already exists.")
            results[clip.id] = output_path
            continue

        logger.info(f"\n[{i}/{total}] Generating clip: {clip.label}")
        path = generate_clip(
            clip_prompt=clip,
            config=config,
            approved_image_paths=approved_image_paths,
        )
        results[clip.id] = path

    return results
