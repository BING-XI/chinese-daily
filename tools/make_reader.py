"""Export PaddleOCR's PP-OCRv5 server recogniser to ONNX for chinese_daily/recognise.py.

    PADDLE_PYTHON -I tools/make_reader.py

Runs in a separate Python environment with paddlepaddle, paddleocr, and paddle2onnx, writing
data/paddleocr/PP-OCRv5_server_rec.onnx and .chars.txt. See docs/writing.md and docs/development.md."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

NAME = "PP-OCRv5_server_rec"
PROJECT = Path(__file__).resolve().parent.parent


def main() -> int:
    cache_env = os.environ.get("PADDLE_PDX_CACHE_HOME", "").strip()
    models_env = os.environ.get("AI_MODELS_DIR", "").strip()
    if cache_env:
        cache_home = Path(cache_env)
    elif models_env:
        cache_home = Path(models_env) / "paddlex"
    else:
        print("error: AI_MODELS_DIR is not set (set AI_MODELS_DIR or PADDLE_PDX_CACHE_HOME)", file=sys.stderr)
        return 1
    os.environ["PADDLE_PDX_CACHE_HOME"] = str(cache_home)
    os.environ.setdefault("PADDLE_PDX_MODEL_SOURCE", "huggingface")

    search_path = os.pathsep.join(filter(None, [str(Path(sys.executable).parent), os.environ.get("PATH", "")]))
    paddle2onnx = shutil.which("paddle2onnx", path=search_path)
    if not paddle2onnx:
        print("error: paddle2onnx executable not found", file=sys.stderr)
        return 1

    import yaml
    from paddleocr import TextRecognition

    TextRecognition(model_name=NAME)  # fetches the model, if it isn't there yet
    source = cache_home / "official_models" / NAME
    out = PROJECT / "data" / "paddleocr"
    out.mkdir(parents=True, exist_ok=True)
    subprocess.run([paddle2onnx, "--model_dir", str(source),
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
