"""
image_generator.py
Generates images via Nano Banana 2 (gemini-3.1-flash-image-preview).
Highest quality: 4K landscape output with exponential backoff retry.
"""

from __future__ import annotations
import os
import time
import base64
import logging
from pathlib import Path
from typing import Optional

from google import genai
from google.genai import types

from prompt_parser import ImagePrompt, PipelineConfig

logger = logging.getLogger(__name__)

# Nano Banana 2 — highest quality, 4K support, landscape
IMAGE_MODEL = "gemini-3.1-flash-image-preview"

# Quality suffix appended to every prompt to lock in max quality settings
QUALITY_SUFFIX = (
    " Shot on Phase One IQ4 150MP medium format digital back, 35mm equivalent lens. "
    "16:9 landscape crop. 4K resolution. Ultra-high detail. "
    "Photorealistic ray-traced rendering. Neutral warm color grade, slightly desaturated. "
    "No HDR processing. No lens flare. No god rays. No vignetting. "
    "No AI composite artifacts. No fantasy geometry. No oversaturation."
)


class ImageGenerationError(Exception):
    pass


def _get_client() -> genai.Client:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise ImageGenerationError(
            "GEMINI_API_KEY not set. Add it to your .env file."
        )
    return genai.Client(api_key=api_key)


def generate_image(
    image_prompt: ImagePrompt,
    config: PipelineConfig,
    reference_image_paths: Optional[list[Path]] = None,
    max_retries: int = 4,
) -> Path:
    """
    Generate a single image via Nano Banana 2.
    Returns the path to the saved PNG file.
    Retries with exponential backoff on transient errors.
    """
    client = _get_client()
    output_path = config.get_image_path(image_prompt.id)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    full_prompt = image_prompt.prompt + QUALITY_SUFFIX

    # Build content parts — prompt text + any reference images
    content_parts = []

    if reference_image_paths:
        for ref_path in reference_image_paths:
            if ref_path.exists():
                logger.info(f"  Using reference image: {ref_path.name}")
                with open(ref_path, "rb") as f:
                    image_data = base64.b64encode(f.read()).decode("utf-8")
                content_parts.append(
                    types.Part.from_bytes(
                        data=base64.b64decode(image_data),
                        mime_type="image/png",
                    )
                )

    content_parts.append(types.Part.from_text(text=full_prompt))

    for attempt in range(1, max_retries + 1):
        try:
            logger.info(f"  Generating image '{image_prompt.label}' (attempt {attempt}/{max_retries})...")

            response = client.models.generate_content(
                model=IMAGE_MODEL,
                contents=content_parts,
                config=types.GenerateContentConfig(
                    response_modalities=["IMAGE", "TEXT"],
                    response_mime_type="image/png",
                ),
            )

            # Extract image data from response
            image_saved = False
            for part in response.candidates[0].content.parts:
                if part.inline_data is not None:
                    image_bytes = part.inline_data.data
                    with open(output_path, "wb") as f:
                        f.write(image_bytes)
                    image_saved = True
                    logger.info(f"  ✓ Saved: {output_path}")
                    break

            if not image_saved:
                # Check if model returned text explaining refusal
                text_parts = [
                    p.text for p in response.candidates[0].content.parts
                    if hasattr(p, "text") and p.text
                ]
                reason = " ".join(text_parts) if text_parts else "No image in response."
                raise ImageGenerationError(f"No image returned. Model said: {reason}")

            return output_path

        except ImageGenerationError:
            raise

        except Exception as e:
            wait = 2 ** attempt
            logger.warning(f"  Attempt {attempt} failed: {e}. Retrying in {wait}s...")
            if attempt == max_retries:
                raise ImageGenerationError(
                    f"Failed to generate image '{image_prompt.id}' after {max_retries} attempts: {e}"
                ) from e
            time.sleep(wait)

    # Should never reach here
    raise ImageGenerationError(f"Exhausted retries for image '{image_prompt.id}'")


def generate_all_images(
    config: PipelineConfig,
    skip_existing: bool = False,
) -> dict[str, Path]:
    """
    Generate all images in the config.
    Returns a dict mapping image_id -> output path.
    """
    results: dict[str, Path] = {}

    for image_prompt in config.images:
        output_path = config.get_image_path(image_prompt.id)

        if skip_existing and output_path.exists():
            logger.info(f"  Skipping '{image_prompt.label}' — already exists.")
            results[image_prompt.id] = output_path
            continue

        # Use any already-generated images as style references for consistency
        # Feed all previously approved images as style reference
        existing_refs = [
            path for path in results.values()
            if path.exists()
        ]

        path = generate_image(
            image_prompt=image_prompt,
            config=config,
            reference_image_paths=existing_refs[:4],  # Cap at 4 refs to avoid token bloat
        )
        results[image_prompt.id] = path

    return results


def regenerate_image(
    image_id: str,
    config: PipelineConfig,
    approved_image_paths: dict[str, Path],
) -> Path:
    """Regenerate a single rejected image, using approved images as style references."""
    image_prompt = next(
        (img for img in config.images if img.id == image_id), None
    )
    if image_prompt is None:
        raise ImageGenerationError(f"Unknown image id: '{image_id}'")

    # Remove the old file so a clean version is generated
    old_path = config.get_image_path(image_id)
    if old_path.exists():
        old_path.unlink()

    ref_paths = list(approved_image_paths.values())[:4]
    return generate_image(
        image_prompt=image_prompt,
        config=config,
        reference_image_paths=ref_paths,
    )
