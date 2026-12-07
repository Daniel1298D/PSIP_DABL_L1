"""Export a vector PDF from the current QGIS canvas without exporting source data."""

# Biblioteki do plików i folderu tymczasowego użytego przy eksporcie.
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QColor, QFont
from qgis.core import (
    Qgis, QgsLayout, QgsLayoutExporter, QgsLayoutItemLabel, QgsLayoutItemMap, QgsLayoutItemPage,
    QgsLayoutPoint, QgsLayoutSize, QgsProject,
)
from python.iop_style import DEFAULT_IOP_COLORS

from . import APP_NAME


# Przygotowanie pliku PDF z aktualnie widocznej mapy.
def export_map_pdf(canvas, destination, *, iop_limits=None, iop_colors=DEFAULT_IOP_COLORS):
    # Zamiana ścieżki docelowej na obiekt do obsługi plików.
    destination = Path(destination)
    # Pobranie widocznych warstw i bieżącego zasięgu mapy.
    layers = canvas.layers()
    extent = canvas.extent()
    # Pustej mapy nie eksportujemy.
    if not layers or extent.isEmpty():
        raise ValueError('Brak widocznej mapy do wyeksportowania.')

    # Utworzenie układu strony do druku.
    layout = QgsLayout(QgsProject.instance())
    layout.initializeDefaults()
    page = layout.pageCollection().pages()[0]
    # Pozioma kartka A4.
    page.setPageSize('A4', QgsLayoutItemPage.Landscape)
    ink = QColor('#17372a')

    # Wspólne dodawanie napisów oraz kolorowych pól legendy.
    def caption(text, x, y, width, height, *, size=9, bold=False, background=None, align=Qt.AlignLeft):
        item = QgsLayoutItemLabel(layout)
        item.setText(text)
        # Rozmiar i pogrubienie napisu na stronie.
        item.setFont(QFont('Segoe UI', size, QFont.Bold if bold else QFont.Normal))
        # Rozmiar i pogrubienie napisu na stronie.
        item.setFontColor(ink)
        item.setHAlign(align)
        item.setVAlign(Qt.AlignVCenter)
        # Próbki legendy dostają własne kolorowe tło i ramkę.
        if background is not None:
            # Zachowanie tła aktualnego motywu mapy.
            item.setBackgroundColor(QColor(background))
            item.setBackgroundEnabled(True)
            item.setFrameStrokeColor(QColor('#8b9e92'))
            item.setFrameEnabled(True)
        layout.addLayoutItem(item)
        # Ustawienie pozycji oraz wielkości elementu w milimetrach.
        item.attemptMove(QgsLayoutPoint(x, y))
        item.attemptResize(QgsLayoutSize(width, height))

    # Dodanie tytułu albo stopki z nazwą programu.
    caption(f'{APP_NAME} | Mapa przejezdności', 10, 6, 215, 11, size=16, bold=True)
    caption(f'{len(layers)} widoczne warstwy · {canvas.mapSettings().destinationCrs().authid()}',
            10, 17, 215, 7)
    # Wymiary obszaru strony przeznaczonego na mapę.
    map_top = 28
    map_height = 156
    available_width = 277
    # Zachowanie proporcji zasięgu, żeby mapa się nie rozciągała.
    ratio = extent.width() / extent.height()
    width = min(available_width, map_height * ratio)
    height = width / ratio

    # Wstawienie mapy na środek wolnego obszaru.
    item = QgsLayoutItemMap(layout)
    layout.addLayoutItem(item)
    # Ustawienie pozycji oraz wielkości elementu w milimetrach.
    item.attemptMove(QgsLayoutPoint((297 - width) / 2, map_top + (map_height - height) / 2))
    item.attemptResize(QgsLayoutSize(width, height))
    # Mapa w PDF ma ten sam układ i warstwy co widok aplikacji.
    item.setCrs(canvas.mapSettings().destinationCrs())
    item.setLayers(layers)
    item.setKeepLayerSet(True)
    # Zachowanie tła aktualnego motywu mapy.
    item.setBackgroundColor(canvas.mapSettings().backgroundColor())
    item.setBackgroundEnabled(True)
    item.setFrameEnabled(True)
    item.setFrameStrokeColor(QColor('#8b9e92'))
    # Ustawienie tego samego obszaru, który użytkownik oglądał.
    item.zoomToExtent(extent)

    # Legenda IOP jest dodawana, gdy na mapie widać siatkę.
    if iop_limits is not None:
        caption('Skala IOP', 10, 189, 28, 9, bold=True)
        low, high = iop_limits
        # Trzy próbki: kolor minimum, zera i maksimum z bieżącej palety.
        for index, (color, value) in enumerate(zip(iop_colors, (low, 0, high))):
            x = 40 + index * 42
            caption('', x, 191, 7, 5, background=color)
            caption(f'{value:g}'.replace('.', ','), x + 8, 189, 30, 9)
    # Odczyt rzeczywistej skali mapy na wydruku.
    scale = f'{round(item.scale()):,}'.replace(',', ' ')
    caption(f'Skala wydruku 1 : {scale}', 195, 189, 92, 9, align=Qt.AlignRight)
    # Dodanie tytułu albo stopki z nazwą programu.
    caption(f'{APP_NAME} · PSIP', 10, 199, 140, 6, size=8)

    # Ustawienia sposobu zapisu dokumentu.
    settings = QgsLayoutExporter.PdfExportSettings()
    # Zachowanie rysunku wektorowego, czytelnego po powiększeniu.
    settings.forceVectorOutput = True
    settings.exportMetadata = False
    # Tekst pozostaje tekstem, który można odczytać w PDF.
    settings.textRenderFormat = Qgis.TextRenderFormat.AlwaysText
    # Najpierw powstaje plik tymczasowy w folderze docelowym.
    with TemporaryDirectory(prefix='.geoanaliza-', dir=destination.parent) as folder:
        staged = Path(folder) / 'mapa.pdf'
        exporter = QgsLayoutExporter(layout)
        # Wygenerowanie dokumentu i sprawdzenie, czy się udało.
        result = exporter.exportToPdf(str(staged), settings)
        if result != QgsLayoutExporter.Success or not staged.is_file():
            raise OSError('Nie udało się wygenerować pliku PDF.')
        # Podmiana pliku docelowego dopiero po poprawnym eksporcie.
        os.replace(staged, destination)
