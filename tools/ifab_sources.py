"""IFAB pilot. Trusted locators, a narrow reader and a separate hand encoding."""
from dataclasses import asdict, dataclass
from hashlib import sha256
from io import BytesIO
import logging
from pathlib import Path
import re


@dataclass(frozen=True)
class Locator:
    edition: str
    article: str
    printed_page: int
    pdf_page: int
    file: str
    url: str
    pdf_sha256: str
    raw_page_sha256: str
    start: int
    end: int
    excerpt_sha256: str


DOCUMENTS = (
    Locator("2024/25", "12.2", 108, 55, "24.pdf",
            "https://downloads.theifab.com/downloads/laws-of-the-game-2024-25-double-pages?l=en",
            "732f64161a7e2fd01cbfa6e32ae41d79452100c73cd5f0d12337af0b444c043f",
            "1312692f1fbbd378045ccd9019ff58306fe6a51ca339ceaf92fda047d68e6e42",
            872, 1071, "248a8bfb6be6fd33d92719cd5b81ff1398a425558a2aff248e5a9a142032bc4d"),
    Locator("2025/26", "12.3", 113, 113, "25.pdf",
            "https://downloads.theifab.com/downloads/laws-of-the-game-2025-26-single-pages",
            "48b81a71a1e02598ae88ae2332970c0f9e6a1e5b86c20a98d156ad28fbf2eae8",
            "c4e08799c8ebc476aacd14d3a00cd25df3488504c5a5ba6bfe5dc8bbe8557d9e",
            690, 851, "b391f97f910d8621520dc91be2d484703a618df8edd4ab076d0f42a6e75a66a2"),
)


def checked(data, expected, what):
    if sha256(data).hexdigest() != expected:
        raise ValueError(f"{what} SHA-256 mismatch")


def load_sources(folder):
    """No network. Parse the very bytes checked, never a second file read."""
    import pypdf

    logging.getLogger("pypdf").setLevel(logging.ERROR)
    documents = {}
    for loc in DOCUMENTS:
        data = (Path(folder) / loc.file).read_bytes()
        checked(data, loc.pdf_sha256, loc.file)
        raw = pypdf.PdfReader(BytesIO(data)).pages[loc.pdf_page - 1].extract_text()
        checked(raw.encode(), loc.raw_page_sha256, f"{loc.file} page (use pypdf 6.21.4)")
        text = " ".join(raw.split())[loc.start:loc.end]
        checked(text.encode(), loc.excerpt_sha256, f"{loc.file} excerpt")
        documents[loc.edition] = (asdict(loc), text)
    return documents


# Deliberately limited grammar on a selected passage. Require the whole
# condition and consequence, including the list introduction when present.
PATTERN = re.compile(
    r"An? (?P<restart>indirect free kick|corner kick) is awarded if "
    r"(?P<who>a goalkeeper), (?P<inside>inside their penalty area), "
    r"(?:commits any of the following offences: \u2022 )?"
    r"(?P<control>controls the ball with (?:the hand/arm|their hand\(s\)/arm\(s\))) for "
    r"(?P<comparator>more than) (?P<number>[a-z]+) (?P<unit>seconds) "
    r"(?P<until>before releasing it)\.?"
)
NUMBERS = "zero one two three four five six seven eight nine ten eleven twelve".split()


def read_clause(text):
    """Text only. No edition, date, expected guard, or manual table is available here."""
    m = PATTERN.fullmatch(text)
    if not m or m["number"] not in NUMBERS:
        return None
    return dict(restart=m["restart"].replace(" ", "_"), comparator=">",
                limit_ms=1000 * NUMBERS.index(m["number"]),
                spans={key: list(m.span(key)) for key in m.groupdict()})


def supplied_clause(edition):
    """Diagnostic reference, separately transcribed. Never feeds the text arms."""
    if edition == "2024/25":
        return dict(restart="indirect_free_kick", comparator=">", limit_ms=6000,
                    spans=dict(restart=[3, 21], who=[36, 48], inside=[50, 75], control=[118, 153],
                               comparator=[158, 167], number=[168, 171], unit=[172, 179], until=[180, 199]))
    if edition == "2025/26":
        return dict(restart="corner_kick", comparator=">", limit_ms=8000,
                    spans=dict(restart=[2, 13], who=[28, 40], inside=[42, 67], control=[69, 112],
                               comparator=[117, 126], number=[127, 132], unit=[133, 140], until=[141, 160]))
    raise ValueError("unrecognised edition")
