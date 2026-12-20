@echo off
chcp 65001 >nul
cd /d "%~dp0"
for %%P in (8767 8768 8769) do (
    curl.exe --noproxy "*" --silent --fail --max-time 2 "http://127.0.0.1:%%P/api/tutor" | findstr.exe /L /C:"sql-tutor-v1" >nul
    if not errorlevel 1 (
        start "" "http://127.0.0.1:%%P/"
        exit /b 0
    )
)
curl.exe --noproxy "*" --silent --max-time 2 "http://127.0.0.1:8767/api/start" >nul
if errorlevel 1 (
    python -B "实验室\server.py" --open
) else (
    curl.exe --noproxy "*" --silent --max-time 2 "http://127.0.0.1:8768/api/start" >nul
    if errorlevel 1 (
        python -B "实验室\server.py" --alternate --open
    ) else (
        python -B "实验室\server.py" --tutor-port --open
    )
)
if errorlevel 1 pause
