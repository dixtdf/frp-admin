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
        nav=page.locator(".fa-roles button")
        def select(index):
            nav.nth(index).click()
            root=page.locator(".frp-panel").nth(index)
            expect(root).to_be_visible()
            return root

        def check_layout(name):
            page.wait_for_function("getComputedStyle(document.querySelector('.fa-card')).borderRadius === '12px'")
            assert page.locator(".frp-app").evaluate("""el=>el.scrollWidth <= el.clientWidth + 2"""), "horizontal overflow"
            assert page.locator('.frp-panel:visible').count()==1
            page.evaluate("window.scrollTo(0,0)")
            page.mouse.move(1,1)
            page.screenshot(path=f"work/luci-{sys.argv[1]}-{name}.png",full_page=False)

        def set_text(root,value):
            root.locator('.CodeMirror').evaluate('(el,text)=>el.CodeMirror.setValue(text)',value)

        if len(sys.argv)>2:
            expected=sys.argv[2]
            expect(page.locator('.fa-version')).to_contain_text(expected)
            for i in [1,0]:
                role=select(i)
                expect(role.locator('.fa-run')).to_have_text('Running',timeout=30000)
                role.locator('.fa-details > summary').click()
                expect(role.locator('.fa-meta')).to_contain_text(expected)
                role.locator('.fa-details > summary').click()
            expect(role.locator('.fa-badges')).to_contain_text("Registered",timeout=40000)
            expect(role.locator('.fa-masked')).to_contain_text("serverAddr")
            check_layout('upgraded')
            page.add_init_script("""new MutationObserver(()=>{
              if(document.documentElement && document.documentElement.lang!=='zh-CN') document.documentElement.lang='zh-CN';
            }).observe(document,{childList:true,subtree:true,attributes:true,attributeFilter:['lang']})""")
            page.set_viewport_size({"width":390,"height":844})
            page.reload()
            expect(page.locator('.frp-panel').first.locator('.fa-badges')).to_contain_text('已注册',timeout=30000)
            expect(page.locator('.frp-panel').first.locator('.fa-masked')).to_contain_text("serverAddr")
            check_layout('upgraded-zh')
            print("OK: LuCI after native upgrade",expected)
            sys.exit(0)
        for role in ["frps","frpc"]:
            root=select(int(role=="frps"))
            field=root.locator(".fa-masked")
            expect(field).to_contain_text("adminMode" if role=="frpc" else "bindPort")
            expect(root.get_by_text("Restart",exact=True)).to_be_disabled()
            root.get_by_text("Edit source",exact=True).click()
            cm=root.locator('.CodeMirror')
            expect(cm).to_be_visible()
            text=Path("tests/fixture-"+role+".toml").read_text().rstrip()
            set_text(root,text)
            expect(root.get_by_text("Unsaved",exact=True)).to_be_visible()
            root.get_by_text("Validate",exact=True).click()
            expect(root.locator('.fa-note')).to_have_text("Valid configuration",timeout=30000)
            root.get_by_text("Save",exact=True).click()
            expect(root.locator('.fa-footer')).to_contain_text("Saved")
            root.get_by_text("Hide source",exact=True).click()
            expect(field).not_to_contain_text('"fixture"')
            root.locator("input[type=checkbox]").first.check()
            expect(root.locator('.fa-run')).to_have_text("Running",timeout=40000)
        client=root
        expect(client.locator('.fa-badges')).to_contain_text("Registered",timeout=40000)
        check_layout('desktop')
        old_pid=client.locator('.fa-meta .fa-cell').filter(has_text='PID').locator('strong').text_content()
        client.get_by_text("Save and apply",exact=True).click()
        expect(client.locator('.fa-note')).to_have_text('Running and registered',timeout=45000)
        expect(client.locator('.fa-meta .fa-cell').filter(has_text='PID').locator('strong')).not_to_have_text(old_pid)
        client.get_by_text('Events',exact=True).click()
        expect(client.locator('.fa-events')).to_contain_text('Registered',timeout=20000)
        client.get_by_text('Configuration',exact=True).click()
        server=select(1)
        expect(server.locator('.fa-identity')).to_contain_text("17000",timeout=25000)
        expect(server.locator('.fa-metrics .fa-cell strong').first).to_have_text('1',timeout=20000)
        check_layout('server')
        select(0)
        client.get_by_text("History",exact=True).click()
        client.get_by_text("Preview",exact=True).first.click()
        expect(client.locator('.fa-review').first).to_contain_text("adminMode")
        client.get_by_text("Configuration",exact=True).click()
        client.get_by_text("Edit source",exact=True).click()
        set_text(client,text.replace("serverPort", "# inserted\nserverPort"))
        client.locator('.fa-tools').get_by_text("Compare",exact=True).click()
        expect(client.locator('.fa-diff .fa-plus')).to_have_count(1)
        expect(client.locator('.fa-diff .fa-minus')).to_have_count(0)
        client.get_by_text("Close comparison",exact=True).click()
        select(1)
        select(0)
        expect(client.locator('.fa-footer')).to_contain_text("Unsaved")
        client.get_by_text("Edit source",exact=True).click()
        page.set_viewport_size({"width":390,"height":844})
        client.get_by_text("Full screen",exact=True).click()
        client.locator('.fa-search input').fill('clientID')
        client.locator('.fa-search input').press('Enter')
        assert client.locator('.CodeMirror').evaluate("el=>el.CodeMirror.getSelection()")=='clientID'
        expect(page.locator('.fa-full')).to_be_visible()
        page.keyboard.press('Escape')
        expect(page.locator('.fa-full')).to_have_count(0)
        # Simulate another writer on the device while a draft is open.
        import subprocess
        def remote(cmd):
            subprocess.run(['ssh','-p','2222','-i','work/key-'+sys.argv[1],'-o','StrictHostKeyChecking=no',
                            '-o','UserKnownHostsFile=/dev/null','root@127.0.0.1',cmd],check=True,timeout=15)
        remote("echo '# changed' >> /etc/frp-admin/frpc.toml")
        expect(client.locator('.fa-conflict')).to_contain_text("changed",timeout=25000)
        expect(client.get_by_text("Save",exact=True)).to_be_disabled()
        page.once('dialog',lambda dialog:dialog.accept())
        client.locator('.fa-conflict').get_by_text('Reload',exact=True).click()
        expect(client.locator('.fa-footer .fa-muted')).to_have_text("Saved")
        client.get_by_text("Hide source",exact=True).click()
        for width in [320,390,768]:
            page.set_viewport_size({"width":width,"height":844})
            check_layout(str(width))
        page.emulate_media(color_scheme="dark")
        page.set_viewport_size({"width":390,"height":844})
        check_layout('dark')
        # Hide only the frps executable temporarily in this isolated guest.
        remote('mv /usr/bin/frps-admin /usr/bin/frps-admin.test')
        try:
            page.add_init_script("""new MutationObserver(()=>{
              if(document.documentElement && document.documentElement.lang!=='zh-CN') document.documentElement.lang='zh-CN';
            }).observe(document,{childList:true,subtree:true,attributes:true,attributeFilter:['lang']})""")
            page.reload()
            expect(page.locator('.frp-panel')).to_have_count(1)
            expect(page.locator('.fa-roles')).to_have_count(0)
            expect(page.locator('.fa-masked')).to_contain_text("serverAddr")
            expect(page.locator('.fa-badges')).to_contain_text("已注册")
            check_layout('single-zh')
            page.emulate_media(color_scheme="light")
            check_layout('single-zh-light')
            # A disk update without a draft must reload automatically.
            remote("""sed -i "s/clientID = .router-fixture./clientID = 'router-fixture'/" /etc/frp-admin/frpc.toml""")
            expect(page.locator('.fa-masked')).to_contain_text("'router-fixture'",timeout=20000)
            page.locator('.frp-panel').first.locator('.fa-tools summary').first.click()
            page.get_by_text("默认配置",exact=True).click()
            expect(page.locator('.fa-masked')).to_contain_text('frp.example.com')
            expect(page.locator('.fa-masked')).to_contain_text("'router-fixture'")
            # Discard the unsaved template, leave the production-like config on disk.
            page.once("dialog",lambda dialog:dialog.accept())
            page.locator('.frp-panel').first.locator('.fa-tools summary').last.click()
            page.locator('.fa-tools').get_by_text('重新载入',exact=True).click()
            expect(page.locator('.fa-footer .fa-muted')).to_have_text('已保存')
        finally:
            remote('mv /usr/bin/frps-admin.test /usr/bin/frps-admin')
        print("OK: LuCI roles, editor, enrollment, history, conflict, responsive layouts and single client")
    except Exception:
        print("LuCI path:",page.url.split("?")[0])
        print(page.locator("body").inner_text()[:750])
        page.screenshot(path="work/luci-failure.png")
        raise
    finally:
        browser.close()
