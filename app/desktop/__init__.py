"""Desktop interface for the PSIP laboratory."""

# Path pozwala budować ścieżki do plików.
from pathlib import Path

# Nazwa pokazywana w oknie, nagłówku i eksporcie PDF.
APP_NAME = 'QGIS PRO WYDRUK'
# Ikona geoidy znajduje się w folderze assets obok kodu interfejsu.
APP_ICON = Path(__file__).with_name('assets') / 'geoid.ico'
