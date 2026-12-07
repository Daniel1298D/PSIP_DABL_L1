"""Map layer order, visibility and local vector sources."""

# Narzędzia do nazw plików oraz klasy listy warstw i symboli punktów.
from pathlib import Path

from qgis.PyQt.QtCore import QSignalBlocker, Qt, QVariant, pyqtSignal
from qgis.PyQt.QtWidgets import (
    QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMenu, QPushButton, QVBoxLayout, QWidget,
)
from qgis.core import QgsField, QgsMarkerSymbol, QgsVectorLayer

from .data import DataError


# Odczyt pliku SHP jako warstwy mapowej.
def load_shape(path):
    path = Path(path)
    # Dostawca OGR potrafi otwierać SHP razem z jego plikami towarzyszącymi.
    layer = QgsVectorLayer(str(path), path.stem, 'ogr')
    # Sprawdzenie, czy plik zawiera poprawną warstwę przestrzenną.
    if not layer.isValid() or not layer.isSpatial():
        raise DataError(f'{path.name} — nie można odczytać geometrii lub plików składowych SHP.')
    # Bez poprawnego układu współrzędnych nie da się właściwie umieścić warstwy.
    if not layer.crs().isValid():
        raise DataError(f'{path.name} — brak poprawnego układu współrzędnych. Sprawdź plik .prj.')
    return layer


# Tworzenie pustej warstwy punktowej w pamięci bieżącej sesji.
def make_point_layer(name):
    # Nowe punkty przechowujemy w globalnym układzie EPSG:4326.
    layer = QgsVectorLayer('Point?crs=EPSG:4326', name, 'memory')
    # Dodanie numeru i nazwy do każdego punktu.
    layer.dataProvider().addAttributes([QgsField('numer', QVariant.Int), QgsField('nazwa', QVariant.String)])
    # Odświeżenie listy pól po ich dodaniu.
    layer.updateFields()
    # Ustawienie niebieskiego punktu z białą obwódką.
    layer.renderer().setSymbol(QgsMarkerSymbol.createSimple({
        'name': 'circle', 'color': '#2259c6', 'outline_color': '#ffffff', 'outline_width': '0.5', 'size': '3.6',
    }))
    return layer


