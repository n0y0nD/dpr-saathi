"""Read scanned pages on this computer, without internet.

A scanned page is only a picture. The words found by OCR and the ruled lines of its tables
are placed on a blank page of the same size, so the normal text and table reader can use it.
"""
import re

import numpy as np
import pymupdf

DPI = 150
SURE = 0.6              # words read with less confidence are left out
_engine = None

# OCR often joins the words of a line. Joined words are split only when every part is in this list.
WORDS = set("""a above across additional air all along alignment amount an and annexure approach approaches area arrangement as at
authority average bay bays be bearing below between bituminous both box brick bridge bridges bus bypass canal carriageway category cattle
chainage clause clear code concrete connecting construction course crash barrier cross crossing cross culvert culverts cutting deck
depth description design details deviation deviations drain drains each earth earthwork edge embankment end existing following for foot
four from full gradient granular grade height highway horizontal hume in indicated interchange is item junction junctions lane length
light left lhs location locations main major marking median mean metre minor minimum name new no nos number of on one open or over
overpass paved pavement pedestrian pier pipe plain plaza project proposed provided provision protection quantity rate reconstruction
remarks retained retaining rhs right rigid road roads roadway roadside row rs rolling safety schedule section sections separator service
shall shoulder side sides sign single skew slab slip slope solid span special speed speeds spiral start steel stone stretch structure
structures sub subgrade summary super superstructure surface syphon table terrain the there thickness to toll total traffic truck two
type typical under underpass underpasses underpassess unit up upto utility value vehicle vehicular vertical viaduct wall walls wearing
where which widening width with without work works yes per given are m njcb designs proposal realignment utilized utilised stations"""
            .split())


def available() -> bool:
    try:
        import rapidocr_onnxruntime  # noqa: F401
        return True
    except ImportError:
        return False


def is_scanned(page) -> bool:
    """Almost no text, but pictures over most of the page or letters drawn as lines."""
    if len(re.sub(r"\s", "", page.get_text())) > 40:
        return False
    covered = sum(abs(pymupdf.Rect(i["bbox"])) for i in page.get_image_info())
    return covered > 0.5 * abs(page.rect) or len(page.get_drawings()) > 300


def _rulings(grey: np.ndarray) -> list[tuple]:
    """Long straight dark lines, which are the borders of tables."""
    import cv2
    dark = cv2.adaptiveThreshold(255 - grey, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY, 31, -10)
    h, w = dark.shape
    out = []
    for size, flat in (((w // 40, 1), True), ((1, h // 90), False)):
        lines = cv2.morphologyEx(dark, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, size))
        lines = cv2.dilate(lines, np.ones((3, 3), np.uint8))
        for x, y, a, b in (cv2.boundingRect(c) for c in cv2.findContours(lines, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)[0]):
            if flat and a > w // 40 and b < 14:
                out.append((x, y + b / 2, x + a, y + b / 2))
            elif not flat and b > h // 90 and a < 14:
                out.append((x + a / 2, y, x + a / 2, y + b))
    return out


def _borders(upright, flat) -> list[tuple]:
    """Table borders touch a horizontal line at both ends. The stems of letters do not."""
    def touches(x, y):
        return any(f[0] - 8 <= x <= f[2] + 8 and abs(f[1] - y) <= 4 for f in flat)
    return [u for u in upright if touches(u[0], u[1]) and touches(u[0], u[3])]


def _split_words(run: str) -> str:
    """'ServiceRoadonBothSide' -> 'Service Road on Both Side', or unchanged if a part is unknown."""
    low, best = run.lower(), [0] + [None] * len(run)        # best[i]: fewest words that make up run[:i]
    back = [0] * (len(run) + 1)
    if low in WORDS:
        return run
    for i in range(1, len(run) + 1):
        for j in range(max(0, i - 16), i):
            if best[j] is not None and low[j:i] in WORDS and (best[i] is None or best[j] + 1 < best[i]):
                best[i], back[i] = best[j] + 1, j
    if best[-1] is None:
        return run
    out, i = [], len(run)
    while i:
        out.append(run[back[i]:i])
        i = back[i]
    return " ".join(reversed(out))


def tidy(text: str) -> str:
    text = re.sub(r"^[一—–－_]$", "-", text.strip()).replace("≤", "<=").replace("≥", ">=").replace("，", ", ")
    text = re.sub(r"(\d)m(?=[A-Z][a-z])", r"\1m ", text)
    text = re.sub(r"[A-Za-z]{6,}", lambda m: _split_words(m[0]), text)
    return re.sub(r"(?<=[a-z]{3})(?=\d)", " ", text)


def _snap(lines, flat: bool) -> list[tuple]:
    """Give borders that are a pixel or two apart the same position."""
    at = 1 if flat else 0
    out, last = [], None
    for line in sorted((x for x in lines if (x[1] == x[3]) == flat), key=lambda x: x[at]):
        line = list(line)
        if last is not None and line[at] - last < 7:
            line[at] = line[at + 2] = last
        last = line[at]
        out.append(line)
    return out


def read_page(page) -> pymupdf.Document:
    """A one-page document with the same size that carries the words and lines of the scan."""
    global _engine
    if _engine is None:
        from rapidocr_onnxruntime import RapidOCR
        _engine = RapidOCR(rec_batch_num=1)
    pix = page.get_pixmap(dpi=DPI, colorspace=pymupdf.csRGB)
    image = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, 3)
    scale = 72 / DPI
    doc = pymupdf.open()
    out = doc.new_page(width=page.rect.width, height=page.rect.height)
    grey = image.mean(axis=2).astype(np.uint8)
    lines = _rulings(grey)
    flat = _snap(lines, True)
    upright = _borders(_snap(lines, False), flat)
    for x0, y0, x1, y1 in flat + upright:
        out.draw_line((x0 * scale, y0 * scale), (x1 * scale, y1 * scale), width=0.7)
    words, _ = _engine(image[:, :, ::-1].copy(), use_cls=False)
    for box, text, sure in words or []:
        if float(sure) < SURE or not text.strip():
            continue
        x0, y0 = (min(p[i] for p in box) for i in (0, 1))
        x1, y1 = (max(p[i] for p in box) for i in (0, 1))
        text = tidy(text)
        text = text.encode("latin-1", "replace").decode("latin-1")
        size = max(3.0, (y1 - y0) * scale * 0.72)
        wide = pymupdf.get_text_length(text, fontsize=size)
        size *= min(1.0, (x1 - x0) * scale / wide) if wide else 1
        out.insert_text((x0 * scale, y1 * scale - (y1 - y0) * scale * 0.24), text, fontsize=size)
    return doc
