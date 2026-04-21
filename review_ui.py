"""
review_ui.py
Local Flask browser-based review UI for image approval.
Serves images, collects approve/reject decisions, triggers regeneration inline.
"""

from __future__ import annotations
import threading
import logging
import base64
import webbrowser
from pathlib import Path
from typing import Callable

from flask import Flask, jsonify, request, Response

from prompt_parser import PipelineConfig

logger = logging.getLogger(__name__)


def _encode_image_b64(path: Path) -> str:
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")


def build_review_html(config: PipelineConfig) -> str:
    """Build the standalone HTML review page."""
    image_cards = ""
    for img in config.images:
        image_cards += f"""
        <div class="card" id="card-{img.id}" data-id="{img.id}">
          <div class="card-header">
            <span class="label">{img.label}</span>
            <span class="badge" id="badge-{img.id}">Pending</span>
          </div>
          <div class="img-wrap">
            <img id="img-{img.id}" src="/image/{img.id}" alt="{img.label}" />
            <div class="spinner hidden" id="spin-{img.id}">
              <div class="spin-ring"></div>
              <p>Regenerating...</p>
            </div>
          </div>
          <div class="prompt-text" id="prompt-{img.id}">{img.prompt[:200]}...</div>
          <div class="actions">
            <button class="btn approve" onclick="approve('{img.id}')">✓ Approve</button>
            <button class="btn reject" onclick="reject('{img.id}')">↺ Regenerate</button>
          </div>
        </div>
        """

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1.0"/>
  <title>NYA Image Review — {config.project}</title>
  <style>
    *, *::before, *::after {{ box-sizing: border-box; margin: 0; padding: 0; }}

    :root {{
      --bg: #0e0f11;
      --surface: #16181c;
      --border: #2a2d35;
      --text: #e8eaf0;
      --muted: #7a7f8e;
      --accent: #c8a96e;
      --approve: #3a7d44;
      --approve-hover: #4a9d57;
      --reject: #2a4a7f;
      --reject-hover: #3a5a9f;
      --danger: #7d3a3a;
      --radius: 8px;
      --font: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
    }}

    body {{
      font-family: var(--font);
      background: var(--bg);
      color: var(--text);
      min-height: 100vh;
    }}

    header {{
      background: var(--surface);
      border-bottom: 1px solid var(--border);
      padding: 20px 40px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      position: sticky;
      top: 0;
      z-index: 100;
    }}

    .logo {{ display: flex; align-items: center; gap: 12px; }}
    .logo-mark {{
      width: 36px; height: 36px;
      background: var(--accent);
      border-radius: 4px;
      display: flex; align-items: center; justify-content: center;
      font-weight: 800; font-size: 14px; color: #000; letter-spacing: -1px;
    }}
    .project-name {{ font-size: 18px; font-weight: 600; letter-spacing: -0.3px; }}
    .project-sub {{ font-size: 12px; color: var(--muted); margin-top: 2px; }}

    .status-bar {{
      display: flex; align-items: center; gap: 20px;
    }}
    .status-count {{
      font-size: 13px; color: var(--muted);
    }}
    .status-count strong {{ color: var(--text); }}

    #proceed-btn {{
      background: var(--accent);
      color: #000;
      border: none;
      padding: 10px 24px;
      border-radius: var(--radius);
      font-weight: 700;
      font-size: 14px;
      cursor: pointer;
      opacity: 0.4;
      pointer-events: none;
      transition: opacity 0.2s, transform 0.1s;
    }}
    #proceed-btn.ready {{
      opacity: 1;
      pointer-events: all;
    }}
    #proceed-btn.ready:hover {{ transform: translateY(-1px); }}

    main {{
      padding: 40px;
      max-width: 1600px;
      margin: 0 auto;
    }}

    .instructions {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-left: 3px solid var(--accent);
      border-radius: var(--radius);
      padding: 16px 20px;
      margin-bottom: 32px;
      font-size: 14px;
      color: var(--muted);
      line-height: 1.6;
    }}
    .instructions strong {{ color: var(--text); }}

    .grid {{
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(680px, 1fr));
      gap: 28px;
    }}

    .card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      overflow: hidden;
      transition: border-color 0.2s;
    }}
    .card.approved {{ border-color: var(--approve); }}
    .card.rejected {{ border-color: var(--danger); opacity: 0.6; }}
    .card.regenerating {{ border-color: var(--accent); }}

    .card-header {{
      padding: 14px 18px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      border-bottom: 1px solid var(--border);
    }}

    .label {{ font-weight: 600; font-size: 14px; }}

    .badge {{
      font-size: 11px;
      font-weight: 700;
      padding: 3px 10px;
      border-radius: 20px;
      background: #2a2d35;
      color: var(--muted);
      text-transform: uppercase;
      letter-spacing: 0.5px;
    }}
    .badge.approved {{ background: rgba(58,125,68,0.2); color: #5bc76d; }}
    .badge.pending {{ background: rgba(200,169,110,0.15); color: var(--accent); }}
    .badge.regenerating {{ background: rgba(200,169,110,0.2); color: var(--accent); }}

    .img-wrap {{
      position: relative;
      width: 100%;
      aspect-ratio: 16/9;
      background: #0a0b0d;
      overflow: hidden;
    }}

    .img-wrap img {{
      width: 100%;
      height: 100%;
      object-fit: cover;
      display: block;
      transition: opacity 0.3s;
    }}

    .spinner {{
      position: absolute;
      inset: 0;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      background: rgba(0,0,0,0.8);
      gap: 16px;
      color: var(--muted);
      font-size: 13px;
    }}
    .spinner.hidden {{ display: none; }}

    .spin-ring {{
      width: 40px; height: 40px;
      border: 3px solid var(--border);
      border-top-color: var(--accent);
      border-radius: 50%;
      animation: spin 0.8s linear infinite;
    }}
    @keyframes spin {{ to {{ transform: rotate(360deg); }} }}

    .prompt-text {{
      padding: 12px 18px;
      font-size: 11px;
      color: var(--muted);
      line-height: 1.5;
      border-bottom: 1px solid var(--border);
      font-family: 'Courier New', monospace;
    }}

    .actions {{
      padding: 14px 18px;
      display: flex;
      gap: 10px;
    }}

    .btn {{
      flex: 1;
      padding: 10px 0;
      border: none;
      border-radius: var(--radius);
      font-weight: 700;
      font-size: 13px;
      cursor: pointer;
      transition: background 0.15s, transform 0.1s;
      letter-spacing: 0.3px;
    }}
    .btn:hover {{ transform: translateY(-1px); }}
    .btn:active {{ transform: translateY(0); }}
    .btn.approve {{ background: var(--approve); color: #fff; }}
    .btn.approve:hover {{ background: var(--approve-hover); }}
    .btn.reject {{ background: var(--reject); color: #fff; }}
    .btn.reject:hover {{ background: var(--reject-hover); }}
    .btn:disabled {{ opacity: 0.4; cursor: not-allowed; transform: none; }}

    .toast {{
      position: fixed;
      bottom: 30px;
      left: 50%;
      transform: translateX(-50%);
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 12px 24px;
      font-size: 13px;
      z-index: 1000;
      opacity: 0;
      transition: opacity 0.3s;
      pointer-events: none;
    }}
    .toast.show {{ opacity: 1; }}
    .toast.success {{ border-left: 3px solid var(--approve-hover); }}
    .toast.info {{ border-left: 3px solid var(--accent); }}
    .toast.error {{ border-left: 3px solid var(--danger); }}

    #done-overlay {{
      display: none;
      position: fixed;
      inset: 0;
      background: rgba(0,0,0,0.85);
      z-index: 200;
      align-items: center;
      justify-content: center;
    }}
    #done-overlay.show {{ display: flex; }}
    .done-box {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 48px 56px;
      text-align: center;
      max-width: 480px;
    }}
    .done-icon {{ font-size: 48px; margin-bottom: 16px; }}
    .done-box h2 {{ font-size: 22px; margin-bottom: 8px; }}
    .done-box p {{ color: var(--muted); font-size: 14px; line-height: 1.6; }}
  </style>
</head>
<body>

<header>
  <div class="logo">
    <div class="logo-mark">NYA</div>
    <div>
      <div class="project-name">{config.project}</div>
      <div class="project-sub">Image Review — Approve all images to proceed to video generation</div>
    </div>
  </div>
  <div class="status-bar">
    <div class="status-count">
      <strong id="approved-count">0</strong> / <strong>{len(config.images)}</strong> approved
    </div>
    <button id="proceed-btn" onclick="proceedToVideo()">
      Proceed to Video Generation →
    </button>
  </div>
</header>

<main>
  <div class="instructions">
    <strong>Review each image below.</strong> Click <strong>✓ Approve</strong> to accept an image,
    or <strong>↺ Regenerate</strong> to discard it and generate a new one with the same prompt.
    Once all {len(config.images)} images are approved, the <strong>Proceed to Video Generation</strong>
    button will unlock. You <strong>must approve all images</strong> before video generation begins.
  </div>

  <div class="grid">
    {image_cards}
  </div>
</main>

<div class="toast" id="toast"></div>

<div id="done-overlay">
  <div class="done-box">
    <div class="done-icon">✓</div>
    <h2>All Images Approved</h2>
    <p>Video generation has started in the terminal. This window can be closed.<br><br>
    The pipeline will notify you when video clips are ready for review.</p>
  </div>
</div>

<script>
  const TOTAL = {len(config.images)};
  const approved = new Set();

  function updateCount() {{
    document.getElementById('approved-count').textContent = approved.size;
    const btn = document.getElementById('proceed-btn');
    if (approved.size === TOTAL) {{
      btn.classList.add('ready');
    }} else {{
      btn.classList.remove('ready');
    }}
  }}

  function showToast(msg, type='info') {{
    const t = document.getElementById('toast');
    t.textContent = msg;
    t.className = `toast show ${{type}}`;
    setTimeout(() => {{ t.className = 'toast'; }}, 3000);
  }}

  function setCardState(id, state) {{
    const card = document.getElementById(`card-${{id}}`);
    const badge = document.getElementById(`badge-${{id}}`);
    card.className = `card ${{state}}`;
    badge.className = `badge ${{state}}`;
    badge.textContent = state.charAt(0).toUpperCase() + state.slice(1);
  }}

  function setButtons(id, disabled) {{
    const card = document.getElementById(`card-${{id}}`);
    card.querySelectorAll('.btn').forEach(b => b.disabled = disabled);
  }}

  function approve(id) {{
    fetch(`/approve/${{id}}`, {{ method: 'POST' }})
      .then(r => r.json())
      .then(data => {{
        if (data.ok) {{
          approved.add(id);
          setCardState(id, 'approved');
          updateCount();
          showToast(`✓ Image approved`, 'success');
        }}
      }})
      .catch(() => showToast('Error communicating with server', 'error'));
  }}

  function reject(id) {{
    if (!confirm('Regenerate this image? This will call the API and may take 30–60 seconds.')) return;

    approved.delete(id);
    setCardState(id, 'regenerating');
    setButtons(id, true);

    const spin = document.getElementById(`spin-${{id}}`);
    const img = document.getElementById(`img-${{id}}`);
    spin.classList.remove('hidden');
    img.style.opacity = '0.2';
    updateCount();
    showToast('Regenerating... please wait.', 'info');

    fetch(`/regenerate/${{id}}`, {{ method: 'POST' }})
      .then(r => r.json())
      .then(data => {{
        spin.classList.add('hidden');
        img.style.opacity = '1';
        setButtons(id, false);

        if (data.ok) {{
          // Bust cache and reload image
          img.src = `/image/${{id}}?t=${{Date.now()}}`;
          setCardState(id, 'pending');
          badge.textContent = 'Pending';
          showToast('New image generated — please review', 'info');
        }} else {{
          setCardState(id, 'pending');
          showToast(`Regeneration failed: ${{data.error}}`, 'error');
        }}
      }})
      .catch(() => {{
        spin.classList.add('hidden');
        img.style.opacity = '1';
        setButtons(id, false);
        setCardState(id, 'pending');
        showToast('Network error during regeneration', 'error');
      }});
  }}

  function proceedToVideo() {{
    if (approved.size < TOTAL) return;
    fetch('/proceed', {{ method: 'POST' }})
      .then(r => r.json())
      .then(data => {{
        if (data.ok) {{
          document.getElementById('done-overlay').classList.add('show');
        }}
      }});
  }}

  // Initialize pending badges
  document.querySelectorAll('.badge').forEach(b => b.classList.add('pending'));
  updateCount();
</script>
</body>
</html>"""


class ReviewServer:
    """
    Manages the Flask review server lifecycle.
    The server runs in a background thread.
    Exposes a threading.Event that is set when the user clicks Proceed.
    """

    def __init__(
        self,
        config: PipelineConfig,
        on_regenerate: Callable[[str, dict[str, Path]], Path],
        port: int = 5050,
    ):
        self.config = config
        self.on_regenerate = on_regenerate
        self.port = port
        self.approved_ids: set[str] = set()
        self.approved_paths: dict[str, Path] = {}
        self.proceed_event = threading.Event()
        self._app = self._build_app()
        self._thread: threading.Thread | None = None

    def _build_app(self) -> Flask:
        app = Flask(__name__)
        app.logger.setLevel(logging.WARNING)
        config = self.config

        @app.route("/")
        def index():
            return build_review_html(config)

        @app.route("/image/<image_id>")
        def serve_image(image_id: str):
            path = config.get_image_path(image_id)
            if not path.exists():
                return Response("Image not found", status=404)
            with open(path, "rb") as f:
                return Response(f.read(), mimetype="image/png")

        @app.route("/approve/<image_id>", methods=["POST"])
        def approve(image_id: str):
            path = config.get_image_path(image_id)
            if not path.exists():
                return jsonify({"ok": False, "error": "Image file not found"})
            self.approved_ids.add(image_id)
            self.approved_paths[image_id] = path
            logger.info(f"  Approved: {image_id} ({len(self.approved_ids)}/{len(config.images)})")
            return jsonify({"ok": True})

        @app.route("/regenerate/<image_id>", methods=["POST"])
        def regenerate(image_id: str):
            # Remove from approved if it was there
            self.approved_ids.discard(image_id)
            self.approved_paths.pop(image_id, None)
            try:
                new_path = self.on_regenerate(image_id, self.approved_paths)
                self.config.get_image_path(image_id)  # ensure path is correct
                return jsonify({"ok": True, "path": str(new_path)})
            except Exception as e:
                logger.error(f"Regeneration failed for {image_id}: {e}")
                return jsonify({"ok": False, "error": str(e)})

        @app.route("/proceed", methods=["POST"])
        def proceed():
            if len(self.approved_ids) < len(config.images):
                return jsonify({"ok": False, "error": "Not all images approved"})
            # Ensure final approved_paths is complete
            for img in config.images:
                if img.id not in self.approved_paths:
                    self.approved_paths[img.id] = config.get_image_path(img.id)
            self.proceed_event.set()
            return jsonify({"ok": True})

        return app

    def start(self, open_browser: bool = True):
        """Start the Flask server in a background thread."""
        import werkzeug.serving

        log = logging.getLogger("werkzeug")
        log.setLevel(logging.ERROR)

        self._thread = threading.Thread(
            target=lambda: self._app.run(
                host="127.0.0.1",
                port=self.port,
                debug=False,
                use_reloader=False,
            ),
            daemon=True,
        )
        self._thread.start()
        time.sleep(0.8)  # Let Flask start

        url = f"http://127.0.0.1:{self.port}"
        logger.info(f"\n  Review UI running at: {url}")
        if open_browser:
            webbrowser.open(url)

    def wait_for_approval(self) -> dict[str, Path]:
        """Block until all images are approved and user clicks Proceed."""
        self.proceed_event.wait()
        return self.approved_paths


import time  # noqa: E402 (needed for ReviewServer.start delay)
