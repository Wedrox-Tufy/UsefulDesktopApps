@echo off
REM Mouse Jiggler'i tek bir .exe dosyasina paketler. Cikti: dist\MouseJiggler.exe
python -m pip install --upgrade -r requirements.txt pyinstaller || goto :error
python -m PyInstaller --onefile --noconsole --name MouseJiggler --clean jiggler.py || goto :error
echo.
echo Tamam: dist\MouseJiggler.exe
goto :eof
:error
echo Derleme basarisiz oldu.
exit /b 1
