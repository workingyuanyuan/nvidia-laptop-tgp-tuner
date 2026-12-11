@echo off
rem Start the window without a console. Uses the Python launcher if present.
where pyw >nul 2>nul && (start "" pyw -3 -I "%~dp0tgp_tuner.pyw" & exit /b)
start "" pythonw -I "%~dp0tgp_tuner.pyw"
