"""前端瀏覽器自動化測試（Playwright + Chromium，組員 3）。

會自動啟動 tests/mock_api_server.py（本機，非正式 Backend），測試：
  A. Mock Mode（?mock=1）：棋盤操作、FEN、PGN、各種模擬情境
  B. 正式 API 模式：對本機 Mock HTTP API 發出真正的 fetch，檢查 request 內容、輪詢與錯誤處理
並把展示用截圖存到 demo/screenshots/。

用法：.venv/bin/python tests/test_frontend.py [--headed]
"""
import json
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
SHOTS = ROOT / "demo" / "screenshots"
DATA = ROOT / "experiments" / "test_data"
PORT = 8790
BASE = f"http://127.0.0.1:{PORT}"
START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
FAIL_FEN = "8/8/8/4k3/8/8/4P3/4K3 w - - 0 1"

results = []


def check(cond, name, detail=""):
    results.append((bool(cond), name, detail))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""), flush=True)


def fen(page):
    return page.input_value("#fenText")


def sq(page, name):
    return page.locator(f'#board .sq[data-square="{name}"]')


def wait_status(page, state, timeout=15000):
    page.wait_for_selector(f'#status[data-state="{state}"]', timeout=timeout)


def shot(page, name):
    SHOTS.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(SHOTS / name), full_page=True)


def set_scenario(page, value):
    page.select_option("#scenario", value)


def fen_submit(page, text):
    page.fill("#fenText", text)
    page.click("#loadFen")
    page.click("#analyze")


