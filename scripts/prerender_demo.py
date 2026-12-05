"""Build every demo explainer once (live ElevenLabs voice) so the demo never waits on rendering.

    .venv/bin/python scripts/prerender_demo.py [--org org_keane_keith]

Safe to re-run: builds are cached by content, so a second run spends no TTS characters.
Prints each video and Excel share link (on the current PUBLIC_BASE_URL).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from proven import config  # noqa: E402
from proven.core import store  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", default="org_keane_keith")
    a = ap.parse_args()
    import proven.docs.generate  # noqa: F401  (registers tables)
    import proven.storage.files  # noqa: F401
    from proven.media import explainers

    store.init_db()
    usage = config.settings.data_dir / "media" / "tts_usage.json"
    before = json.loads(usage.read_text())["characters"] if usage.exists() else 0
    for item in explainers.available():
        t = time.time()
        r = explainers.build(item["kind"], org_id=a.org)
        print(f"{item['kind']}: voice={r['voice']} cached={r['cached']} proofs={r['proofs']['verified']}/{r['proofs']['total']} "
              f"gate={'ok' if r['gate']['ok'] else 'FAIL'} {round(time.time() - t, 1)}s {r.get('size_bytes', 0) // 1024} KB")
        print(f"   video: {r['video_url']}")
        print(f"   excel: {r['excel_url']}")
    after = json.loads(usage.read_text())["characters"] if usage.exists() else 0
    print(f"ElevenLabs characters spent this run: {after - before}")


if __name__ == "__main__":
    main()
