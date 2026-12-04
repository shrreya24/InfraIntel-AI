"""Build-time, checksum-verified OCR and embedding assets for Render."""

import hashlib
from pathlib import Path
from shutil import copyfileobj
from time import time
from urllib.request import Request, urlopen


DIRECTORY = Path(__file__).resolve().parents[1] / ".deploy-assets"
HF_REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
HF_BASE = f"https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/{HF_REVISION}"
ONNX_PATH = DIRECTORY / "model.onnx"
TOKENIZER_PATH = DIRECTORY / "tokenizer.json"
TESSDATA_PATH = DIRECTORY / "tessdata"


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def download(url, path, expected):
    if path.is_file() and sha256(path) == expected:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(path.suffix + ".part")
    request = Request(url, headers={"User-Agent": "InfraIntel-AI-build"})
    try:
        with urlopen(request, timeout=90) as response, partial.open("wb") as output:
            copyfileobj(response, output, length=1024 * 1024)
        if sha256(partial) != expected:
            raise RuntimeError(f"Checksum mismatch for {path.name}.")
        partial.replace(path)
    finally:
        partial.unlink(missing_ok=True)


def prepare_assets():
    download(
        f"{HF_BASE}/onnx/model_quint8_avx2.onnx?download=true&build={int(time())}",
        ONNX_PATH,
        "b941bf19f1f1283680f449fa6a7336bb5600bdcd5f84d10ddc5cd72218a0fd21",
    )
    download(
        f"{HF_BASE}/tokenizer.json",
        TOKENIZER_PATH,
        "be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037",
    )
    download(
        "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/4.1.0/eng.traineddata",
        TESSDATA_PATH / "eng.traineddata",
        "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2",
    )


if __name__ == "__main__":
    prepare_assets()
    print("Verified MiniLM ONNX, tokenizer, and English Tesseract data.")
