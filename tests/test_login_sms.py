"""验证扫码后短信二次验证的检测、指令队列与状态导出（不启动浏览器）。

运行：python3 tests/test_login_sms.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import login_session

PASS, FAIL = 0, 0


def check(name, cond):
    global PASS, FAIL
    print(("PASS" if cond else "FAIL"), name)
    PASS += cond
    FAIL += (not cond)


class FakeLocator:
    def __init__(self, visible=False, page=None, kind="text"):
        self._visible = visible
        self._page = page
        self._kind = kind
        self.filled = None

    def count(self):
        return 1 if self._visible else 0

    def nth(self, _i):
        return self

    @property
    def first(self):
        return self

    def is_visible(self):
        return self._visible

    def click(self, timeout=0):
        if self._page is not None:
            self._page.clicked.append(self._kind)

    def fill(self, value, timeout=0):
        self.filled = value
        if self._page is not None:
            self._page.filled_code = value


class FakePage:
    def __init__(self, texts, inputs=None):
        self.texts = list(texts)
        self.inputs = inputs or {}
        self.frames = [self]
        self.main_frame = self
        self.clicked = []
        self.filled_code = None
        self.keyboard = self

    def get_by_text(self, text, exact=False):
        visible = any(text in item for item in self.texts)
        return FakeLocator(visible=visible, page=self, kind=text)

    def locator(self, sel):
        visible = False
        if "验证码" in sel or "短信" in sel or 'maxlength="6"' in sel or 'type="tel"' in sel:
            visible = bool(self.inputs.get("code"))
        return FakeLocator(visible=visible, page=self, kind="input")

    def wait_for_timeout(self, _ms):
        return None

    def type(self, code, delay=0):
        self.filled_code = code


# ── 检测 ──
qr_page = FakePage(["扫码登录", "二维码已过期"])
check("S1 普通扫码页不判定为短信验证", login_session._sms_verification_present(qr_page) is False)

sms_page = FakePage(["身份认证", "接收短信验证码", "发送验证码"], inputs={"code": True})
check("S2 识别接收短信验证码页面", login_session._sms_verification_present(sms_page) is True)

face_page = FakePage(["身份验证", "手机刷脸验证"])
check("S3 刷脸验证页不误判为短信验证", login_session._sms_verification_present(face_page) is False)

send_page = FakePage(["身份验证", "发送验证码"], inputs={"code": True})
check("S4 身份验证+发送验证码判定为短信流程", login_session._sms_verification_present(send_page) is True)

# ── 点击发送 / 填码 ──
check("S5 能点击发送验证码", login_session._trigger_sms_send(sms_page) is True)
check("S6 发送动作点到了接收短信或发送按钮", any(x in sms_page.clicked for x in ("接收短信验证码", "发送验证码")))
check("S7 能填入并提交验证码", login_session._submit_sms_code_on_page(sms_page, "123456") is True)
check("S8 验证码写入输入框", sms_page.filled_code == "123456")

# ── 会话指令：无会话时拒绝 ──
login_session._sessions.clear()
login_session._clear_sms_commands("default")
check("S9 非短信阶段拒绝发送", login_session.request_sms_send("default")["ok"] is False)
check("S10 非法验证码被拒绝", login_session.submit_sms_code("default", "12")["ok"] is False)

login_session._sessions["default"] = login_session._new_state(
    "default", status="waiting_sms", message="等待短信验证", sms_sent=False
)
check("S11 短信阶段允许请求发送", login_session.request_sms_send("default")["ok"] is True)
check("S12 工作线程能取到发送指令", login_session._take_sms_send("default") is True)
check("S13 发送指令只消费一次", login_session._take_sms_send("default") is False)
check("S14 合法验证码可提交", login_session.submit_sms_code("default", "654321")["ok"] is True)
check("S15 工作线程能取到验证码", login_session._take_sms_code("default") == "654321")

pub = login_session._public(login_session._sessions["default"])
check("S16 状态导出标记需要短信验证", pub["sms_required"] is True)
check("S17 waiting_sms 属于进行中状态", "waiting_sms" in login_session._ACTIVE_STATUSES)

st = login_session.status("default")
check("S18 status 接口返回 waiting_sms", st["status"] == "waiting_sms" and st["sms_required"] is True)

login_session._sessions.clear()
login_session._clear_sms_commands("default")

index_html = (Path(__file__).resolve().parent.parent / "static" / "index.html").read_text(encoding="utf-8")
check("S19 前端提供发送验证码按钮", "sendLoginSms" in index_html and "发送验证码" in index_html)
check("S20 前端提供验证码提交", "submitLoginSms" in index_html)
check("S21 扫码须知提到短信二次验证", "短信二次验证" in index_html)

print(f"\n结果: {PASS} 通过 / {FAIL} 失败")
sys.exit(1 if FAIL else 0)
