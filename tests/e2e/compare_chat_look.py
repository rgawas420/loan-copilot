"""Compare New Chat / Document Chat screenshots with the Stage 0 baselines (DESIGN_REFRESH_AUDIT.md §5).

    python tests/e2e/compare_chat_look.py <new_dir> [baseline_dir]

A shot matches when it has the same size and no pixel's colour channel differs by more than TOLERANCE: two runs of
the same code differ by at most 2/255 on a few pixels (font anti-aliasing), while any real colour or font change is
far above it. Exit code 1 when any shot differs or is missing."""
import sys
from pathlib import Path

from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parents[2]
TOLERANCE = 8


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
        worst = max(hi for _, hi in ImageChops.difference(a, b).getextrema())
        if worst > TOLERANCE:
            box = ImageChops.difference(a, b).point(lambda v: 255 if v > TOLERANCE else 0).getbbox()
            problems.append(f"differs (max {worst}/255, area {box}): {base.name}")
    return problems


if __name__ == "__main__":
    new_dir = Path(sys.argv[1])
    base_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "tests" / "e2e" / "baselines" / "chat-look"
    found = compare(new_dir, base_dir)
    print("\n".join(found) if found else f"all {len(list(base_dir.glob('*.png')))} shots match")
    sys.exit(1 if found else 0)
