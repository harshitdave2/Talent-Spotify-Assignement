import io, re
from pypdf import PdfReader

def load(name, data):
    """Return blocks of (page_or_None, section, [(sentence, line_no)])."""
    if not data:
        raise ValueError(f"{name} is empty")
    split = lambda t: [s for s in re.split(r"(?<=[.!?])\s+", t.strip()) if s]
    ext = name.lower().rsplit(".", 1)[-1]
    blocks = []
    if ext == "pdf":
        try:
            pages = [p.extract_text() or "" for p in PdfReader(io.BytesIO(data)).pages]
        except Exception as e:
            raise ValueError(f"Cannot read PDF {name}: {e}") from e
        for n, text in enumerate(pages, 1):
            units = [(s, 0) for s in split(" ".join(text.split()))]
            if units:
                blocks.append((n, "", units))
    elif ext == "txt":
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252", errors="replace")
        section, units = "", []
        for no, line in enumerate(text.splitlines(), 1):
            if line.startswith("#"):
                if units:
                    blocks.append((None, section, units))
                section, units = line.lstrip("# ").strip(), []
            else:
                units += [(s, no) for s in split(line)]
        if units:
            blocks.append((None, section, units))
    else:
        raise ValueError("Only PDF and TXT files are supported")
    if not blocks:
        raise ValueError(f"No extractable text in {name} (scanned PDFs need OCR, which is not supported)")
    return blocks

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
