@echo off
where py >nul 2>&1
if errorlevel 1 goto fallback
py -3 "%~dp0zipit.py" %*
exit /b %errorlevel%
:fallback
python "%~dp0zipit.py" %*
exit /b %errorlevel%
