"""验证 AUTH_TOKEN 默认不注入网页，仅在显式开启时注入。

运行：python3 tests/test_auth_inject.py
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

os.environ["AUTH_TOKEN"] = 'tok"en<>&'
os.environ["INJECT_AUTH_TOKEN"] = "0"
os.environ.setdefault("AUTO_OPEN_BROWSER", "0")

import app as appmod

PASS, FAIL = 0, 0


def check(name, cond):
    global PASS, FAIL
    print(("PASS" if cond else "FAIL"), name)
    PASS += cond
    FAIL += (not cond)


INJECT_SNIPPET = "<script>window.__SERVER_AUTH_TOKEN__ ="

html_off = appmod.index().body.decode("utf-8")
check("A1 默认不注入 AUTH_TOKEN", INJECT_SNIPPET not in html_off)
check("A2 默认页面不含服务端令牌原文", 'tok"en<>&' not in html_off)

appmod.INJECT_AUTH_TOKEN = True
appmod.AUTH_TOKEN = 'tok"en<>&'
html_on = appmod.index().body.decode("utf-8")
check("A3 显式开启后注入令牌", INJECT_SNIPPET in html_on)
check("A4 注入值经 JSON 转义", 'window.__SERVER_AUTH_TOKEN__ = "tok\\"en<>&"' in html_on)

appmod.INJECT_AUTH_TOKEN = False
html_again = appmod.index().body.decode("utf-8")
check("A5 关闭注入后页面恢复不含令牌", INJECT_SNIPPET not in html_again)

index_html = (Path(__file__).resolve().parent.parent / "static" / "index.html").read_text(encoding="utf-8")
check("A6 前端不再静默回落到默认令牌", "spark_secret_token_change_me" not in index_html.split("const getToken")[1].split("const setToken")[0])
check("A7 未注入且本地无令牌时弹出输入框", "tokenDialogVisible.value = true" in index_html)

print(f"\n结果: {PASS} 通过 / {FAIL} 失败")
sys.exit(1 if FAIL else 0)
