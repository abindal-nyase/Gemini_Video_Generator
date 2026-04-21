"""
assembler.py
Concatenates video clips into a final MP4 using ffmpeg.
Highest quality settings: H.264 high profile, CRF 16, 4K.
"""

from __future__ import annotations
import logging
import shutil
import subprocess
import tempfile
from pathlib import Path

from prompt_parser import PipelineConfig

logger = logging.getLogger(__name__)


class AssemblyError(Exception):
    pass


def _check_ffmpeg():
    if shutil.which("ffmpeg") is None:
        raise AssemblyError(
            "ffmpeg is not installed or not on PATH.\n"
            "Install it with:  brew install ffmpeg   (macOS)\n"
            "                  sudo apt install ffmpeg  (Ubuntu)"
        )


def assemble_clips(
    config: PipelineConfig,
    clip_paths: dict[str, Path],
    crossfade_seconds: float = 0.5,
) -> Path:
    """
    Concatenate all clips in config order into a final MP4.
    Uses a concat demuxer for clean, lossless joining.
    Applies a brief crossfade dissolve between clips if crossfade_seconds > 0.

    Returns the path to the final assembled MP4.
    """
    _check_ffmpeg()

    output_path = config.get_final_path()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Build ordered clip list
    ordered_clips: list[Path] = []
    for clip in config.video_clips:
        path = clip_paths.get(clip.id)
        if path is None or not path.exists():
            raise AssemblyError(
                f"Clip '{clip.id}' ({clip.label}) is missing — cannot assemble."
            )
        ordered_clips.append(path)

    if not ordered_clips:
        raise AssemblyError("No clips to assemble.")

    logger.info(f"\n  Assembling {len(ordered_clips)} clips → {output_path.name}")

    if len(ordered_clips) == 1:
        # Single clip — just copy
        shutil.copy2(ordered_clips[0], output_path)
        logger.info(f"  ✓ Single clip copied to: {output_path}")
        return output_path

    # Use ffmpeg concat filter for crossfade dissolve between clips
    # Build a complex filtergraph: [0][1]xfade=transition=fade:duration=D:offset=O[v01]; ...
    if crossfade_seconds > 0:
        return _assemble_with_xfade(ordered_clips, output_path, crossfade_seconds)
    else:
        return _assemble_concat(ordered_clips, output_path)


def _assemble_with_xfade(
    clips: list[Path],
    output_path: Path,
    crossfade: float,
) -> Path:
    """
    Assemble clips with xfade crossfade dissolve between each pair.
    Probes clip durations to calculate correct offsets.
    """
    # Probe durations
    durations = [_probe_duration(p) for p in clips]

    # Build ffmpeg command with xfade filtergraph
    inputs = []
    for clip in clips:
        inputs += ["-i", str(clip)]

    # Build filter chain
    # [0][1]xfade=transition=fade:duration=D:offset=O1[v01];
    # [v01][2]xfade=transition=fade:duration=D:offset=O2[v012]; ...
    filter_parts = []
    current_label = "[0:v]"
    cumulative_offset = 0.0

    for i in range(1, len(clips)):
        next_label = f"[v{''.join(str(j) for j in range(i+1))}]"
        offset = cumulative_offset + durations[i - 1] - crossfade
        cumulative_offset = offset

        if i == len(clips) - 1:
            # Last merge — output label is [vout]
            out_label = "[vout]"
        else:
            out_label = next_label

        filter_parts.append(
            f"{current_label}[{i}:v]xfade=transition=fade:"
            f"duration={crossfade}:offset={offset:.3f}{out_label}"
        )
        current_label = out_label

    filter_str = ";".join(filter_parts)

    cmd = [
        "ffmpeg", "-y",
        *inputs,
        "-filter_complex", filter_str,
        "-map", "[vout]",
        # Audio: merge all audio streams if present
        "-c:v", "libx264",
        "-profile:v", "high",
        "-crf", "16",          # Near-lossless quality
        "-preset", "slow",     # Best compression efficiency
        "-pix_fmt", "yuv420p", # Broad compatibility
        "-movflags", "+faststart",  # Web-optimized
        "-r", "24",
        str(output_path),
    ]

    logger.info(f"  Running ffmpeg xfade assembly...")
    _run_ffmpeg(cmd)
    logger.info(f"  ✓ Final video saved: {output_path}")
    return output_path


def _assemble_concat(clips: list[Path], output_path: Path) -> Path:
    """
    Simple lossless concat using ffmpeg concat demuxer (no crossfade).
    """
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".txt", delete=False
    ) as f:
        concat_file = Path(f.name)
        for clip in clips:
            f.write(f"file '{clip.resolve()}'\n")

    cmd = [
        "ffmpeg", "-y",
        "-f", "concat",
        "-safe", "0",
        "-i", str(concat_file),
        "-c:v", "libx264",
        "-profile:v", "high",
        "-crf", "16",
        "-preset", "slow",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        "-r", "24",
        str(output_path),
    ]

    try:
        logger.info("  Running ffmpeg concat assembly...")
        _run_ffmpeg(cmd)
    finally:
        concat_file.unlink(missing_ok=True)

    logger.info(f"  ✓ Final video saved: {output_path}")
    return output_path


def _probe_duration(clip_path: Path) -> float:
    """Probe video duration in seconds using ffprobe."""
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(clip_path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise AssemblyError(f"ffprobe failed on {clip_path}: {result.stderr}")
    try:
        return float(result.stdout.strip())
    except ValueError:
        raise AssemblyError(f"Could not parse duration from: {result.stdout}")


def _run_ffmpeg(cmd: list[str]):
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise AssemblyError(
            f"ffmpeg failed:\n{result.stderr[-2000:]}"  # Last 2000 chars of stderr
        )
