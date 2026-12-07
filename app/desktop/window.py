"""Desktop window, session, map and analytical tools."""
# Biblioteki systemowe oraz narzędzia do ścieżek plików.
import os
from pathlib import Path
import sys

# Elementy Qt potrzebne do tworzenia okien, przycisków i obsługi zdarzeń.
from qgis.PyQt.QtCore import QByteArray, Qt, QSettings, QTimer, QSize, QDateTime, QSignalBlocker
from qgis.PyQt.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPixmap, QKeySequence
from qgis.PyQt.QtSvg import QSvgRenderer
from qgis.PyQt.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel,
    QMainWindow, QMessageBox, QPushButton, QShortcut, QStackedWidget, QTabWidget, QToolBar, QToolButton,
    QVBoxLayout, QWidget,
)
# Klasy GIS do warstw, geometrii i układów współrzędnych.
from qgis.core import QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsFeature, QgsGeometry, QgsProject, QgsRectangle
from qgis.gui import QgsMapCanvas, QgsMapToolEmitPoint, QgsMapToolIdentify
from python.iop_style import DEFAULT_IOP_COLORS

# Pozostałe części naszej aplikacji: konto, dane, okna narzędzi i mapa.
from . import APP_ICON, APP_NAME
from .accounts import Accounts
from .data import DataError, MapData
from .dialogs import LoginPanel, SearchDialog, StyleDialog, WeightsDialog
from .layers import LayerPanel, load_shape, make_point_layer
from .map_tools import DistanceTool, InspectPanTool
from .object_panel import ObjectPanel
from .pdf_export import export_map_pdf
from .theme import THEMES, qt_palette, stylesheet

# Stałe podpisy używane w kilku miejscach interfejsu.
PAN_HINT = 'Kliknij obiekt, aby zobaczyć atrybuty · przeciągnij mapę, aby ją przesunąć'
MEASURE_LABEL = 'Zmierz odległość'


# Zapis liczby całkowitej ze spacjami między tysiącami.
def integer(value):
    return f'{value:,}'.replace(',', ' ')


# Zapis IOP ze znakiem i polskim przecinkiem dziesiętnym.
def number(value):
    return f'{value:+.4f}'.replace('.', ',')


# Tworzenie napisu i ewentualne nadanie nazwy stylu, np. Title.
def label(text='', name=None):
    item = QLabel(text)
    if name:
        item.setObjectName(name)
    return item


# Rysowanie małej ikony przycisku na podstawie kształtu SVG.
def icon(name, color, size=20):
    # Opisy kształtów dla ikon, np. słońca, lupy i linijki.
    shapes = {
        'moon': '<path d="M20 15.5A8.5 8.5 0 0 1 8.5 4 8.5 8.5 0 1 0 20 15.5Z"/>',
        'sun': '<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/>',
        'weights': '<path d="M3 6h8m4 0h6M3 12h3m4 0h11M3 18h11m4 0h3"/><circle cx="13" cy="6" r="2"/><circle cx="8" cy="12" r="2"/><circle cx="16" cy="18" r="2"/>',
        'style': '<path d="M12 3a9 9 0 1 0 0 18h1a2 2 0 0 0 1-3.7 1.5 1.5 0 0 1 1-2.7h2a4 4 0 0 0 4-4C21 6.4 17 3 12 3Z"/><path d="M7 11h.01M10 7h.01M15 7h.01M18 10h.01" stroke-width="2.7"/>',
        'search': '<path d="M12 20H3V4h16v6M3 9h12M3 14h6M8 9v11"/><circle cx="16" cy="16" r="4"/><path d="m19 19 3 3"/>',
        'measure': '<path d="m3 16 13-13 5 5L8 21Z M12 7l2 2m-5 1 2 2m-5 1 2 2"/>',
        'pdf': '<path d="M5 21V3h10l4 4v14ZM14 3v5h5M8 16h8m-8-4h8"/>',
        'plus': '<circle cx="10" cy="10" r="6"/><path d="m15 15 5 5M7 10h6m-3-3v6"/>',
        'minus': '<circle cx="10" cy="10" r="6"/><path d="m15 15 5 5M7 10h6"/>',
        'extent': '<path d="M9 3H3v6m12-6h6v6M3 15v6h6m6 0h6v-6"/><circle cx="12" cy="12" r="3"/>',
        'refresh': '<path d="M20 7v5h-5M4 17v-5h5M6 6a8 8 0 0 1 13 2M5 16a8 8 0 0 0 13 2"/>',
    }
    # Połączenie wybranego kształtu z kolorem i grubością linii.
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">{shapes[name]}</svg>'
    # Przygotowanie przezroczystego obrazu ikony w podwójnej rozdzielczości.
    pixmap = QPixmap(size * 2, size * 2)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    # Narysowanie kształtu na obrazie.
    QSvgRenderer(QByteArray(svg.encode())).render(painter)
    painter.end()
    # Dzięki temu ikona pozostaje ostra także przy powiększeniu ekranu.
    pixmap.setDevicePixelRatio(2)
    return QIcon(pixmap)


# Ustawienie nazwy przycisku, podpowiedzi pod kursorem i opisu dostępności.
def set_tool_label(button, caption):
    button.setText(caption)
    button.setToolTip(caption)
    button.setAccessibleName(caption)


# Wspólne tworzenie bocznego panelu z zakładkami.
def tabbed_sidebar(name):
    sidebar = QFrame()
    sidebar.setObjectName(name)
    # Ustawienie stałej szerokości panelu bocznego.
    sidebar.setFixedWidth(298)
    layout = QVBoxLayout(sidebar)
    layout.setContentsMargins(0, 10, 0, 0)
    # Utworzenie miejsca na zakładki, takie jak Analiza IOP lub Warstwy.
    tabs = QTabWidget()
    tabs.setDocumentMode(True)
    layout.addWidget(tabs)
    return sidebar, tabs


# Własny pasek pokazujący przejście kolorów od minimum przez zero do maksimum.
class Legend(QWidget):
    def __init__(self):
        super().__init__()
        # Wysokość paska legendy.
        self.setFixedHeight(13)
        self.border = '#dde6e0'
        # Położenie zera na pasku, początkowo dokładnie w połowie.
        self.zero = .5
        self.colors = DEFAULT_IOP_COLORS
        self.setAccessibleName('Skala IOP od minimum przez zero do maksimum')

    # Rysowanie legendy przy odświeżaniu okna.
    def paintEvent(self, event):
        painter = QPainter(self)
        # Wygładzenie krawędzi rysunku.
        painter.setRenderHint(QPainter.Antialiasing)
        # Przygotowanie płynnego przejścia kolorów w poziomie.
        gradient = QLinearGradient(0, 0, self.width(), 0)
        # Ustawienie trzech punktów koloru: minimum, zero i maksimum.
        for position, color in zip((0, self.zero, 1), self.colors):
            gradient.setColorAt(position, QColor(color))
        painter.setBrush(gradient)
        painter.setPen(QColor(self.border))
        # Narysowanie paska z zaokrąglonymi narożnikami.
        painter.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 5, 5)


