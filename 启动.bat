@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ============================================
echo  StoryCanvas - AI 互动漫画工坊
echo ============================================
echo.

where python >nul 2>nul
if %errorlevel%==0 (
    python server.py
    goto end
)

where py >nul 2>nul
if %errorlevel%==0 (
    py server.py
    goto end
)

if exist "D:\python\python.exe" (
    "D:\python\python.exe" server.py
    goto end
)

echo [错误] 没有找到 Python。请先安装 Python 3.9+ 并勾选 Add to PATH。
pause

:end
