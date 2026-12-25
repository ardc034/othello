"""Build the static site for GitHub Pages into _site/.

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
PYTHON = ["engine.py", "bots/puct.py", "bots/mcts.py", "bots/minimax.py",
          "web/pages/browser.py"]


def main():
    shutil.rmtree(SITE, ignore_errors=True)
    (SITE / "py").mkdir(parents=True)
    for name in ("index.html", "backend.js", "worker.js"):
        shutil.copy(PAGES / name, SITE)
    for path in PYTHON:
        shutil.copy(ROOT / path, SITE / "py")

    net = Net()
    net.load_state_dict(torch.load(ROOT / "az_final.pt", map_location="cpu", weights_only=True))
    net.eval()
    torch.onnx.export(net, (torch.zeros(1, 3, 8, 8),), SITE / "model.onnx", input_names=["x"],
                      output_names=["logits", "value"], dynamo=True, external_data=False)


if __name__ == "__main__":
    main()
