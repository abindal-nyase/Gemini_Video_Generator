"""
tests/test_assembler.py
Unit tests for assembler.py — ffmpeg calls are mocked.
"""
import pytest
from pathlib import Path
from unittest.mock import patch, MagicMock
import sys

sys.path.insert(0, str(Path(__file__).parent.parent))

from prompt_parser import PipelineConfig, ImagePrompt, VideoClipPrompt
from assembler import assemble_clips, AssemblyError


# ─── Helpers ──────────────────────────────────────────────────────────────────

def make_config(tmp_path: Path) -> PipelineConfig:
    return PipelineConfig(
        project="Test Project",
        output_dir=tmp_path,
        images=[],
        video_clips=[
            VideoClipPrompt(id="clip_01", label="A", prompt="P", duration_seconds=3),
            VideoClipPrompt(id="clip_02", label="B", prompt="Q", duration_seconds=3),
            VideoClipPrompt(id="clip_03", label="C", prompt="R", duration_seconds=2),
        ],
    )


def make_clip_files(config: PipelineConfig, tmp_path: Path) -> dict[str, Path]:
    config.video_output_dir().mkdir(parents=True, exist_ok=True)
    paths = {}
    for clip in config.video_clips:
        p = config.get_clip_path(clip.id)
        p.write_bytes(b"FAKE_MP4")
        paths[clip.id] = p
    return paths


# ─── Happy Path ───────────────────────────────────────────────────────────────

def test_assemble_creates_output_directory(tmp_path):
    config = make_config(tmp_path)
    clip_paths = make_clip_files(config, tmp_path)

    with patch("assembler.shutil.which", return_value="/usr/bin/ffmpeg"), \
         patch("assembler._probe_duration", return_value=3.0), \
         patch("assembler._run_ffmpeg") as mock_ffmpeg:

        # Create a fake output file to simulate ffmpeg writing it
        def fake_run(cmd):
            output = Path(cmd[-1])
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(b"FAKE_FINAL_MP4")

        mock_ffmpeg.side_effect = fake_run
        result = assemble_clips(config, clip_paths, crossfade_seconds=0.0)

    assert config.final_output_dir().exists()


def test_assemble_single_clip_copies_without_ffmpeg(tmp_path):
    config = PipelineConfig(
        project="Test",
        output_dir=tmp_path,
        images=[],
        video_clips=[
            VideoClipPrompt(id="clip_01", label="A", prompt="P", duration_seconds=3),
        ],
    )
    config.video_output_dir().mkdir(parents=True)
    config.final_output_dir().mkdir(parents=True)
    clip_path = config.get_clip_path("clip_01")
    clip_path.write_bytes(b"SINGLE_CLIP")
    clip_paths = {"clip_01": clip_path}

    with patch("assembler.shutil.which", return_value="/usr/bin/ffmpeg"):
        result = assemble_clips(config, clip_paths)

    assert result.exists()
    assert result.read_bytes() == b"SINGLE_CLIP"


def test_assemble_final_path_contains_project_name(tmp_path):
    config = make_config(tmp_path)
    clip_paths = make_clip_files(config, tmp_path)

    with patch("assembler.shutil.which", return_value="/usr/bin/ffmpeg"), \
         patch("assembler._probe_duration", return_value=3.0), \
         patch("assembler._run_ffmpeg") as mock_ffmpeg:

        def fake_run(cmd):
            output = Path(cmd[-1])
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(b"MP4")

        mock_ffmpeg.side_effect = fake_run
        result = assemble_clips(config, clip_paths, crossfade_seconds=0.0)

    assert "Test_Project" in result.name


# ─── Error Cases ──────────────────────────────────────────────────────────────

def test_assemble_raises_when_ffmpeg_not_installed(tmp_path):
    config = make_config(tmp_path)
    clip_paths = make_clip_files(config, tmp_path)

    with patch("assembler.shutil.which", return_value=None):
        with pytest.raises(AssemblyError, match="ffmpeg"):
            assemble_clips(config, clip_paths)


def test_assemble_raises_when_clip_file_missing(tmp_path):
    config = make_config(tmp_path)
    # Only provide clip_01 and clip_02, not clip_03
    config.video_output_dir().mkdir(parents=True, exist_ok=True)
    clip_paths = {
        "clip_01": config.get_clip_path("clip_01"),
        "clip_02": config.get_clip_path("clip_02"),
        # clip_03 intentionally missing
    }
    for p in clip_paths.values():
        p.write_bytes(b"FAKE")

    with patch("assembler.shutil.which", return_value="/usr/bin/ffmpeg"):
        with pytest.raises(AssemblyError, match="clip_03"):
            assemble_clips(config, clip_paths)


def test_assemble_raises_when_clip_path_value_is_none(tmp_path):
    config = make_config(tmp_path)
    config.video_output_dir().mkdir(parents=True, exist_ok=True)
    clip_paths = {
        "clip_01": config.get_clip_path("clip_01"),
        "clip_02": config.get_clip_path("clip_02"),
        "clip_03": None,  # None value
    }
    # Write clip_01 and clip_02
    for cid, p in clip_paths.items():
        if p:
            p.write_bytes(b"FAKE")

    with patch("assembler.shutil.which", return_value="/usr/bin/ffmpeg"):
        with pytest.raises(AssemblyError):
            assemble_clips(config, clip_paths)


def test_assemble_raises_when_no_clips(tmp_path):
    config = PipelineConfig(
        project="Empty",
        output_dir=tmp_path,
        images=[],
        video_clips=[],
    )
    with patch("assembler.shutil.which", return_value="/usr/bin/ffmpeg"):
        with pytest.raises(AssemblyError, match="No clips"):
            assemble_clips(config, {})
