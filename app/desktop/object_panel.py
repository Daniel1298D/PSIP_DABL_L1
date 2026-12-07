"""Show the active map object's attributes and the contents of an H3 cell."""

# Kontrolki tabeli i sygnał obsługi przybliżenia.
from qgis.PyQt.QtCore import Qt, pyqtSignal
from qgis.PyQt.QtWidgets import QHeaderView, QLabel, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget
from qgis.core import QgsVariantUtils

from .data import SCENARIO_FIELD


# Czytelny zapis wartości atrybutu w panelu obiektu.
def value_text(value):
    # Brakująca wartość jest pokazana kreską.
    if QgsVariantUtils.isNull(value):
        return '—'
    # Liczby są formatowane inaczej niż zwykły tekst.
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        # Bardzo małe wartości pokazujemy zapisem naukowym, żeby nie wyglądały jak zero.
        if 0 < abs(value) < .0001:
            formatted = f'{value:.3g}'
        else:
            formatted = f'{value:,}' if isinstance(value, int) else f'{value:,.4f}'.rstrip('0').rstrip('.')
        # Oddzielenie tysięcy spacją i użycie polskiego przecinka.
        return formatted.replace(',', ' ').replace('.', ',')
    return str(value)


# Lewa zakładka z zawartością klikniętego obiektu.
class ObjectPanel(QWidget):
    # Powiadomienie głównego okna o naciśnięciu przybliżenia.
    zoom_requested = pyqtSignal()

    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 16)
        # Nazwa warstwy i identyfikator wybranego obiektu.
        self.title = QLabel()
        self.title.setObjectName('MapTitle')
        self.subtitle = QLabel()
        self.subtitle.setObjectName('Muted')
        # Użytkownik może zaznaczyć i skopiować identyfikator.
        self.subtitle.setTextInteractionFlags(Qt.TextSelectableByMouse)
        # Wyróżniony napis z aktualnym wynikiem IOP.
        self.iop = QLabel()
        self.iop.setObjectName('Value')
        self.note = QLabel()
        self.note.setObjectName('Muted')
        # Ustawienie zawijania zwykłego tekstu we wszystkich opisach.
        for item in (self.title, self.subtitle, self.iop, self.note):
            item.setWordWrap(True)
            item.setTextFormat(Qt.PlainText)
            layout.addWidget(item)
        # Tabela składa się z nazwy atrybutu i odpowiadającej wartości.
        self.table = QTableWidget(0, 2)
        self.table.setAccessibleName('Atrybuty wybranego obiektu')
        self.table.setHorizontalHeaderLabels(['Zawartość / atrybut', 'Wartość'])
        # Nazwa wypełnia dostępne miejsce, a wartość ma stałą szerokość.
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Fixed)
        self.table.setColumnWidth(1, 97)
        self.table.verticalHeader().hide()
        # W tym panelu dane są tylko do przeglądania.
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setAlternatingRowColors(True)
        layout.addWidget(self.table, 1)
        # Przycisk dopasowania mapy do wybranego obiektu.
        self.zoom = QPushButton('Przybliż do obiektu')
        # Kliknięcie wysyła sygnał obsługiwany przez główne okno.
        self.zoom.clicked.connect(self.zoom_requested.emit)
        layout.addWidget(self.zoom)
        self.clear()

    # Powrót do podpowiedzi i pustej tabeli bez zaznaczonego obiektu.
    def clear(self):
        self.title.setText('Zawartość obiektu')
        self.subtitle.setText('Kliknij heksagon lub inny obiekt na mapie.')
        self.iop.hide()
        self.note.clear()
        self.table.setRowCount(0)
        # Przybliżenie działa tylko przy istniejącej, niepustej geometrii.
        self.zoom.setEnabled(False)

    # Pokazanie danych wskazanego obiektu.
    def show_feature(self, layer, feature, criteria=None):
        self.title.setText(layer.name())
        self.table.setRowCount(0)
        entries = []
        # Siatka H3 otrzymuje dodatkowy opis IOP i zawartości kryteriów.
        if criteria is not None:
            self.subtitle.setText(f'H3: {feature["h3_index"]}')
            # Wynik uwzględnia zmiany wag wykonane w bieżącej sesji.
            self.iop.setText(f'IOP {float(feature[SCENARIO_FIELD]):+.5f}'.replace('.', ','))
            self.iop.show()
            # Przejście po kryteriach, żeby opisać zawartość heksagonu.
            for column, title in criteria.items():
                value = feature[column]
                # Brakująca wartość jest pokazana kreską.
                # W tej liście pomijamy brakujące i zerowe ilości obiektów.
                if QgsVariantUtils.isNull(value) or value == 0:
                    continue
                # Dobranie jednostki z końcówki nazwy: powierzchnia, długość albo liczba punktów.
                unit = {'a': 'm²', 'l': 'm', 'p': 'pkt'}.get(column[-1], '')
                entries.append((f'{title} · {column.upper()}', f'{value_text(value)} {unit}'.strip()))
            self.note.setText(f'Warstwy BDOT10k z wynikiem większym od zera: {len(entries)}')
        else:
            self.subtitle.setText(f'Identyfikator obiektu: {feature.id()}')
            self.iop.hide()
            self.note.clear()
            # Dla zwykłej warstwy pokazujemy wszystkie jej pola i wartości.
            entries = [(field.name(), value_text(feature[field.name()])) for field in feature.fields()]
        # Dopasowanie liczby wierszy do przygotowanej zawartości.
        self.table.setRowCount(len(entries))
        # Wpisanie nazw oraz wartości do kolejnych komórek.
        for index, (name, value) in enumerate(entries):
            name_item = QTableWidgetItem(name)
            # Podpowiedź pokazuje pełną nazwę, gdy nie mieści się w kolumnie.
            name_item.setToolTip(name)
            self.table.setItem(index, 0, name_item)
            value_item = QTableWidgetItem(value)
            value_item.setToolTip(value)
            self.table.setItem(index, 1, value_item)
        # Dopasowanie wysokości wierszy do zawartości.
        self.table.resizeRowsToContents()
        # Przybliżenie działa tylko przy istniejącej, niepustej geometrii.
        self.zoom.setEnabled(feature.hasGeometry() and not feature.geometry().isEmpty())
