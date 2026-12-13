@echo off
cd /d "%~dp0"

start "Chatvocate backend - port 8000" cmd /k ""%~dp0start_backend.bat""
start "Chatvocate frontend - port 5173" cmd /k ""%~dp0start_frontend.bat""
