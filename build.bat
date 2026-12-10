@echo off
REM Bouwt "PVDB Print Helper.exe" in de map dist. Vereist Python 3 op deze pc.
python -m pip install --upgrade pywin32 pyinstaller
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
python -m PyInstaller --onefile --noconsole --name "PVDB Print Helper" pvdb_print_helper.py
echo.
echo Klaar: dist\PVDB Print Helper.exe
pause
