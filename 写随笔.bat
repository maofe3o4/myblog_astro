@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 正在启动「雪上加霜 · 随笔发布台」...
python local-tools\essay_studio.py
pause
