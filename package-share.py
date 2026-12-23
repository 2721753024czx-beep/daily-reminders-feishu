"""从空白模板生成可公开分享的安装包，不读取个人配置或已有签名文件。"""

import os
import tempfile
from pathlib import Path
from zipfile import ZipFile

from configure import MAIN_NAME, ROOT, SYNC_NAME, sign_pair

if __name__ == "__main__":
    target = ROOT / "downloads"
    target.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target) as tmp:
        directory = Path(tmp)
        sign_pair(None, directory)
        package = directory / "daily-reminders.zip"
        with ZipFile(package, "w") as archive:
            for name in (MAIN_NAME, SYNC_NAME):
                archive.write(directory / "signed" / (name + ".shortcut"), name + ".shortcut")
            archive.writestr("安装说明.txt", """先安装「新增必做」，再安装「同步必做状态」。如有同名旧版，请先暂停自动化并把旧版改名。

只在「新增必做」中填写两项
1. 自己的任务收件箱网址，含 /base/ 和 table=tbl。知识库 /wiki/ 链接先按项目说明转换。
2. 同一份表格的多维表格授权码，不加 Bearer。不要分享填过授权码的指令。

若导入时未提问，在「新增必做」顶部的前两个文本动作中填写。保留两条指令原名。
先新增一条测试任务，核对苹果和自己的飞书副本各有一条。确认旧任务的「苹果导入」列后再同步，标记为「待导入」的行会进入手机。
详细步骤见 https://github.com/2721753024czx-beep/daily-reminders-feishu
""")
        os.replace(package, target / package.name)
        print(target / package.name)
