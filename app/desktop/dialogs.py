"""Controls for signing in, changing the map style, and searching a grid."""

# Liczby dziesiętne, wiązanie funkcji z argumentami i pobieranie danych porcjami.
from decimal import Decimal
from functools import partial
from itertools import islice
import sqlite3

# Klasy do okien, sygnałów, tabel i obsługi zdarzeń.
from qgis.PyQt.QtCore import QAbstractTableModel, QModelIndex, QSignalBlocker, Qt, QTimer, pyqtSignal
from qgis.PyQt.QtGui import QColor, QIcon, QPixmap
from qgis.PyQt.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QFrame, QHBoxLayout, QHeaderView,
    QInputDialog, QLabel, QLineEdit, QMenu, QMessageBox, QPushButton, QSizePolicy, QSlider, QTableView,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)
from qgis.core import QgsFeatureRequest, QgsVariantUtils
from python.iop_style import DEFAULT_IOP_COLORS

from . import APP_NAME
from .data import SCENARIO_FIELD


# Tworzenie przycisku, podłączenie działania i dodanie go do układu.
def add_button(layout, text, on_click):
    button = QPushButton(text)
    # Kliknięcie uruchamia przekazaną funkcję.
    button.clicked.connect(on_click)
    layout.addWidget(button)
    return button


# Formularz logowania i tworzenia pierwszego konta.
class LoginPanel(QWidget):
    # Sygnał przekazuje nazwę użytkownika do głównego okna po udanym logowaniu.
    signed_in = pyqtSignal(str)

    def __init__(self, accounts):
        super().__init__()
        # Dostęp do klasy zapisującej i sprawdzającej lokalne konto.
        self.accounts = accounts
        layout = QVBoxLayout(self)
        # Ramka formularza pośrodku ekranu.
        card = QFrame()
        card.setObjectName('Summary')
        card.setFixedWidth(408)
        form = QVBoxLayout(card)
        # Marginesy i odstępy wewnątrz ramki.
        form.setContentsMargins(24, 24, 24, 24)
        form.setSpacing(12)
        # Tytuł oraz instrukcja zależą od tego, czy konto już istnieje.
        self.title = QLabel()
        self.title.setObjectName('Title')
        self.instructions = QLabel()
        self.instructions.setWordWrap(True)
        self.instructions.setObjectName('Muted')
        form.addWidget(self.title)
        form.addWidget(self.instructions)
        # Układ z podpisami po lewej i polami do wpisywania po prawej.
        fields = QFormLayout()
        # Pole nazwy użytkownika.
        self.username = QLineEdit()
        self.username.setMaxLength(64)
        # Pola hasła i jego powtórzenia.
        self.password = QLineEdit()
        self.confirmation = QLineEdit()
        # Wspólna konfiguracja obu pól hasła.
        for entry in (self.password, self.confirmation):
            entry.setMaxLength(256)
            # Maskowanie wpisywanego hasła kropkami.
            entry.setEchoMode(QLineEdit.Password)
            # Enter w polu hasła uruchamia logowanie.
            entry.returnPressed.connect(self.login)
        fields.addRow('Użytkownik', self.username)
        fields.addRow('Hasło', self.password)
        # Powtórzenie hasła jest potrzebne tylko przy zakładaniu konta.
        self.confirmation_label = QLabel('Powtórz hasło')
        fields.addRow(self.confirmation_label, self.confirmation)
        form.addLayout(fields)
        # Miejsce na opis błędu logowania lub zapisu konta.
        self.error = QLabel()
        self.error.setWordWrap(True)
        self.error.setObjectName('Error')
        form.addWidget(self.error)
        # Przycisk uruchamia sprawdzenie formularza.
        self.submit = add_button(form, '', self.login)
        layout.addStretch()
        # Wyśrodkowanie formularza logowania.
        layout.addWidget(card, 0, Qt.AlignCenter)
        layout.addStretch()

    # Przygotowanie formularza do nowej próby logowania.
    def reset(self):
        # Sprawdzenie, czy trzeba utworzyć pierwsze konto.
        self.creating = self.accounts.record() is None
        self.title.setText(f'Utwórz konto w {APP_NAME}' if self.creating else f'Zaloguj się do {APP_NAME}')
        self.instructions.setText('Pierwsze uruchomienie. Wybierz nazwę użytkownika i hasło (co najmniej 8 znaków).'
                                  if self.creating else 'Wpisz dane swojego lokalnego konta.')
        # Pole powtórzenia hasła jest widoczne przy zakładaniu konta.
        self.confirmation.setVisible(self.creating)
        self.confirmation_label.setVisible(self.creating)
        self.submit.setText('Utwórz konto i wejdź' if self.creating else 'Zaloguj się')
        # Usunięcie hasła z pola po zakończonej czynności lub powrocie do formularza.
        self.password.clear()
        self.confirmation.clear()
        self.error.clear()
        # Ustawienie kursora wpisywania w polu nazwy.
        self.username.setFocus()

    # Odczyt formularza oraz próba logowania albo utworzenia konta.
    def login(self):
        # Usunięcie przypadkowych spacji z początku i końca nazwy.
        username = self.username.text().strip()
        password = self.password.text()
        try:
            # Dla nowego konta najpierw sprawdzamy zgodność obu haseł.
            if self.creating:
                if password != self.confirmation.text():
                    raise ValueError('Hasła muszą być identyczne.')
                # Przekazanie nowego konta do bezpiecznego zapisu.
                self.accounts.create(username, password)
            # Dla istniejącego konta sprawdzamy nazwę i hasło.
            elif not self.accounts.verify(username, password):
                raise ValueError('Nieprawidłowy użytkownik lub hasło.')
        # Błąd formularza jest pokazywany w oknie zamiast zamykać program.
        except ValueError as exc:
            self.error.setText(str(exc))
            return
        # Oddzielny komunikat o problemie z lokalnym plikiem konta.
        except sqlite3.Error:
            self.error.setText('Nie udało się odczytać lub zapisać lokalnego konta.')
            return
        # Usunięcie hasła z pola po zakończonej czynności lub powrocie do formularza.
        self.password.clear()
        self.confirmation.clear()
        # Powiadomienie głównego okna, że użytkownik się zalogował.
        self.signed_in.emit(username)


