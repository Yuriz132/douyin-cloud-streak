"""验证 open_browser 任务级 Context/Page 关闭、异常路径与空闲池回收。

运行：python3 tests/test_browser_lifecycle.py
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import accounts, browser

PASS, FAIL = 0, 0


def check(name, cond):
    global PASS, FAIL
    print(("PASS" if cond else "FAIL"), name)
    PASS += cond
    FAIL += (not cond)


class FakePage:
    def __init__(self, context):
        self.context = context
        self.closed = False
        self.close_should_fail = False

    def is_closed(self):
        return self.closed

    def close(self):
        if self.close_should_fail:
            raise RuntimeError("page close failed")
        self.closed = True


class FakeContext:
    def __init__(self, browser):
        self.browser = browser
        self.closed = False
        self.close_should_fail = False
        self.pages = []
        self.cookies_added = None

    def add_cookies(self, cookies):
        self.cookies_added = cookies

    def new_page(self):
        if self.browser.fail_new_page:
            raise RuntimeError("new_page failed")
        page = FakePage(self)
        page.close_should_fail = self.browser.fail_page_close
        self.pages.append(page)
        return page

    def close(self):
        if self.close_should_fail:
            raise RuntimeError("context close failed")
        self.closed = True
        for page in self.pages:
            page.closed = True


class FakeBrowser:
    def __init__(self):
        self.closed = False
        self.contexts = []
        self.fail_new_context = False
        self.fail_new_page = False
        self.fail_context_close = False
        self.fail_page_close = False
        self.fail_browser_close = False

    def is_connected(self):
        return not self.closed

    def new_context(self, **kwargs):
        if self.fail_new_context:
            raise RuntimeError("new_context failed")
        ctx = FakeContext(self)
        ctx.close_should_fail = self.fail_context_close
        self.contexts.append(ctx)
        return ctx

    def close(self):
        if self.fail_browser_close:
            raise RuntimeError("browser close failed")
        self.closed = True
        for ctx in self.contexts:
            ctx.closed = True


class FakeChromium:
    def __init__(self):
        self.launched = []
        self.next_browser_factory = FakeBrowser

    def launch(self, headless=True, args=None):
        b = self.next_browser_factory()
        self.launched.append(b)
        return b


class FakePW:
    def __init__(self):
        self.chromium = FakeChromium()

    def stop(self):
        pass


def _reset_pool():
    browser._BROWSER_POOL.clear()
    browser._PW = FakePW()


def _slot_value():
    return accounts.browser_slots_available()


_reset_pool()
browser.get_valid_state_path = lambda account_id=None: None
browser._apply_stealth = lambda page: None

slots_before = _slot_value()

# ── 1. 正常退出：关闭 context/page，浏览器留池复用 ──
with browser.open_browser() as (_p, br, ctx, page):
    check("L1 正常进入拿到 page/context", page is not None and ctx is not None)
    check("L2 任务进行中 context 未关闭", ctx.closed is False)
    first_browser = br
check("L3 正常退出关闭 Page", page.closed is True)
check("L4 正常退出关闭 BrowserContext", ctx.closed is True)
check("L5 正常退出后浏览器仍留在池中", first_browser.closed is False)
check("L6 正常退出后并发名额归还", _slot_value() == slots_before)
entry = browser._BROWSER_POOL.get("__no_state__")
check("L7 正常退出后 refs 归零", entry is not None and entry.get("refs") == 0)

# ── 2. 池复用：第二次任务拿到同一浏览器，并新建 context ──
with browser.open_browser() as (_p, br2, ctx2, page2):
    check("L8 短任务复用同一 Chromium", br2 is first_browser)
    check("L9 复用时创建新的 Context", ctx2 is not ctx)
check("L10 第二次任务同样关闭 Context", ctx2.closed is True)
check("L11 第二次任务后浏览器仍复用存活", first_browser.closed is False)

# ── 3. 任务异常：仍关闭 context/page 并归还名额 ──
raised = False
try:
    with browser.open_browser() as (_p, br3, ctx3, page3):
        raise RuntimeError("task boom")
except RuntimeError as e:
    raised = str(e) == "task boom"
check("L12 任务异常向外抛出", raised)
check("L13 任务异常仍关闭 Page", page3.closed is True)
check("L14 任务异常仍关闭 Context", ctx3.closed is True)
check("L15 任务异常后名额归还", _slot_value() == slots_before)
check("L16 任务异常后 refs 归零", browser._BROWSER_POOL["__no_state__"]["refs"] == 0)

# ── 4. new_context 失败：不泄漏名额与 refs ──
browser._BROWSER_POOL["__no_state__"]["browser"].fail_new_context = True
ctx_failed = False
try:
    with browser.open_browser() as (_p, _br, _ctx, _page):
        pass
except RuntimeError as e:
    ctx_failed = "new_context failed" in str(e)
check("L17 new_context 失败向外抛出", ctx_failed)
check("L18 new_context 失败后名额归还", _slot_value() == slots_before)
check("L19 new_context 失败后 refs 归零", browser._BROWSER_POOL["__no_state__"]["refs"] == 0)
browser._BROWSER_POOL["__no_state__"]["browser"].fail_new_context = False

# ── 5. new_page 失败：已创建的 context 必须关闭 ──
browser._BROWSER_POOL["__no_state__"]["browser"].fail_new_page = True
page_failed = False
created_ctx = None
orig_new_context = browser._BROWSER_POOL["__no_state__"]["browser"].new_context


def _capture_context(**kwargs):
    global created_ctx
    created_ctx = orig_new_context(**kwargs)
    return created_ctx


browser._BROWSER_POOL["__no_state__"]["browser"].new_context = _capture_context
try:
    with browser.open_browser() as (_p, _br, _ctx, _page):
        pass
except RuntimeError as e:
    page_failed = "new_page failed" in str(e)
check("L20 new_page 失败向外抛出", page_failed)
check("L21 new_page 失败仍关闭已创建 Context", created_ctx is not None and created_ctx.closed is True)
check("L22 new_page 失败后名额归还", _slot_value() == slots_before)
browser._BROWSER_POOL["__no_state__"]["browser"].fail_new_page = False
browser._BROWSER_POOL["__no_state__"]["browser"].new_context = orig_new_context

# ── 6. context.close 失败：仍释放 refs 与名额，并丢弃该浏览器 ──
live = browser._BROWSER_POOL["__no_state__"]["browser"]
live.fail_context_close = True
with browser.open_browser() as (_p, br_fail, ctx_fail, page_fail):
    pass
check("L23 close 失败后名额仍归还", _slot_value() == slots_before)
check("L24 close 失败后池中不再保留该实例", "__no_state__" not in browser._BROWSER_POOL)
check("L25 close 失败后尝试关闭浏览器", br_fail.closed is True)

# ── 7. 空闲回收：无需再次 open_browser ──
_reset_pool()
with browser.open_browser() as (_p, idle_br, idle_ctx, idle_page):
    pass
check("L26 任务结束后页面已关闭", idle_page.closed is True and idle_ctx.closed is True)
entry = browser._BROWSER_POOL.get("__no_state__")
check("L27 空闲未超时前浏览器仍在池中", entry is not None and idle_br.closed is False)
entry["last_used"] = time.time() - (browser.POOL_IDLE_TIMEOUT + 1)
browser.reap_idle()
check("L28 空闲超时后无需新任务即可回收浏览器", idle_br.closed is True)
check("L29 空闲回收后池为空", "__no_state__" not in browser._BROWSER_POOL)

# ── 8. shutdown_pool 清理残留 ──
_reset_pool()
with browser.open_browser() as (_p, shut_br, shut_ctx, shut_page):
    pass
browser.shutdown_pool()
check("L30 shutdown 关闭池中浏览器", shut_br.closed is True)
check("L31 shutdown 后驱动释放", browser._PW is None)

print(f"\n结果: {PASS} 通过 / {FAIL} 失败")
sys.exit(1 if FAIL else 0)
