"""Check actual inference and OCR during the native Render build."""

import math

import pymupdf

from .indexing import ocr_page
from .onnx_embed import encode


def check():
    vector, = encode(["Fictional roadworks inspection."])
    assert len(vector) == 384
    assert math.isclose(math.sqrt(sum(value * value for value in vector)), 1.0, abs_tol=1e-6)

    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text((60, 80), "Road inspection 2407", fontsize=25)
        assert "2407" in ocr_page(page)
    print("Hosted runtime check passed with normalized 384-dimensional vectors and real Tesseract OCR.")


if __name__ == "__main__":
    check()
