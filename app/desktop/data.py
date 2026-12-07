"""Read the existing H3 results directly from PostGIS, without exporting data."""
# Biblioteki do ustawień połączenia, liczb dziesiętnych i odczytu konfiguracji.
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_CEILING
import json
import os
import socket
from pathlib import Path

# Klasy QGIS do odczytu warstw PostgreSQL i przeliczania współrzędnych.
from qgis.PyQt.QtCore import QSettings, QVariant
from qgis.core import (
    QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsDataSourceUri,
    QgsFeatureRequest, QgsField, QgsFillSymbol, QgsProject, QgsVectorLayer, QgsWkbTypes,
)
from python.iop_style import DEFAULT_IOP_COLORS, custom_renderer, renderer

# Nazwa kolumny IOP przeliczanej w pamięci po zmianie suwaków.
SCENARIO_FIELD = 'iop_scenariusz'


class DataError(RuntimeError):
    """A connection/data error with a message that never contains credentials."""


# Zestaw ustawień połączenia, którego zwykły wydruk nie ujawnia hasła.
@dataclass(repr=False)
# Dane potrzebne do połączenia z PostgreSQL.
class DatabaseConfig:
    host: str
    port: str
    database: str
    user: str
    password: str = field(repr=False)

    @classmethod
    # Odczyt połączenia z profilu QGIS lub ze zmiennych uruchomieniowych.
    def from_environment(cls):
        # Ścieżka do ustawień domyślnego profilu QGIS na tym komputerze.
        profile = Path(os.environ.get('APPDATA', Path.home() / 'AppData/Roaming')) / 'QGIS/QGIS3/profiles/default/QGIS/QGIS3.ini'
        settings = QSettings(str(profile), QSettings.IniFormat)
        # Wskazanie zapisanego połączenia środowiska env-test.
        prefix = 'PostgreSQL/connections/[PSIP] env-test/'
        # Zmienna procesu ma pierwszeństwo przed wartością zapisaną w profilu.
        def value(name, default=''):
            return str(os.environ.get('PSIP_DB_' + name.upper()) or settings.value(prefix + name, default) or default)
        # Odczyt hasła z ustawień, a nie z jawnego wpisu w kodzie.
        password = os.environ.get('PSIP_DB_PASSWORD') or os.environ.get('PGPASSWORD') or str(settings.value(prefix + 'password', '') or '')
        # Brak hasła przerywa ładowanie z czytelnym komunikatem.
        if not password:
            raise DataError('Brakuje hasła do bazy. Ustaw PSIP_DB_PASSWORD albo zapisz hasło połączenia [PSIP] env-test w QGIS.')
        return cls(value('host', 'localhost'), value('port', '5434'), value('database', 'psip'), value('username', 'psip'), password)

    # Budowanie opisu źródła warstwy, z którego skorzysta QGIS.
    def uri(self, schema, table, srid):
        uri = QgsDataSourceUri()
        uri.setConnection(self.host, self.port, self.database, self.user, self.password)
        # Wskazanie schematu, tabeli, kolumny geometrii i identyfikatora obiektu.
        uri.setDataSource(schema, table, 'geom', '', 'id')
        # Zapisanie układu współrzędnych oraz rodzaju geometrii.
        uri.setSrid(str(srid))
        uri.setWkbType(QgsWkbTypes.MultiPolygon)
        return uri.uri(False)


@dataclass
# Opis jednej siatki: rozdzielczość, warstwa, liczba obiektów i zakres IOP.
class Grid:
    resolution: int
    layer: QgsVectorLayer
    count: int
    minimum: float
    maximum: float


# Odczyt tylko podanych atrybutów, żeby nie pobierać zbędnej geometrii.
def _attribute_request(layer, column_names):
    return QgsFeatureRequest().setFlags(QgsFeatureRequest.NoGeometry).setSubsetOfAttributes(column_names, layer.fields())


# Wyznaczenie granicy skali obejmującej największą wartość bezwzględną IOP.
def _rounded_detail_limit(ranges):
    largest = max(abs(value) for bounds in ranges for value in bounds)
    # Zaokrąglanie granicy w górę do 0,01, z minimum równym 0,01.
    step = Decimal('0.01')
    return max(step, Decimal(str(largest)).quantize(step, rounding=ROUND_CEILING))


