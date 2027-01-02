"""Real Chromium check. Run from repository root with python -m tests.browser_check."""

from __future__ import annotations

import argparse
from pathlib import Path
import tempfile
from threading import Thread

from playwright.sync_api import expect, sync_playwright

from optimus_grid.server import make_server
from optimus_grid.vision.export import export


def check(page, address):
    page.goto(address)
    expect(page.locator("#then")).to_contain_text("F")
    expect(page.locator("#error")).to_be_hidden()
    page.locator("#scene").select_option("pulse")
    expect(page.locator("#range")).to_contain_text("Frame 3 /")
    page.locator("#proof").click()
    expect(page.locator("#then")).to_contain_text("F3 ")
    expect(page.locator("#meaning")).to_contain_text("verouderd")
    delayed = page.locator("#range").inner_text()
    page.locator('[data-delay="0"]').click()
    page.locator("#proof").click()
    expect(page.locator("#range")).not_to_have_text(delayed)
    page.locator('[data-view="age"]').click()
    page.locator("#next").click()
    expect(page.locator("#meaning")).to_contain_text("oudste tegel")
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.body.scrollWidth") <= 390
    wide = page.add_style_tag(content='body {font-family: "DejaVu Sans", sans-serif}')
    for width in (360, 390, 412):
        page.set_viewport_size({"width": width, "height": 844})
        assert page.evaluate("document.body.scrollWidth") <= width
    wide.evaluate("style => style.remove()")
    page.set_viewport_size({"width": 390, "height": 844})
    page.locator("#overlay").click()
    expect(page.locator("#overlay")).to_have_attribute("aria-pressed", "false")
    page.locator("#play").click()
    expect(page.locator("#notice")).to_contain_text("wachtrij", timeout=10000)
    page.set_viewport_size({"width": 1440, "height": 1000})


def check_motion(page, address):
    page.goto(address)
    expect(page.locator("#camera")).to_have_attribute("data-frame", "50")
    expect(page.locator("#visibility")).to_have_text("Afgedekt")
    expect(page.locator("#stamp")).to_contain_text("SCHATTING")
    page.locator('[data-scene="bounce"]').click()
    expect(page.locator("#stamp")).to_contain_text("AFWIJKING")
    page.locator("#truth").click()
    expect(page.locator("#blind")).to_be_visible()
    expect(page.locator("#metric")).to_have_text("Actieve tegels")
    page.locator("#truth").click()
    page.get_by_role("button", name="Terug in beeld").click()
    expect(page.locator("#stamp")).to_contain_text("METING")
    expect(page.locator("#note")).to_contain_text("te ver")
    page.get_by_role("button", name="Afwijking").click()
    expect(page.locator("#tiles")).to_contain_text("onverwacht")
    page.locator("#prev").click()
    expect(page.locator("#stamp")).to_contain_text("SCHATTING")
    page.locator('[data-scene="empty"]').click()
    page.locator('[data-grid="raw"]').click()
    expect(page.locator("#metric")).to_have_text("Actieve tegels")
    page.locator('[data-scene="approach"]').click()
    expect(page.locator("#metric")).to_have_text("Schijnbare groei")
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.body.scrollWidth") <= 390
    page.locator("#speed").select_option("2")
    page.locator("#play").click()
    expect(page.locator("#play")).to_have_text("Opnieuw", timeout=10000)
    expect(page.locator("#camera")).to_have_attribute("data-frame", "100")
    expect(page.locator("#error")).to_be_hidden()
    page.set_viewport_size({"width": 1440, "height": 1000})


def check_forecast(page, address):
    page.goto(address)
    expect(page.locator("#camera")).to_have_attribute("data-frame", "63", timeout=15000)
    expect(page.locator("#notice")).to_contain_text("Omkeren")
    expect(page.locator("#pool")).to_have_text("12 / 12 tegels")
    page.get_by_role("button", name="Afwijking").click()
    expect(page.locator("#stamp")).to_have_text("AFWIJKING")
    page.locator("#hardware summary").click()
    expect(page.locator("#gain")).to_have_text("576")
    page.get_by_role("button", name="Terug in beeld").click()
    expect(page.locator("#notice")).to_contain_text("hetzelfde nummer")
    page.locator('#truth').click()
    expect(page.locator("#ground")).to_be_visible()
    page.locator("#scene").select_option("dual")
    expect(page.locator("#groups section")).to_have_count(2)
    page.locator('[data-mode="flat"]').click()
    expect(page.locator("#notice")).to_contain_text("even zwaar")
    page.locator('[data-mode="adaptive"]').click()
    expect(page.locator("#newcalls")).to_have_text("29")
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.body.scrollWidth") <= 390
    page.locator("#scene").select_option("stop")
    page.get_by_role("button", name="Spoor vervalt").click()
    expect(page.locator("#pool")).to_have_text("0 / 12 tegels")
    page.locator("#speed").select_option("2")
    page.locator("#play").click()
    expect(page.locator("#play")).to_have_text("Opnieuw", timeout=10000)
    expect(page.locator("#error")).to_be_hidden()
    page.set_viewport_size({"width": 1440, "height": 1000})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--browser", help="Path to a local Chrome/Chromium executable")
    parser.add_argument("--screenshot", type=Path)
    args = parser.parse_args()
    server = make_server(port=0)
    server.RequestHandlerClass.log_message = lambda *a: None
    Thread(target=server.serve_forever, daemon=True).start()
    errors = []
    try:
        with sync_playwright() as pw, tempfile.TemporaryDirectory() as tmp:
            browser = pw.chromium.launch(executable_path=args.browser)
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            base = f"http://127.0.0.1:{server.server_port}"
            page.goto(base)
            expect(page.locator("#play-button")).to_be_enabled(timeout=20000)
            check(page, base + "/watch")
            check_motion(page, base + "/motion")
            check_forecast(page, base + "/forecast")
            target = Path(tmp) / "preview.html"
            export(target)
            page.context.set_offline(True)
            motion = Path(tmp, "motion.html")
            export(motion, motion=True)
            check_motion(page, motion.as_uri())
            forecast = Path(tmp, "forecast.html")
            export(forecast, forecast=True)
            check_forecast(page, forecast.as_uri())
            check(page, target.as_uri())
            if args.screenshot:
                page.reload()
                expect(page.locator("#then")).to_contain_text("F")
                page.screenshot(path=str(args.screenshot), full_page=True)
            browser.close()
        if errors:
            raise AssertionError(errors)
    finally:
        server.shutdown()
        server.server_close()
    print("PASS simulator, motion, forecast, RTL trace, video, offline HTML, delayed event, playback and mobile controls")


if __name__ == "__main__":
    main()
