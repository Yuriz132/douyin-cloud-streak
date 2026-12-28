"""验证执行器空闲回调会在工作线程触发，且不影响任务执行。

运行：python3 tests/test_executor_idle.py
"""
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.executor import executor

PASS, FAIL = 0, 0


def check(name, cond):
    global PASS, FAIL
    print(("PASS" if cond else "FAIL"), name)
    PASS += cond
    FAIL += (not cond)


hits = []
worker_idents = []


def hook():
    hits.append(time.time())
    worker_idents.append(threading.get_ident())


executor.add_idle_hook(hook)

ran = {"ok": False, "ident": None}


def job():
    ran["ok"] = True
    ran["ident"] = threading.get_ident()


executor.submit_and_wait(job, timeout=5)
check("E1 任务仍可正常执行", ran["ok"] is True)

deadline = time.time() + 8
while time.time() < deadline and not hits:
    time.sleep(0.2)
check("E2 队列空闲后触发 idle hook", len(hits) >= 1)
check("E3 idle hook 运行在 browser-worker 线程", worker_idents and worker_idents[0] == ran["ident"])

print(f"\n结果: {PASS} 通过 / {FAIL} 失败")
sys.exit(1 if FAIL else 0)