# Prawy panel kolejności i widoczności warstw.
class LayerPanel(QWidget):
    # Sygnały powiadamiają główne okno o działaniach wykonanych w panelu.
    changed = pyqtSignal()
    import_files = pyqtSignal()
    import_folder = pyqtSignal()
    create_points = pyqtSignal()
    digitize = pyqtSignal(bool)

    def __init__(self):
        super().__init__()
        # Słownik łączy klucz na liście z właściwą warstwą QGIS.
        self.layers = {}
        # Zbiór warstw, do których użytkownik może dodawać punkty.
        self.point_layers = set()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 16)
        layout.addWidget(QLabel('Kolejność warstw'))
        # Wyjaśnienie, że kolejność na liście odpowiada kolejności rysowania.
        hint = QLabel('Warstwy wyżej na liście są rysowane na wierzchu.')
        hint.setObjectName('Muted')
        hint.setWordWrap(True)
        layout.addWidget(hint)
        # Lista nazw warstw z polami widoczności.
        self.list = QListWidget()
        self.list.setAccessibleName('Kolejność i widoczność warstw mapy')
        # Zaznaczenie pola widoczności wymaga przerysowania mapy.
        self.list.itemChanged.connect(self.changed.emit)
        # Zmiana wybranej warstwy aktualizuje dostępność przycisków.
        self.list.currentRowChanged.connect(self.sync_buttons)
        layout.addWidget(self.list, 1)
        # Dwa przyciski przesuwające wybraną warstwę.
        order = QHBoxLayout()
        self.up = QPushButton('↑ Wyżej')
        self.down = QPushButton('↓ Niżej')
        # Kliknięcie przesuwa pozycję o jeden w górę.
        self.up.clicked.connect(lambda: self.move(-1))
        # Kliknięcie przesuwa pozycję o jeden w dół.
        self.down.clicked.connect(lambda: self.move(1))
        order.addWidget(self.up)
        order.addWidget(self.down)
        layout.addLayout(order)
        # Przycisk z menu wczytywania plików albo całego folderu SHP.
        self.import_button = QPushButton('Wczytaj SHP')
        # Dwie drogi importu uruchamiają odpowiednie funkcje głównego okna.
        menu = QMenu(self.import_button)
        menu.addAction('Wybierz pliki .shp…', self.import_files.emit)
        menu.addAction('Wczytaj pliki .shp z folderu…', self.import_folder.emit)
        self.import_button.setMenu(menu)
        layout.addWidget(self.import_button)
        # Przycisk tworzy nową warstwę punktową po podaniu nazwy.
        create = QPushButton('Nowa warstwa punktowa')
        create.clicked.connect(self.create_points.emit)
        layout.addWidget(create)
        # Przycisk włącza i wyłącza tryb dodawania punktów.
        self.digitize_button = QPushButton('Dodawaj punkty na mapie')
        self.digitize_button.setCheckable(True)
        # Stan przycisku trafia do obsługi narzędzi mapy.
        self.digitize_button.toggled.connect(self.digitize.emit)
        layout.addWidget(self.digitize_button)
        self.sync_buttons()

    # Dodanie warstwy albo aktualizacja istniejącej pozycji na liście.
    def upsert(self, key, layer, *, at_top=False, editable=False):
        self.layers[key] = layer
        # Zapamiętanie, że do tej warstwy można dopisywać punkty.
        if editable:
            self.point_layers.add(key)
        # Zmiana listy z kodu nie powinna wywoływać po drodze kolejnych odświeżeń.
        with QSignalBlocker(self.list):
            item = self.find(key)
            if item is None:
                item = QListWidgetItem()
                # Ukryty klucz pozwala odnaleźć warstwę niezależnie od jej nazwy.
                item.setData(Qt.UserRole, key)
                # Dodanie pola wyboru widoczności do pozycji listy.
                item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
                item.setCheckState(Qt.Checked)
                # Nowa warstwa trafia na górę albo na koniec zgodnie z argumentem at_top.
                self.list.insertItem(0 if at_top else self.list.count(), item)
            # Pokazanie aktualnej nazwy i podpowiedzi dla warstwy.
            item.setText(layer.name())
            item.setToolTip(layer.name())
        self.sync_buttons()

    # Odszukanie pozycji listy po kluczu warstwy.
    def find(self, key):
        for row in range(self.list.count()):
            item = self.list.item(row)
            if item.data(Qt.UserRole) == key:
                return item
        return None

    # Zaznaczenie albo odznaczenie pola widoczności.
    def set_visible(self, key, visible):
        item = self.find(key)
        if item is not None:
            item.setCheckState(Qt.Checked if visible else Qt.Unchecked)

    # Sprawdzenie, czy konkretna warstwa jest obecnie widoczna.
    def visible(self, key):
        item = self.find(key)
        return item is not None and item.checkState() == Qt.Checked

    # Odczyt klucza aktualnie wybranej warstwy.
    def selected_key(self):
        item = self.list.currentItem()
        return item.data(Qt.UserRole) if item is not None else None

    # Wybranie wskazanej warstwy na liście.
    def select(self, key):
        self.list.setCurrentItem(self.find(key))

    # Zwrócenie zaznaczonych warstw w kolejności od najwyższej.
    def visible_layers(self):
        return [self.layers[self.list.item(row).data(Qt.UserRole)] for row in range(self.list.count())
                if self.list.item(row).checkState() == Qt.Checked]

    # Zmiana kolejności wybranej warstwy.
    def move(self, delta):
        row = self.list.currentRow()
        # Nowy numer wiersza jest przesunięty o jedną pozycję.
        target = row + delta
        # Ochrona przed przesunięciem poza początek lub koniec listy.
        if row < 0 or not 0 <= target < self.list.count():
            return
        # Zmiana listy z kodu nie powinna wywoływać po drodze kolejnych odświeżeń.
        with QSignalBlocker(self.list):
            # Wyjęcie pozycji i wstawienie jej w nowe miejsce.
            item = self.list.takeItem(row)
            # Nowa warstwa trafia na górę albo na koniec zgodnie z argumentem at_top.
            self.list.insertItem(target, item)
            self.list.setCurrentRow(target)
        self.sync_buttons()
        # Powiadomienie mapy o nowej kolejności.
        self.changed.emit()

    # Włączanie przycisków tylko wtedy, gdy można wykonać ich działanie.
    def sync_buttons(self):
        row = self.list.currentRow()
        # Pierwszej pozycji nie da się przesunąć wyżej.
        self.up.setEnabled(row > 0)
        # Ostatniej pozycji nie da się przesunąć niżej.
        self.down.setEnabled(0 <= row < self.list.count() - 1)
        # Dodawanie punktów działa tylko dla warstwy punktowej utworzonej w aplikacji.
        self.digitize_button.setEnabled(self.selected_key() in self.point_layers)

    # Czyszczenie całej listy i jej powiązań po wylogowaniu.
    def clear(self):
        self.list.clear()
        self.layers.clear()
        self.point_layers.clear()
        self.sync_buttons()