# Wczytane warstwy i ustawienia analizy dla bieżącego okna aplikacji.
class MapData:
    """Own all layers for this application; never open or modify a QGIS project."""
    def __init__(self):
        # Początkowo nie ma jeszcze pobranych siatek ani granicy powiatu.
        self.grids = {}
        self.boundary = None
        self.limit = Decimal('0.07')
        # Mapa jest rysowana w EPSG:3857.
        self.crs = QgsCoordinateReferenceSystem('EPSG:3857')
        self.extent = None
        # Wagi bazowe i ich opisy są oddzielone od zmian wykonanych suwakami.
        self.weights = {}
        self.labels = {}
        # Zapamiętanie tylko wag różniących się od wartości bazowych.
        self.overrides = {}
        self.scenario_ranges = {}

    # Wczytanie siatek H3, wag i granicy Warszawy z PostgreSQL.
    def load(self):
        config = DatabaseConfig.from_environment()
        try:
            # Krótkie sprawdzenie, czy serwer bazy odpowiada na swoim porcie.
            with socket.create_connection((config.host, int(config.port)), timeout=3):
                pass
        except (OSError, ValueError):
            raise DataError(f'Baza env-test nie odpowiada na porcie {config.port}. Uruchom Docker Desktop i kontener remote-db-env-test-postgis-1, następnie spróbuj ponownie.') from None
        # Ograniczenie czasu oczekiwania na właściwe połączenie PostgreSQL.
        os.environ.setdefault('PGCONNECT_TIMEOUT', '5')
        # Odczyt trzech oddzielnych siatek H3 7, H3 8 i H3 9.
        grids = {resolution: self._read_grid(config, resolution) for resolution in (7, 8, 9)}
        # Z pliku konfiguracji pobieramy polskie opisy kryteriów.
        config_path = Path(__file__).resolve().parents[1] / 'config/iop_weights.json'
        groups = json.loads(config_path.read_text(encoding='utf-8'))['criteria']
        self.labels = {column: group['label'] for group in groups for column in group['columns']}
        # Sprawdzenie, czy każda siatka ma ten sam zestaw wag.
        for grid in grids.values():
            layer = grid.layer
            weights = self._read_weights(layer)
            if self.weights and weights != self.weights:
                raise DataError('Siatki mają różne zestawy wag. Sprawdź wyniki IOP w bazie.')
            self.weights = weights
            # Kolumna wirtualna pozwala zmieniać IOP na mapie bez zapisywania zmian w bazie.
            layer.addExpressionField('"iop"', QgsField(SCENARIO_FIELD, QVariant.Double))
        # Wczytanie granicy powiatu przechowywanej w układzie EPSG:2180.
        boundary = QgsVectorLayer(config.uri('grid', 'powiat', 2180), 'Granica Warszawy', 'postgres')
        if not boundary.isValid():
            raise DataError('Nie udało się odczytać granicy Warszawy z bazy.')
        # Dobranie wspólnej skali szczegółowej na podstawie wszystkich siatek.
        limit = _rounded_detail_limit((grid.minimum, grid.maximum) for grid in grids.values())
        self.grids, self.boundary, self.limit = grids, boundary, limit
        # Na początek ustawiamy skalę szczegółową i kolor obrysu granicy.
        self.set_style('detail')
        self.set_boundary_color('#50645a')
        # Przeliczenie zasięgu granicy na układ mapy.
        transform = QgsCoordinateTransform(boundary.crs(), self.crs, QgsProject.instance().transformContext())
        self.extent = transform.transformBoundingBox(boundary.extent())
        # Dodanie małego marginesu, żeby cała Warszawa mieściła się w widoku.
        self.extent.scale(1.12)

    @staticmethod
    # Odczyt jednej siatki wraz z kontrolą jej zawartości.
    def _read_grid(config, resolution):
        layer = QgsVectorLayer(config.uri('viz', f'iop_h3_{resolution}', 3857), f'H3 {resolution} — IOP', 'postgres')
        if not layer.isValid():
            raise DataError(f'Nie udało się odczytać H3 {resolution}. Sprawdź, czy Docker i baza env-test na porcie {config.port} działają.')
        # Wyszukanie kolumny IOP i sprawdzenie liczby heksagonów.
        index = layer.fields().indexFromName('iop')
        count = layer.featureCount()
        if index < 0 or count <= 0:
            raise DataError(f'Warstwa H3 {resolution} nie zawiera wyników IOP.')
        # Warstwa do wyświetlania ma być już w EPSG:3857.
        if layer.crs().authid() != 'EPSG:3857':
            raise DataError('Nieoczekiwany układ warstwy mapowej.')
        return Grid(resolution, layer, count, float(layer.minimumValue(index)), float(layer.maximumValue(index)))

    @staticmethod
    # Odczyt wag zapisanych przy kolumnach poszczególnych kryteriów.
    def _read_weights(layer):
        names = layer.fields().names()
        # Kolumny z końcówką _norm wskazują kryteria po normalizacji.
        columns = [name.removesuffix('_norm') for name in names if name.endswith('_norm')]
        # Każdej normalizacji musi odpowiadać kolumna z końcówką _waga.
        weight_fields = [column + '_waga' for column in columns]
        if not columns or any(name not in names for name in weight_fields):
            raise DataError('Warstwa nie zawiera pełnego zestawu wag i normalizacji.')
        # Wagi są stałe w całej siatce, więc wystarczy odczytać jeden obiekt.
        example = next(layer.getFeatures(_attribute_request(layer, weight_fields).setLimit(1)), None)
        if example is None:
            raise DataError('Nie można odczytać wag z PostgreSQL.')
        return {column: float(example[field]) for column, field in zip(columns, weight_fields)}

    # Zwrócenie granic skali: własnej, pełnej albo szczegółowej.
    def style_limits(self, mode, custom=None):
        if mode == 'custom' and custom is not None:
            return custom
        limit = Decimal('1') if mode == 'full' else self.detail_limit()
        return -limit, limit

    # Przypisanie wybranych kolorów i przedziałów do wszystkich trzech siatek.
    def set_style(self, mode, custom=None, *, colors=DEFAULT_IOP_COLORS):
        lower, upper = self.style_limits(mode, custom)
        if mode == 'custom' and custom is not None:
            style = custom_renderer(lower, upper, SCENARIO_FIELD, colors=colors)
        else:
            # Zaokrąglanie granicy w górę do 0,01, z minimum równym 0,01.
            step = Decimal('0.01') if mode == 'full' else Decimal('0.005')
            # Liczba przedziałów wynika z szerokości skali i przyjętego kroku.
            classes = int((upper - lower) / step)
            style = renderer(lower, upper, classes, SCENARIO_FIELD, colors=colors)
        for grid in self.grids.values():
            # Każda warstwa dostaje własną kopię tego samego stylu.
            grid.layer.setRenderer(style.clone())
            grid.layer.triggerRepaint()
        return lower, upper

    # Skala szczegółowa uwzględnia wyniki po zmianie wag, jeśli takie zmiany są.
    def detail_limit(self):
        if not self.scenario_ranges:
            return self.limit
        return _rounded_detail_limit(self.scenario_ranges.values())

    # Przeliczenie wyniku IOP w pamięci według nowych ustawień suwaków.
    def set_weights(self, overrides):
        # Sprawdzenie nazw kryteriów i dozwolonego zakresu wag od -1 do 1.
        if any(column not in self.weights or not -1 <= value <= 1 for column, value in overrides.items()):
            raise ValueError('Każda waga musi należeć do przedziału [−1, +1].')
        # Zapamiętanie tylko wag różniących się od wartości bazowych.
        self.overrides = {column: value for column, value in overrides.items() if value != self.weights[column]}
        # Dla zmienionych kryteriów liczymy normalizacja razy różnica nowej i starej wagi.
        terms = [f'"{column}_norm" * ({value:.8f} - "{column}_waga")' for column, value in self.overrides.items()]
        # Punktem wyjścia jest gotowy IOP odczytany z bazy.
        expression = '"iop"'
        if terms:
            # Dodanie sumy poprawek podzielonej przez liczbę wszystkich kryteriów.
            expression += f' + ({" + ".join(terms)}) / {len(self.weights)}'
        # Usunięcie starego zakresu wyników sprzed zmiany wag.
        self.scenario_ranges.clear()
        for resolution, grid in self.grids.items():
            layer = grid.layer
            # Podmiana wzoru w kolumnie wirtualnej, bez zmiany tabel PostgreSQL.
            layer.updateExpressionField(layer.fields().indexFromName(SCENARIO_FIELD), expression)
            if terms:
                request = _attribute_request(layer, [SCENARIO_FIELD])
                # Sprawdzenie najmniejszego i największego IOP po przeliczeniu.
                values = [float(feature[SCENARIO_FIELD]) for feature in layer.getFeatures(request)]
                self.scenario_ranges[resolution] = min(values), max(values)
            layer.triggerRepaint()

    # Zmiana koloru samego obrysu granicy, bez wypełniania powiatu.
    def set_boundary_color(self, color):
        if self.boundary:
            self.boundary.renderer().setSymbol(QgsFillSymbol.createSimple({
                'style': 'no', 'outline_color': color, 'outline_width': '0.35',
            }))
            self.boundary.triggerRepaint()

    # Zestawienie liczby heksagonów, zakresów IOP i źródła danych do kontroli.
    def report(self):
        return {'source': 'PostgreSQL / env-test', 'map_crs': self.crs.authid(),
                'detail_limit': str(self.limit), 'layers': [
                    {'resolution': g.resolution, 'provider': g.layer.providerType(), 'rows': g.count,
                     'minimum': g.minimum, 'maximum': g.maximum, 'fields': len(g.layer.fields())}
                    for g in self.grids.values()]}
