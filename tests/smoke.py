"""網站冒煙測試：啟動本機伺服器，台股／美股 × 全部頁面 × 桌機 1366／手機 390，
檢查 JS 錯誤、HTTP 錯誤與橫向溢出。通過時結束碼 0，否則 1。
用法：python tests/smoke.py [--shots [頁面,頁面]]   （需要 pip install playwright && python -m playwright install chromium）"""
import asyncio, subprocess, sys, time, os, re
from playwright.async_api import async_playwright
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
V = ['flow', 'news', 'chips', 'cycle', 'macro', 'cb', 'inst', 'whale', 'retail', 'risk', 'trump', 'ind', 'picks', 'lab', 'bt', 'report', 'etf', 'fin']
PORT = 8799
# --shots：同時把台股各頁 1366／390 截圖存到 /tmp/smoke_shots/<頁面>_<寬>.png，給主控看圖驗收（不另開伺服器）
SHOTS = '--shots' in sys.argv
_i = sys.argv.index('--shots') + 1 if SHOTS else 0
SHOT_V = sys.argv[_i].split(',') if SHOTS and _i < len(sys.argv) and not sys.argv[_i].startswith('-') else None
SHOT_DIR = '/tmp/smoke_shots'


def js_syntax():
    s = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
    open('/tmp/_smoke.js', 'w').write('\n'.join(re.findall(r'<script>(.*?)</script>', s, re.S)))
    r = subprocess.run(['node', '--check', '/tmp/_smoke.js'], capture_output=True, text=True)
    return r.returncode == 0, r.stderr[:500]


async def run():
    fail = []
    async with async_playwright() as p:
        b = await p.chromium.launch()
        for W, H in ((1366, 900), (390, 844)):
            pg = await b.new_page(viewport={'width': W, 'height': H}, reduced_motion='reduce')
            errs, bad = [], []
            pg.on('pageerror', lambda e: errs.append(str(e)[:200]))
            pg.on('response', lambda r: bad.append(r.url) if r.status >= 400 and f'localhost:{PORT}' in r.url else None)
            await pg.goto(f'http://localhost:{PORT}/index.html', wait_until='domcontentloaded'); await pg.wait_for_timeout(5000)
            for mk in ('tw', 'us'):
                await pg.click(f'button[data-m="{mk}"]:visible', timeout=3000, no_wait_after=True); await pg.wait_for_timeout(700)
                for v in V:
                    await pg.evaluate(f"location.hash='{v}'"); await pg.wait_for_timeout(500)
                    if await pg.evaluate('document.documentElement.scrollWidth>window.innerWidth+1'): errs.append(f'overflow {mk} {v} @{W}')
                    if SHOTS and mk == 'tw' and (SHOT_V is None or v in SHOT_V):
                        await pg.wait_for_timeout(1500); os.makedirs(SHOT_DIR, exist_ok=True)
                        hh = await pg.evaluate('document.documentElement.scrollHeight')
                        await pg.screenshot(path=f'{SHOT_DIR}/{v}_{W}.png', full_page=True, clip={'x': 0, 'y': 0, 'width': W, 'height': min(hh, 6000)})
            print(W, 'errs', errs[:10], 'bad', bad[:5])
            fail += errs + [f'HTTP {u}' for u in bad]
        await b.close()
    return fail


def main():
    ok, err = js_syntax()
    if not ok: print('JS 語法錯誤', err); sys.exit(1)
    srv = subprocess.Popen([sys.executable, '-m', 'http.server', str(PORT)], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1.5)
    try: fail = asyncio.run(run())
    finally: srv.terminate()
    if SHOTS: print('截圖：', SHOT_DIR)
    print('PASS' if not fail else f'FAIL {len(fail)}'); sys.exit(0 if not fail else 1)


if __name__ == '__main__':
    main()
