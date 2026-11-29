"""Tag grammar for NORSOK-style plant tags: AREA-FUNCTION-NUMBER[-SUFFIX], e.g. 23-PT-92504, 23-TE-96114-02."""
import re
from dataclasses import dataclass, field

AREA = r"\d{2}"
FUNC = r"[A-Z]{1,6}"
NUM = r"\d{3,5}[A-Z]?"
SUFFIX = r"[A-Z0-9]{1,3}"

FULL_TAG = re.compile(rf"(?<![A-Z0-9])({AREA})\s*[-–]?\s*({FUNC})\s*[-–]\s*({NUM})(?:\s*[-–]\s*({SUFFIX}))?(?![A-Z0-9])")
FUNC_ONLY = re.compile(rf"^{FUNC}$")
NUM_ONLY = re.compile(rf"^({NUM})(?:[-–]({SUFFIX}))?$")

# Common ISA 5.1 instrument codes, so a drawing can surface a code type the register has never used.
ISA_CODES = {f + s for f in "AFLPTHZYXS" for s in ("E", "I", "T", "C", "IC", "V", "CV", "Y", "S", "SH", "SL", "AH", "AL", "AHH", "ALL", "SHH", "SLL", "X")}


@dataclass(frozen=True)
class Box:
    """Normalized page coordinates, origin top-left, 0..1."""
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def cx(self): return (self.x0 + self.x1) / 2

    @property
    def cy(self): return (self.y0 + self.y1) / 2

    @property
    def h(self): return self.y1 - self.y0

    def union(self, o): return Box(min(self.x0, o.x0), min(self.y0, o.y0), max(self.x1, o.x1), max(self.y1, o.y1))

    def iou(self, o):
        ix = max(0.0, min(self.x1, o.x1) - max(self.x0, o.x0))
        iy = max(0.0, min(self.y1, o.y1) - max(self.y0, o.y0))
        inter = ix * iy
        a = (self.x1 - self.x0) * (self.y1 - self.y0) + (o.x1 - o.x0) * (o.y1 - o.y0) - inter
        return inter / a if a > 0 else 0.0

    def contains_center(self, o, pad=0.0):
        return self.x0 - pad <= o.cx <= self.x1 + pad and self.y0 - pad <= o.cy <= self.y1 + pad


@dataclass(frozen=True)
class Word:
    text: str
    box: Box
    conf: float


@dataclass
class Detection:
    tag: str
    box: Box
    conf: float
    method: str  # "full" | "bubble"
    raw: list[str] = field(default_factory=list)


def canonical(area: str, func: str, num: str, suffix: str | None = None) -> str:
    return f"{area}-{func}-{num}" + (f"-{suffix}" if suffix else "")


def normalize(text: str) -> str | None:
    """Canonical tag for a string that is a full tag, else None. Also used to normalize register names."""
    m = FULL_TAG.search(fix_ocr(text.upper()))
    return canonical(*m.groups()) if m else None


def fix_ocr(s: str) -> str:
    """Repair common OCR confusions inside digit runs (O->0, I/l->1, S->5) without touching letter codes."""
    s = re.sub(r"[^A-Z0-9 .()/-]", "", s.replace("—", "-").replace("–", "-"))
    return re.sub(r"(?<=\d)[OQ](?=\d)|(?<=\d)[OQ]$", "0", re.sub(r"(?<=\d)[Il|](?=\d)", "1", s))


def base(tag: str) -> str:
    """Tag without suffix: 23-TE-96114-02 -> 23-TE-96114."""
    parts = tag.split("-")
    return "-".join(parts[:3])
