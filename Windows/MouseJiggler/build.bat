@echo off
REM Mouse Jiggler'i tek bir .exe dosyasina paketler.
REM Cikti: dist\MouseJiggler.exe ve yayin icin dist\MouseJiggler-<surum>-windows.exe
python -m pip install --upgrade -r requirements.txt pyinstaller || goto :error
python -m PyInstaller --onefile --noconsole --name MouseJiggler --clean jiggler.py || goto :error
for /f "delims=" %%v in ('python jiggler.py --version') do set APPVER=%%v
set APPVER=%APPVER:MouseJiggler =%
copy /y dist\MouseJiggler.exe dist\MouseJiggler-%APPVER%-windows.exe >nul || goto :error
echo.
echo Tamam: dist\MouseJiggler.exe ve dist\MouseJiggler-%APPVER%-windows.exe
goto :eof
:error
echo Derleme basarisiz oldu.
exit /b 1
