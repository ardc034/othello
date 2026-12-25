"""Build the static site for GitHub Pages into _site/.

    pip install torch numpy onnx onnxscript
    python web/pages/build.py
    python -m http.server -d _site      # try it at http://127.0.0.1:8000
"""
import shutil
import sys
from pathlib import Path

import torch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from bots.alphaflip import Net  # noqa: E402

PAGES = ROOT / "web" / "pages"
SITE = ROOT / "_site"
PYTHON = ["engine.py", "bots/puct.py", "bots/mcts.py", "bots/minimax.py", "web/shared.py",
          "web/pages/browser.py"]


def main():
    shutil.rmtree(SITE, ignore_errors=True)
    shutil.copytree(ROOT / "web" / "static", SITE)
    for name in ("backend.js", "worker.js"):        # backend.js replaces the server's version
        shutil.copy(PAGES / name, SITE)
    (SITE / "py").mkdir()
    for path in PYTHON:
        shutil.copy(ROOT / path, SITE / "py")

    net = Net()
    net.load_state_dict(torch.load(ROOT / "az_final.pt", map_location="cpu", weights_only=True))
    net.eval()
    torch.onnx.export(net, (torch.zeros(1, 3, 8, 8),), SITE / "model.onnx", input_names=["x"],
                      output_names=["logits", "value"], dynamo=True, external_data=False)


if __name__ == "__main__":
    main()
