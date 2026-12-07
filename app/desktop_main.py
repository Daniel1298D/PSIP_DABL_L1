"""Launch QGIS PRO as a standalone desktop application."""
# Biblioteki do opcji uruchamiania, odczytu plików i obsługi systemu.
import argparse
import json
import os
from pathlib import Path
import sys

# Wspólna nazwa aplikacji i ścieżka do ikony geoidy.
from desktop import APP_ICON, APP_NAME


# Uruchamianie całej aplikacji.
def main():
    # Odczyt opcji podanych przy starcie programu.
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--validate', action='store_true', help='Check live map data and theme palettes without opening a window')
    args = parser.parse_args()
    # Opcja --validate sprawdza dane i kolory bez otwierania okna.
    if args.validate:
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    # Wczytanie silnika GIS i kontrolek okien z instalacji QGIS.
    from qgis.core import QgsApplication
    from qgis.PyQt.QtCore import Qt
    from qgis.PyQt.QtGui import QFont, QIcon
    # Ustawienie ostrych ikon i poprawnego skalowania na ekranach o wysokiej rozdzielczości.
    QgsApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    # Ustawienie ostrych ikon i poprawnego skalowania na ekranach o wysokiej rozdzielczości.
    QgsApplication.setAttribute(Qt.AA_UseHighDpiPixmaps)
    # Tworzenie aplikacji, która będzie obsługiwać mapę i okna.
    app = QgsApplication([], True)
    # Nazwa organizacji służy do zapisywania ustawień programu.
    app.setOrganizationName('PSIP')
    # Dawna nazwa pozostaje kluczem ustawień, żeby zachować zapisany profil.
    app.setApplicationName('GeoAnaliza')
    # Nazwa QGIS PRO i ikona pokazywane użytkownikowi.
    app.setApplicationDisplayName(APP_NAME)
    app.setWindowIcon(QIcon(str(APP_ICON)))
    # Ustawienie wyglądu kontrolek i domyślnej czcionki.
    app.setStyle('Fusion')
    app.setFont(QFont('Segoe UI', 10))
    # Przygotowanie dostawców danych, rysowania map i pozostałych bibliotek QGIS.
    app.initQgis()
    # Opcja --validate sprawdza dane i kolory bez otwierania okna.
    if args.validate:
        from desktop.data import MapData
        from desktop.theme import THEMES, qt_palette
        # Pobranie prawdziwych warstw bezpośrednio z PostgreSQL do sprawdzenia.
        data = MapData()
        data.load()
        # Sprawdzenie kolorów krańcowych i koloru zera dla obu zakresów IOP.
        for mode in ('full', 'detail'):
            data.set_style(mode)
            for grid in data.grids.values():
                style = grid.layer.renderer()
                assert style.ranges()[0].symbol().color().name() == '#ff0000'
                assert style.sourceColorRamp().color(.5).name() == '#ffffff'
                assert style.ranges()[-1].symbol().color().name() == '#008000'
        # Sprawdzenie, czy oba motywy mają prawidłowy kolor tła.
        for colors in THEMES.values():
            assert qt_palette(colors).color(qt_palette(colors).Window).name() == colors['surface']
        # Wypisanie raportu z wynikiem kontroli.
        print(json.dumps(dict(data.report(), themes=list(THEMES), validation='passed'), indent=2))
        # Zwolnienie warstw przed zamknięciem bibliotek GIS.
        del data
        app.exitQgis()
        return 0
    # Odczyt klasy naszego głównego okna.
    from desktop.window import MainWindow
    window = MainWindow()
    # Otwarcie okna na cały ekran.
    window.showMaximized()
    # Obsługa kliknięć i innych zdarzeń aż do zamknięcia aplikacji.
    result = app.exec()
    # Zamknięcie okna i zwolnienie bibliotek GIS po zakończeniu pracy.
    window.close()
    del window
    app.exitQgis()
    return result


# Uruchomienie tego fragmentu tylko przy bezpośrednim starcie pliku.
if __name__ == '__main__':
    try:
        # Uruchomienie programu i przekazanie jego kodu zakończenia do systemu.
        raise SystemExit(main())
    # Zapisanie szczegółów błędu startu do pliku, żeby można je było sprawdzić.
    except Exception:
        # Wersja pythonw nie pokazuje konsoli, więc błąd startu zapisujemy do pliku.
        import logging
        folder = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'GeoAnaliza'
        folder.mkdir(parents=True, exist_ok=True)
        # Ustawienie miejsca i kodowania dziennika błędów.
        logging.basicConfig(filename=folder / 'startup.log', level=logging.ERROR, encoding='utf-8')
        logging.exception('%s startup failed', APP_NAME)
        # Ponowne zgłoszenie błędu po zapisaniu go w dzienniku.
        raise