def test_mock_mode(page, console_errors):
    page.goto(f"{BASE}/?mock=1")
    page.wait_for_selector("#board .sq")
    check(page.locator("#board .sq").count() == 64, "board renders 64 squares")
    check(page.is_visible("#mockBar") and page.is_visible("#mockNotice"), "mock mode banner is visible")
    check(fen(page) == START_FEN, "initial FEN is the starting position", fen(page))

    # fen.js unit checks inside the browser
    unit = page.evaluate("""async () => {
      const f = await import('/fen.js');
      const out = {};
      out.roundtrip = f.toFen(f.parseFen('r3k2r/8/8/8/8/8/8/R3K2R b Kq e3 5 40'));
      for (const bad of ['', 'abc', '8/8/8/8/8/8/8/9 w - - 0 1', '8/8/8/8/8/8/8/8 x - - 0 1',
                         'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0']) {
        try { f.parseFen(bad); out['accepted:' + bad] = true; } catch (e) { }
      }
      out.prune = f.pruneCastling('KQkq', f.parseFen('4k3/8/8/8/8/8/8/R3K3 w - - 0 1').board);
      out.problems = f.basicProblems(f.parseFen('8/8/8/8/8/8/8/8 w - - 0 1')).length;
      return out;
    }""")
    check(unit.get("roundtrip") == "r3k2r/8/8/8/8/8/8/R3K2R b Kq e3 5 40", "FEN parse/generate round-trip", str(unit))
    check(not any(k.startswith("accepted:") for k in unit), "malformed FENs are rejected", str(unit))
    check(unit.get("prune") == "Q" and unit.get("problems") == 2, "castling pruning and king checks", str(unit))
    shot(page, "01_fen_board_start.png")

    # move e2 -> e4 by clicking
    sq(page, "e2").click()
    check("selected" in (sq(page, "e2").get_attribute("class") or ""), "clicking a piece selects it")
    sq(page, "e4").click()
    check(fen(page).startswith("rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR w"), "click-to-move updates FEN", fen(page))

    # drag and drop g1 -> f3
    sq(page, "g1").drag_to(sq(page, "f3"))
    check("5N2/PPPP1PPP/RNBQKB1R" in fen(page), "drag-and-drop moves a piece", fen(page))

    # right-click removes a1 rook -> castling Q dropped
    sq(page, "a1").click(button="right")
    check(fen(page).split()[0].endswith("1NBQKB1R") and fen(page).split()[2] == "Kkq",
          "right-click removes piece and prunes castling (KQkq -> Kkq)", fen(page))

    # palette: place a black queen on d4
    page.click('#palette .pal[data-piece="q"]')
    sq(page, "d4").click()
    page.click('#palette .pal[data-piece="q"]')  # deselect tool
    check(fen(page).split()[0].split("/")[4] == "3qP3", "palette places a piece (black queen d4)", fen(page))

    # eraser
    page.click("#eraser")
    sq(page, "d4").click()
    page.click("#eraser")
    check(fen(page).split()[0].split("/")[4] == "4P3", "eraser removes a piece", fen(page))

    # side to move
    page.click('#sideToMove button[data-side="b"]')
    check(fen(page).split()[1] == "b", "Black-to-move sets FEN field 2 = b", fen(page))
    page.click('#sideToMove button[data-side="w"]')
    check(fen(page).split()[1] == "w", "White-to-move sets FEN field 2 = w", fen(page))

    # castling checkbox
    page.uncheck('#castling input[value="k"]')
    check(fen(page).split()[2] == "Kq", "castling checkbox updates FEN field 3", fen(page))

    # load FEN keeps all fields
    sample = "r1bqkbnr/pppp1ppp/2n5/1B2p3/4P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 3 3"
    page.fill("#fenText", sample)
    page.click("#loadFen")
    check(fen(page) == sample and "n" in (sq(page, "c6").get_attribute("aria-label") or ""),
          "load FEN onto board (Ruy Lopez, black to move)", fen(page))
    check(page.locator('#sideToMove button[data-side="b"]').get_attribute("class") == "active",
          "side selector follows loaded FEN")

    # invalid FEN
    page.fill("#fenText", "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBN w KQkq - 0 1")
    page.click("#loadFen")
    check("非法 FEN" in page.inner_text("#inputError"), "invalid FEN shows error", page.inner_text("#inputError"))
    check("n" in (sq(page, "c6").get_attribute("aria-label") or "")
          and "B" in (sq(page, "b5").get_attribute("aria-label") or ""),
          "board unchanged after invalid FEN")

    # flip
    page.click("#flipBoard")
    first = page.locator("#board .sq").first.get_attribute("data-square")
    page.click("#flipBoard")
    check(first == "h1", "flip board shows h1 at top-left", first)

    # clear / no kings -> blocked
    page.click("#clearBoard")
    check(fen(page).startswith("8/8/8/8/8/8/8/8 "), "clear board empties FEN", fen(page))
    page.click("#analyze")
    check("國王" in page.inner_text("#inputError") and page.get_attribute("#status", "data-state") == "IDLE",
          "empty board is not submitted (king check)", page.inner_text("#inputError"))
    page.click("#resetBoard")
    check(fen(page) == START_FEN, "reset board restores starting position", fen(page))

    # --- FEN normal job: PENDING -> RUNNING -> DONE
    set_scenario(page, "normal")
    page.fill("#fenText", sample)
    page.click("#loadFen")
    page.click("#analyze")
    check(page.is_disabled("#analyze"), "Analyze is disabled while submitting/tracking")
    wait_status(page, "PENDING")
    job_id = page.inner_text("#jobId")
    check(len(job_id) == 36, "Job ID is displayed", job_id)
    shot(page, "02_fen_job_pending.png")
    wait_status(page, "RUNNING")
    shot(page, "03_fen_job_running.png")
    wait_status(page, "DONE")
    rows = page.locator(".fen-table tbody tr:not(.pv-row)").count()
    text = page.inner_text("#result")
    check(rows == 3 and "e4" in text and "+0.32" in text and "e2e4 → e7e5" in text,
          "FEN result: 3 moves with SAN, eval, PV", text[:200])
    check(page.is_visible("#resultTag") and "模擬資料" in text, "mock result is labelled as mock data")
    check(not page.is_disabled("#analyze"), "Analyze re-enabled after DONE")
    shot(page, "04_fen_result_mock.png")

    # mate scenario
    set_scenario(page, "mate")
    page.click("#analyze")
    wait_status(page, "DONE")
    text = page.inner_text("#result")
    check("#1" in text and "#-3" in text and "+4.50" in text, "mate scores shown as #N / #-N", text[:200])
    shot(page, "05_fen_result_mate_mock.png")

    # FAILED
    set_scenario(page, "failed")
    page.click("#analyze")
    wait_status(page, "FAILED")
    check("Stockfish reported no legal moves" in page.inner_text("#jobError"), "FAILED shows backend error message")
    shot(page, "06_job_failed_mock.png")

    for scenario, needle, name in [("http400", "HTTP 400", "HTTP 400 on submit"),
                                   ("http500", "HTTP 500", "HTTP 500 on submit"),
                                   ("offline", "網路連線失敗", "network failure on submit")]:
        set_scenario(page, scenario)
        page.click("#analyze")
        page.wait_for_function("document.getElementById('inputError').textContent.length > 0")
        check(needle in page.inner_text("#inputError") and not page.is_disabled("#analyze"), name,
              page.inner_text("#inputError"))
        if scenario == "http400":
            shot(page, "07_http400_mock.png")
    set_scenario(page, "http404")
    page.click("#analyze")
    wait_status(page, "ERROR")
    check("HTTP 404" in page.inner_text("#jobError") and page.is_visible("#retryPolling"),
          "HTTP 404 while polling stops and offers retry")

    # --- PGN mode
    page.click("#tabPgn")
    check(page.is_visible("#pgnPanel") and not page.is_visible("#board"), "PGN tab switches panels")
    set_scenario(page, "normal")
    page.click("#analyze")
    check("請貼上 PGN" in page.inner_text("#inputError"), "empty PGN is rejected")
    page.set_input_files("#pgnFile", str(DATA / "pgn" / "long_game_01.pgn"))
    page.wait_for_function("document.getElementById('pgnText').value.length > 100")
    check("[Event" in page.input_value("#pgnText") and "KB" in page.inner_text("#pgnSize"),
          "PGN file upload fills the textarea", page.inner_text("#pgnSize"))
    page.click('#pgnSide button[data-side="black"]')
    shot(page, "08_pgn_input.png")
    page.click("#analyze")
    wait_status(page, "DONE")
    check("黑方" in page.inner_text("#jobMode"), "PGN job shows analysed side")
    text = page.inner_text("#result")
    check(page.locator(".pgn-table tbody tr").count() == 8 and "e7e5" in text and "−0.29" in text,
          "PGN result table (ply/played/best/eval)", text[:200])
    shot(page, "09_pgn_result_mock.png")
    set_scenario(page, "mate")
    page.click("#analyze")
    wait_status(page, "DONE")
    check("#4" in page.inner_text("#result") and "#3" in page.inner_text("#result"), "PGN mate scores shown")

    # PGN size limit (paste)
    big = "1. e4 e5 " * 11400  # ~102.6 KB
    page.fill("#pgnText", big)
    check("超過上限" in page.inner_text("#pgnSize"), "size indicator flags >100 KB", page.inner_text("#pgnSize"))
    page.click("#analyze")
    check("PGN 過大" in page.inner_text("#inputError"), "PGN over 100 KB is not submitted")
    ok_size = "1. e4 e5 " * 11300  # ~101.7 KB (< 102400 B)
    page.fill("#pgnText", ok_size)
    check("超過上限" not in page.inner_text("#pgnSize"), "PGN just under 100 KB is accepted by size check")

    # PGN size limit (file)
    big_file = ROOT / "demo" / "_tmp_big.pgn"
    big_file.write_text(big)
    try:
        page.set_input_files("#pgnFile", str(big_file))
        page.wait_for_function("document.getElementById('inputError').textContent.includes('檔案過大')")
        check(True, "PGN file over 100 KB is rejected")
    finally:
        big_file.unlink()
    check(not console_errors, "no JavaScript errors in mock mode", "; ".join(console_errors))


