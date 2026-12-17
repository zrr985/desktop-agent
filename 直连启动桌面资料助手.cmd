@echo off
setlocal
pushd "%~dp0" || exit /b 1
set "agent_python=.venv\Scripts\pythonw.exe"
if not exist "%agent_python%" set "agent_python=..\.venv\Scripts\pythonw.exe"
if exist "%agent_python%" (
    start "" "%agent_python%" -m app.launcher --direct
) else (
    powershell -NoProfile -Command "Add-Type -AssemblyName PresentationFramework; [void][System.Windows.MessageBox]::Show('Python environment missing. Follow README.md to create .venv and install the dependencies.', 'Desktop Agent')"
)
popd
