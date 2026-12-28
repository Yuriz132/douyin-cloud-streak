"""验证 el9 部署脚本、Python 3.9 兼容声明与启动健康检查。

运行：python3 tests/test_deploy_el9.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

PASS, FAIL = 0, 0


def check(name, cond):
    global PASS, FAIL
    print(("PASS" if cond else "FAIL"), name)
    PASS += cond
    FAIL += (not cond)


deploy = (ROOT / "deploy" / "deploy.sh").read_text(encoding="utf-8")
reqs = (ROOT / "requirements.txt").read_text(encoding="utf-8")

needed = [
    "nss", "nspr", "atk", "at-spi2-atk", "cups-libs", "libdrm", "libxkbcommon",
    "libXcomposite", "libXdamage", "libXfixes", "libXrandr", "mesa-libgbm",
    "pango", "cairo", "alsa-lib",
]
dnf_block = deploy.split("elif command -v dnf")[1].split("elif command -v yum")[0]
yum_block = deploy.split("elif command -v yum")[1].split("echo \"==> 2.")[0]
check("D1 dnf 分支安装全部 Chromium 运行库", all(pkg in dnf_block for pkg in needed))
check("D2 yum 分支安装全部 Chromium 运行库", all(pkg in yum_block for pkg in needed))
check("D3 非 apt 环境不再调用 playwright --with-deps", "playwright\" install chromium" in deploy)
check("D4 启动后做健康检查而非只 sleep 2", "/api/health" in deploy and "sleep 2" not in deploy.split("systemctl restart douyin-cloud-streak")[1][:400])
check("D5 启动失败会退出并打印日志", "journalctl -u douyin-cloud-streak" in deploy and "exit 1" in deploy)
check("D6 requirements 声明 Python 3.9 eval_type_backport", 'eval_type_backport; python_version < "3.10"' in reqs)

# 现有代码使用 from __future__ import annotations，3.9 可解析函数注解；
# pydantic 模型仍需 backport。这里确认关键模型文件带 future annotations。
app_src = (ROOT / "app.py").read_text(encoding="utf-8")
check("D7 app.py 使用 postponed annotations", "from __future__ import annotations" in app_src)
check("D8 pydantic 模型仍使用 3.10 联合语法（需 backport）", "bool | None" in app_src)

print(f"\n结果: {PASS} 通过 / {FAIL} 失败")
sys.exit(1 if FAIL else 0)
