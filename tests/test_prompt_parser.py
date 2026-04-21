"""
tests/test_prompt_parser.py
Unit tests for prompt_parser.py
"""
import pytest
import tempfile
import yaml
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).parent.parent))

from prompt_parser import parse_prompt_file, PromptParseError, PipelineConfig


# ─── Fixtures ─────────────────────────────────────────────────────────────────

def make_yaml_file(data: dict) -> str:
    """Write a dict to a temp YAML file, return its path."""
    f = tempfile.NamedTemporaryFile(
        mode="w", suffix=".yaml", delete=False
    )
    yaml.dump(data, f)
    f.flush()
    return f.name


VALID_DATA = {
    "project": "Test Project",
    "output_dir": "./output",
    "images": [
        {"id": "img_01", "label": "Exterior", "prompt": "A building."},
        {"id": "img_02", "label": "Lobby", "prompt": "A lobby."},
    ],
    "video_clips": [
        {
            "id": "clip_01",
            "label": "Exterior to Lobby",
            "prompt": "Slow dolly in.",
            "duration_seconds": 3,
            "reference_images": ["img_01", "img_02"],
        }
    ],
}


# ─── Happy Path ───────────────────────────────────────────────────────────────

def test_parse_valid_file_returns_pipeline_config():
    path = make_yaml_file(VALID_DATA)
    config = parse_prompt_file(path)
    assert isinstance(config, PipelineConfig)
    assert config.project == "Test Project"


def test_parse_images_count_matches_yaml():
    path = make_yaml_file(VALID_DATA)
    config = parse_prompt_file(path)
    assert len(config.images) == 2


def test_parse_image_fields_are_correct():
    path = make_yaml_file(VALID_DATA)
    config = parse_prompt_file(path)
    img = config.images[0]
    assert img.id == "img_01"
    assert img.label == "Exterior"
    assert img.prompt == "A building."


def test_parse_video_clips_count_matches_yaml():
    path = make_yaml_file(VALID_DATA)
    config = parse_prompt_file(path)
    assert len(config.video_clips) == 1


def test_parse_clip_fields_are_correct():
    path = make_yaml_file(VALID_DATA)
    config = parse_prompt_file(path)
    clip = config.video_clips[0]
    assert clip.id == "clip_01"
    assert clip.duration_seconds == 3
    assert clip.reference_images == ["img_01", "img_02"]


def test_parse_output_dir_is_path():
    path = make_yaml_file(VALID_DATA)
    config = parse_prompt_file(path)
    assert isinstance(config.output_dir, Path)


def test_image_output_dir_is_subdir_of_output():
    path = make_yaml_file(VALID_DATA)
    config = parse_prompt_file(path)
    assert config.image_output_dir() == config.output_dir / "images"


def test_get_image_path_returns_correct_path():
    path = make_yaml_file(VALID_DATA)
    config = parse_prompt_file(path)
    assert config.get_image_path("img_01") == config.output_dir / "images" / "img_01.png"


def test_get_final_path_uses_project_name():
    path = make_yaml_file(VALID_DATA)
    config = parse_prompt_file(path)
    assert "Test_Project" in config.get_final_path().name


def test_clips_with_no_reference_images_default_to_empty_list():
    data = {**VALID_DATA, "video_clips": [{
        "id": "clip_01",
        "label": "Test",
        "prompt": "Test.",
        "duration_seconds": 2,
        # no reference_images key
    }]}
    path = make_yaml_file(data)
    config = parse_prompt_file(path)
    assert config.video_clips[0].reference_images == []


# ─── Error Cases ──────────────────────────────────────────────────────────────

def test_missing_file_raises_parse_error():
    with pytest.raises(PromptParseError, match="not found"):
        parse_prompt_file("/nonexistent/path/file.yaml")


def test_missing_project_field_raises_parse_error():
    data = {k: v for k, v in VALID_DATA.items() if k != "project"}
    path = make_yaml_file(data)
    with pytest.raises(PromptParseError, match="project"):
        parse_prompt_file(path)


def test_missing_images_field_raises_parse_error():
    data = {k: v for k, v in VALID_DATA.items() if k != "images"}
    path = make_yaml_file(data)
    with pytest.raises(PromptParseError, match="images"):
        parse_prompt_file(path)


def test_missing_image_id_raises_parse_error():
    data = {**VALID_DATA, "images": [{"label": "X", "prompt": "Y"}]}
    path = make_yaml_file(data)
    with pytest.raises(PromptParseError, match="id"):
        parse_prompt_file(path)


def test_duplicate_image_id_raises_parse_error():
    data = {**VALID_DATA, "images": [
        {"id": "img_01", "label": "A", "prompt": "P"},
        {"id": "img_01", "label": "B", "prompt": "Q"},
    ]}
    path = make_yaml_file(data)
    with pytest.raises(PromptParseError, match="Duplicate"):
        parse_prompt_file(path)


def test_clip_referencing_unknown_image_raises_parse_error():
    data = {**VALID_DATA, "video_clips": [{
        "id": "clip_01",
        "label": "X",
        "prompt": "P",
        "duration_seconds": 2,
        "reference_images": ["img_99"],  # doesn't exist
    }]}
    path = make_yaml_file(data)
    with pytest.raises(PromptParseError, match="unknown image id"):
        parse_prompt_file(path)


def test_missing_clip_duration_raises_parse_error():
    data = {**VALID_DATA, "video_clips": [{
        "id": "clip_01",
        "label": "X",
        "prompt": "P",
        # no duration_seconds
    }]}
    path = make_yaml_file(data)
    with pytest.raises(PromptParseError, match="duration_seconds"):
        parse_prompt_file(path)


def test_non_yaml_mapping_raises_parse_error():
    f = tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False)
    f.write("- just a list\n- not a map\n")
    f.flush()
    with pytest.raises(PromptParseError, match="mapping"):
        parse_prompt_file(f.name)
