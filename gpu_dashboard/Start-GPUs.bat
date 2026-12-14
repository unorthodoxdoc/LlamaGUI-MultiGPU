@echo off
setlocal
cd /d "%~dp0"
if not defined LLAMA_GUI_ROOT set "LLAMA_GUI_ROOT=%USERPROFILE%\LLama-GUI"
rem Optional exact preset names without .json, Arc follows NVIDIA
rem set "GPU0_PRESET=Qwen"
rem set "GPU1_PRESET=Nemotron"
if not exist "%LLAMA_GUI_ROOT%\.venv\Scripts\python.exe" (
 echo Set LLAMA_GUI_ROOT to your installed Llama GUI folder.
 pause
 exit /b 1
)
"%LLAMA_GUI_ROOT%\.venv\Scripts\python.exe" multi_gpu.py %*
if errorlevel 1 pause
