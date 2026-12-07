"""Regression test for coordinates borrowed from the native map click signal."""

# Wykrywanie dostępności bibliotek QGIS w używanym interpreterze.
from importlib.util import find_spec
import os
import unittest


# Test jest pomijany, jeśli interpreter nie ma bibliotek QGIS.
@unittest.skipUnless(find_spec('qgis'), 'Requires the QGIS desktop Python runtime')
class DesktopMeasurementTests(unittest.TestCase):
    @classmethod
    # Jednorazowe przygotowanie silnika GIS dla całej klasy testów.
    def setUpClass(cls):
        # Test działa bez pokazywania okna na ekranie.
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from qgis.core import QgsApplication

        cls.app = QgsApplication.instance() or QgsApplication([], True)
        cls.app.initQgis()

    # Sprawdzenie dawnego błędu, w którym dwa różne kliknięcia dawały zero metrów.
    def test_distinct_canvas_clicks_produce_a_nonzero_distance(self):
        from qgis.PyQt.QtCore import QPoint, Qt
        from qgis.PyQt.QtTest import QTest
        from qgis.core import QgsCoordinateReferenceSystem, QgsPointXY, QgsRectangle
        from qgis.gui import QgsMapCanvas
        from desktop.map_tools import DistanceTool

        # Przygotowanie mapy testowej z ustalonym rozmiarem i zasięgiem.
        canvas = QgsMapCanvas()
        self.addCleanup(canvas.close)
        canvas.resize(900, 550)
        # Ten sam układ mapy co w aplikacji.
        canvas.setDestinationCrs(QgsCoordinateReferenceSystem('EPSG:3857'))
        canvas.setExtent(QgsRectangle(2310000, 6830000, 2350000, 6880000))
        canvas.show()
        # Podłączenie prawdziwego narzędzia pomiarowego.
        tool = DistanceTool(canvas)
        canvas.setMapTool(tool)
        # Krótki czas na ułożenie okna i przygotowanie zdarzeń.
        QTest.qWait(60)

        viewport = canvas.viewport()
        # Dwa różne miejsca kliknięcia podane w pikselach.
        start, end = QPoint(305, 183), QPoint(590, 332)
        # Zasymulowanie kliknięcia myszy tak jak w oknie aplikacji.
        QTest.mouseClick(viewport, Qt.LeftButton, pos=start)
        # Zapamiętanie współrzędnych pierwszego znacznika.
        first = QgsPointXY(tool.markers[0].center())
        # Zasymulowanie kliknięcia myszy tak jak w oknie aplikacji.
        QTest.mouseClick(viewport, Qt.LeftButton, pos=end)
        # Zapamiętanie współrzędnych drugiego znacznika.
        second = QgsPointXY(tool.markers[1].center())
        self.assertEqual(tool.points, [first, second])
        # Wynik dla tego zasięgu powinien być wyraźnie większy od zera.
        self.assertGreater(tool.meters, 1000)
        # Porównanie wyniku narzędzia z niezależnym wywołaniem pomiaru tych samych punktów.
        self.assertAlmostEqual(tool.meters, tool.measure.measureLine(first, second), places=6)
        # Narysowany odcinek ma kończyć się dokładnie w wybranych punktach.
        self.assertEqual(tool.line.asGeometry().asPolyline(), [first, second])
