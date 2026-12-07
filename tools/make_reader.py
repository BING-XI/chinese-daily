"""Make the model that reads a character drawn whole (chinese_daily/recognise.py).

    PADDLE_PYTHON -I tools/make_reader.py

PaddleOCR's PP-OCRv5 server text recogniser (Apache-2.0) is fetched from Hugging Face by PaddleX
into $AI_MODELS_DIR/paddlex, converted to ONNX by paddle2onnx, and saved with its list of characters
as data/paddleocr/PP-OCRv5_server_rec.onnx and .chars.txt, which the app runs with onnxruntime. The
repository keeps those two files (since 2026-12-07), so commit them again after making them. Run it with a Python that has paddlepaddle, paddleocr and paddle2onnx (about 1.2 GB,
so not the app's own environment); it imports nothing from the app.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

NAME = "PP-OCRv5_server_rec"
PROJECT = Path(__file__).resolve().parent.parent


def main() -> int:
    models = Path(os.environ["AI_MODELS_DIR"])
    os.environ.setdefault("PADDLE_PDX_CACHE_HOME", str(models / "paddlex"))
    os.environ.setdefault("PADDLE_PDX_MODEL_SOURCE", "huggingface")
    import yaml
    from paddleocr import TextRecognition

    TextRecognition(model_name=NAME)  # fetches the model, if it isn't there yet
    source = models / "paddlex" / "official_models" / NAME
    out = PROJECT / "data" / "paddleocr"
    out.mkdir(parents=True, exist_ok=True)
    subprocess.run([str(Path(sys.executable).with_name("paddle2onnx")), "--model_dir", str(source),
                    "--model_filename", "inference.json", "--params_filename", "inference.pdiparams",
                    "--save_file", str(out / f"{NAME}.onnx"), "--opset_version", "14"], check=True)
    config = yaml.safe_load((source / "inference.yml").read_text(encoding="utf-8"))
    chars = config["PostProcess"]["character_dict"]
    # the model's classes: the CTC blank, then the list, then a space (CTCLabelDecode, use_space_char)
    (out / f"{NAME}.chars.txt").write_text("\n".join(chars) + "\n", encoding="utf-8")
    print(f"saved {out / (NAME + '.onnx')} and its {len(chars)} characters")
    return 0


if __name__ == "__main__":
    sys.exit(main())
