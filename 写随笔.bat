@echo off
chcp 65001 >nul
title 雪上加霜 · 随笔管理台
cd /d "%~dp0"
echo 正在启动「雪上加霜 · 随笔管理台（基于时间的增删改查）」...
python local-tools\essay_studio.py
pause