# Okno listy kryteriów, suwaka wag i tabeli przykładów.
class WeightsDialog(QDialog):
    # Sygnał przekazuje zestaw zmienionych wag do mapy.
    weights_changed = pyqtSignal(dict)
    # Trzy przykładowe wartości normalizacji pokazywane w tabeli.
    EXAMPLE_VALUES = (0.0, 0.5, 1.0)

    def __init__(self, data, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Wagi kryteriów IOP')
        self.setMinimumWidth(515)
        self.data = data
        # Kopia aktualnych zmian wag dla tego okna.
        self.values = dict(data.overrides)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel('Wybierz kryterium i ustaw wagę od −1 do +1. Mapa reaguje podczas zmiany.'))
        # Lista kryteriów, dla których można ustawić wagę.
        self.criterion = QComboBox()
        # Alfabetyczna lista z polskim opisem każdego kryterium.
        for column in sorted(data.weights):
            name = data.labels.get(column, column.upper())
            self.criterion.addItem(f'{name} · {column.upper()}', column)
        layout.addWidget(self.criterion)
        row = QHBoxLayout()
        row.addWidget(QLabel('−1'))
        # Poziomy suwak do zmiany wagi.
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setAccessibleName('Waga wybranego kryterium')
        # Pozycja suwaka od -100 do 100 będzie dzielona przez 100.
        self.slider.setRange(-100, 100)
        # Kliknięcie dalej na pasku przesuwa suwak o 10 jednostek.
        self.slider.setPageStep(10)
        row.addWidget(self.slider, 1)
        row.addWidget(QLabel('+1'))
        # Napis z aktualną wagą.
        self.weight_display = QLabel()
        self.weight_display.setFixedWidth(55)
        row.addWidget(self.weight_display)
        layout.addLayout(row)
        # Napis przypominający wagę zapisaną w bazie.
        self.baseline = QLabel()
        self.baseline.setObjectName('Muted')
        layout.addWidget(self.baseline)

        # Wyświetlenie wzoru wpływu zmiany wagi na wynik.
        formula = QLabel('Zmiana IOP = wartość po normalizacji × (nowa waga − waga z bazy) ÷ liczba kryteriów')
        formula.setWordWrap(True)
        layout.addWidget(formula)
        # Objaśnienie znaków wzrostu i spadku w tabeli.
        hint = QLabel('Poniższe przykłady pokazują zmianę względem IOP z bazy. Znak „+” oznacza wzrost wyniku, a „−” spadek.')
        hint.setObjectName('Muted')
        hint.setWordWrap(True)
        layout.addWidget(hint)
        # Tabela z normalizacją, obliczeniem i zmianą IOP.
        self.impact_table = QTableWidget(len(self.EXAMPLE_VALUES), 3)
        self.impact_table.setAccessibleName('Przykładowa zmiana IOP po zmianie wagi')
        self.impact_table.setHorizontalHeaderLabels(['Wartość po normalizacji', 'Obliczenie', 'Zmiana IOP'])
        header = self.impact_table.horizontalHeader()
        # Dopasowanie szerokości kolumn do tekstu i wolnego miejsca.
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        # Dopasowanie szerokości kolumn do tekstu i wolnego miejsca.
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        # Dopasowanie szerokości kolumn do tekstu i wolnego miejsca.
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.impact_table.verticalHeader().hide()
        # Tabela służy tylko do odczytu przykładów.
        self.impact_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.impact_table.setSelectionMode(QTableWidget.NoSelection)
        # Dopasowanie wysokości do trzech wierszy.
        self.impact_table.setSizeAdjustPolicy(QTableWidget.AdjustToContents)
        self.impact_table.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        layout.addWidget(self.impact_table)

        row = QHBoxLayout()
        # Przywrócenie jednej wagi albo wszystkich wag bazowych.
        add_button(row, 'Przywróć tę wagę', self.reset_one)
        # Przywrócenie jednej wagi albo wszystkich wag bazowych.
        add_button(row, 'Przywróć wszystkie', self.reset_all)
        row.addStretch()
        add_button(row, 'Zamknij', self.accept)
        layout.addLayout(row)
        # Krótkie opóźnienie ogranicza liczbę przeliczeń podczas przesuwania suwaka.
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        # Przeliczenie po 200 milisekundach bez kolejnej zmiany.
        self.timer.setInterval(200)
        # Po odliczeniu czasu wysyłamy wagi do głównego okna.
        self.timer.timeout.connect(self.publish)
        # Zamknięcie okna wysyła też ostatnią oczekującą zmianę.
        self.finished.connect(self.flush)
        # Inne kryterium przestawia suwak na jego wagę.
        self.criterion.currentIndexChanged.connect(self.show_weight)
        # Ruch suwaka przelicza jego pozycję na wagę.
        self.slider.valueChanged.connect(self.move_weight)
        self.show_weight()

    # Pokazanie bieżącej wagi wybranego kryterium.
    def show_weight(self):
        column = self.criterion.currentData()
        baseline = self.data.weights[column]
        # Użycie własnej wartości albo wartości z bazy.
        value = self.values.get(column, baseline)
        # Programowe ustawienie suwaka nie wywoła ponownie jego obsługi.
        with QSignalBlocker(self.slider):
            self.slider.setValue(round(value * 100))
        self.weight_display.setText(f'{value:+.2f}'.replace('.', ','))
        self.baseline.setText(f'Waga z bazy: {baseline:+.2f}  ·  Zmienione kryteria: {len(self.values)}'.replace('.', ','))
        # W tabeli liczymy zmianę względem wagi bazowej.
        self.show_weight_impact(value - baseline)

    # Aktualizacja trzech przykładów pod suwakiem.
    def show_weight_impact(self, weight_change):
        # Dzielnikiem jest liczba wszystkich kryteriów, także tych z wagą zero.
        count = len(self.data.weights)
        for row, normalized in enumerate(self.EXAMPLE_VALUES):
            # Zmiana IOP = normalizacja razy różnica wag, podzielone przez liczbę kryteriów.
            change = normalized * weight_change / count
            # Przygotowanie tekstów w trzech kolumnach.
            cells = (
                f'{normalized:.2f}',
                f'{normalized:.2f} × ({weight_change:+.2f}) ÷ {count}',
                f'{change:+.4f}' if change else '0,0000',
            )
            for column_index, cell in enumerate(cells):
                # Zapis liczb z polskim przecinkiem i czytelnym minusem.
                item = QTableWidgetItem(cell.replace('.', ',').replace('-', '−'))
                item.setTextAlignment(Qt.AlignCenter)
                self.impact_table.setItem(row, column_index, item)

    # Obsługa przesunięcia suwaka.
    def move_weight(self, slider_position):
        column = self.criterion.currentData()
        # Zamiana pozycji -100..100 na wagę -1..1.
        weight = slider_position / 100
        # Powrót do wagi bazowej usuwa kryterium z listy zmian.
        if weight == self.data.weights[column]:
            self.values.pop(column, None)
        else:
            self.values[column] = weight
        self.show_weight()
        # Kolejny ruch od nowa odlicza opóźnienie.
        self.timer.start()

    # Przywrócenie bazowej wagi wybranego kryterium.
    def reset_one(self):
        self.values.pop(self.criterion.currentData(), None)
        self.show_weight()
        self.publish()

    # Usunięcie wszystkich własnych zmian wag.
    def reset_all(self):
        self.values.clear()
        self.show_weight()
        self.publish()

    # Wysłanie aktualnych zmian i zatrzymanie odliczania.
    def publish(self):
        self.timer.stop()
        self.weights_changed.emit(dict(self.values))

    # Dopilnowanie ostatniej zmiany przy zamykaniu okna.
    def flush(self):
        if self.timer.isActive():
            self.publish()


