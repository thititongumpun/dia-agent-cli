"""End-to-end tests: the real CLI, relay and extension against an isolated headless Chromium.
run: python3 -m unittest discover tests      (needs a Playwright Chromium, or DIACTL_TEST_CHROME)"""
import json, os, re, shutil, signal, socket, subprocess, sys, tempfile, threading, time, unittest, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGES = {
    '/form': '''<title>Form</title><h1>Sign up</h1><p id=para>Plain paragraph</p>
        <input aria-label=Name value=old><input type=date aria-label=Day><input type=password aria-label=Secret>
        <select aria-label=Color><option value=r>Red<option value=b>Blue</select>
        <input type=checkbox aria-label=Agree>
        <button onclick="out.textContent='saved '+document.querySelector('input').value+' '+event.isTrusted">Save</button>
        <p id=out></p><div style="height:3000px"></div><button onclick="out.textContent='far'">Far</button>''',
    '/next': '<title>Next</title><button onclick="document.title=\'WRONG\'">Danger</button>',
    '/covered': '''<title>Covered</title><button onclick="document.title='WRONG'">Under</button>
        <div id=cookie style="position:fixed;inset:0;background:#fff">Cookies</div>''',
    '/links': '''<title>Links</title><a href=/next target=_blank>Blank link</a>
        <button onclick="window.open('/next')">Popup</button>''',
    '/dialogs': '''<title>Dialogs</title><button onclick="document.title='got '+confirm('Delete all?')">Ask</button>
        <button onclick="alert('hi');document.title='alerted'">Alert</button>''',
    '/late': "<title>Late</title><script>setTimeout(()=>document.body.append('Arrived'),700)</script><body>",
    '/long': '<title>Long</title><p>' + 'word ' * 5000,
    '/shift': '''<title>Shift</title><div id=pad style="height:40px"></div>
        <button style="display:block;height:40px" onclick="document.title='Keep'">Keep</button>
        <button style="display:block;height:40px" onclick="document.title='Delete'">Delete</button>
        <script>document.querySelector('button').onmouseenter=()=>{pad.style.height='0'}</script>''',
    '/hover': '''<title>Hover</title><div style="position:relative"><button id=a onclick="document.title='Real'">Real</button>
        <button id=trap style="position:absolute;inset:0;display:none" onclick="document.title='WRONG'">Trap</button></div>
        <script>a.onmouseenter=()=>{trap.style.display='block'}</script>''',
    '/tree': '''<title>Tree</title><ul role=tree><li role=treeitem aria-label=Parent onclick="document.title='Parent'">Parent
        <ul role=group><li role=treeitem aria-label=C1 onclick="event.stopPropagation();document.title='C1'">C1</li>
        <li role=treeitem aria-label=C2 onclick="event.stopPropagation();document.title='C2'">C2</li></ul></li></ul>''',
    '/card': '''<title>Card</title><div onclick="document.title='WRONG'"><button style="pointer-events:none">Off</button></div>''',
    '/reuse': '''<title>Reuse</title><button id=b onclick="document.title=b.textContent">Delete Alice</button>''',
    '/slot': '''<title>Slot</title><my-b><span>Save</span></my-b><script>customElements.define('my-b',class extends HTMLElement{
        constructor(){super();this.attachShadow({mode:'open'}).innerHTML='<button><slot></slot></button>';
        this.shadowRoot.firstChild.onclick=()=>{document.title='slotted'}}})</script>''',
    '/race': '''<title>Race</title><div id=pad style="height:40px"></div>
        <button style="display:block;height:40px" onclick="document.title='Keep'">Keep</button>
        <button style="display:block;height:40px" onclick="document.title='Delete'" onmousedown="document.title='Delete'">Delete</button>
        <script>const b=document.querySelector('button'),o=b.scrollIntoView;
        b.scrollIntoView=function(...a){o.apply(this,a);const d=+location.hash.slice(1);if(d)setTimeout(()=>pad.style.height='0',d)}</script>''',
    '/nested': '''<title>Nested</title><div role=menuitem aria-label=Outer onclick="document.title='Outer'" style="padding:0">
        <div role=menuitemradio aria-label=Inner onclick="event.stopPropagation();document.title='Inner'" style="height:60px">Inner</div></div>
        <div role=tree><div role=treeitem aria-label=Row style="padding:0"><label style="display:block;height:60px"><input type=checkbox id=cb>pick</label></div></div>''',
    '/latepopup': '''<title>LP</title><button onclick="setTimeout(()=>window.open('/next'),700)">Later</button>''',
    '/redirect': '<title>R</title><script>location.replace("/next")</script>',
    '/latedialog': '''<title>LD</title><button onclick="setTimeout(()=>{document.title='got '+confirm('Late?')},600)">Ask</button>''',
    '/window': '''<title>W</title><button onclick="window.open('/next','p','width=300,height=300')">Window</button>''',
    '/user': '<title>Owner page</title><p>mine</p>',
}


