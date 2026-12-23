#!/bin/sh
set -eu

if ! python3 --version >/dev/null 2>&1; then
    echo '请先从 https://www.python.org/downloads/macos/ 安装 Python 3，再重新打开终端。' >&2
    exit 1
fi
if [ ! -x /usr/bin/shortcuts ]; then
    echo '请在带有「快捷指令」的 Mac 上运行。' >&2
    exit 1
fi

destination=dist
create_name='新增必做（可同步）.shortcut'
case "$#" in
    1)
        if [ "$1" != "--share" ]; then echo '通用版请使用 --share' >&2; exit 2; fi
        destination=dist/share
        create_name='新增必做.shortcut'
        set --
        ;;
    0)
        printf '请粘贴飞书「任务收件箱」数据表的完整网址（不要输入授权码），然后按回车：'
        IFS= read -r url
        set -- --url "$url"
        ;;
    2) set -- --base-token "$1" --table-id "$2" ;;
    *) echo '请直接运行 sh build-shortcuts.sh，再按提示粘贴数据表网址。' >&2; exit 2 ;;
esac

cd "$(dirname "$0")"
unsigned_dir="$(mktemp -d)"
trap 'rm -rf "$unsigned_dir"' EXIT
mkdir -p "$destination"

build_shortcut() {
    variant="$1"
    filename="$2"
    shift 2
    python3 shortcut/build.py --variant "$variant" "$@" \
        "$unsigned_dir/$filename"
    /usr/bin/shortcuts sign --mode anyone --input "$unsigned_dir/$filename" --output "$destination/$filename"
}

build_shortcut create "$create_name" "$@"
build_shortcut sync '同步必做状态.shortcut' "$@"
printf '两条快捷指令已生成，请打开这个文件夹并传到 iPhone：%s\n' "$PWD/$destination"
