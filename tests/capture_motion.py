"""Optional demo movie from genuine offline playback frames, requires FFmpeg and Playwright."""

import argparse
from pathlib import Path
import subprocess
import tempfile

from playwright.sync_api import expect, sync_playwright

from optimus_grid.vision.export import export


def capture(directory, browser_path, forecast=False):
    html = directory / "motion.html"
    export(html, motion=not forecast, forecast=forecast)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=browser_path)
        page = browser.new_page(viewport={"width": 1280, "height": 864})
        page.context.set_offline(True)
        page.goto(html.as_uri())
        screen = page.locator("#camera")
        expect(screen).to_have_attribute("data-frame", "63" if forecast else "50")
        n = 0
        scenes = (("bounce", 22, 75, {50: 8, 59: 12, 63: 15, 66: 12}),
                  ("dual", 23, 71, {25: 10, 46: 10, 63: 12})) if forecast else (
                  ("pass", 20, 78, {50: 8}), ("bounce", 25, 82, {59: 20, 66: 12}))
        for scene, start, end, pauses in scenes:
            if forecast:
                page.locator("#scene").select_option(scene)
            else:
                page.locator(f'[data-scene="{scene}"]').click()
            page.mouse.move(0, 0)
            for i in range(start, end):
                page.locator("#seek").fill(str(i))
                expect(screen).to_have_attribute("data-frame", str(i))
                shot = page.screenshot()
                for _ in range(1+pauses.get(i, 0)):
                    (directory / f"frame{n:03}.png").write_bytes(shot)
                    n += 1
                if forecast and scene == "bounce" and i == 59:
                    page.locator("#hardware summary").click()
                    page.evaluate("window.scrollTo(0,document.body.scrollHeight)")
                    page.mouse.move(0, 0)
                    hardware = page.screenshot()
                    for _ in range(25):
                        (directory / f"frame{n:03}.png").write_bytes(hardware)
                        n += 1
                    page.locator("#hardware summary").click()
                    page.evaluate("window.scrollTo(0,0)")
        browser.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--browser", help="Path to a local Chromium executable")
    parser.add_argument("--forecast", action="store_true")
    args = parser.parse_args()
    Path("results").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        capture(Path(tmp), args.browser, args.forecast)
        source = ["ffmpeg", "-v", "error", "-y", "-framerate", "10", "-i", f"{tmp}/frame%03d.png"]
        subprocess.run(source + ["-an", "-c:v", "libx264", "-threads", "2", "-crf", "17", "-preset", "veryfast",
                                 "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                                 "results/Optimus-Grid-0.5.mp4" if args.forecast else "results/Optimus-Grid-0.4.mp4"], check=True)
        filters = ("fps=5,scale=860:-2:flags=lanczos,split[a][b];"
                   "[a]palettegen=stats_mode=full:max_colors=192[p];"
                   "[b][p]paletteuse=dither=bayer:bayer_scale=3:diff_mode=rectangle")
        subprocess.run(source + ["-filter_complex_threads", "1", "-filter_complex", filters,
                                 "-loop", "0", "results/forecast.gif" if args.forecast else "results/motion.gif"], check=True)


if __name__ == "__main__":
    main()
