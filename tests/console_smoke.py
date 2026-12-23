"""Offline Chromium checks for the bundled website. The live API is simulated."""
import os
from pathlib import Path
from playwright.sync_api import expect, sync_playwright

STATIC = Path(__file__).resolve().parents[1] / "control-plane/src/main/resources/static"


def main():
    incident = dict(id="aaaaaaaa-1111", error="ZeroDivisionError", branch="main",
                    file="orders.py", status="PR_OPENED", ms=2000, tokens=124,
                    attempts=1, local_fix=True, duplicates=3)
    rows = [incident]
    errors = []

    def serve(route):
        request = route.request
        path = request.url.removeprefix("http://console.test/")
        if path in ("", "cases.js", "app.js", "ui.css"):
            return route.fulfill(path=STATIC / (path or "index.html"))
        if not path.startswith("api/v1/console"):
            return route.fulfill(status=404)
        if request.headers.get("x-key") != "reader":
            return route.fulfill(status=401)
        if path == "api/v1/console":
            return route.fulfill(json=rows)
        return route.fulfill(json=dict(steps=[], diff="+fixed\n", pr_url="file:///local"))

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        page = browser.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route("**/*", serve)
        page.goto("http://console.test/")
        find = page.locator
        expect(find("tbody tr")).to_have_count(6)
        for width in (320, 375, 768, 950, 1280):
            page.set_viewport_size({"width": width, "height": 850})
            assert page.evaluate("document.documentElement.scrollWidth") == width
        find("#metric").select_option("tokens")
        find("circle[tabindex]").nth(1).press("Enter")
        expect(find("#stream")).to_contain_text("INC-002")
        find('nav a[href="#incidents"]').click()
        expect(find("#plots")).to_be_hidden()
        find("#query").fill("INC-001")
        expect(find("tbody button")).to_have_count(1)
        with page.expect_download() as export:
            find("#export").click()
        assert len(export.value.path().read_text().splitlines()) == 2
        find("#mode").click()
        find("form input").fill("wrong")
        find("form button").click()
        expect(find("form p")).to_contain_text("key")
        find("form input").fill("reader")
        find("form button").click()
        expect(find("#mode")).to_contain_text("Connected")
        expect(find("#query")).to_have_value("")
        expect(find("tbody")).to_contain_text("Local fix")
        find('nav a[href="#overview"]').click()
        rows.insert(0, dict(incident, id="bbbbbbbb-2222", ms=None, status="RUNNING", local_fix=False))
        find("#refresh").click()
        expect(find("tbody button")).to_have_count(2)
        expect(find("#stream")).to_contain_text("aaaaaaaa")
        find("#sort").click()
        find("#sort").click()
        expect(find("tbody button").first).to_have_text("aaaaaaaa")
        find("#filter").select_option("LOCAL_FIX")
        expect(find("tbody button")).to_have_count(1)
        find("#patch").click()
        expect(find("#content")).to_contain_text("Local dry run")
        with page.expect_download() as patch:
            find("#save").click()
        assert patch.value.path().read_text() == "+fixed\n"
        find("#close").click()
        rows.clear()
        find("#refresh").click()
        expect(find("#next")).to_be_disabled()
        expect(find("#export")).to_be_disabled()
        find("#mode").click()
        find("#disconnect").click()
        expect(find("tbody button")).to_have_count(6)
        expect(find("#refresh")).to_be_hidden()
        assert not errors, errors
        browser.close()
        print("Console smoke checks passed")


if __name__ == "__main__":
    main()