class Site(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        page = PAGES.get(self.path)
        self.send_response(200 if page else 404)
        self.send_header('content-type', 'text/html; charset=utf-8')
        self.end_headers()
        self.wfile.write((page or '').encode())


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def dia(*args, session='main', ok=True):
    p = subprocess.run([sys.executable, str(ROOT / 'diactl'), '--session', session, *args], env=ENV, capture_output=True, text=True, encoding='utf-8', timeout=60)
    if ok and p.returncode:
        raise AssertionError(f'dia {args} -> {p.returncode}\n{p.stdout}\n{p.stderr}')
    return p.stdout.strip() if ok else p


def ref(name, session='main'):
    return '@' + re.search(rf'"{name}".*?\[@(e\d+)\]', dia('snapshot', session=session))[1]


def active_url():
    return [t['url'] for t in json.loads(dia('tabs', '--json')) if t['active']]


def setUpModule():
    global ENV, TMP, CHROME, SITE, URL, PORT
    TMP = Path(tempfile.mkdtemp(prefix='dia-test-')).resolve()  # full names: CI's Windows temp folder is RUNNER~1
    PORT = free_port()
    ENV = {**os.environ, 'HOME': str(TMP), 'USERPROFILE': str(TMP), 'DIACTL_PORT': str(PORT)}
    SITE = ThreadingHTTPServer(('127.0.0.1', 0), Site)
    SITE.daemon_threads = True
    threading.Thread(target=SITE.serve_forever, daemon=True).start()
    URL = f'http://127.0.0.1:{SITE.server_port}'
    dia('setup', '--extension-dir', str(TMP / 'ext'))
    exe = os.environ.get('DIACTL_TEST_CHROME') or str(sorted(Path('~/.cache/ms-playwright').expanduser().glob('chromium-*/*/chrome'))[-1])
    CHROME = subprocess.Popen([exe, '--headless=new', '--no-sandbox', '--no-first-run', f'--user-data-dir={TMP}/profile',
                               f'--load-extension={TMP}/ext', URL + '/user'],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def tearDownModule():
    if 'CHROME' in globals():
        if os.name == 'nt':
            subprocess.run(['taskkill', '/T', '/F', '/PID', str(CHROME.pid)], capture_output=True)
        else:
            os.killpg(CHROME.pid, signal.SIGKILL)
        CHROME.wait()
    subprocess.run([sys.executable, str(ROOT / 'diactl'), 'stop'], env=ENV, capture_output=True)
    SITE.shutdown()
    SITE.server_close()
    shutil.rmtree(TMP, ignore_errors=True)


class Case(unittest.TestCase):
    def tearDown(self):
        # Whatever a command did, the owner's tab must still be the active one.
        self.assertEqual(active_url(), [URL + '/user'])
        for s in ('main', 'other'):
            dia('close', session=s, ok=False)

    def title(self, want):
        self.assertEqual(json.loads(dia('eval', 'document.title')), want)


class Dia(Case):
    def test_open_reports_page_and_stays_in_background(self):
        self.assertIn('Form', dia('open', URL + '/form'))

    def test_open_reuses_the_session_tab(self):
        dia('open', URL + '/form')
        n = len(json.loads(dia('tabs', '--json')))
        self.assertIn('Next', dia('open', URL + '/next'))
        self.assertEqual(len(json.loads(dia('tabs', '--json'))), n)

    def test_open_rejects_non_web_urls(self):
        self.assertNotEqual(dia('open', 'javascript:alert(1)', ok=False).returncode, 0)

    def test_open_reports_unreachable_site(self):
        p = dia('open', f'http://127.0.0.1:{free_port()}/', ok=False)
        self.assertEqual(p.returncode, 1)
        self.assertIn('ERR_CONNECTION_REFUSED', p.stderr)

    def test_snapshot_lists_controls_with_refs_and_state(self):
        dia('open', URL + '/form')
        s = dia('snapshot')
        self.assertRegex(s, r'heading "Sign up"')
        self.assertRegex(s, r'button "Save" \[@e\d+\]')
        self.assertRegex(s, r'textbox "Name" .*value="old"')

    def test_fill_replaces_text_and_click_is_trusted(self):
        dia('open', URL + '/form')
        dia('fill', ref('Name'), 'สวัสดี "dia"')
        dia('click', ref('Save'))
        self.assertEqual(dia('read', '#out'), 'saved สวัสดี "dia" true')

    def test_fill_can_clear_a_field(self):
        dia('open', URL + '/form')
        dia('fill', ref('Name'), '')
        self.assertEqual(json.loads(dia('eval', 'document.querySelector("input").value')), '')

    def test_fill_date_and_select(self):
        dia('open', URL + '/form')
        dia('fill', ref('Day'), '2026-12-24')
        dia('fill', ref('Color'), 'Blue')
        got = dia('eval', '[document.querySelector("[type=date]").value, document.querySelector("select").value]')
        self.assertEqual(json.loads(got), ['2026-12-24', 'b'])

    def test_fill_unknown_option_fails(self):
        dia('open', URL + '/form')
        self.assertEqual(dia('fill', ref('Color'), 'Green', ok=False).returncode, 1)

    def test_password_values_are_never_printed(self):
        dia('open', URL + '/form')
        out = dia('fill', ref('Secret'), 'hunter2')
        self.assertNotIn('hunter2', out + dia('snapshot'))

    def test_click_scrolls_to_far_element(self):
        dia('open', URL + '/form')
        dia('click', ref('Far'))
        self.assertEqual(dia('read', '#out'), 'far')

    def test_press_sends_keys(self):
        dia('open', URL + '/form')
        dia('click', ref('Agree'))
        dia('press', 'Space')
        self.assertIs(json.loads(dia('eval', 'document.querySelector("[type=checkbox]").checked')), False)
        dia('fill', ref('Name'), 'abc')
        dia('press', 'Control+a')
        dia('press', 'Backspace')
        self.assertEqual(json.loads(dia('eval', 'document.querySelector("input").value')), '')

    def test_ref_from_previous_page_is_stale(self):
        dia('open', URL + '/form')
        r = ref('Save')
        dia('open', URL + '/next')
        p = dia('click', r, ok=False)
        self.assertEqual(p.returncode, 1)
        self.assertIn('snapshot', p.stderr)
        self.assertEqual(json.loads(dia('eval', 'document.title')), 'Next')

    def test_click_refuses_covered_element(self):
        dia('open', URL + '/covered')
        p = dia('click', ref('Under'), ok=False)
        self.assertIn('covered by div#cookie', p.stderr)
        self.assertEqual(json.loads(dia('eval', 'document.title')), 'Covered')

    def test_new_tab_links_stay_in_the_background(self):
        for name in ('Blank link', 'Popup'):
            with self.subTest(name):
                dia('open', URL + '/links')
                out = dia('click', ref(name))
                new = re.search(r'diactl use (\d+)', out)[1]
                time.sleep(.3)
                self.assertEqual(active_url(), [URL + '/user'])
                dia('use', new)
                self.assertIn('Danger', dia('snapshot'))
                dia('eval', 'window.close()')
                dia('close')

    def test_confirm_is_dismissed_unless_accepted(self):
        dia('open', URL + '/dialogs')
        self.assertIn('Delete all?', dia('click', ref('Ask')))
        self.assertEqual(json.loads(dia('eval', 'document.title')), 'got false')
        dia('click', ref('Ask'), '--accept-dialog')
        self.assertEqual(json.loads(dia('eval', 'document.title')), 'got true')
        dia('click', ref('Ask'))
        self.assertEqual(json.loads(dia('eval', 'document.title')), 'got false')

    def test_alert_does_not_hang(self):
        dia('open', URL + '/dialogs')
        dia('click', ref('Alert'))
        self.assertEqual(json.loads(dia('eval', 'document.title')), 'alerted')

    def test_wait_for_text_and_timeout(self):
        dia('open', URL + '/late')
        dia('wait', 'Arrived')
        self.assertEqual(dia('wait', 'Never', '--timeout', '0.5', ok=False).returncode, 1)

    def test_long_output_is_cut_with_a_note(self):
        dia('open', URL + '/long')
        cut = dia('read')
        self.assertLess(len(cut), 13000)
        self.assertIn('--full', cut)
        self.assertGreater(len(dia('read', '--full')), 24000)

    def test_eval_error_fails(self):
        dia('open', URL + '/form')
        p = dia('eval', 'nope()', ok=False)
        self.assertEqual(p.returncode, 1)
        self.assertIn('nope is not defined', p.stderr)

    def test_screenshot_writes_png(self):
        dia('open', URL + '/form')
        f = TMP / 'shot.png'
        self.assertIn(str(f), dia('screenshot', str(f)))
        self.assertTrue(f.read_bytes().startswith(b'\x89PNG'))

    def test_screenshot_without_a_name_is_private(self):
        dia('open', URL + '/form')
        f = Path(dia('screenshot'))
        self.addCleanup(f.unlink)
        self.assertTrue(f.read_bytes().startswith(b'\x89PNG'))
        if os.name != 'nt':
            self.assertEqual(f.stat().st_mode & 0o777, 0o600)

    def test_screenshots_of_a_still_page_do_not_hang(self):
        # Chromium sometimes waits for a frame that a still page never draws; this order brings it out.
        for i in range(1, 10):
            dia('open', URL + ('/form', '/next')[i % 2])
            if i % 3 == 0:
                dia('close')
                dia('open', URL + '/form')
            t = time.time()
            dia('screenshot', str(TMP / 'still.png'))
            self.assertLess(time.time() - t, 12)

    def test_sessions_run_in_parallel_in_their_own_tabs(self):
        def work(s):
            page = {'main': 'form', 'other': 'next'}[s]
            dia('open', f'{URL}/{page}', session=s)
            return [dia('eval', 'location.pathname', session=s) for _ in range(5)]
        with ThreadPoolExecutor() as ex:
            self.assertEqual(list(ex.map(work, ['main', 'other'])), [['"/form"'] * 5, ['"/next"'] * 5])

    def test_close_never_closes_a_borrowed_tab(self):
        owner = next(t['id'] for t in json.loads(dia('tabs', '--json')) if t['url'].endswith('/user'))
        dia('use', str(owner))
        self.assertEqual(dia('read'), 'mine')
        dia('open', URL + '/form')          # must not navigate the owner's tab
        dia('use', str(owner))
        dia('close')
        self.assertIn(owner, [t['id'] for t in json.loads(dia('tabs', '--json'))])

    def test_no_tab_is_a_clear_error(self):
        p = dia('snapshot', session='empty', ok=False)
        self.assertEqual(p.returncode, 1)
        self.assertIn('diactl open', p.stderr)

    def test_relay_rejects_callers_without_the_token(self):
        dia('status')
        for path in ('/poll', '/result', '/request', '/health'):
            with self.subTest(path), self.assertRaises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{PORT}{path}', data=b'{}'), timeout=5)
            self.assertEqual(e.exception.code, 403)
            self.assertIsNone(e.exception.headers.get('access-control-allow-origin'))
            e.exception.close()

    def test_timed_out_command_never_runs_later(self):
        port, home = free_port(), TMP / 'lonely'     # a relay with no browser attached
        home.mkdir()
        env = {**ENV, 'HOME': str(home), 'USERPROFILE': str(home), 'DIACTL_PORT': str(port), 'DIACTL_CONNECT_TIMEOUT': '1'}
        run = lambda *a: subprocess.run([sys.executable, str(ROOT / 'diactl'), *a], env=env, capture_output=True, text=True, encoding='utf-8', timeout=30)
        run('setup', '--extension-dir', str(home / 'ext'))
        try:
            p = run('open', URL + '/form')
            self.assertEqual(p.returncode, 2)
            self.assertIn('chrome://extensions', p.stderr)
            token = json.loads((home / '.config/diactl/config.json').read_text())['token']
            send = lambda path, data, timeout: urllib.request.urlopen(urllib.request.Request(
                f'http://127.0.0.1:{port}{path}', data=data, headers={'x-dia-token': token}), timeout=timeout)
            with self.assertRaises(TimeoutError):       # the caller gives up while the command is queued
                send('/request', b'{"id": "x", "op": "tabs", "args": {}}', .3)
            time.sleep(1.2)
            with send('/poll?wait=1', b'', 10) as r:    # then Dia connects
                self.assertEqual(r.status, 204)
        finally:
            run('stop')

    def test_setup_keeps_the_token(self):
        cfg = TMP / '.config/diactl/config.json'
        before = cfg.read_text()
        dia('setup', '--extension-dir', str(TMP / 'ext'))
        self.assertEqual(cfg.read_text(), before)
        if os.name != 'nt':
            self.assertEqual(cfg.stat().st_mode & 0o777, 0o600)
            js = TMP / 'ext/config.js'      # the extension's copy of the token
            self.assertEqual(js.stat().st_mode & 0o777, 0o600)
            js.chmod(0o644)                 # as an older version left it
            dia('setup', '--extension-dir', str(TMP / 'ext'))
            self.assertEqual(js.stat().st_mode & 0o777, 0o600)
        self.assertTrue((TMP / '.agents/skills/diactl/SKILL.md').is_file())


class Safety(Case):
    """Cases found in review: the wrong element, the wrong tab, or a wrong report."""

    def test_click_follows_an_element_that_moves_on_hover(self):
        dia('open', URL + '/shift')
        dia('click', ref('Keep'))
        self.title('Keep')

    def test_click_refuses_element_covered_on_hover(self):
        dia('open', URL + '/hover')
        self.assertIn('covered by button#trap', dia('click', ref('Real'), ok=False).stderr)
        self.title('Hover')

    def test_click_on_tree_parent_does_not_hit_child(self):
        dia('open', URL + '/tree')
        dia('click', ref('Parent'))
        self.title('Parent')

    def test_click_through_to_the_card_behind_is_refused(self):
        dia('open', URL + '/card')
        self.assertEqual(dia('click', ref('Off'), ok=False).returncode, 1)
        self.title('Card')

    def test_ref_is_stale_when_the_node_now_means_something_else(self):
        dia('open', URL + '/reuse')
        r = ref('Delete Alice')
        dia('eval', 'b.textContent = "Delete Bob"')
        self.assertIn('snapshot', dia('click', r, ok=False).stderr)
        self.title('Reuse')

    def test_click_web_component_with_slotted_label(self):
        dia('open', URL + '/slot')
        dia('click', ref('Save'))
        self.title('slotted')

    def test_popup_keeps_its_opener_and_close_closes_both(self):
        n = len(json.loads(dia('tabs', '--json')))
        for path, name in (('/links', 'Popup'), ('/window', 'Window')):
            with self.subTest(name):
                dia('open', URL + path)
                opener = re.search(r'(\d+) \(mine\)', dia('tabs'))[1]
                dia('use', re.search(r'diactl use (\d+)', dia('click', ref(name)))[1])
                self.title('Next')
                dia('eval', 'setTimeout(() => window.close(), 50) && 1')
                time.sleep(.5)
                self.assertIn(f'diactl use {opener}', dia('snapshot', ok=False).stderr)
                dia('use', opener)
                dia('click', ref(name))     # not switched to: must still be cleaned up
                dia('close')
                self.assertEqual(len(json.loads(dia('tabs', '--json'))), n)

    def test_owner_can_answer_dialogs_in_a_borrowed_tab(self):
        owner = next(t['id'] for t in json.loads(dia('tabs', '--json')) if t['active'])
        dia('use', str(owner))
        dia('eval', "setTimeout(() => { document.title = 'got ' + confirm('Mine?') }, 3000) && 1")
        time.sleep(4)
        titles = {t['id']: t['title'] for t in json.loads(dia('tabs', '--json'))}
        self.assertEqual(titles[owner], 'Owner page')       # still open, waiting for the owner
        token = json.loads((TMP / '.config/diactl/config.json').read_text())['token']
        cmd = {'id': 'x', 'op': 'cdp', 'args': {'tabId': owner, 'method': 'Page.handleJavaScriptDialog', 'params': {'accept': True}}}
        with urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{PORT}/request', data=json.dumps(cmd).encode(),
                                                           headers={'x-dia-token': token}), timeout=10) as r:
            self.assertTrue(json.load(r)['ok'])
        self.title('got true')

    def test_open_is_quick_when_the_page_redirects(self):
        t = time.time()
        self.assertIn('Next', dia('open', URL + '/redirect'))
        self.assertLess(time.time() - t, 5)

    def test_late_dialog_is_accepted_or_reported(self):
        dia('open', URL + '/latedialog')
        self.assertIn('accepted', dia('click', ref('Ask'), '--accept-dialog'))
        self.title('got true')
        dia('click', ref('Ask'))
        time.sleep(1)
        self.assertIn('Late?', dia('click', ref('Ask')))

    @unittest.skipIf(os.name == 'nt', 'links need admin rights on Windows')
    def test_setup_refuses_a_foreign_link_and_restarts_the_relay(self):
        link = TMP / '.local/bin/diactl'
        link.unlink()
        link.symlink_to('/bin/true')
        try:
            self.assertEqual(dia('setup', ok=False).returncode, 1)
            self.assertEqual(os.readlink(link), '/bin/true')
        finally:
            link.unlink()
        dia('status')
        dia('setup')
        self.assertEqual(dia('stop'), 'not running')

    def test_layout_shift_between_check_and_press_never_hits_the_neighbour(self):
        for ms in [7, 8, 9, 10, 11, 12, 13, 14, 16, 18, 20, 24] * 3:
            dia('open', f'{URL}/user')
            dia('open', f'{URL}/race#{ms}')
            p = dia('click', ref('Keep'), ok=False)
            with self.subTest(ms):
                self.title('Race' if p.returncode or 'note:' in p.stdout else 'Keep')

    def test_click_refuses_when_only_a_nested_control_can_be_hit(self):
        dia('open', URL + '/nested')
        for name in ('Outer', 'Row'):
            self.assertIn('covered by', dia('click', ref(name), ok=False).stderr)
        self.title('Nested')
        self.assertIs(json.loads(dia('eval', 'cb.checked')), False)

    def test_use_a_popup_that_click_did_not_report(self):
        n = len(json.loads(dia('tabs', '--json')))
        dia('open', URL + '/latepopup')
        dia('click', ref('Later'))
        time.sleep(1)
        popup = next(t['id'] for t in json.loads(dia('tabs', '--json')) if t.get('openedBy'))
        dia('use', str(popup))
        self.title('Next')
        self.assertEqual(len(json.loads(dia('tabs', '--json'))), n + 2)
        dia('close')
        self.assertEqual(len(json.loads(dia('tabs', '--json'))), n)

    def test_close_keeps_tabs_the_owner_opened_from_a_borrowed_tab(self):
        owner = next(t['id'] for t in json.loads(dia('tabs', '--json')) if t['active'])
        dia('use', str(owner))
        dia('eval', "window.w = window.open('/form') && 1")
        time.sleep(.5)
        theirs = next(t['id'] for t in json.loads(dia('tabs', '--json')) if t.get('openedBy') == owner)
        dia('close')
        self.assertIn(theirs, [t['id'] for t in json.loads(dia('tabs', '--json'))])
        dia('use', str(theirs))
        dia('eval', 'window.close()', ok=False)

    @unittest.skipIf(os.name == 'nt', 'links need admin rights on Windows')
    def test_setup_survives_a_skill_folder_linked_to_the_project(self):
        d = TMP / '.agents/skills/diactl'
        shutil.rmtree(d)
        proj = TMP / 'proj'
        shutil.copytree(ROOT, proj, ignore=shutil.ignore_patterns('tests', '__pycache__'))
        d.symlink_to(proj)
        for l in ('.local/bin/diactl', '.claude/skills/diactl/SKILL.md'):
            (TMP / l).unlink()
        subprocess.run([sys.executable, str(proj / 'diactl'), 'setup'], env=ENV, capture_output=True, timeout=30)
        try:
            self.assertFalse((proj / 'SKILL.md').is_symlink())
        finally:
            d.unlink()
            for l in ('.local/bin/diactl', '.claude/skills/diactl/SKILL.md'):
                (TMP / l).unlink(missing_ok=True)
            dia('setup')



if __name__ == '__main__':
    unittest.main()
