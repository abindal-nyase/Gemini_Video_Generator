# NYA TI Video Pipeline — Claude Code Context

## Project Purpose

This is a Python CLI pipeline for  **Nabih Youssef Associates (NYA)** , a structural and seismic engineering firm. It generates photorealistic architectural marketing videos for the firm's webpage by:

1. Generating high-quality images via **Nano Banana 2** (`gemini-3.1-flash-image-preview`)
2. Presenting images in a **local browser review UI** (Flask) for approve/regenerate
3. Generating cinematic video clips via **Veo 3** (`veo-3.0-generate-preview`) only after all images are approved
4. Assembling clips into a final MP4 via **ffmpeg** with crossfade dissolves

The current use case is a 20-second showcase video of a high-rise structural engineering project for NYA microsites like `tenantimprovements.nyase.com` and `hospital.nyase.com`.

---

## Project Structure

```
TIVideo/
├── main.py                 # CLI entrypoint — orchestrates all 4 stages
├── prompt_parser.py        # Parses prompts.yaml → typed PipelineConfig dataclass
├── image_generator.py      # Nano Banana 2 image generation with retry + quality suffix
├── review_ui.py            # Flask browser review UI (approve / regenerate per image)
├── video_generator.py      # Veo 3 async job submission + polling loop
├── assembler.py            # ffmpeg concat/xfade assembly → final MP4
├── prompts.example.yaml    # Full 8-image / 7-clip NYA example prompt file
├── requirements.txt
├── .env.example            # Copy to .env, add GEMINI_API_KEY
├── README.md
└── tests/
    ├── test_prompt_parser.py
    ├── test_image_generator.py
    └── test_assembler.py
```

---

## Architecture

### Data Flow

```
prompts.yaml
    └── prompt_parser.py → PipelineConfig
            ├── images[]       → image_generator.py → output/images/*.png
            │                         ↓
            │                   review_ui.py (Flask, localhost:5050)
            │                   User approves all images
            │                         ↓
            ├── video_clips[]  → video_generator.py → output/video/*.mp4
            │                   (polls Veo 3 jobs, ~2–5 min each)
            │                         ↓
            └── assembler.py → output/final/<project>_final.mp4
```

### Key Data Types (prompt_parser.py)

```python
@dataclass
class ImagePrompt:
    id: str           # e.g. "img_01"
    label: str        # e.g. "Exterior Establishing Shot"
    prompt: str       # Full text prompt sent to Nano Banana 2

@dataclass
class VideoClipPrompt:
    id: str
    label: str
    prompt: str
    duration_seconds: int
    reference_images: List[str]   # image IDs to use as visual reference

@dataclass
class PipelineConfig:
    project: str
    output_dir: Path
    images: List[ImagePrompt]
    video_clips: List[VideoClipPrompt]
```

### API Models

| Stage            | Model         | API identifier                     |
| ---------------- | ------------- | ---------------------------------- |
| Image generation | Nano Banana 2 | `gemini-3.1-flash-image-preview` |
| Video generation | Veo 3         | `veo-3.0-generate-preview`       |

Both use the same `GEMINI_API_KEY` via `google-genai` SDK.

### Quality Strategy

**Images** — Every prompt has a `QUALITY_SUFFIX` appended in `image_generator.py`:

* 4K resolution, 16:9 landscape
* Phase One medium format reference
* Ray-traced, neutral warm grade
* Explicit negatives: no HDR, no lens flare, no AI artifacts, no fantasy geometry

**Videos** — Every prompt has a `VIDEO_QUALITY_SUFFIX` appended in `video_generator.py`:

* 16:9 landscape, 24fps, 4K
* Motorized camera movement only
* No handheld shake, no rack focus, no HDR halos

**Style consistency** — During image generation, previously generated images are passed as reference images (up to 4) to Nano Banana 2 to lock in building identity and material palette across the sequence.

---

## Environment Setup

```bash
# Python dependencies
pip install -r requirements.txt

# ffmpeg (required for Stage 4 assembly)
brew install ffmpeg       # macOS
sudo apt install ffmpeg   # Ubuntu

# API key
cp .env.example .env
# Edit .env → GEMINI_API_KEY=your_key_here
```

### .env format

```
GEMINI_API_KEY=your_gemini_api_key_here
```

---

## Running the Pipeline

```bash
# Full pipeline (all 4 stages)
python main.py --prompts prompts.yaml

# Generate + review images only (no video)
python main.py --prompts prompts.yaml --images-only

# Skip image generation, use existing images (video + assembly only)
python main.py --prompts prompts.yaml --video-only

# Skip re-generating files that already exist on disk
python main.py --prompts prompts.yaml --skip-existing

# Custom review UI port
python main.py --prompts prompts.yaml --port 8080

# Verbose logging
python main.py --prompts prompts.yaml --verbose
```

