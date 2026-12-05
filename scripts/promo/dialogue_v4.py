"""v4 call dialogue: short and crisp (ElevenLabs eleven_v4, George + Lily), cached in data/promo/v4/."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dialogue as D  # noqa: E402

D.OUT = D.ROOT / "data" / "promo" / "v4"
D.LINES = [
    ("agent", D.GEORGE, "Hi Fiona. The Budget changed Helen's tax, so I've updated her figures. Shall I send them?"),
    ("fiona", D.LILY, "Yes, send them."),
    ("agent", D.GEORGE, "Done."),
]
if __name__ == "__main__":
    D.main()
