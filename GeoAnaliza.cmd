@echo off
REM Ukrycie wypisywania poleceń przy uruchamianiu aplikacji.
REM Zmienne ustawiane w tym pliku dotyczą tylko uruchamianego procesu.
setlocal
REM Domyślna ścieżka instalacji QGIS, którą można zastąpić zmienną PSIP_QGIS_ROOT.
if not defined PSIP_QGIS_ROOT set "PSIP_QGIS_ROOT=C:\Program Files\QGIS 3.44.1"
REM Sprawdzenie, czy w instalacji istnieje Python potrzebny do aplikacji.
if not exist "%PSIP_QGIS_ROOT%\bin\pythonw.exe" (
  echo Nie znaleziono bibliotek GIS. Ustaw PSIP_QGIS_ROOT na katalog instalacji QGIS.
  pause
  exit /b 1
)
REM Przygotowanie środowiska bibliotek QGIS.
call "%PSIP_QGIS_ROOT%\bin\o4w_env.bat"
REM Dopisanie katalogu z bibliotekami GIS do ścieżki tego procesu.
set "PATH=%OSGEO4W_ROOT%\apps\qgis\bin;%PATH%"
REM Wskazanie głównego katalogu QGIS, ze slashem wymaganym w tej ścieżce.
set "QGIS_PREFIX_PATH=%OSGEO4W_ROOT:\=/%/apps/qgis"
REM Wskazanie dodatków Qt potrzebnych do wyświetlania okien.
set "QT_PLUGIN_PATH=%OSGEO4W_ROOT%\apps\qgis\qtplugins;%OSGEO4W_ROOT%\apps\qt5\plugins"
REM Wskazanie modułów Pythona dostarczonych przez QGIS.
set "PYTHONPATH=%OSGEO4W_ROOT%\apps\qgis\python;%PYTHONPATH%"
REM Obsługa nazw plików w kodowaniu UTF-8.
set "GDAL_FILENAME_IS_UTF8=YES"
REM Przełączenie na kontrolę danych po podaniu opcji --validate.
if /I "%~1"=="--validate" goto validate
REM Otwieranie aplikacji bez konsoli, w powiększonym oknie.
start "QGIS PRO" /MAX "%OSGEO4W_ROOT%\bin\pythonw.exe" "%~dp0app\desktop_main.py"
REM Zakończenie lokalnego zestawu zmiennych.
endlocal
exit /b 0

REM Osobna ścieżka uruchomienia sprawdza dane i wypisuje raport.
:validate
REM Do kontroli używamy Pythona z konsolą, żeby zobaczyć wynik.
"%OSGEO4W_ROOT%\bin\python.exe" "%~dp0app\desktop_main.py" --validate
REM Przekazanie kodu powodzenia albo błędu do procesu uruchamiającego.
exit /b %ERRORLEVEL%
