"""保留旧版知识库链接转换命令。"""

from configure import resolve

if __name__ == "__main__":
    try:
        print(resolve(input("粘贴知识库数据表网址（不要输入授权码），按回车：")))
    except ValueError as exc:
        raise SystemExit(str(exc))
