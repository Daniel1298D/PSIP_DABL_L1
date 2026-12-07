"""Interactive map distance measured on the WGS84 ellipsoid."""

# Klasy do zdarzeń myszy, rysowania znaczników i pomiaru.
from qgis.PyQt.QtCore import QPoint, Qt, pyqtSignal
from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtWidgets import QApplication
from qgis.core import QgsDistanceArea, QgsGeometry, QgsPointXY, QgsProject, QgsWkbTypes
from qgis.gui import QgsMapTool, QgsMapToolEmitPoint, QgsMapToolPan, QgsRubberBand, QgsVertexMarker


# Przesuwanie mapy połączone z wybieraniem obiektu krótkim kliknięciem.
class InspectPanTool(QgsMapToolPan):
    # Sygnał przekazuje pozycję kliknięcia w pikselach okna mapy.
    clicked = pyqtSignal(int, int)

    def __init__(self, canvas):
        super().__init__(canvas)
        # Brak zapamiętanego początku kliknięcia lub przeciągania.
        self.start = None

    # Wyłączenie wbudowanego menu kopiowania współrzędnych pod prawym przyciskiem.
    def flags(self):
        return super().flags() & ~QgsMapTool.ShowContextMenu

    # Zapamiętanie miejsca naciśnięcia lewego przycisku myszy.
    def canvasPressEvent(self, event):
        if event.button() == Qt.LeftButton:
            # Kopia pozycji pozwala później sprawdzić, jak daleko przesunęła się mysz.
            self.start = QPoint(event.pos())
        # Przekazanie zdarzenia również do zwykłego narzędzia przesuwania QGIS.
        super().canvasPressEvent(event)

    # Rozróżnienie krótkiego kliknięcia od przeciągania mapy.
    def canvasReleaseEvent(self, event):
        position = QPoint(event.pos())
        # Obiekt wybieramy, jeśli nie rozpoczęło się przeciąganie i ruch był mały.
        inspect = (event.button() == Qt.LeftButton and self.start is not None
                   and not self.isDragging()
                   and (position - self.start).manhattanLength() < QApplication.startDragDistance())
        if event.button() == Qt.LeftButton:
            # Brak zapamiętanego początku kliknięcia lub przeciągania.
            self.start = None
        # Wysłanie współrzędnych do funkcji odczytującej obiekt.
        if inspect:
            self.clicked.emit(position.x(), position.y())
        else:
            # Obsługę przeciągania kończy standardowe narzędzie QGIS.
            super().canvasReleaseEvent(event)

    # Sprzątanie stanu narzędzia przy przejściu do innego trybu.
    def deactivate(self):
        # Brak zapamiętanego początku kliknięcia lub przeciągania.
        self.start = None
        super().deactivate()


# Pomiar odległości między dwoma klikniętymi punktami.
class DistanceTool(QgsMapToolEmitPoint):
    # Jeden sygnał niesie instrukcję tekstową, a drugi gotową odległość.
    message = pyqtSignal(str)
    measured = pyqtSignal(float)

    def __init__(self, canvas):
        super().__init__(canvas)
        # Lista punktów wybranych do bieżącego pomiaru.
        self.points = []
        # Wynik jest nieznany do czasu wskazania drugiego punktu.
        self.meters = None
        # Przygotowanie pomiaru geodezyjnego.
        self.measure = QgsDistanceArea()
        # Podanie układu współrzędnych punktów pochodzących z mapy.
        self.measure.setSourceCrs(canvas.mapSettings().destinationCrs(), QgsProject.instance().transformContext())
        # Pomiar po elipsoidzie WGS84 zamiast po rozciągniętej mapie 3857.
        self.measure.setEllipsoid('WGS84')
        # Linia pomocnicza pokazująca połączenie końców pomiaru.
        self.line = QgsRubberBand(canvas, QgsWkbTypes.LineGeometry)
        # Ustawienie niebieskiej linii z białym tłem.
        self.line.setColor(QColor('#2259c6'))
        self.line.setSecondaryStrokeColor(QColor('#ffffff'))
        self.line.setWidth(3)
        self.markers = []
        # Przygotowanie dwóch znaczników końców odcinka.
        for _ in range(2):
            marker = QgsVertexMarker(canvas)
            marker.setIconType(QgsVertexMarker.ICON_CIRCLE)
            # Rozmiar i grubość obrysu znaczników.
            marker.setIconSize(10)
            marker.setPenWidth(2)
            marker.setColor(QColor('#2259c6'))
            marker.setFillColor(QColor('#ffffff'))
            self.markers.append(marker)
        # Krzyżyk sygnalizuje tryb wskazywania punktów.
        self.setCursor(Qt.CrossCursor)
        # Kliknięcie mapy wywoła dodanie punktu do pomiaru.
        self.canvasClicked.connect(self.add_point)
        self.clear()

    # Rozpoczęcie świeżego pomiaru po włączeniu narzędzia.
    def activate(self):
        super().activate()
        self.restart()

    # Wyczyszczenie starego odcinka i prośba o punkt początkowy.
    def restart(self):
        self.clear()
        self.message.emit('Pomiar · kliknij punkt początkowy')

    # Sprzątanie stanu narzędzia przy przejściu do innego trybu.
    def deactivate(self):
        # Nieukończony pomiar usuwamy przy zmianie narzędzia.
        if self.meters is None:
            self.clear()
        super().deactivate()

    # Usunięcie zapamiętanych punktów i schowanie linii oraz znaczników.
    def clear(self):
        self.points.clear()
        # Wynik jest nieznany do czasu wskazania drugiego punktu.
        self.meters = None
        self.line.reset(QgsWkbTypes.LineGeometry)
        for marker in self.markers:
            marker.hide()

    # Przyjęcie początku albo końca mierzonego odcinka.
    def add_point(self, point, button):
        # Prawy przycisk myszy nie dodaje końca odcinka.
        if button != Qt.LeftButton:
            return
        # Następne kliknięcie po gotowym pomiarze rozpoczyna nowy pomiar.
        if len(self.points) == 2:
            self.clear()
        # Współrzędne ze zdarzenia Qt są dostępne tylko w czasie jego obsługi.
        # Własna kopia współrzędnych zapobiega utracie punktu po zakończeniu zdarzenia Qt.
        point = QgsPointXY(point)
        # Wybór znacznika początku albo końca odcinka.
        marker = self.markers[len(self.points)]
        marker.setCenter(point)
        marker.show()
        # Zapamiętanie wskazanego punktu.
        self.points.append(point)
        # Po pierwszym kliknięciu czekamy jeszcze na punkt końcowy.
        if len(self.points) == 1:
            self.message.emit('Pomiar · kliknij punkt końcowy')
            return
        # Narysowanie odcinka, gdy są już oba punkty.
        self.line.setToGeometry(QgsGeometry.fromPolylineXY(self.points), None)
        self.line.show()
        # Obliczenie odległości w metrach.
        self.meters = self.measure.measureLine(*self.points)
        # Przekazanie gotowej liczby do paska wyniku w głównym oknie.
        self.measured.emit(self.meters)
