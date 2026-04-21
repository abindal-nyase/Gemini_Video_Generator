# NYA TI Video Pipeline

A Python CLI pipeline that generates photorealistic architectural images via **Nano Banana 2** (Gemini 3.1 Flash Image) and cinematic video clips via **Veo 3**, with a browser-based review UI between stages.

## Pipeline Flow

```
prompts.yaml → Generate Images → Browser Review → Regenerate Rejected → All Approved → Generate Video Clips → Assemble Final MP4
```

## Setup

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Install ffmpeg (required for video assembly)
brew install ffmpeg   # macOS

# 3. Add your Gemini API key
cp .env.example .env
# Edit .env and add your GEMINI_API_KEY

# 4. Run the pipeline
python main.py --prompts prompts.yaml
```

## Prompt File Format

See `prompts.example.yaml` for a fully documented example.

```yaml
project: "NYA Hospital Tower"
output_dir: "./output"

images:
  - id: img_01
    label: "Exterior Establishing Shot"
    prompt: "Your detailed image prompt here..."

video_clips:
  - id: clip_01
    label: "Exterior to X-Ray Transition"
    prompt: "Your video clip prompt here..."
    duration_seconds: 3
    reference_images: [img_01, img_02]   # IDs of approved images to use as style reference
```

## Output Structure

```
output/
  images/
    img_01.png
    img_02.png
    ...
  video/
    clip_01.mp4
    clip_02.mp4
    ...
  final/
    NYA_Hospital_Tower_final.mp4
```

## CLI Options

```bash
python main.py --prompts prompts.yaml          # Full pipeline
python main.py --prompts prompts.yaml --images-only   # Generate + review images only
python main.py --prompts prompts.yaml --video-only    # Skip to video (images must exist)
python main.py --prompts prompts.yaml --port 8080     # Custom review UI port
```
