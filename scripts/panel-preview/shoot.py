"""Screenshot the panel preview for the README.

    python scripts/panel-preview/shoot.py [out dir]

Serves the repo, opens scripts/panel-preview/index.html in Chromium (needs
Playwright) and writes images/panel-*.png. Fails on a page error or a page
wider than the screen.
"""

from __future__ import annotations

import asyncio
import functools
import http.server
import sys
import threading
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[2]
PAGE = "scripts/panel-preview/index.html"
# (file, query, width, height)
SHOTS = [
    ("panel-devices.png", "?tab=devices", 1280, 900),
    ("panel-connected.png", "?tab=connected", 1280, 700),
    ("panel-network.png", "?tab=network", 1280, 820),
    ("panel-config.png", "?tab=config", 1400, 1300),
    ("panel-progress.png", "?tab=devices&run=1", 1280, 700),
    ("panel-phone.png", "?tab=devices&collapsed=1", 390, 1100),
    ("panel-connected-phone.png", "?tab=connected", 390, 900),
]


def serve() -> int:
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args: object) -> None:
            pass

    handler = functools.partial(Quiet, directory=str(ROOT))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server.server_address[1]


async def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    port = serve()
    errors: list[str] = []
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        for name, query, width, height in SHOTS:
            page = await browser.new_page(
                viewport={"width": width, "height": height}, device_scale_factor=2
            )
            page.on("pageerror", lambda e, n=name: errors.append(f"{n}: {e}"))
            await page.goto(f"http://127.0.0.1:{port}/{PAGE}{query}")
            await page.wait_for_timeout(800)
            wide = await page.evaluate(
                "() => document.documentElement.scrollWidth > window.innerWidth"
            )
            if wide:
                errors.append(f"{name}: scrolls sideways")
            await page.screenshot(path=str(out / name))
            await page.close()
        await browser.close()
    if errors:
        raise SystemExit("\n".join(errors))


if __name__ == "__main__":
    asyncio.run(main(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "images"))
