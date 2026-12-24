#!/bin/bash
set -e
cd "$(dirname "$0")"

echo "正在准备本地浏览器抓取环境..."
if [ ! -d ".venv" ]; then
  python3 -m venv .venv
fi

.venv/bin/pip install --upgrade pip >/dev/null
.venv/bin/pip install playwright

echo ""
echo "安装完成。即将打开浏览器，请扫码登录小红书（登录成功后窗口会自动保存状态并关闭）。"
.venv/bin/python3 xhs_browser.py --login

echo ""
echo "小红书登录态已保存！现在双击 start.command 即可实时自动抓取。"