# Okno zakresu i kolorów minimum, zera oraz maksimum IOP.
class StyleDialog(QDialog):
    # Gotowe kolory dostępne po kliknięciu próbki.
    PRESET_COLORS = (
        ('Czerwony', DEFAULT_IOP_COLORS[0]), ('Pomarańczowy', '#f97316'), ('Żółty', '#facc15'),
        ('Zielony', DEFAULT_IOP_COLORS[2]), ('Niebieski', '#2563eb'), ('Fioletowy', '#9333ea'),
        ('Biały', DEFAULT_IOP_COLORS[1]), ('Szary', '#808080'), ('Czarny', '#000000'),
    )

    def __init__(self, limits, colors, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Edytuj styl IOP')
        self.setMinimumWidth(430)
        # Podpisy formularza są po lewej, ustawienia po prawej.
        form = QFormLayout(self)
        hint = QLabel('Kliknij próbkę, aby wybrać kolor. Wartości poza zakresem przyjmują kolor najbliższego końca skali.')
        hint.setWordWrap(True)
        form.addRow(hint)
        # Dwa pola liczbowe dla granic skali.
        self.lower, self.upper = QDoubleSpinBox(), QDoubleSpinBox()
        # Ustawienie precyzji, dozwolonych granic i wartości początkowych.
        for spin, minimum, maximum, value in ((self.lower, -1, -.0001, limits[0]), (self.upper, .0001, 1, limits[1])):
            spin.setDecimals(4)
            spin.setRange(minimum, maximum)
            # Strzałki przy polu zmieniają wartość o 0,005.
            spin.setSingleStep(.005)
            spin.setValue(float(value))
        self.color_buttons = []
        # Kopia kolorów pozwala anulować edycję.
        self.palette_colors = list(colors)
        # Tworzenie wierszy dla minimum, zera i maksimum.
        for index, (caption, value) in enumerate((('Minimum', self.lower), ('Zero', QLabel('0')), ('Maksimum', self.upper))):
            row = QHBoxLayout()
            row.addWidget(value, 1)
            button = QPushButton()
            button.setMinimumWidth(130)
            button.setToolTip(f'Wybierz kolor dla wartości: {caption.lower()}')
            button.setAccessibleName(f'Wybierz kolor — {caption}')
            # Enter nie wybierze przypadkowo tego przycisku.
            button.setAutoDefault(False)
            # Lista gotowych kolorów i opcji wpisania HEX.
            menu = QMenu(button)
            for color_name, color in self.PRESET_COLORS:
                menu.addAction(self.swatch_icon(color), color_name,
                               # Zapamiętanie końca skali i koloru dla tej pozycji menu.
                               partial(self.set_color, index, color))
            menu.addSeparator()
            # Otwarcie pola do wpisania dowolnego koloru.
            menu.addAction('Wpisz kod HEX…', partial(self.choose_hex, index, caption))
            # Podpięcie listy kolorów do przycisku z próbką.
            button.setMenu(menu)
            row.addWidget(button)
            self.color_buttons.append(button)
            self.update_swatch(index)
            form.addRow(caption, row)
        # Zastosuj zatwierdza, a Anuluj odrzuca ustawienia.
        buttons = QDialogButtonBox(QDialogButtonBox.Apply | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Apply).setText('Zastosuj')
        buttons.button(QDialogButtonBox.Cancel).setText('Anuluj')
        # Zatwierdzenie zamyka okno z wynikiem Accepted.
        buttons.button(QDialogButtonBox.Apply).clicked.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    # Odczyt granic skali jako liczb dziesiętnych.
    def limits(self):
        return Decimal(str(self.lower.value())), Decimal(str(self.upper.value()))

    # Trzy kolory w kolejności minimum, zero, maksimum.
    def colors(self):
        return tuple(self.palette_colors)

    # Wpisywanie koloru w postaci sześciocyfrowego kodu HEX.
    def choose_hex(self, index, name):
        text, accepted = QInputDialog.getText(
            self, f'Kolor — {name}', 'Kod HEX (#RRGGBB)', text=self.palette_colors[index],
        )
        # Anulowanie pozostawia dotychczasowy kolor.
        if not accepted:
            return
        # Ujednolicenie wpisu, także po pominięciu znaku #.
        code = '#' + text.strip().lstrip('#')
        color = QColor(code)
        # Sprawdzenie formatu #RRGGBB i poprawności koloru.
        if len(code) == 7 and color.isValid():
            self.set_color(index, color.name())
        else:
            QMessageBox.warning(self, 'Nieprawidłowy kolor', 'Wpisz sześć cyfr lub liter od A do F, np. #2563EB.')

    # Podmiana jednego koloru i odświeżenie próbki.
    def set_color(self, index, color):
        self.palette_colors[index] = color
        self.update_swatch(index)

    # Zmiana kolorowego kwadratu i podpisu na przycisku.
    def update_swatch(self, index):
        color = self.palette_colors[index]
        button = self.color_buttons[index]
        button.setIcon(self.swatch_icon(color))
        button.setText(color.upper())

    @staticmethod
    # Rysowanie jednolitego kwadratu koloru.
    def swatch_icon(color):
        swatch = QPixmap(16, 16)
        swatch.fill(QColor(color))
        return QIcon(swatch)


# Model dostarcza tabeli nazwy kolumn i wartości obiektów.
class AttributeTableModel(QAbstractTableModel):
    # Pobieranie po 200 wierszy zamiast od razu całej dużej tabeli.
    BATCH_SIZE = 200

    def __init__(self, parent=None):
        super().__init__(parent)
        # Nazwy kolumn w nagłówkach.
        self.headers = []
        # Opisy do podpowiedzi i wyszukiwania po nazwie.
        self.descriptions = []
        # Obiekty pobrane do tej pory.
        self.features = []
        # Brak aktywnego odczytu kolejnych obiektów.
        self.iterator = None

    # Zastąpienie tabeli danymi nowo wybranej warstwy.
    def set_layer(self, layer, labels):
        self.close_iterator()
        # Powiadomienie widoku, że tabela będzie miała nowe dane.
        self.beginResetModel()
        self.features.clear()
        # Nazwy kolumn w nagłówkach.
        self.headers = []
        # Opisy do podpowiedzi i wyszukiwania po nazwie.
        self.descriptions = []
        # Przygotowanie podpisów kolejnych pól warstwy.
        for index, field in enumerate(layer.fields()):
            name = field.name()
            header = layer.attributeDisplayName(index)
            # Bez końcówki _norm lub _waga można znaleźć opis kryterium.
            base = name.removesuffix('_norm').removesuffix('_waga')
            detail = labels.get(base)
            if name == SCENARIO_FIELD:
                detail = 'IOP z aktualnymi wagami'
            # Połączenie nazwy i opisu bez pustych i powtarzających się części.
            parts = [part for part in (header, name, detail) if part]
            self.headers.append(header)
            self.descriptions.append(' · '.join(dict.fromkeys(parts)))
        # Pobranie samych atrybutów, bez zbędnej w tej tabeli geometrii.
        self.iterator = layer.getFeatures(QgsFeatureRequest().setFlags(QgsFeatureRequest.NoGeometry))
        # Pozwolenie widokowi na użycie nowej struktury kolumn.
        self.endResetModel()
        self.fetchMore()

    # Zakończenie odczytu po zmianie warstwy lub zamknięciu okna.
    def close_iterator(self):
        if self.iterator is not None:
            self.iterator.close()
            # Brak aktywnego odczytu kolejnych obiektów.
            self.iterator = None

    # Liczba obiektów dotąd wczytanych do tabeli.
    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.features)

    # Liczba pól wybranej warstwy.
    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.headers)

    # Informacja dla Qt, czy są jeszcze wiersze do pobrania.
    def canFetchMore(self, parent=QModelIndex()):
        return not parent.isValid() and self.iterator is not None

    # Doczytanie kolejnej porcji obiektów.
    def fetchMore(self, parent=QModelIndex()):
        if not self.canFetchMore(parent):
            return
        # Pobranie najwyżej 200 kolejnych rekordów.
        batch = list(islice(self.iterator, self.BATCH_SIZE))
        # Mniejsza porcja oznacza koniec źródła danych.
        if len(batch) < self.BATCH_SIZE:
            self.close_iterator()
        if batch:
            start = len(self.features)
            # Zgłoszenie nowych wierszy przed ich dopisaniem.
            self.beginInsertRows(QModelIndex(), start, start + len(batch) - 1)
            self.features.extend(batch)
            self.endInsertRows()

    # Tekst nagłówka albo podpowiedź dla kolumny.
    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal:
            if role == Qt.DisplayRole:
                return self.headers[section]
            if role == Qt.ToolTipRole:
                return self.descriptions[section]
        return super().headerData(section, orientation, role)

    # Odczyt wartości konkretnej komórki tabeli.
    def data(self, index, role=Qt.DisplayRole):
        if index.isValid() and role in (Qt.DisplayRole, Qt.ToolTipRole):
            value = self.features[index.row()][index.column()]
            # Brakująca wartość źródłowa będzie pokazana jako kreska.
            if QgsVariantUtils.isNull(value):
                return '—'
            return f'{value:.12g}' if isinstance(value, float) else str(value)
        return None


