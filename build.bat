@echo off
REM Bouwt "PVDB Print Helper.exe" in de map dist. Vereist Python 3 op deze pc.
python -m pip install --upgrade pywin32 pyinstaller pillow
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
python -m PyInstaller --onefile --noconsole --hidden-import win32ui --hidden-import win32con --hidden-import gdi_print_win --hidden-import bon_opmaak --hidden-import beeld --hidden-import autostart --hidden-import updater --hidden-import ophalen --hidden-import PIL.ImageWin --name "PVDB Print Helper" pvdb_print_helper.py
echo.
echo Klaar: dist\PVDB Print Helper.exe
pause