# Główne okno łączące mapę, boczne panele i przyciski.
class MainWindow(QMainWindow):
    def __init__(self, accounts=None, settings=None):
        super().__init__()
        # Ustawienie tytułu okna i ikony aplikacji.
        self.setWindowTitle(f'{APP_NAME} — Warszawa | Przejezdność terenu')
        self.setWindowIcon(QIcon(str(APP_ICON)))
        # Początkowy rozmiar okna i jego najmniejszy dopuszczalny rozmiar.
        self.resize(1440, 900)
        self.setMinimumSize(1080, 720)
        # Odczyt zapisanych ustawień użytkownika.
        self.settings = settings if settings is not None else QSettings('PSIP', 'GeoAnaliza')
        # Folder lokalnego konta aplikacji w profilu Windows.
        profile = Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'GeoAnaliza'
        self.accounts = accounts if accounts is not None else Accounts(profile / 'account.sqlite3')
        # Odtworzenie ostatniego motywu albo wybór jasnego przy nieznanym ustawieniu.
        self.theme = str(self.settings.value('theme', 'light'))
        if self.theme not in THEMES:
            self.theme = 'light'
        try:
            # Próba odtworzenia ostatnio wybranej rozdzielczości H3.
            self.resolution = int(self.settings.value('resolution', 8))
        except (TypeError, ValueError):
            self.resolution = 8
        if self.resolution not in (7, 8, 9):
            self.resolution = 8
        # Tu będą dane po wczytaniu; None oznacza, że nic jeszcze nie wczytano.
        self.data = None
        # Brak aktywnego użytkownika do czasu udanego logowania.
        self.session_user = None
        # Własne granice skali i kolory obowiązują w bieżącej sesji.
        self.custom_limits = None
        self.iop_colors = DEFAULT_IOP_COLORS
        # Miejsce na otwarte okno wag oraz stan aktualnych narzędzi mapy.
        self.weights_dialog = None
        self.point_target = None
        self.inspected = None
        self.loading = False
        # Zbudowanie wszystkich elementów widocznego interfejsu.
        self.build_ui()
        # Zastosowanie zapamiętanego motywu przy uruchomieniu.
        self.apply_theme(self.theme, persist=False)
        # Skrót klawiaturowy przełącza jasny i ciemny wygląd.
        QShortcut(QKeySequence('Ctrl+Shift+L'), self, activated=self.toggle_theme)
        # Klawisz Esc przywraca przesuwanie mapy.
        QShortcut(QKeySequence('Escape'), self, activated=self.use_pan)
        self.sign_out()

    # Złożenie głównego widoku z nagłówka, paska ikon, paneli, mapy i stopki.
    def build_ui(self):
        root = QWidget()
        root.setObjectName('Root')
        self.setCentralWidget(root)
        # Układ pionowy ustawia główne części jedną pod drugą.
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        # Dodanie nagłówka i paska narzędzi w górnej części okna.
        outer.addWidget(self.build_header())
        outer.addWidget(self.build_toolbar())

        # Układ poziomy ustawia analizę po lewej, mapę w środku i warstwy po prawej.
        content = QHBoxLayout()
        content.setSpacing(0)
        content.addWidget(self.build_analysis_sidebar())
        # Mapa dostaje wolne miejsce pomiędzy bocznymi panelami.
        content.addLayout(self.build_map_area(), 1)
        content.addWidget(self.build_layers_sidebar())
        outer.addLayout(content, 1)
        # Dodanie dolnego paska ze współrzędnymi i skalą.
        outer.addWidget(self.build_footer())

    # Tworzenie nagłówka z logo, statusem połączenia i wylogowaniem.
    def build_header(self):
        header = QFrame()
        header.setObjectName('Header')
        # Ustawienie wysokości nagłówka.
        header.setFixedHeight(78)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(24, 12, 26, 12)
        # Pokazanie ikony geoidy obok nazwy programu.
        brand_icon = label()
        brand_icon.setPixmap(self.windowIcon().pixmap(44, 44))
        header_layout.addWidget(brand_icon)
        # Nazwa programu i podpis są ustawione jeden pod drugim.
        brand = QVBoxLayout()
        brand.setSpacing(0)
        brand.addWidget(label(APP_NAME, 'Brand'))
        brand.addWidget(label('PRACOWNIA PRZESTRZENNA', 'Eyebrow'))
        header_layout.addLayout(brand)
        # Puste rozciągliwe miejsce przesuwa status i konto na prawą stronę.
        header_layout.addStretch()
        # Etykieta pokazująca, czy program jest połączony z bazą.
        self.connection_badge = label('Zaloguj się', 'Badge')
        header_layout.addWidget(self.connection_badge)
        # Etykieta z nazwą zalogowanego użytkownika.
        self.user_label = label('', 'Muted')
        header_layout.addWidget(self.user_label)
        # Tworzenie przycisku wylogowania.
        self.logout_button = QPushButton('Wyloguj się')
        # Po kliknięciu kończymy sesję użytkownika.
        self.logout_button.clicked.connect(self.sign_out)
        header_layout.addWidget(self.logout_button)
        return header

    # Tworzenie lewego panelu analizy IOP i podglądu obiektu.
    def build_analysis_sidebar(self):
        # Przygotowanie ramki lewego panelu i jego zakładek.
        self.sidebar, self.side_tabs = tabbed_sidebar('Sidebar')
        analysis_panel = QWidget()
        self.side_tabs.addTab(analysis_panel, 'Analiza IOP')
        # Panel pokazuje zawartość klikniętego heksagonu lub innego obiektu.
        self.object_panel = ObjectPanel()
        self.side_tabs.addTab(self.object_panel, 'Obiekt')
        # Przycisk w panelu obiektu uruchomi przybliżenie mapy.
        self.object_panel.zoom_requested.connect(self.zoom_to_object)
        side = QVBoxLayout(analysis_panel)
        # Ustawienie odstępów od brzegów i między elementami.
        side.setContentsMargins(22, 22, 22, 18)
        side.setSpacing(11)
        side.addWidget(label('Warszawa', 'Title'))
        subtitle = label('Analiza przejezdności terenu', 'Muted')
        # Dłuższy opis może przejść do następnego wiersza.
        subtitle.setWordWrap(True)
        side.addWidget(subtitle)
        side.addSpacing(12)
        side.addWidget(label('ROZDZIELCZOŚĆ SIATKI', 'Eyebrow'))
        # Słownik pozwala później zmieniać podpisy przycisków H3.
        self.layer_buttons = {}
        # Grupowanie przycisków tak, żeby wybrana była jedna siatka naraz.
        group = QButtonGroup(self)
        # Kliknięcie przekazuje numer H3 do funkcji zmieniającej siatkę.
        group.idClicked.connect(self.select_grid)
        # Utworzenie trzech przycisków wyboru rozdzielczości.
        for resolution in (7, 8, 9):
            button = QPushButton(f'H3 {resolution}')
            # Nazwa pozwala nadać przyciskowi wygląd karty w arkuszu stylu.
            button.setObjectName('LayerCard')
            button.setAccessibleName(f'Wybierz heksagony H3 {resolution}')
            button.setMinimumHeight(61)
            # Przycisk może pozostać zaznaczony po kliknięciu.
            button.setCheckable(True)
            # Zaznaczenie rozdzielczości zapamiętanej w ustawieniach.
            button.setChecked(resolution == self.resolution)
            # Numer przycisku odpowiada rozdzielczości siatki.
            group.addButton(button, resolution)
            self.layer_buttons[resolution] = button
            side.addWidget(button)
        side.addSpacing(7)
        side.addWidget(label('WIDOK WSKAŹNIKA', 'Eyebrow'))
        # Lista wyboru skali pełnej lub szczegółowej.
        self.style_combo = QComboBox()
        self.style_combo.setAccessibleName('Zakres prezentacji IOP')
        self.style_combo.addItem('Szczegółowy · −0,07 … +0,07', 'detail')
        self.style_combo.addItem('Pełny · −1 … +1', 'full')
        # Zmiana pozycji na liście od razu zmieni styl mapy.
        self.style_combo.currentIndexChanged.connect(self.change_style)
        side.addWidget(self.style_combo)
        # Pole wyboru pozwala pokazać lub ukryć granicę Warszawy.
        self.boundary_check = QCheckBox('Granica Warszawy')
        self.boundary_check.setChecked(True)
        # Stan pola jest przekazywany do widoczności warstwy granicy.
        self.boundary_check.toggled.connect(lambda shown: self.layer_panel.set_visible('boundary', shown))
        side.addWidget(self.boundary_check)
        # Cienka linia oddziela wybór siatki od legendy.
        divider = QFrame()
        divider.setObjectName('Divider')
        divider.setFixedHeight(1)
        side.addWidget(divider)
        side.addSpacing(3)
        side.addWidget(label('WSPÓŁCZYNNIK IOP', 'Eyebrow'))
        # Dodanie paska kolorów wskaźnika IOP.
        self.legend = Legend()
        side.addWidget(self.legend)
        # Podpisy minimum, zera i maksimum pod paskiem kolorów.
        ticks = QHBoxLayout()
        self.legend_ticks = ticks
        self.legend_low = label('−0,07', 'Small')
        self.legend_high = label('+0,07', 'Small')
        ticks.addWidget(self.legend_low)
        ticks.addStretch(50)
        ticks.addWidget(label('0', 'Small'))
        ticks.addStretch(50)
        ticks.addWidget(self.legend_high)
        side.addLayout(ticks)
        # Opis znaczenia ujemnych i dodatnich wartości.
        explanation = label('Ujemne wartości: utrudnienie\nDodatnie wartości: ułatwienie', 'Muted')
        side.addWidget(explanation)
        side.addSpacing(6)
        # Ramka z rzeczywistym zakresem IOP dla bieżącej siatki.
        summary = QFrame()
        summary.setObjectName('Summary')
        summary_layout = QVBoxLayout(summary)
        summary_layout.setContentsMargins(13, 12, 13, 12)
        summary_layout.setSpacing(5)
        summary_layout.addWidget(label('Zakres IOP w tej siatce', 'Small'))
        # W tym miejscu będzie najmniejszy i największy wynik.
        self.range_value = label('—', 'Value')
        self.range_value.setStyleSheet('font-size: 16px;')
        summary_layout.addWidget(self.range_value)
        # Podpis pokaże liczbę kryteriów albo liczbę zmienionych wag.
        self.summary_caption = label('Dane z 73 kryteriów BDOT10k', 'Small')
        summary_layout.addWidget(self.summary_caption)
        side.addWidget(summary)
        # Rozciągliwe miejsce trzyma informację o bazie przy dole panelu.
        side.addStretch()
        side.addWidget(label('ŹRÓDŁO DANYCH', 'Eyebrow'))
        side.addWidget(label('PostGIS · env-test', 'MapTitle'))
        # Miejsce na czas ostatniego poprawnego odczytu.
        self.read_time = label('Oczekiwanie na odczyt', 'Small')
        side.addWidget(self.read_time)
        return self.sidebar

    # Tworzenie środkowej części z oknem mapowym i komunikatami.
    def build_map_area(self):
        map_area = QVBoxLayout()
        # Odstęp pomiędzy mapą a bocznymi panelami.
        map_area.setContentsMargins(20, 20, 20, 20)
        # Ramka obejmująca tytuł mapy, pasek pomiaru i samą mapę.
        frame = QFrame()
        frame.setObjectName('MapFrame')
        frame_layout = QVBoxLayout(frame)
        frame_layout.setContentsMargins(1, 1, 1, 1)
        frame_layout.setSpacing(0)
        # Osobny pasek z tytułem mapy i liczbą heksagonów.
        map_header = QFrame()
        map_header.setObjectName('MapHeader')
        map_header.setFixedHeight(54)
        titles = QVBoxLayout(map_header)
        titles.setContentsMargins(18, 6, 14, 6)
        titles.setSpacing(1)
        titles.addWidget(label('Mapa przejezdności', 'MapTitle'))
        self.map_subtitle = label('Łączenie z danymi przestrzennymi…', 'Small')
        titles.addWidget(self.map_subtitle)
        frame_layout.addWidget(map_header)
        # Pasek pomiaru pokazuje wynik oraz instrukcję wybierania punktów.
        self.measure_panel = QFrame()
        self.measure_panel.setObjectName('MeasurePanel')
        measure_layout = QHBoxLayout(self.measure_panel)
        measure_layout.setContentsMargins(18, 10, 14, 10)
        measure_layout.setSpacing(14)
        measure_layout.addWidget(label('Odległość', 'MapTitle'))
        # Wyraźny napis z odległością w metrach.
        self.measure_value = label('—', 'MeasureValue')
        self.measure_value.setAccessibleName('Zmierzona odległość w metrach')
        self.measure_value.setMinimumWidth(104)
        measure_layout.addWidget(self.measure_value)
        # Instrukcja pomiaru może zawijać się do kolejnej linii.
        self.measure_hint = label('', 'Muted')
        self.measure_hint.setWordWrap(True)
        measure_layout.addWidget(self.measure_hint, 1)
        # Przycisk usuwa odcinek i wynik poprzedniego pomiaru.
        clear_measure = QPushButton('Wyczyść pomiar')
        clear_measure.clicked.connect(self.clear_measurement)
        measure_layout.addWidget(clear_measure)
        frame_layout.addWidget(self.measure_panel)
        # Pasek pomiaru pojawia się dopiero podczas używania narzędzia.
        self.measure_panel.hide()
        # W tym samym obszarze przełączamy logowanie, komunikat ładowania i mapę.
        self.pages = QStackedWidget()
        # Tworzenie formularza logowania z lokalnym kontem.
        self.login_panel = LoginPanel(self.accounts)
        # Udane logowanie wywoła wczytanie danych.
        self.login_panel.signed_in.connect(self.sign_in)
        self.pages.addWidget(self.login_panel)
        # Widok komunikatu używany także przy problemach z połączeniem.
        self.loading_page = QWidget()
        loading_layout = QVBoxLayout(self.loading_page)
        loading_layout.setContentsMargins(50, 30, 50, 30)
        loading_layout.addStretch()
        self.load_title = label('Wczytywanie heksagonów…', 'Title')
        self.load_message = label('Odczyt danych bezpośrednio z PostgreSQL.', 'Muted')
        # Wyśrodkowanie tytułu i opisu oraz pozwolenie na zawijanie tekstu.
        for line in (self.load_title, self.load_message):
            line.setAlignment(Qt.AlignCenter)
            line.setWordWrap(True)
            loading_layout.addWidget(line)
        # Przycisk ponawia odczyt danych po błędzie.
        self.retry_button = QPushButton('Spróbuj ponownie')
        # Po kliknięciu wykonujemy ponowną próbę połączenia.
        self.retry_button.clicked.connect(self.load_data)
        self.retry_button.hide()
        loading_layout.addWidget(self.retry_button, 0, Qt.AlignCenter)
        loading_layout.addStretch()
        self.pages.addWidget(self.loading_page)
        # Tworzenie interaktywnego okna mapowego.
        self.canvas = QgsMapCanvas()
        self.canvas.setAccessibleName('Interaktywna mapa heksagonów Warszawy')
        # Wygładzenie rysunku oraz użycie pamięci podręcznej i równoległego rysowania.
        self.canvas.enableAntiAliasing(True)
        self.canvas.setCachingEnabled(True)
        self.canvas.setParallelRenderingEnabled(True)
        # Mapa wyświetla warstwy w EPSG:3857.
        self.canvas.setDestinationCrs(QgsCoordinateReferenceSystem('EPSG:3857'))
        # Siła przybliżania i oddalania kółkiem myszy.
        self.canvas.setWheelFactor(1.7)
        # Narzędzie pozwala przesuwać mapę i wybierać obiekt krótkim kliknięciem.
        self.pan_tool = InspectPanTool(self.canvas)
        # Krótkie kliknięcie uruchamia odczyt atrybutów obiektu.
        self.pan_tool.clicked.connect(self.inspect_at)
        # Narzędzie QGIS do znajdowania obiektów pod kursorem.
        self.identify_tool = QgsMapToolIdentify(self.canvas)
        # Ikona dłoni sygnalizuje możliwość przesuwania mapy.
        self.pan_tool.setCursor(Qt.OpenHandCursor)
        self.canvas.setMapTool(self.pan_tool)
        # Przygotowanie narzędzia pomiaru odległości.
        self.distance_tool = DistanceTool(self.canvas)
        # Przygotowanie narzędzia dodawania punktów po kliknięciu mapy.
        self.point_tool = QgsMapToolEmitPoint(self.canvas)
        self.point_tool.setCursor(Qt.CrossCursor)
        # Kliknięcie będzie przekazane do funkcji zapisującej punkt w warstwie.
        self.point_tool.canvasClicked.connect(self.add_map_point)
        # Przeliczanie pozycji kursora z układu mapy do długości i szerokości geograficznej.
        self.to_wgs84 = QgsCoordinateTransform(self.canvas.mapSettings().destinationCrs(),
            QgsCoordinateReferenceSystem('EPSG:4326'), QgsProject.instance().transformContext())
        # Dodanie mapy jako kolejnego widoku w centralnym obszarze.
        self.pages.addWidget(self.canvas)
        frame_layout.addWidget(self.pages)
        map_area.addWidget(frame)
        return map_area

    # Tworzenie prawej zakładki Warstwy i podłączenie jej przycisków.
    def build_layers_sidebar(self):
        self.layers_sidebar, layers_tabs = tabbed_sidebar('LayersSidebar')
        # Lista warstw oraz przyciski importu, kolejności i dodawania punktów.
        self.layer_panel = LayerPanel()
        layers_tabs.addTab(self.layer_panel, 'Warstwy')
        # Zmiana kolejności lub widoczności warstw odświeża mapę.
        self.layer_panel.changed.connect(self.update_map_layers)
        # Wczytanie plików SHP wskazanych przez użytkownika.
        self.layer_panel.import_files.connect(self.pick_shape_files)
        # Wczytanie plików SHP znalezionych w wybranym folderze.
        self.layer_panel.import_folder.connect(self.pick_shape_folder)
        # Wywołanie formularza nazwy nowej warstwy punktowej.
        self.layer_panel.create_points.connect(self.prompt_point_layer)
        # Przełączenie mapy w tryb dodawania punktów.
        self.layer_panel.digitize.connect(self.toggle_digitize)
        # Zmiana wybranej warstwy może zakończyć dodawanie punktów do poprzedniej.
        self.layer_panel.list.currentRowChanged.connect(self.point_selection_changed)
        return self.layers_sidebar

    # Tworzenie dolnego paska ze współrzędnymi, podpowiedzią i skalą.
    def build_footer(self):
        footer = QFrame()
        footer.setObjectName('Footer')
        footer.setFixedHeight(34)
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(22, 0, 24, 0)
        # Napis na dole po lewej pokazuje pozycję kursora w EPSG:4326.
        self.coordinates = label('Najedź na mapę · EPSG:4326', 'Small')
        footer_layout.addWidget(self.coordinates)
        # Odstęp rozsuwa elementy stopki.
        footer_layout.addStretch()
        # Krótkie podpowiedzi dotyczące bieżącego narzędzia.
        self.tool_hint = label(PAN_HINT, 'Small')
        # Komunikaty i wyniki pomiaru będą pokazywane w pasku pomiaru.
        self.distance_tool.message.connect(self.show_measure_instruction)
        self.distance_tool.measured.connect(self.show_measurement)
        footer_layout.addWidget(self.tool_hint)
        footer_layout.addSpacing(24)
        # Miejsce na aktualną skalę mapy.
        self.scale_label = label('Skala —', 'Small')
        footer_layout.addWidget(self.scale_label)
        # Ruch kursora aktualizuje napis ze współrzędnymi.
        self.canvas.xyCoordinates.connect(self.show_coordinates)
        # Zmiana powiększenia aktualizuje wyświetlaną skalę.
        self.canvas.scaleChanged.connect(lambda scale: self.scale_label.setText(f'Skala 1 : {integer(round(scale))}'))
        return footer

    # Tworzenie górnego paska małych ikon.
    def build_toolbar(self):
        toolbar = QToolBar('Narzędzia mapy', self)
        toolbar.setObjectName('MapTools')
        toolbar.setAccessibleName('Narzędzia mapy')
        # Pasek ma stałe miejsce i nie odrywa się od okna.
        toolbar.setMovable(False)
        toolbar.setFloatable(False)

        # Wspólne tworzenie ikonowego przycisku o wybranym działaniu.
        def add_tool(caption, action=None):
            button = QToolButton()
            # Pokazywanie samej ikony; nazwa pojawia się po najechaniu kursorem.
            button.setToolButtonStyle(Qt.ToolButtonIconOnly)
            # Ustawienie jednakowego rozmiaru kafelków.
            button.setFixedSize(34, 34)
            button.setIconSize(QSize(20, 20))
            # Pozwolenie na wybranie przycisku także klawiaturą.
            button.setFocusPolicy(Qt.StrongFocus)
            set_tool_label(button, caption)
            if action is not None:
                # Podłączenie kliknięcia do konkretnej funkcji programu.
                button.clicked.connect(action)
            toolbar.addWidget(button)
            return button

        # Pierwsza grupa ikon otwiera wagi, styl, wyszukiwanie i pomiar.
        self.analysis_buttons = {
            'weights': add_tool('Wagi IOP', self.edit_weights),
            'style': add_tool('Edytuj styl', self.edit_style),
            'search': add_tool('Wyszukaj', self.search_attributes),
            'measure': add_tool(MEASURE_LABEL),
        }
        self.measure_button = self.analysis_buttons['measure']
        # Pomiar działa jako tryb włączany i wyłączany przyciskiem.
        self.measure_button.setCheckable(True)
        # Zmiana stanu przycisku przełącza narzędzie pomiarowe.
        self.measure_button.toggled.connect(self.toggle_measure)
        toolbar.addSeparator()
        # Kolejna grupa ikon odświeża dane i zmienia zasięg mapy.
        self.tools = {
            'refresh': add_tool('Odśwież dane z bazy', self.load_data),
            'extent': add_tool('Pokaż całą Warszawę', self.full_extent),
            'minus': add_tool('Oddal mapę', lambda: self.canvas.zoomOut()),
            'plus': add_tool('Przybliż mapę', lambda: self.canvas.zoomIn()),
        }
        toolbar.addSeparator()
        # Ostatnie ikony uruchamiają eksport PDF i zmianę motywu.
        self.pdf_button = add_tool('Eksport PDF', self.save_pdf)
        self.theme_button = add_tool('Zmień motyw', self.toggle_theme)
        return toolbar

    # Zastosowanie jasnej albo ciemnej palety do całej aplikacji.
    def apply_theme(self, name, persist=True):
        self.theme = name
        colors = THEMES[name]
        app = QApplication.instance()
        # Kolory standardowych kontrolek pochodzą z wybranego motywu.
        app.setPalette(qt_palette(colors))
        # Arkusz stylu ustawia szczegóły wyglądu przycisków, paneli i tabel.
        app.setStyleSheet(stylesheet(colors))
        # Osobne ustawienie tła okna mapowego.
        self.canvas.setCanvasColor(QColor(colors['map']))
        # Podpowiedź pokazuje motyw, na który można teraz przełączyć.
        theme_label = 'Tryb jasny' if name == 'dark' else 'Tryb ciemny'
        set_tool_label(self.theme_button, theme_label)
        self.theme_button.setToolTip(f'{theme_label} · Ctrl+Shift+L')
        self.theme_button.setIcon(icon('sun' if name == 'dark' else 'moon', colors['text']))
        self.pdf_button.setIcon(icon('pdf', colors['text']))
        # Dopasowanie kolorów ikon do wybranego motywu.
        for key, button in self.analysis_buttons.items():
            button.setIcon(icon(key, colors['accent']))
        for key, button in self.tools.items():
            button.setIcon(icon(key, colors['text']))
        # Dopasowanie obrysu legendy i szerokości napisu wyniku pomiaru.
        self.legend.border = colors['border']
        self.legend.update()
        self.fit_measure_value()
        if self.data:
            self.data.set_boundary_color(colors['line'])
        self.canvas.refresh()
        # Zapamiętanie motywu dla następnego uruchomienia programu.
        if persist:
            self.settings.setValue('theme', name)
            # Zapis zgromadzonych ustawień na dysku.
            self.settings.sync()
        # Dopasowanie systemowego paska tytułu Windows do wybranego motywu.
        # Dopasowanie systemowego paska tytułu na komputerach z Windows.
        if sys.platform == 'win32':
            try:
                import ctypes
                # Informacja dla Windows, czy pasek tytułu ma być ciemny.
                dark = ctypes.c_int(name == 'dark')
                ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    ctypes.c_void_p(int(self.winId())), 20, ctypes.byref(dark), ctypes.sizeof(dark))
                for attribute, value in ((34, colors['border']), (35, colors['surface']), (36, colors['text'])):
                    color = QColor(value)
                    # Przepisanie składowych RGB na liczbę wymaganą przez Windows.
                    colorref = ctypes.c_uint(color.red() | (color.green() << 8) | (color.blue() << 16))
                    ctypes.windll.dwmapi.DwmSetWindowAttribute(
                        ctypes.c_void_p(int(self.winId())), attribute, ctypes.byref(colorref), ctypes.sizeof(colorref))
            # Starszy Windows może nie obsługiwać tych ustawień paska tytułu.
            except (AttributeError, OSError):
                pass

    # Kliknięcie zmienia jasny motyw na ciemny albo odwrotnie.
    def toggle_theme(self):
        self.apply_theme('light' if self.theme == 'dark' else 'dark')

    # Ustalenie, które przyciski są dostępne po zalogowaniu i wczytaniu danych.
    def sync_actions(self):
        signed_in = self.session_user is not None
        # Narzędzia mapy działają, gdy użytkownik jest zalogowany i dane są gotowe.
        ready = signed_in and self.data is not None and not self.loading
        self.logout_button.setVisible(signed_in)
        # Podczas odczytu danych wylogowanie jest chwilowo wyłączone.
        self.logout_button.setEnabled(not self.loading)
        self.user_label.setVisible(signed_in)
        # Boczne panele są widoczne po zalogowaniu.
        for sidebar in (self.sidebar, self.layers_sidebar):
            sidebar.setVisible(signed_in)
            sidebar.setEnabled(ready)
        for button in self.analysis_buttons.values():
            button.setEnabled(ready)
        # Eksport działa tylko przy gotowych danych i widocznych warstwach.
        self.pdf_button.setEnabled(ready and bool(self.canvas.layers()))
        for name, button in self.tools.items():
            button.setEnabled(ready or (name == 'refresh' and signed_in and not self.loading))

    # Zapamiętanie użytkownika po poprawnym logowaniu.
    def sign_in(self, username):
        self.session_user = username
        self.user_label.setText(username)
        # Nazwę użytkownika traktujemy jak zwykły tekst.
        self.user_label.setTextFormat(Qt.PlainText)
        self.pages.setCurrentWidget(self.loading_page)
        self.sync_actions()
        # Odczyt zacznie się po obsłużeniu bieżącego zdarzenia okna.
        QTimer.singleShot(0, self.load_data)

    # Zakończenie sesji, wyczyszczenie mapy i powrót do formularza logowania.
    def sign_out(self):
        # Brak aktywnego użytkownika do czasu udanego logowania.
        self.session_user = None
        if self.weights_dialog is not None:
            self.weights_dialog.close()
        self.canvas.stopRendering()
        self.canvas.setLayers([])
        # Powrót do zwykłego narzędzia mapy.
        self.use_pan()
        self.clear_measurement()
        self.clear_inspection()
        # Usunięcie listy warstw z bieżącej sesji.
        self.layer_panel.clear()
        # Tu będą dane po wczytaniu; None oznacza, że nic jeszcze nie wczytano.
        self.data = None
        # Własne granice skali i kolory obowiązują w bieżącej sesji.
        self.custom_limits = None
        self.iop_colors = DEFAULT_IOP_COLORS
        # Powrót do domyślnego zakresu i usunięcie pozycji zakresu własnego.
        self.style_combo.setCurrentIndex(0)
        custom_index = self.style_combo.findData('custom')
        if custom_index >= 0:
            self.style_combo.removeItem(custom_index)
        self.range_value.setText('—')
        self.summary_caption.setText('Dane z 73 kryteriów BDOT10k')
        self.coordinates.setText('Najedź na mapę · EPSG:4326')
        self.scale_label.setText('Skala —')
        self.map_subtitle.setText('Zaloguj się, aby wczytać mapę')
        self.connection_badge.setText('Niezalogowano')
        # Wyświetlenie formularza logowania.
        self.pages.setCurrentWidget(self.login_panel)
        self.login_panel.reset()
        self.sync_actions()

    # Odczyt danych z bazy i podłączenie ich do aktualnego widoku mapy.
    def load_data(self):
        # Ochrona przed odczytem bez logowania lub drugim odczytem naraz.
        if self.session_user is None or self.loading:
            return
        if self.weights_dialog is not None:
            self.weights_dialog.close()
        # Na czas odczytu blokujemy narzędzia korzystające z danych.
        self.loading = True
        # Powrót do zwykłego narzędzia mapy.
        self.use_pan()
        self.clear_measurement()
        self.clear_inspection()
        self.sync_actions()
        self.connection_badge.setText('Łączenie z bazą…')
        self.load_title.setText('Wczytywanie heksagonów…')
        self.load_message.setText('Odczyt danych bezpośrednio z PostgreSQL.')
        self.retry_button.hide()
        # Kursor oczekiwania sygnalizuje trwające ładowanie.
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            # Najpierw przygotowujemy cały nowy zestaw danych.
            staged = MapData()
            staged.load()
            # Odświeżenie zachowuje wagi zmienione wcześniej w tej sesji.
            if self.data and self.data.overrides:
                staged.set_weights({key: value for key, value in self.data.overrides.items() if key in staged.weights})
            self.canvas.stopRendering()
            # Wstrzymanie odświeżania podczas podmieniania warstw.
            self.canvas.freeze(True)
            self.canvas.setLayers([])
            # Poprawnie odczytane dane zastępują dotychczasowe.
            self.data = staged
            self.data.set_boundary_color(THEMES[self.theme]['line'])
            self.data.set_style(self.style_combo.currentData(), self.custom_limits, colors=self.iop_colors)
            # Uzupełnienie przycisków H3 liczbami heksagonów.
            for resolution, grid in self.data.grids.items():
                self.layer_buttons[resolution].setText(f'H3 {resolution}\n{integer(grid.count)} heksagonów')
            # Dodanie granicy i aktywnej siatki do prawej listy warstw.
            self.layer_panel.upsert('boundary', self.data.boundary)
            # Podmiana warstwy siatki bez zmieniania reszty listy.
            self.layer_panel.upsert('grid', self.data.grids[self.resolution].layer)
            if self.layer_panel.selected_key() is None:
                self.layer_panel.select('grid')
            self.pages.setCurrentWidget(self.canvas)
            # Pokazanie potwierdzenia połączenia i czasu odczytu.
            self.connection_badge.setText('●  Połączono · env-test')
            self.read_time.setText('Odczyt: ' + QDateTime.currentDateTime().toString('HH:mm:ss'))
            self.update_map_layers()
            self.update_values()
            # Po odczycie mapa obejmie całą Warszawę.
            QTimer.singleShot(0, self.full_extent)
        # Pokazanie opisu błędu i przycisku ponownego połączenia.
        except DataError as exc:
            self.canvas.stopRendering()
            self.canvas.setLayers([])
            # Tu będą dane po wczytaniu; None oznacza, że nic jeszcze nie wczytano.
            self.data = None
            self.load_title.setText('Nie można wczytać danych')
            self.load_message.setText(str(exc))
            self.retry_button.show()
            self.pages.setCurrentWidget(self.loading_page)
            self.connection_badge.setText('Brak połączenia')
        # Także po błędzie przywracamy obsługę okna i zwykły kursor.
        finally:
            self.loading = False
            self.sync_actions()
            self.canvas.freeze(False)
            QApplication.restoreOverrideCursor()

    # Przełączanie między H3 7, H3 8 i H3 9.
    def select_grid(self, resolution):
        if self.data:
            self.data.grids[self.resolution].layer.removeSelection()
            if self.inspected is not None and self.inspected[0] is self.data.grids[self.resolution].layer:
                self.clear_inspection()
        # Zapamiętanie nowego numeru siatki.
        self.resolution = resolution
        self.settings.setValue('resolution', resolution)
        if self.data:
            # Podmiana warstwy siatki bez zmieniania reszty listy.
            self.layer_panel.upsert('grid', self.data.grids[resolution].layer)
        self.update_map_layers()
        self.update_values()

    # Narysowanie widocznych warstw we wskazanej kolejności.
    def update_map_layers(self):
        if not self.data:
            return
        # Synchronizacja pola granicy bez ponownego wywoływania jego zdarzenia.
        with QSignalBlocker(self.boundary_check):
            self.boundary_check.setChecked(self.layer_panel.visible('boundary'))
        # Lista zawiera tylko zaznaczone warstwy, od górnej do dolnej.
        layers = self.layer_panel.visible_layers()
        # Ukrycie warstwy usuwa też jej aktywne zaznaczenie.
        if self.inspected is not None and self.inspected[0] not in layers:
            self.clear_inspection()
        # Przekazanie listy warstw do mapy i jej odświeżenie.
        self.canvas.setLayers(layers)
        self.canvas.refresh()
        self.pdf_button.setEnabled(bool(layers) and not self.loading)

    # Otwarcie okna wyboru jednego lub wielu plików SHP.
    def pick_shape_files(self):
        paths, _ = QFileDialog.getOpenFileNames(self, 'Wybierz warstwy SHP', str(Path.home()), 'Shapefile (*.shp)')
        self.import_shapes(paths)

    # Wyszukanie plików SHP bezpośrednio w wybranym folderze.
    def pick_shape_folder(self):
        folder = QFileDialog.getExistingDirectory(self, 'Wybierz folder z warstwami SHP', str(Path.home()))
        if not folder:
            return
        try:
            # Wybieramy wyłącznie pliki z rozszerzeniem .shp, niezależnie od wielkości liter.
            paths = sorted(p for p in Path(folder).iterdir() if p.is_file() and p.suffix.lower() == '.shp')
        except OSError:
            QMessageBox.warning(self, 'Wczytywanie SHP', 'Nie udało się odczytać wybranego folderu.')
            return
        # Komunikat, jeśli w wybranym folderze nie ma warstw SHP.
        if not paths:
            QMessageBox.information(self, 'Wczytywanie SHP', 'W tym folderze nie ma plików .shp.')
            return
        self.import_shapes(paths)

    # Dodawanie wskazanych warstw do listy i do mapy.
    def import_shapes(self, paths):
        errors = []
        added = 0
        for path in paths:
            try:
                # Pełna ścieżka służy jako klucz zapobiegający ponownemu dodaniu tego samego pliku.
                key = 'shp:' + os.path.normcase(str(Path(path).resolve()))
                if key not in self.layer_panel.layers:
                    # Nowa warstwa trafia na górę listy.
                    self.layer_panel.upsert(key, load_shape(path), at_top=True)
                    added += 1
                self.layer_panel.set_visible(key, True)
                self.layer_panel.select(key)
            # Zbieranie błędów odczytu, żeby pokazać je razem po próbie importu.
            except (DataError, OSError) as exc:
                errors.append(str(exc))
        # Po udanym imporcie odświeżamy mapę i pokazujemy liczbę nowych warstw.
        if added:
            self.update_map_layers()
            self.tool_hint.setText(f'Wczytane warstwy SHP: {added}')
        if errors:
            QMessageBox.warning(self, 'Nie udało się wczytać części plików SHP', '\n'.join(errors))

    # Pytanie użytkownika o nazwę nowej warstwy punktowej.
    def prompt_point_layer(self):
        name, accepted = QInputDialog.getText(self, 'Nowa warstwa punktowa', 'Nazwa warstwy', text='Punkty')
        # Anulowanie lub pusta nazwa nie tworzy warstwy.
        if accepted and name.strip():
            self.add_point_layer(name.strip())

    # Utworzenie warstwy punktowej w pamięci i włączenie dodawania punktów.
    def add_point_layer(self, name):
        layer = make_point_layer(name)
        self.layer_panel.upsert(layer.id(), layer, at_top=True, editable=True)
        # Wybór nowej warstwy jako miejsca zapisu kolejnych kliknięć.
        self.layer_panel.select(layer.id())
        self.update_map_layers()
        self.layer_panel.digitize_button.setChecked(True)
        return layer

    # Zakończenie dodawania punktów po wybraniu innej warstwy.
    def point_selection_changed(self):
        if self.point_target is not None and self.layer_panel.selected_key() != self.point_target:
            # Powrót do zwykłego narzędzia mapy.
            self.use_pan()

    # Włączenie zwykłego przesuwania i wybierania obiektów.
    def use_pan(self):
        self.point_target = None
        # Wyłączenie zaznaczenia obu trybów bez wywoływania ich funkcji ponownie.
        with QSignalBlocker(self.measure_button), QSignalBlocker(self.layer_panel.digitize_button):
            self.measure_button.setChecked(False)
            self.layer_panel.digitize_button.setChecked(False)
        self.canvas.setMapTool(self.pan_tool)
        self.tool_hint.setText(PAN_HINT)
        set_tool_label(self.measure_button, MEASURE_LABEL)
        # Nieukończony pomiar ukrywamy; gotowy wynik pozostaje dostępny.
        if self.distance_tool.meters is None:
            # Pasek pomiaru pojawia się dopiero podczas używania narzędzia.
            self.measure_panel.hide()
        else:
            self.measure_hint.setText('Ostatni pomiar')

    # Włączanie i wyłączanie pomiaru dwóch punktów.
    def toggle_measure(self, active):
        if not active:
            # Powrót do zwykłego narzędzia mapy.
            self.use_pan()
            return
        self.point_target = None
        with QSignalBlocker(self.layer_panel.digitize_button):
            self.layer_panel.digitize_button.setChecked(False)
        # Kliknięcia mapy będą obsługiwane przez narzędzie pomiaru.
        self.canvas.setMapTool(self.distance_tool)
        self.canvas.setFocus()
        set_tool_label(self.measure_button, 'Zakończ pomiar')

    # Pokazanie wyniku lub instrukcji w pasku pomiaru.
    def show_measure_instruction(self, message, value='—'):
        self.measure_value.setText(value)
        self.fit_measure_value()
        self.measure_hint.setText(message)
        self.measure_panel.show()

    # Zapis wyniku z dwoma miejscami po przecinku i jednostką metrów.
    def show_measurement(self, meters):
        distance = f'{meters:,.2f}'.replace(',', ' ').replace('.', ',')
        self.show_measure_instruction('Kliknij mapę, aby rozpocząć nowy pomiar. Esc wraca do przesuwania.',
                                      f'{distance} m')

    # Dopasowanie szerokości napisu, żeby wynik się nie ucinał.
    def fit_measure_value(self):
        width = self.measure_value.fontMetrics().horizontalAdvance(self.measure_value.text())
        self.measure_value.setMinimumWidth(max(104, width + 4))

    # Usunięcie pomiaru lub rozpoczęcie go od nowa w aktywnym trybie.
    def clear_measurement(self):
        if self.canvas.mapTool() is self.distance_tool:
            self.distance_tool.restart()
        else:
            self.distance_tool.clear()
            self.measure_value.setText('—')
            # Pasek pomiaru pojawia się dopiero podczas używania narzędzia.
            self.measure_panel.hide()

    # Włączanie dodawania punktów do zaznaczonej warstwy punktowej.
    def toggle_digitize(self, active):
        key = self.layer_panel.selected_key()
        if not active or key not in self.layer_panel.point_layers:
            # Powrót do zwykłego narzędzia mapy.
            self.use_pan()
            return
        # Zapamiętanie warstwy, do której mają trafiać nowe punkty.
        self.point_target = key
        self.layer_panel.set_visible(key, True)
        with QSignalBlocker(self.measure_button):
            self.measure_button.setChecked(False)
        # Od teraz kliknięcie tworzy punkt zamiast wybierać heksagon.
        self.canvas.setMapTool(self.point_tool)
        set_tool_label(self.measure_button, MEASURE_LABEL)
        self.clear_measurement()
        self.canvas.setFocus()
        self.tool_hint.setText('Kliknij na mapie, aby dodać punkt · Esc kończy dodawanie')

    # Obsługa pojedynczego kliknięcia podczas dodawania punktów.
    def add_map_point(self, point, button):
        if button != Qt.LeftButton or self.point_target is None:
            return
        layer = self.layer_panel.layers[self.point_target]
        next_number = layer.featureCount() + 1
        # Przygotowanie nowego obiektu z polami warstwy punktowej.
        feature = QgsFeature(layer.fields())
        # Przeliczenie klikniętej pozycji na EPSG:4326 i utworzenie geometrii punktu.
        feature.setGeometry(QgsGeometry.fromPointXY(self.to_wgs84.transform(point)))
        # Nadanie kolejnego numeru i domyślnej nazwy.
        feature.setAttributes([next_number, f'Punkt {next_number}'])
        # Zapis punktu w warstwie istniejącej w pamięci aplikacji.
        ok, _ = layer.dataProvider().addFeatures([feature])
        if not ok:
            self.tool_hint.setText('Nie udało się dodać punktu.')
            return
        # Uaktualnienie zasięgu warstwy po dodaniu obiektu.
        layer.updateExtents()
        layer.triggerRepaint()
        self.canvas.refresh()
        self.tool_hint.setText(f'Dodano punkt {next_number} · kliknij ponownie lub naciśnij Esc')

    # Aktualizowanie podpisów, zakresu wyników i legendy.
    def update_values(self):
        if not self.data:
            return
        grid = self.data.grids[self.resolution]
        self.map_subtitle.setText(f'H3 {grid.resolution} · {integer(grid.count)} heksagonów · Warszawa')
        # Pokazujemy wyniki po zmianie wag albo oryginalne wartości z bazy.
        low, high = self.data.scenario_ranges.get(self.resolution, (grid.minimum, grid.maximum))
        self.range_value.setText(f'{number(low)} … {number(high)}')
        # Podpis wyjaśnia, czy używamy własnych wag.
        self.summary_caption.setText(f'Zmienione wagi: {len(self.data.overrides)}' if self.data.overrides
                                     else f'Dane z {len(self.data.weights)} kryteriów BDOT10k')
        detail = self.data.detail_limit()
        caption = str(detail).replace('.', ',')
        self.style_combo.setItemText(0, f'Szczegółowy · −{caption} … +{caption}')
        low, high = self.current_limits()
        self.legend_low.setText(number(low).rstrip('0').rstrip(','))
        self.legend_high.setText(number(high).rstrip('0').rstrip(','))
        # Położenie zera zależy od wybranego minimum i maksimum skali.
        self.legend.zero = float(-low / (high - low))
        self.legend.colors = self.iop_colors
        # Przesunięcie podpisu zera zgodnie z jego miejscem na legendzie.
        self.legend_ticks.setStretch(1, round(self.legend.zero * 1000))
        # Przesunięcie podpisu zera zgodnie z jego miejscem na legendzie.
        self.legend_ticks.setStretch(3, round((1 - self.legend.zero) * 1000))
        self.legend.update()

    # Przerysowanie warstw według wybranego zakresu i kolorów.
    def change_style(self):
        if self.data:
            self.canvas.stopRendering()
            self.data.set_style(self.style_combo.currentData(), self.custom_limits, colors=self.iop_colors)
            self.update_map_layers()
            self.update_values()

    # Pobranie aktualnego minimum i maksimum skali.
    def current_limits(self):
        return self.data.style_limits(self.style_combo.currentData(), self.custom_limits)

    # Otwarcie jednego wspólnego okna suwaków wag.
    def edit_weights(self):
        if not self.data:
            return
        if self.weights_dialog is None:
            self.weights_dialog = WeightsDialog(self.data, self)
            # Okno zostanie usunięte z pamięci po zamknięciu.
            self.weights_dialog.setAttribute(Qt.WA_DeleteOnClose)
            # Zmiana suwaka przekaże nowe wagi do obliczenia IOP.
            self.weights_dialog.weights_changed.connect(self.apply_weights)
            self.weights_dialog.finished.connect(self.release_weights_dialog)
        self.weights_dialog.show()
        self.weights_dialog.raise_()
        self.weights_dialog.activateWindow()

    # Wyczyszczenie odwołania do zamkniętego okna wag.
    def release_weights_dialog(self):
        # Miejsce na otwarte okno wag oraz stan aktualnych narzędzi mapy.
        self.weights_dialog = None

    # Zastosowanie zmian suwaków i odświeżenie mapy oraz opisu obiektu.
    def apply_weights(self, weights):
        # Pomijamy przeliczenie, gdy brak danych albo wagi się nie zmieniły.
        if self.session_user is None or not self.data or weights == self.data.overrides:
            return
        self.canvas.stopRendering()
        self.data.set_weights(weights)
        self.change_style()
        if self.inspected is not None:
            layer, feature_id = self.inspected
            self.object_panel.show_feature(layer, layer.getFeature(feature_id), self.criteria_for(layer))

    # Otwarcie okna wyboru zakresu i trzech kolorów IOP.
    def edit_style(self):
        if not self.data:
            return
        limits = self.current_limits()
        dialog = StyleDialog(limits, self.iop_colors, self)
        # Nowe ustawienia przyjmujemy dopiero po naciśnięciu Zastosuj.
        if dialog.exec() == StyleDialog.Accepted:
            self.iop_colors = dialog.colors()
            chosen_limits = dialog.limits()
            # Sama zmiana kolorów nie wymaga zmiany rodzaju skali.
            if chosen_limits != limits:
                self.custom_limits = chosen_limits
                index = self.style_combo.findData('custom')
                if index < 0:
                    # Dopisanie zakresu własnego do listy, jeśli to pierwszy taki wybór.
                    self.style_combo.addItem('Własny zakres', 'custom')
                    index = self.style_combo.findData('custom')
                with QSignalBlocker(self.style_combo):
                    self.style_combo.setCurrentIndex(index)
            self.change_style()
        # Zwolnienie zamkniętego okna po zakończeniu obsługi zdarzenia.
        dialog.deleteLater()

    # Otwarcie tabeli atrybutów dla warstwy wybranej z listy.
    def search_attributes(self):
        if not self.data:
            return
        # W wyszukiwaniu są wszystkie trzy siatki H3.
        layers = {resolution: grid.layer for resolution, grid in self.data.grids.items()}
        # Dodanie granicy, warstw SHP i punktów bez dublowania aktywnej siatki.
        layers.update((key, layer) for key, layer in self.layer_panel.layers.items() if key != 'grid')
        selected = self.layer_panel.selected_key()
        dialog = SearchDialog(layers, selected if selected in layers else self.resolution, self.data.labels, self)
        # Wybór wiersza w tabeli pozwala wskazać i przybliżyć ten obiekt na mapie.
        dialog.feature_chosen.connect(self.select_feature)
        dialog.selection_cleared.connect(self.clear_inspection)
        dialog.exec()
        # Zwolnienie zamkniętego okna po zakończeniu obsługi zdarzenia.
        dialog.deleteLater()

    # Przejście od wyniku wyszukiwania do obiektu na mapie.
    def select_feature(self, key, feature_id):
        # Numery 7, 8 i 9 wskazują siatki, pozostałe klucze inne warstwy.
        if isinstance(key, int):
            self.select_grid(key)
            key = 'grid'
        layer = self.layer_panel.layers[key]
        self.layer_panel.set_visible(key, True)
        self.show_inspected(layer, layer.getFeature(feature_id))
        self.zoom_to_object()

    # Pobranie polskich opisów kryteriów dla aktywnej siatki IOP.
    def criteria_for(self, layer):
        if self.data and layer is self.data.grids[self.resolution].layer:
            return {key: self.data.labels.get(key, key) for key in self.data.weights}
        return None

    # Wyszukanie obiektu po kliknięciu mapy.
    def inspect_at(self, x, y):
        if not self.data:
            return
        # Granicę powiatu pomijamy przy wybieraniu zawartości heksagonu.
        layers = [layer for layer in self.canvas.layers() if layer is not self.data.boundary]
        # Szukanie w widocznych warstwach zaczyna się od warstwy narysowanej najwyżej.
        results = self.identify_tool.identify(x, y, layers, QgsMapToolIdentify.TopDownStopAtFirst) if layers else []
        if results:
            layer = results[0].mLayer
            transform = QgsCoordinateTransform(self.canvas.mapSettings().destinationCrs(), layer.crs(),
                                               QgsProject.instance().transformContext())
            point = transform.transform(self.canvas.getCoordinateTransform().toMapCoordinates(x, y))
            # Punkt kliknięcia służy do wyboru najbliższego ze znalezionych obiektów.
            target = QgsGeometry.fromPointXY(point)
            # Wybór obiektu o najmniejszej odległości od klikniętego miejsca.
            result = min(results, key=lambda entry: entry.mFeature.geometry().distance(target))
            self.show_inspected(layer, result.mFeature)
        else:
            self.clear_inspection()

    # Zaznaczenie obiektu i pokazanie jego atrybutów w lewym panelu.
    def show_inspected(self, layer, feature):
        if not feature.isValid():
            self.clear_inspection()
            return
        self.clear_inspection()
        # Zapamiętanie warstwy i identyfikatora, zamiast kopii całego obiektu.
        self.inspected = layer, feature.id()
        # Zaznaczenie wybranego obiektu na mapie.
        layer.selectByIds([feature.id()])
        # Ponowny odczyt uwzględnia aktualny wzór wirtualnej kolumny IOP.
        self.object_panel.show_feature(layer, layer.getFeature(feature.id()), self.criteria_for(layer))
        # Automatyczne przejście do zakładki Obiekt.
        self.side_tabs.setCurrentWidget(self.object_panel)
        self.canvas.refresh()

    # Usunięcie zaznaczenia i wyczyszczenie podglądu atrybutów.
    def clear_inspection(self):
        if self.inspected is not None:
            layer, _ = self.inspected
            layer.removeSelection()
        self.inspected = None
        self.object_panel.clear()

    # Dopasowanie widoku mapy do aktualnie wskazanego obiektu.
    def zoom_to_object(self):
        if self.inspected is None:
            return
        layer, feature_id = self.inspected
        # Odczyt geometrii wybranego obiektu.
        geometry = layer.getFeature(feature_id).geometry()
        if geometry.isEmpty():
            self.clear_inspection()
            return
        transform = QgsCoordinateTransform(layer.crs(), self.canvas.mapSettings().destinationCrs(),
                                           QgsProject.instance().transformContext())
        # Przeliczenie geometrii na układ mapy przed ustaleniem zasięgu.
        geometry.transform(transform)
        bounds = geometry.boundingBox()
        center = bounds.center()
        # Dodanie marginesu, także gdy wybranym obiektem jest pojedynczy punkt.
        half_width = max(bounds.width() * .7, 90)
        half_height = max(bounds.height() * .7, 90)
        self.canvas.setExtent(QgsRectangle(center.x() - half_width, center.y() - half_height,
                                           center.x() + half_width, center.y() + half_height))
        self.canvas.refresh()

    # Zapis bieżącego widoku mapy i legendy do PDF.
    def save_pdf(self):
        if not self.data or not self.canvas.layers():
            return
        # Okno wyboru folderu i nazwy pliku.
        filename, _ = QFileDialog.getSaveFileName(self, 'Eksportuj widok mapy',
            str(Path.home() / 'Documents' / f'Mapa {APP_NAME}.pdf'), 'Plik PDF (*.pdf)')
        if not filename:
            return
        # Dopisanie rozszerzenia .pdf, jeśli użytkownik go pominął.
        if not filename.lower().endswith('.pdf'):
            filename += '.pdf'
        # Legenda IOP trafia do PDF wtedy, gdy warstwa siatki jest widoczna.
        limits = self.current_limits() if self.layer_panel.visible('grid') else None
        try:
            # Uruchomienie eksportu z aktualnymi granicami i kolorami.
            export_map_pdf(self.canvas, filename, iop_limits=limits, iop_colors=self.iop_colors)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, 'Eksport PDF', f'Nie udało się zapisać mapy.\n{exc}')
            return
        self.tool_hint.setText(f'Zapisano PDF: {Path(filename).name}')

    # Powrót do widoku obejmującego cały powiat.
    def full_extent(self):
        if self.data:
            self.canvas.setExtent(self.data.extent)
            self.canvas.refresh()

    # Przeliczenie położenia kursora i wyświetlenie go w lewym dolnym rogu.
    def show_coordinates(self, point):
        try:
            # Zamiana współrzędnych mapy na długość i szerokość geograficzną.
            position = self.to_wgs84.transform(point)
            self.coordinates.setText(f'Szer. {position.y():.5f}° · Dł. {position.x():.5f}° · EPSG:4326')
        except Exception:
            self.coordinates.setText('Współrzędne niedostępne')

    # Zapis ustawień i zwolnienie mapy przy zamykaniu aplikacji.
    def closeEvent(self, event):
        self.settings.setValue('theme', self.theme)
        self.settings.setValue('resolution', self.resolution)
        # Zapis zgromadzonych ustawień na dysku.
        self.settings.sync()
        # Brak aktywnego użytkownika do czasu udanego logowania.
        self.session_user = None
        if self.weights_dialog is not None:
            self.weights_dialog.close()
        self.canvas.stopRendering()
        self.canvas.setLayers([])
        # Tu będą dane po wczytaniu; None oznacza, że nic jeszcze nie wczytano.
        self.data = None
        # Przekazanie dalszego zamykania okna do Qt.
        super().closeEvent(event)