### Review UI

* Opens automatically at `http://127.0.0.1:5050` after image generation
* Shows all images in a 16:9 grid with Approve / Regenerate buttons
* Regenerating calls the API again and reloads the image inline — no restart needed
* **All images must be approved** before the "Proceed to Video Generation" button unlocks
* Once clicked, the Flask server continues running in the background while video generates

---

## Output Structure

```
output/
├── images/
│   ├── img_01.png
│   ├── img_02.png
│   └── ...
├── video/
│   ├── clip_01.mp4
│   ├── clip_02.mp4
│   └── ...
└── final/
    └── NYA_Hospital_Tower_final.mp4
```

---

## Prompt File Format

```yaml
project: "NYA Hospital Tower"
output_dir: "./output"

images:
  - id: img_01                          # Must be unique, used as filename
    label: "Exterior Establishing Shot" # Human-readable label shown in review UI
    prompt: >                           # Full prompt — quality suffix auto-appended
      Photorealistic architectural visualization...

video_clips:
  - id: clip_01
    label: "Exterior to X-Ray Reveal"
    duration_seconds: 3
    reference_images: [img_01, img_02]  # Must match image ids defined above
    prompt: >
      Cinematic architectural visualization...
```

See `prompts.example.yaml` for the full 8-image / 7-clip NYA hospital tower sequence.

---

## Testing

```bash
# Run all tests
pytest tests/ -v

# Run with coverage
pytest tests/ -v --cov=. --cov-report=term-missing

# Run a specific test file
pytest tests/test_prompt_parser.py -v
```

Tests mock all external API calls (Gemini, ffmpeg). No API key required to run tests.

**Test coverage:**

* `test_prompt_parser.py` — 18 tests: happy path, all error/edge cases
* `test_image_generator.py` — 10 tests: file saving, retry logic, error handling, regeneration
* `test_assembler.py` — 8 tests: assembly modes, missing clips, no ffmpeg

---

## Common Tasks for Claude Code

### Add a new CLI flag

Edit `parse_args()` in `main.py` and add the corresponding logic in `main()`.

### Change image quality settings

Edit `QUALITY_SUFFIX` in `image_generator.py`. This string is appended to every image prompt.

### Change video quality settings

Edit `VIDEO_QUALITY_SUFFIX` in `video_generator.py`.

### Change the review UI appearance

Edit `build_review_html()` in `review_ui.py`. It returns a self-contained HTML string with embedded CSS and JS.

### Add crossfade duration control

`assemble_clips()` in `assembler.py` accepts a `crossfade_seconds` parameter. It's called from `stage_assemble()` in `main.py` — currently hardcoded to `0.5`. Make it a CLI flag if needed.

### Change polling interval for video jobs

Edit `POLL_INTERVAL_SECONDS` and `MAX_WAIT_SECONDS` constants in `video_generator.py`.

### Support a new output format

Add a new method to `PipelineConfig` in `prompt_parser.py` for the output path, then add assembly logic in `assembler.py`.

---

## Known Limitations & Future Work

* **Video review UI** — Currently there is no browser-based review step for video clips. After generation, clips go straight to assembly. A video review stage (similar to image review) could be added as Stage 3.5.
* **Parallel image generation** — Images are generated sequentially. Could be parallelized with `concurrent.futures.ThreadPoolExecutor` for speed, but sequential generation allows each image to use prior images as style references.
* **Veo 3 audio** — Veo 3 supports native audio generation. The current pipeline discards audio tracks during ffmpeg assembly. Audio could be preserved or mixed.
* **Resume from failure** — If the pipeline crashes mid-video-generation, use `--skip-existing` to resume from where it left off without regenerating completed files.
* **Rate limiting** — Nano Banana 2 has API rate limits. If generating many images, the exponential backoff retry in `image_generator.py` handles transient 429 errors, but sustained high volume may need manual throttling.

---

## Project Context

* **Firm:** Nabih Youssef Associates (NYA), structural and seismic engineering
* **Owner:** Abhinav (abindal@nyase.com)
* **Target deployment:** `hospital.nyase.com` webpage hero section
* **Tech stack context:** This project is standalone Python. The NYA website itself uses Vite + GSAP ScrollTrigger + Cloudflare R2 + Vercel.
* **Related:** NYA also has an AEC code research RAG pipeline (separate project) ingesting IBC, ASCE 7, ACI 318, AISC 360 for cited structural code responses.