# Okno tabeli z wyborem warstwy i filtrowaniem nazw atrybutów.
class SearchDialog(QDialog):
    # Sygnał przekazuje klucz warstwy i identyfikator obiektu.
    feature_chosen = pyqtSignal(object, object)
    # Powiadomienie o usunięciu zaznaczenia również z mapy.
    selection_cleared = pyqtSignal()

    def __init__(self, layers, selected_key, labels, parent=None):
        super().__init__(parent)
        self.layers = layers
        self.labels = labels
        self.setWindowTitle('Tabela atrybutów')
        self.resize(850, 550)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        # Lista warstw dostępnych w wyszukiwaniu.
        self.layer_choice = QComboBox()
        # Widoczna jest nazwa warstwy, a pod pozycją przechowujemy jej klucz.
        for key, layer in layers.items():
            self.layer_choice.addItem(layer.name(), key)
        self.layer_choice.setCurrentIndex(max(0, self.layer_choice.findData(selected_key)))
        form.addRow('Warstwa', self.layer_choice)
        # Pole nazwy atrybutu lub jej fragmentu.
        self.query = QLineEdit()
        # Mały przycisk umożliwia szybkie wyczyszczenie wpisu.
        self.query.setClearButtonEnabled(True)
        self.query.setPlaceholderText('Wpisz pełną nazwę atrybutu lub jej fragment, np. iop')
        form.addRow('Nazwa atrybutu', self.query)
        layout.addLayout(form)
        self.status = QLabel()
        self.status.setObjectName('Muted')
        layout.addWidget(self.status)
        # Przygotowanie danych dla widocznej tabeli.
        self.model = AttributeTableModel(self)
        self.table = QTableView()
        self.table.setAccessibleName('Atrybuty i wartości dla wybranej warstwy')
        self.table.setModel(self.model)
        self.table.horizontalHeader().setDefaultSectionSize(145)
        # Płynne przewijanie tabeli w poziomie.
        self.table.setHorizontalScrollMode(QTableView.ScrollPerPixel)
        # Kliknięcie zaznacza cały obiekt, czyli wiersz.
        self.table.setSelectionBehavior(QTableView.SelectRows)
        self.table.setSelectionMode(QTableView.SingleSelection)
        # Wartości są do przeglądania, bez edycji źródła.
        self.table.setEditTriggers(QTableView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        # Zaznaczenie wiersza odblokuje Pokaż na mapie.
        self.table.selectionModel().selectionChanged.connect(self.sync_buttons)
        # Podwójne kliknięcie także pokazuje obiekt na mapie.
        self.table.doubleClicked.connect(self.choose)
        layout.addWidget(self.table, 1)
        row = QHBoxLayout()
        # Usunięcie zaznaczenia w tabeli i na mapie.
        clear = add_button(row, 'Usuń zaznaczenie', self.table.clearSelection)
        clear.clicked.connect(self.selection_cleared.emit)
        row.addStretch()
        self.show_feature = add_button(row, 'Pokaż na mapie', self.choose)
        close = add_button(row, 'Zamknij', self.reject)
        layout.addLayout(row)
        for button in (clear, self.show_feature, close):
            # Enter nie wybierze przypadkowo tego przycisku.
            button.setAutoDefault(False)
        # Wybór warstwy przeładowuje tabelę.
        self.layer_choice.currentIndexChanged.connect(self.change_layer)
        # Każda zmiana wpisu od razu filtruje kolumny.
        self.query.textChanged.connect(self.filter_fields)
        # Zakończenie odczytu po zamknięciu okna.
        self.finished.connect(self.model.close_iterator)
        self.change_layer()
        self.query.setFocus()

    # Wczytanie tabeli wybranej warstwy.
    def change_layer(self):
        key = self.layer_choice.currentData()
        # Polskie opisy kryteriów dodajemy do siatek H3.
        self.model.set_layer(self.layers[key], self.labels if isinstance(key, int) else {})
        self.filter_fields()
        self.table.scrollToTop()

    # Pokazanie tylko atrybutów pasujących do wpisanej nazwy.
    def filter_fields(self):
        # Usunięcie skrajnych spacji i pominięcie wielkości liter.
        query = self.query.text().strip().casefold()
        visible = 0
        for column, name in enumerate(self.model.descriptions):
            # Wyszukanie fragmentu w nazwie lub opisie.
            matches = query in name.casefold()
            # Ukrycie niepasujących kolumn bez zmiany ich danych.
            self.table.setColumnHidden(column, not matches)
            visible += matches
        # Powrót na początek tabeli po filtrowaniu.
        self.table.horizontalScrollBar().setValue(0)
        # Komunikat wyjaśniający pusty wynik wyszukiwania.
        if not visible:
            self.status.setText('Brak atrybutów pasujących do wpisanej nazwy.' if query else 'Warstwa nie ma atrybutów.')
        elif not self.model.rowCount():
            self.status.setText('Warstwa nie zawiera obiektów. W tabeli widać nazwy atrybutów.')
        else:
            self.status.setText(f'Widoczne atrybuty: {visible} z {self.model.columnCount()}')
        self.sync_buttons()

    # Przycisk mapy wymaga zaznaczonego wiersza i widocznych kolumn.
    def sync_buttons(self):
        self.show_feature.setEnabled(bool(self.table.selectionModel().selectedRows()) and
                                     self.table.horizontalHeader().hiddenSectionCount() < self.model.columnCount())

    # Przekazanie wybranego obiektu do głównego okna.
    def choose(self):
        rows = self.table.selectionModel().selectedRows()
        if rows and self.show_feature.isEnabled():
            feature = self.model.features[rows[0].row()]
            # Wysłanie klucza warstwy i identyfikatora do zaznaczenia na mapie.
            self.feature_chosen.emit(self.layer_choice.currentData(), feature.id())
            self.accept()
