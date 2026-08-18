@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion
cd /d "%~dp0backend"

echo ============================================
echo  蜀道安全助手 - 后端启动脚本
echo ============================================

REM 检查 8000 端口是否被占用（防止重复启动 uvicorn 导致 Milvus 锁冲突）
set FOUND_PID=
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8000" ^| findstr "LISTENING"') do (
    set FOUND_PID=%%a
)

if defined FOUND_PID (
    echo [提示] 检测到端口 8000 已被进程 PID=!FOUND_PID! 占用。
    echo        这通常是之前未关闭的 uvicorn 实例，会占用 Milvus 向量库锁，
    echo        导致新实例无法使用知识库检索。
    set /p CHOICE=是否终止该进程并重新启动？(Y/N):
    if /i "!CHOICE!"=="Y" (
        taskkill /F /PID !FOUND_PID! >nul 2>&1
        echo 已终止旧进程，等待 2 秒释放 Milvus 锁...
        timeout /t 2 >nul
    ) else (
        echo 已取消启动。
        pause
        exit /b
    )
)

echo 启动后端服务（http://localhost:8000）...
.\venv\Scripts\python -m uvicorn app.main:app --reload --port 8000
pause
