"""
tests/test_image_generator.py
Unit tests for image_generator.py — all API calls are mocked.
"""
import pytest
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch, call
import sys

sys.path.insert(0, str(Path(__file__).parent.parent))

from prompt_parser import ImagePrompt, PipelineConfig, VideoClipPrompt
from image_generator import (
    generate_image,
    regenerate_image,
    ImageGenerationError,
    IMAGE_MODEL,
)


# ─── Helpers ──────────────────────────────────────────────────────────────────

def make_config(tmp_path: Path) -> PipelineConfig:
    return PipelineConfig(
        project="Test",
        output_dir=tmp_path,
        images=[
            ImagePrompt(id="img_01", label="Exterior", prompt="A building."),
            ImagePrompt(id="img_02", label="Lobby", prompt="A lobby."),
        ],
        video_clips=[],
    )


def make_fake_response(image_bytes: bytes = b"PNG_FAKE_BYTES"):
    """Build a mock Gemini response with an image part."""
    part = MagicMock()
    part.inline_data = MagicMock()
    part.inline_data.data = image_bytes
    part.text = None

    candidate = MagicMock()
    candidate.content.parts = [part]

    response = MagicMock()
    response.candidates = [candidate]
    return response


# ─── Happy Path ───────────────────────────────────────────────────────────────

def test_generate_image_saves_file_to_correct_path(tmp_path):
    config = make_config(tmp_path)
    prompt = config.images[0]

    with patch("image_generator._get_client") as mock_client_factory:
        client = MagicMock()
        mock_client_factory.return_value = client
        client.models.generate_content.return_value = make_fake_response(b"FAKE_PNG")

        result = generate_image(prompt, config)

    expected = config.get_image_path("img_01")
    assert result == expected
    assert expected.exists()
    assert expected.read_bytes() == b"FAKE_PNG"


def test_generate_image_uses_correct_model(tmp_path):
    config = make_config(tmp_path)
    prompt = config.images[0]

    with patch("image_generator._get_client") as mock_client_factory:
        client = MagicMock()
        mock_client_factory.return_value = client
        client.models.generate_content.return_value = make_fake_response()

        generate_image(prompt, config)

    call_kwargs = client.models.generate_content.call_args
    assert call_kwargs.kwargs.get("model") == IMAGE_MODEL or \
           call_kwargs.args[0] == IMAGE_MODEL or \
           IMAGE_MODEL in str(call_kwargs)


def test_generate_image_appends_quality_suffix_to_prompt(tmp_path):
    config = make_config(tmp_path)
    prompt = config.images[0]

    with patch("image_generator._get_client") as mock_client_factory:
        client = MagicMock()
        mock_client_factory.return_value = client
        client.models.generate_content.return_value = make_fake_response()

        generate_image(prompt, config)

    # Quality suffix includes "4K"
    call_args = client.models.generate_content.call_args
    content_parts = call_args.kwargs.get("contents") or call_args.args[1]
    full_text = " ".join(
        str(p) for p in content_parts
    )
    assert "4K" in full_text or "4K" in str(call_args)


def test_generate_image_creates_output_directory(tmp_path):
    config = make_config(tmp_path / "deep" / "nested")
    prompt = config.images[0]

    with patch("image_generator._get_client") as mock_client_factory:
        client = MagicMock()
        mock_client_factory.return_value = client
        client.models.generate_content.return_value = make_fake_response()

        generate_image(prompt, config)

    assert config.image_output_dir().exists()


# ─── Retry Behavior ───────────────────────────────────────────────────────────

def test_generate_image_retries_on_transient_error(tmp_path):
    config = make_config(tmp_path)
    prompt = config.images[0]

    with patch("image_generator._get_client") as mock_client_factory, \
         patch("image_generator.time.sleep"):
        client = MagicMock()
        mock_client_factory.return_value = client
        # Fail twice, succeed on third
        client.models.generate_content.side_effect = [
            Exception("Transient error 1"),
            Exception("Transient error 2"),
            make_fake_response(),
        ]

        result = generate_image(prompt, config, max_retries=4)

    assert result.exists()
    assert client.models.generate_content.call_count == 3


def test_generate_image_raises_after_max_retries(tmp_path):
    config = make_config(tmp_path)
    prompt = config.images[0]

    with patch("image_generator._get_client") as mock_client_factory, \
         patch("image_generator.time.sleep"):
        client = MagicMock()
        mock_client_factory.return_value = client
        client.models.generate_content.side_effect = Exception("Persistent error")

        with pytest.raises(ImageGenerationError, match="Failed to generate"):
            generate_image(prompt, config, max_retries=3)

    assert client.models.generate_content.call_count == 3


# ─── Error Cases ──────────────────────────────────────────────────────────────

def test_generate_image_raises_when_no_api_key(tmp_path):
    config = make_config(tmp_path)
    prompt = config.images[0]

    with patch.dict("os.environ", {}, clear=True):
        with pytest.raises(ImageGenerationError, match="GEMINI_API_KEY"):
            generate_image(prompt, config)


def test_generate_image_raises_when_response_has_no_image(tmp_path):
    config = make_config(tmp_path)
    prompt = config.images[0]

    # Response with only text, no inline_data
    text_only_part = MagicMock()
    text_only_part.inline_data = None
    text_only_part.text = "Sorry, I can't generate that."
    candidate = MagicMock()
    candidate.content.parts = [text_only_part]
    response = MagicMock()
    response.candidates = [candidate]

    with patch("image_generator._get_client") as mock_client_factory:
        client = MagicMock()
        mock_client_factory.return_value = client
        client.models.generate_content.return_value = response

        with pytest.raises(ImageGenerationError, match="No image returned"):
            generate_image(prompt, config)


# ─── Regeneration ─────────────────────────────────────────────────────────────

def test_regenerate_image_removes_old_file_first(tmp_path):
    config = make_config(tmp_path)
    config.image_output_dir().mkdir(parents=True)

    # Create a fake existing file
    old_path = config.get_image_path("img_01")
    old_path.write_bytes(b"OLD_IMAGE")

    with patch("image_generator._get_client") as mock_client_factory:
        client = MagicMock()
        mock_client_factory.return_value = client
        client.models.generate_content.return_value = make_fake_response(b"NEW_IMAGE")

        regenerate_image("img_01", config, approved_image_paths={})

    assert old_path.read_bytes() == b"NEW_IMAGE"


def test_regenerate_image_raises_for_unknown_id(tmp_path):
    config = make_config(tmp_path)
    with pytest.raises(ImageGenerationError, match="Unknown image id"):
        regenerate_image("nonexistent_id", config, approved_image_paths={})
