"""Run the prebuilt Tesseract library against a PNG from standard input."""

from io import BytesIO
import sys

from PIL import Image
from tesserocr import PyTessBaseAPI

from .deploy_assets import TESSDATA_PATH
from .settings import setting


def recognize_png(data):
    with Image.open(BytesIO(data)) as image:
        with PyTessBaseAPI(path=str(TESSDATA_PATH), lang=setting("OCR_LANGUAGE", "eng")) as engine:
            engine.SetImage(image)
            return engine.GetUTF8Text()


if __name__ == "__main__":
    sys.stdout.buffer.write(recognize_png(sys.stdin.buffer.read()).encode("utf-8"))
