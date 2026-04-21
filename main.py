"""
main.py
CLI entrypoint for the NYA TI Video Pipeline.

Usage:
  python main.py --prompts prompts.yaml
  python main.py --prompts prompts.yaml --images-only
  python main.py --prompts prompts.yaml --video-only
  python main.py --prompts prompts.yaml --port 8080
"""

from __future__ import annotations
import argparse
import logging
import os
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

from prompt_parser import parse_prompt_file, PromptParseError
from image_generator import generate_all_images, regenerate_image, ImageGenerationError
from video_generator import generate_all_clips, VideoGenerationError
from review_ui import ReviewServer
from assembler import assemble_clips, AssemblyError


# ─── Logging ──────────────────────────────────────────────────────────────────

def setup_logging(verbose: bool = False):
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s  %(message)s",
        datefmt="%H:%M:%S",
    )
    # Suppress noisy third-party loggers
    for lib in ("urllib3", "werkzeug", "httpx", "httpcore", "google"):
        logging.getLogger(lib).setLevel(logging.WARNING)


# ─── Banner ───────────────────────────────────────────────────────────────────

BANNER = """
╔══════════════════════════════════════════════════════════╗
║           NYA TI Video Pipeline                          ║
║           Nabih Youssef Associates                       ║
║           Image: Nano Banana 2  │  Video: Veo 3          ║
╚══════════════════════════════════════════════════════════╝
"""


# ─── Pipeline Stages ──────────────────────────────────────────────────────────

def stage_generate_images(config, skip_existing: bool) -> dict[str, Path]:
    """Stage 1: Generate all images via Nano Banana 2."""
    print(f"\n{'─'*60}")
    print(f"  STAGE 1 — Image Generation")
    print(f"  Model : gemini-3.1-flash-image-preview (Nano Banana 2)")
    print(f"  Images: {len(config.images)}")
    print(f"{'─'*60}\n")

    try:
        results = generate_all_images(config, skip_existing=skip_existing)
        print(f"\n  ✓ All {len(results)} images generated.\n")
        return results
    except ImageGenerationError as e:
        print(f"\n  ✗ Image generation failed: {e}", file=sys.stderr)
        sys.exit(1)


def stage_review_images(config, port: int) -> dict[str, Path]:
    """Stage 2: Browser-based image review. Blocks until all approved."""
    print(f"\n{'─'*60}")
    print(f"  STAGE 2 — Image Review")
    print(f"  Opening browser at http://127.0.0.1:{port}")
    print(f"  Approve all {len(config.images)} images to continue.")
    print(f"{'─'*60}\n")

    def on_regenerate(image_id: str, approved_paths: dict[str, Path]) -> Path:
        print(f"\n  ↺ Regenerating image: {image_id}")
        try:
            path = regenerate_image(image_id, config, approved_paths)
            print(f"  ✓ Regenerated: {path.name}")
            return path
        except ImageGenerationError as e:
            print(f"  ✗ Regeneration failed: {e}")
            raise

    server = ReviewServer(config=config, on_regenerate=on_regenerate, port=port)
    server.start(open_browser=True)

    print("  Waiting for image review in browser...\n")
    approved_paths = server.wait_for_approval()

    print(f"\n  ✓ All {len(approved_paths)} images approved. Proceeding to video generation.\n")
    return approved_paths


def stage_generate_video(config, approved_image_paths: dict[str, Path]) -> dict[str, Path]:
    """Stage 3: Generate video clips via Veo 3."""
    print(f"\n{'─'*60}")
    print(f"  STAGE 3 — Video Clip Generation")
    print(f"  Model : veo-3.0-generate-preview (Veo 3)")
    print(f"  Clips : {len(config.video_clips)}")
    print(f"  Note  : Each clip may take 2–5 minutes. Pipeline polls automatically.")
    print(f"{'─'*60}\n")

    try:
        results = generate_all_clips(config, approved_image_paths)
        print(f"\n  ✓ All {len(results)} clips generated.\n")
        return results
    except VideoGenerationError as e:
        print(f"\n  ✗ Video generation failed: {e}", file=sys.stderr)
        sys.exit(1)


