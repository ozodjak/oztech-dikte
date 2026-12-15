"""assets/icon.png (Oztech logosu) dosyasından çok boyutlu assets/icon.ico üretir."""
from __future__ import annotations

from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
SRC = ASSETS / "icon.png"


def main() -> None:
    im = Image.open(SRC).convert("RGBA")
    # kare tuvale oturt
    side = max(im.size)
    canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    canvas.paste(im, ((side - im.width) // 2, (side - im.height) // 2), im)
    canvas.save(ASSETS / "icon.png")
    sizes = [(256, 256), (128, 128), (64, 64), (48, 48), (40, 40), (32, 32), (24, 24), (20, 20), (16, 16)]
    canvas.save(ASSETS / "icon.ico", format="ICO", sizes=sizes)
    print("created", ASSETS / "icon.ico", "from", SRC)


if __name__ == "__main__":
    main()
