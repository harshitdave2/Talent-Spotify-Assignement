import re
import subprocess
import sys
import tempfile
from pathlib import Path


def command(args, timeout=20):
    # Bound malformed PDFs and OCR in child processes, including decompressed output.
    if sys.platform.startswith("linux"):
        args = ["prlimit", "--as=201326592", "--fsize=16777216", "--"] + args
    try:
        return subprocess.run(args, check=True, timeout=timeout, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL).stdout.decode("utf8", "replace")
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("PDF or OCR failed. Check the file, password, size and installed tools.") from exc


def pages(path, report):
    info = command(["pdfinfo", str(path)])
    match = re.search(r"^Pages:\s+(\d+)", info, re.M)
    if not match or not 1 <= int(match[1]) <= 300:
        raise ValueError("Use a readable PDF of 1–300 pages.")
    total = int(match[1])
    root = path.parent
    heading = ""
    for n in range(1, total + 1):
        report("extracting", n, total)
        flags = ["-f", str(n), "-l", str(n)]
        dest = root / "page.txt"
        command(["pdftotext", *flags, "-enc", "UTF-8", str(path), str(dest)])
        if dest.stat().st_size > 500000:
            raise ValueError("Too much text on one page.")
        text = dest.read_text(encoding="utf8").strip()
        if not text:
            report("ocr", n, total)
            command(["pdftocairo", *flags, "-singlefile", "-scale-to", "1500", "-gray",
                     "-png", str(path), str(root / "scan")], 45)
            text = command(["tesseract", str(root / "scan.png"), "stdout", "-l", "eng"], 90)
        if text.strip():
            body = " ".join(text.split())
            # A heading orphaned at the bottom of the previous page can title this list.
            context = heading if body.startswith(("•", "▪", "●")) else ""
            orphan = re.search(r"(?:^|\d+\.\s+)([\w &-]{1,50} (?:highlights|features|overview))$", body, re.I)
            heading = orphan[1] if orphan else ""
            yield n, context, [(s, 0) for s in split(body)]
        else:
            heading = ""


def split(text):
    return [s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s]


def blocks(path, name, report):
    if not path.stat().st_size:
        raise ValueError("File is empty.")
    if name.lower().endswith(".pdf"):
        yield from pages(path, report)
    elif name.lower().endswith(".txt"):
        section, units, length = "", [], 0
        with path.open("rb") as src:
            for no, raw in enumerate(src, 1):
                if len(raw) > 250000 or b"\0" in raw:
                    raise ValueError("Invalid or oversized text line.")
                try:
                    line = raw.decode("utf-8-sig")
                except UnicodeDecodeError:
                    line = raw.decode("cp1252", "replace")
                if line.startswith("#") or length >= 32000 or len(units) >= 2000:
                    if units:
                        yield None, section, units
                    units, length = [], 0
                if line.startswith("#"):
                    section = line.lstrip("# ").strip()[:200]
                else:
                    units.extend((s, no) for s in split(line))
                    length += len(raw)
        if units:
            yield None, section, units
    else:
        raise ValueError("Only PDF and TXT files are supported.")


def load(name, data):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "input"
        path.write_bytes(data)
        result = list(blocks(path, name, lambda *args: None))
        if not result:
            raise ValueError("No extractable text.")
        return result


def chunk(blocks, size=700, overlap=120):
    """Pack whole sentences; chunks never cross a page or section."""
    if not 0 <= overlap < size:
        raise ValueError("overlap must be smaller than chunk size")
    out = []
    def emit(page, section, cur):
        loc = f"page {page}" if page else f"{section or 'Document'}, lines {cur[0][1]}-{cur[-1][1]}"
        out.append({"text": " ".join(s for s, _ in cur), "location": loc, "page": page or 0, "section": section})
    length = lambda units: len(" ".join(s for s, _ in units))
    for page, section, units in blocks:
        units = [(s[i:i + size], n) for s, n in units for i in range(0, len(s), size)]
        cur = []
        for unit in units:
            if cur and length(cur + [unit]) > size:
                emit(page, section, cur)
                keep = []
                for u in reversed(cur):
                    if length([u] + keep) > overlap or length([u] + keep + [unit]) > size:
                        break
                    keep.insert(0, u)
                cur = keep
            cur.append(unit)
        if cur:
            emit(page, section, cur)
    return out