def stage_assemble(config, clip_paths: dict[str, Path]) -> Path:
    """Stage 4: Assemble clips into final MP4."""
    print(f"\n{'─'*60}")
    print(f"  STAGE 4 — Final Assembly")
    print(f"  Output: {config.get_final_path()}")
    print(f"{'─'*60}\n")

    try:
        final_path = assemble_clips(config, clip_paths, crossfade_seconds=0.5)
        return final_path
    except AssemblyError as e:
        print(f"\n  ✗ Assembly failed: {e}", file=sys.stderr)
        sys.exit(1)


# ─── CLI ──────────────────────────────────────────────────────────────────────

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="NYA TI Video Pipeline — Generate architectural images and video from prompts.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python main.py --prompts prompts.yaml
  python main.py --prompts prompts.yaml --images-only
  python main.py --prompts prompts.yaml --video-only
  python main.py --prompts prompts.yaml --port 8080 --verbose
        """
    )
    parser.add_argument(
        "--prompts", required=True,
        help="Path to the YAML prompt file (see prompts.example.yaml)"
    )
    parser.add_argument(
        "--images-only", action="store_true",
        help="Generate and review images only; skip video generation"
    )
    parser.add_argument(
        "--video-only", action="store_true",
        help="Skip image generation (use existing images); go straight to video"
    )
    parser.add_argument(
        "--skip-existing", action="store_true",
        help="Skip re-generating files that already exist on disk"
    )
    parser.add_argument(
        "--port", type=int, default=5050,
        help="Port for the browser review UI (default: 5050)"
    )
    parser.add_argument(
        "--no-browser", action="store_true",
        help="Don't auto-open the browser (print URL instead)"
    )
    parser.add_argument(
        "--verbose", action="store_true",
        help="Enable verbose debug logging"
    )
    return parser.parse_args()


def main():
    args = parse_args()
    setup_logging(verbose=args.verbose)
    load_dotenv()

    print(BANNER)

    # Validate API key early
    if not os.getenv("GEMINI_API_KEY"):
        print("  ✗ GEMINI_API_KEY not set.", file=sys.stderr)
        print("  Add it to a .env file:  GEMINI_API_KEY=your_key_here", file=sys.stderr)
        sys.exit(1)

    # Parse prompt file
    print(f"  Loading prompts from: {args.prompts}\n")
    try:
        config = parse_prompt_file(args.prompts)
    except PromptParseError as e:
        print(f"  ✗ Prompt file error: {e}", file=sys.stderr)
        sys.exit(1)

    # Create output directories
    config.image_output_dir().mkdir(parents=True, exist_ok=True)
    config.video_output_dir().mkdir(parents=True, exist_ok=True)
    config.final_output_dir().mkdir(parents=True, exist_ok=True)

    print(f"  Project : {config.project}")
    print(f"  Images  : {len(config.images)}")
    print(f"  Clips   : {len(config.video_clips)}")
    print(f"  Output  : {config.output_dir.resolve()}")

    t_start = time.time()

    # ── Stage 1: Generate Images ──────────────────────────────────────────────
    if not args.video_only:
        stage_generate_images(config, skip_existing=args.skip_existing)
    else:
        print("\n  --video-only: Skipping image generation.")
        # Verify images exist
        missing = [
            img.id for img in config.images
            if not config.get_image_path(img.id).exists()
        ]
        if missing:
            print(f"  ✗ Missing image files for: {missing}", file=sys.stderr)
            print("  Run without --video-only first to generate images.", file=sys.stderr)
            sys.exit(1)

    if args.images_only and not args.video_only:
        # Run review, then stop
        stage_review_images(config, port=args.port)
        elapsed = time.time() - t_start
        print(f"\n  Pipeline complete (images only) in {elapsed:.0f}s\n")
        return

    # ── Stage 2: Review Images ────────────────────────────────────────────────
    approved_paths = stage_review_images(config, port=args.port)

    # ── Stage 3: Generate Video Clips ─────────────────────────────────────────
    clip_paths = stage_generate_video(config, approved_paths)

    # ── Stage 4: Assemble Final Video ─────────────────────────────────────────
    final_path = stage_assemble(config, clip_paths)

    elapsed = time.time() - t_start
    minutes = int(elapsed // 60)
    seconds = int(elapsed % 60)

    print(f"\n{'═'*60}")
    print(f"  ✓ Pipeline complete in {minutes}m {seconds}s")
    print(f"  Final video: {final_path.resolve()}")
    print(f"{'═'*60}\n")


if __name__ == "__main__":
    main()
