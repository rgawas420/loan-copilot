"""Compare New Chat / Document Chat screenshots with the Stage 0 baselines (DESIGN_REFRESH_AUDIT.md §5).

    python tests/e2e/compare_chat_look.py <new_dir> [baseline_dir]

A shot matches when it has the same size and at most MAX_SHARE of its pixels have a colour channel differing by more
than TOLERANCE. Two launches of Chromium draw a few scattered glyphs differently even with software rendering (measured
2026-12-11: up to 785 pixels in one shot, all single letters); a change to the chats' colours, fonts or spacing
touches far more. Small leaks of the new look (one colour on one icon) are caught instead by
test_e2e_design_skin.py, which reads the chats' CSS variables directly. Exit code 1 when any shot differs or is missing."""
import sys
from pathlib import Path

from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parents[2]
TOLERANCE = 8
MAX_SHARE = 0.0025                 # 0.25%: about 3,200 pixels at 1440x900, 820 at 390x844


def compare(new_dir: Path, base_dir: Path) -> list:
    problems = []
    for base in sorted(base_dir.glob("*.png")):
        new = new_dir / base.name
        if not new.exists():
            problems.append(f"missing: {base.name}")
            continue
        a, b = Image.open(base).convert("RGB"), Image.open(new).convert("RGB")
        if a.size != b.size:
            problems.append(f"size {a.size} -> {b.size}: {base.name}")
            continue
        diff = ImageChops.difference(a, b)
        worst = max(hi for _, hi in diff.getextrema())
        over = diff.convert("L").point(lambda v: 255 if v > TOLERANCE else 0)
        n = over.histogram()[255]
        if n > MAX_SHARE * a.size[0] * a.size[1]:
            problems.append(f"differs ({n} pixels, max {worst}/255, area {over.getbbox()}): {base.name}")
    return problems


if __name__ == "__main__":
    new_dir = Path(sys.argv[1])
    base_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "tests" / "e2e" / "baselines" / "chat-look"
    found = compare(new_dir, base_dir)
    print("\n".join(found) if found else f"all {len(list(base_dir.glob('*.png')))} shots match")
    sys.exit(1 if found else 0)