def test_real_mode(page, console_errors):
    requests = []
    page.on("request", lambda r: requests.append((r.method, r.url, r.post_data)) if "/jobs" in r.url else None)
    page.goto(f"{BASE}/")
    page.wait_for_selector("#board .sq")
    check(not page.is_visible("#mockBar") and not page.is_visible("#mockNotice"),
          "real mode: no mock banner (config MOCK=false)")

    # FEN job through the HTTP API
    fen_text = "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1"
    page.fill("#fenText", fen_text)
    page.click("#loadFen")
    page.dblclick("#analyze")
    page.click("#analyze", force=True, no_wait_after=True)
    wait_status(page, "DONE")
    posts = [r for r in requests if r[0] == "POST"]
    check(len(posts) == 1, "rapid double/triple click creates only one job", f"{len(posts)} POSTs")
    body = json.loads(posts[0][2])
    check(body == {"mode": "FEN", "input": fen_text}, "FEN request body matches spec (no side)", str(body))
    text = page.inner_text("#result")
    check("Rd8#" in text and "#1" in text and not page.is_visible("#resultTag"),
          "real mode parses JSON-string result and shows mate", text[:200])
    gets = len([r for r in requests if r[0] == "GET"])
    time.sleep(4.5)
    check(len([r for r in requests if r[0] == "GET"]) == gets, "polling stops after DONE")
    check(gets >= 3, "status was polled repeatedly (~2 s interval)", str(gets))
    shot(page, "10_real_api_mode_local_mock_server.png")

    # backend 400 for a FEN that passes basic client checks (side not to move is in check)
    fen_submit(page, "4k3/4R3/8/8/8/8/8/4K3 w - - 0 1")
    page.wait_for_function("document.getElementById('inputError').textContent.includes('HTTP 400')")
    check(True, "backend HTTP 400 (illegal position) is displayed")

    # FAILED from backend
    fen_submit(page, FAIL_FEN)
    wait_status(page, "FAILED")
    check("no legal moves" in page.inner_text("#jobError"), "backend FAILED error is displayed")

    # PGN
    requests.clear()
    page.click("#tabPgn")
    page.set_input_files("#pgnFile", str(DATA / "pgn" / "long_game_02.pgn"))
    page.wait_for_function("document.getElementById('pgnText').value.length > 100")
    page.click('#pgnSide button[data-side="white"]')
    page.click("#analyze")
    wait_status(page, "DONE")
    body = json.loads([r for r in requests if r[0] == "POST"][0][2])
    check(body["mode"] == "PGN" and body["side"] == "white" and body["input"].startswith("[Event"),
          "PGN request body has mode/input/side")
    check(page.locator(".pgn-table tbody tr").count() == 40, "PGN result shows 40 analysed moves")

    page.set_input_files("#pgnFile", str(DATA / "invalid" / "invalid_game.pgn"))
    page.wait_for_function("document.getElementById('pgnText').value.includes('Invalid PGN test')")
    page.click("#analyze")
    page.wait_for_function("document.getElementById('inputError').textContent.includes('HTTP 400')")
    check("Invalid PGN" in page.inner_text("#inputError"), "invalid PGN -> backend 400 displayed")

    # HTTP 500 while polling -> auto retry then stop after 5 failures
    page.click("#tabFen")
    page.route("**/jobs/*", lambda route: route.fulfill(status=500, body='{"error":"boom"}',
                                                        content_type="application/json"))
    page.click("#resetBoard")
    page.click("#analyze")
    page.wait_for_function("document.getElementById('jobError').textContent.includes('HTTP 500')")
    check("將自動重試" in page.inner_text("#jobError"), "HTTP 500 while polling is retried")
    wait_status(page, "ERROR", timeout=20000)
    check("停止自動查詢" in page.inner_text("#jobError") and page.is_visible("#retryPolling"),
          "polling stops after 5 consecutive failures", page.inner_text("#jobError"))
    page.unroute("**/jobs/*")
    page.click("#retryPolling")
    wait_status(page, "DONE")
    check(True, "retry button resumes polling to DONE")

    # 404 for unknown job id while polling
    page.route("**/jobs/*", lambda route: route.fulfill(status=404, body='{"error":"job not found"}',
                                                        content_type="application/json"))
    page.click("#analyze")
    wait_status(page, "ERROR")
    check("HTTP 404" in page.inner_text("#jobError"), "real-mode HTTP 404 handled")
    page.unroute("**/jobs/*")

    # network failure on submit
    page.route("**/jobs", lambda route: route.abort())
    page.click("#analyze")
    page.wait_for_function("document.getElementById('inputError').textContent.includes('網路連線失敗')")
    check(True, "real-mode network failure on submit handled")
    page.unroute("**/jobs")

    # stop tracking button
    page.click("#analyze")
    wait_status(page, "PENDING")
    page.click("#stopPolling")
    n = len(requests)
    time.sleep(3)
    check(len(requests) == n and not page.is_disabled("#analyze"), "stop tracking halts polling")
    check(not console_errors, "no JavaScript errors in real mode", "; ".join(console_errors))


def main():
    server = subprocess.Popen([sys.executable, str(ROOT / "tests" / "mock_api_server.py"), "--port", str(PORT),
                               "--quiet", "--fail-fen", FAIL_FEN])
    try:
        for _ in range(50):
            try:
                urlopen(f"{BASE}/health", timeout=1)
                break
            except OSError:
                time.sleep(0.2)
        with sync_playwright() as p:
            browser = p.chromium.launch(headless="--headed" not in sys.argv)
            for test in (test_mock_mode, test_real_mode):
                print(f"\n== {test.__name__}")
                page = browser.new_page(viewport={"width": 1440, "height": 960}, device_scale_factor=2)
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.on("console", lambda m: errors.append(m.text) if m.type == "error"
                        and "Failed to load resource" not in m.text else None)
                try:
                    test(page, errors)
                except Exception as exc:  # report instead of aborting the whole run
                    check(False, f"{test.__name__} crashed", repr(exc)[:300])
                    shot(page, f"_crash_{test.__name__}.png")
                page.close()
            browser.close()
    finally:
        server.terminate()
    failed = [r for r in results if not r[0]]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    for _, name, detail in failed:
        print(f"  FAILED: {name} {detail}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
