"""Drive the real LuCI plugin in an isolated guest. No router credentials are required."""
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
import sys

with sync_playwright() as pw:
    browser=pw.chromium.launch(channel="chrome",headless=True)
    page=browser.new_page(ignore_https_errors=True,viewport={"width":1200,"height":920})
    page.set_default_timeout(16000)
    page.on('pageerror',lambda e: print("LuCI error",str(e)[:200]))
    page.on('console',lambda msg: print("LuCI console",msg.text[:180]) if msg.type=="error" else None)
    try:
        page.goto("http://127.0.0.1:8080/cgi-bin/luci/admin/services/frp-admin")
        if page.locator("input[type=password]").count():
            password=page.locator("input[type=password]").first
            password.fill("integration-only")
            if page.locator("input[name=username]").count():
                page.locator("input[name=username]").first.fill("root")
            password.press("Enter")
        page.locator(".frp-panel").first.wait_for()
        assert page.locator(".frp-panel").count()==2
        for role in ["frps","frpc"]:
            root=page.locator(".frp-panel").nth(int(role=="frps"))
            field=root.locator("textarea")
            page.wait_for_function("(i)=>document.querySelectorAll('.frp-code')[i].value.length>0",arg=int(role=="frps"))
            assert "adminMode" in field.input_value() if role=="frpc" else "bindPort" in field.input_value()
            text=Path("tests/fixture-"+role+".toml").read_text()
            field.fill(text)
            validate=root.get_by_text("Validate",exact=True)
            validate.click()
            expect(validate).to_be_enabled(timeout=30000)
            page.get_by_text("Valid configuration",exact=True).last.wait_for()
            for dismiss in page.get_by_text("Dismiss",exact=True).all()[::-1]:
                dismiss.click()
            root.get_by_text("Save",exact=True).click()
            page.wait_for_function("(i)=>!document.querySelectorAll('.frp-panel h4 small')[i].textContent",arg=int(role=="frps"))
            root.locator("input[type=checkbox]").first.check()
            root.get_by_text("Running",exact=True).wait_for(timeout=30000)
        page.locator(".frp-panel").first.get_by_text("Registered",exact=True).wait_for(timeout=40000)
        page.set_viewport_size({"width":390,"height":920})
        page.screenshot(path="work/luci-"+sys.argv[1]+".png",full_page=True)
        print("OK: LuCI login, both editors, validation, save, procd and authenticated enrollment")
    except Exception:
        print("LuCI path:",page.url.split("?")[0])
        print(page.locator("body").inner_text()[:750])
        page.screenshot(path="work/luci-failure.png")
        raise
    finally:
        browser.close()
