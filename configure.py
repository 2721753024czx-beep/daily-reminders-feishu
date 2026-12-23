"""从飞书数据表网址准备安装资料。无需也不接受个人授权码。"""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from zipfile import ZipFile

from shortcut.build import LINK_PATTERN, MAIN_NAME, SYNC_NAME

ROOT = Path(__file__).resolve().parent
REQUIRED = {"任务标题": "text", "截止时间": "datetime", "已完成": "checkbox", "苹果导入": "text"}


def read_lark(*args):
    try:
        result = subprocess.run(["lark-cli", *args, "--as", "user", "--format", "json"],
                                capture_output=True, text=True, timeout=45)
    except FileNotFoundError:
        raise ValueError("请先安装飞书 CLI 并登录，或用独立表 /base/ 链接离线配置。") from None
    except subprocess.TimeoutExpired:
        raise ValueError("飞书请求超时，请检查网络后重试。") from None
    if result.returncode:
        # 原始错误可能带账号和私有链接，只返回可操作的诊断。
        if 'authentication' in result.stderr or 'keychain' in result.stderr:
            raise ValueError("请在可访问系统钥匙串的终端检查 lark-cli 登录状态，登录有权查看该表的账号。")
        raise ValueError("飞书读取失败，请确认账号可打开副本，且具备知识库节点或表格字段读取权限。")
    return json.loads(result.stdout)["data"]


def resolve(link):
    url = urlsplit(link.strip())
    if url.scheme != "https" or not re.fullmatch(r"[A-Za-z0-9.-]+\.feishu\.cn", url.netloc):
        raise ValueError("请从浏览器复制飞书数据表的完整 https 网址。")
    path = re.fullmatch(r"/(wiki|base)/(?!pt-)([A-Za-z0-9_-]+)/?", url.path)
    if not path:
        raise ValueError("请打开实际数据表，复制含 /base/ 或 /wiki/ 的地址。")
    tables = parse_qs(url.query, keep_blank_values=True).get("table", [])
    if len(tables) != 1 or not re.fullmatch(r"tbl[A-Za-z0-9]+", tables[0]):
        raise ValueError("请点击左侧「任务收件箱」，复制含唯一 table=tbl 的网址，勿选工作流或仪表盘。")
    kind, base = path.groups()
    if kind == "wiki":
        node = read_lark("wiki", "+node-get", "--node-token", base)
        if node.get("obj_type") != "bitable":
            raise ValueError("知识库节点不是多维表格，请打开表格本身。")
        base = node["obj_token"]
    normalized = f"https://{url.netloc}/base/{base}?table={tables[0]}"
    if not re.fullmatch(LINK_PATTERN, normalized):
        raise ValueError("无法生成有效的配置链接。")
    return normalized


def check_fields(link):
    url = urlsplit(link)
    found = {}
    offset = 0
    while True:
        data = read_lark("base", "+field-list", "--base-token", url.path.split("/")[-1],
                         "--table-id", parse_qs(url.query)["table"][0],
                         "--limit", "200", "--offset", str(offset))
        fields = data["fields"]
        found.update((f["name"], f["type"]) for f in fields)
        offset += len(fields)
        if not fields or offset >= data["total"] or REQUIRED.keys() <= found.keys():
            break
    errors = [f"{name} 应为 {kind}，当前{found.get(name, '缺失')}"
              for name, kind in REQUIRED.items() if found.get(name) != kind]
    if errors:
        raise ValueError("请核对目标表字段：" + "、".join(errors))


def sign_pair(link, directory):
    if not Path("/usr/bin/shortcuts").exists():
        raise ValueError("预填版需在 Mac 上签名。去掉 --preset 可单独生成链接供通用版使用。")
    options = ["--preset", "--url", link] if link else []
    for variant, name in (("create", MAIN_NAME), ("sync", SYNC_NAME)):
        unsigned = directory / (name + ".shortcut")
        signed = directory / "signed" / unsigned.name
        signed.parent.mkdir(exist_ok=True)
        subprocess.run([sys.executable, str(ROOT / "shortcut/build.py"), str(unsigned),
                        "--variant", variant, *options], check=True)
        subprocess.run(["/usr/bin/shortcuts", "sign", "--mode", "anyone", "--input", str(unsigned),
                        "--output", str(signed)], check=True, stdout=sys.stderr)
        if not signed.read_bytes().startswith(b"AEA1"):
            raise ValueError("签名输出格式异常，请检查 macOS 快捷指令。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", help="数据表网址，省略时从标准输入读取")
    parser.add_argument("--check-fields", action="store_true", help="用已登录的飞书 CLI 只读检查四列")
    parser.add_argument("--preset", action="store_true", help="在 Mac 上生成只需填授权码的专用安装包")
    parser.add_argument("--json", action="store_true", help="输出机器可读结果，不回显表格链接")
    args = parser.parse_args()
    try:
        link = resolve(args.url if args.url is not None else input("" if args.json else "粘贴数据表网址（不要输入授权码）："))
        if args.check_fields:
            check_fields(link)
        target = ROOT / "dist"
        target.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=target) as tmp:
            directory = Path(tmp)
            if args.preset:
                sign_pair(link, directory)
                artifact = directory / "每日必做-预填版.zip"
                with ZipFile(artifact, "w") as z:
                    for name in (MAIN_NAME, SYNC_NAME):
                        z.write(directory / "signed" / (name + ".shortcut"), name + ".shortcut")
                    z.writestr("安装说明.txt", "先安装「新增必做」，只填该表授权码。测试新增成功后再安装「同步必做状态」，保留原名。首次同步前检查待导入旧任务。此包绑定私人表格，请勿公开分享。")
            else:
                artifact = directory / "配置链接.txt"
                artifact.write_text(link, encoding="utf-8")
            out = Path(tempfile.mkdtemp(prefix="安装-", dir=target)) / artifact.name
            os.replace(artifact, out)
        status = "四列类型已核对" if args.check_fields else "未检查字段"
        print(json.dumps({"ok": True, "fields_checked": args.check_fields, "file": str(out)},
                         ensure_ascii=False) if args.json else f"{status}。已生成 {out}")
    except (EOFError, ValueError, KeyError, OSError, subprocess.CalledProcessError) as exc:
        msg = "生成或签名失败，请检查上方提示及 Mac 网络。" if isinstance(exc, subprocess.CalledProcessError) else str(exc)
        print(json.dumps({"ok": False, "error": msg}, ensure_ascii=False) if args.json else msg, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
