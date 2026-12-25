"""Convert a file to another format, always as a new file beside the original."""

from pathlib import Path

from mars.assistant import files

IMAGES = {".png", ".jpg", ".jpeg", ".bmp", ".webp"}


def _free_name(path: Path) -> Path:
    candidate, number = path, 2
    while candidate.exists():
        candidate = path.with_name(f"{path.stem} ({number}){path.suffix}")
        number += 1
    return candidate


def convert(source: Path, target: str) -> Path:
    kind = source.suffix.casefold()
    suffix = {"word": ".docx", "docx": ".docx", "text": ".txt", "txt": ".txt", "pdf": ".pdf"}[target]
    out = _free_name(source.with_suffix(suffix))
    try:
        if kind == ".pdf" and suffix == ".txt":
            out.write_text(files.read_text(source, 2_000_000), encoding="utf-8")
        elif kind == ".pdf" and suffix == ".docx":
            from pdf2docx import Converter

            converter = Converter(str(source))
            try:
                converter.convert(str(out))
            finally:
                converter.close()
        elif kind in IMAGES and suffix == ".pdf":
            from PIL import Image

            with Image.open(source) as image:
                image.convert("RGB").save(out, "PDF")
        elif kind == ".docx" and suffix == ".pdf":
            from docx2pdf import convert as word_to_pdf  # Uses Microsoft Word.

            word_to_pdf(str(source), str(out))
        else:
            raise RuntimeError(f"I can't convert {kind} to {target} yet")
    except ImportError as error:
        raise RuntimeError("Converting needs: python -m pip install pdf2docx docx2pdf pillow") from error
    except RuntimeError:
        raise
    except Exception as error:
        raise RuntimeError(f"Conversion failed: {str(error)[:150]}") from error
    if not out.exists():
        raise RuntimeError("Conversion produced no file")
    return out
