"""Run with python tests/ui.py after npm install --no-save playwright and npx playwright install chromium."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
from werkzeug.serving import make_server

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))

with tempfile.TemporaryDirectory() as temp:
    os.environ.update(
        DATABASE_URL=f"sqlite:///{temp}/ui.sqlite",
        STARBUCKS_ADMIN_PASSWORD="localtest",
        STARBUCKS_INIT_DB="1",
    )
    from app import app

    server = make_server("127.0.0.1", 0, app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    output = tempfile.mkdtemp(prefix="starbucks-shots-")
    print("Screenshots", output, flush=True)
    try:
        for suite in ("screens", "states", "flows"):
            subprocess.run(
                ["node", str(root / "tests" / f"{suite}.cjs")],
                env=dict(os.environ, UI_PORT=str(server.server_port), SHOTS=output,
                         CHROME=shutil.which("chromium") or ""),
                check=True,
            )
    finally:
        server.shutdown()
