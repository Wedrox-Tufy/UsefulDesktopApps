@echo off
REM Mouse Jiggler'i tek, kendi basina calisan bir .exe olarak derler (.NET 10 SDK gerekir).
REM Cikti: dist\MouseJiggler.exe ve yayin icin dist\MouseJiggler-<surum>-windows.exe
setlocal
cd /d "%~dp0"
set PROJECT=src\MouseJiggler\MouseJiggler.csproj
if exist dist rmdir /s /q dist
dotnet publish %PROJECT% -c Release -o dist -nologo || goto :error
set APPVER=
for /f "delims=" %%v in ('dotnet msbuild %PROJECT% -nologo -getProperty:Version') do set APPVER=%%v
if "%APPVER%"=="" goto :error
copy /y dist\MouseJiggler.exe dist\MouseJiggler-%APPVER%-windows.exe >nul || goto :error
echo.
echo Tamam: dist\MouseJiggler.exe ve dist\MouseJiggler-%APPVER%-windows.exe
goto :eof
:error
echo Derleme basarisiz oldu.
exit /b 1
