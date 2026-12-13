@echo off
python -m pip install -r requirements.txt
python -m pip install pyinstaller
pyinstaller --noconfirm --onefile --windowed --name SmartAttendance main.py
echo.
echo EXE created in dist\SmartAttendance.exe
pause
