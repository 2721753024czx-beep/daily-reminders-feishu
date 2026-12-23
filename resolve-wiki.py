"""只读解析飞书知识库里的多维表格，输出通用快捷指令可用的配置链接。"""

import json
import re
import subprocess
from urllib.parse import parse_qs, urlsplit


def resolve(link):
    url = urlsplit(link.strip())
    if (url.scheme != "https" or not re.fullmatch(r"[A-Za-z0-9.-]+\.feishu\.cn", url.netloc)
            or not re.fullmatch(r"/wiki/[A-Za-z0-9_-]+/?", url.path)):
        raise SystemExit("请复制以 https:// 开头、含 /wiki/ 的飞书数据表网址。")
    tables = parse_qs(url.query, keep_blank_values=True).get("table", [])
    if len(tables) != 1 or not re.fullmatch(r"tbl[A-Za-z0-9]+", tables[0]):
        raise SystemExit("请点击「任务收件箱」，复制包含 table=tbl 的完整网址。")
    try:
        result = subprocess.run(
            ["lark-cli", "wiki", "+node-get", "--as", "user", "--format", "json",
             "--node-token", url.path.split("/")[2]],
            capture_output=True, text=True,
        )
    except FileNotFoundError:
        raise SystemExit("需要先安装飞书 CLI 并登录有权查看副本的账号。")
    if result.returncode:
        # CLI 原始诊断可能含用户信息，只展示错误分类。
        try:
            reason = json.loads(result.stderr).get("error", {}).get("type")
        except json.JSONDecodeError:
            reason = None
        if reason == "authentication":
            raise SystemExit("飞书 CLI 尚未登录或登录已过期，请重新登录。")
        raise SystemExit("无法读取知识库节点，请检查飞书 CLI 登录、知识库读取权限和副本访问权限。")
    node = json.loads(result.stdout)["data"]
    base = node.get("obj_token", "")
    if node.get("obj_type") != "bitable" or not re.fullmatch(r"[A-Za-z0-9_-]+", base):
        raise SystemExit("未取得多维表格标识，请确认打开的是知识库中的多维表格。")
    return f"https://{url.netloc}/base/{base}?table={tables[0]}"


if __name__ == "__main__":
    print(resolve(input("粘贴知识库数据表网址（不要输入授权码），按回车：")))
