"""Save an IOP map project in PostgreSQL, with live PostGIS layers only."""
# Generator projektu do otwarcia w QGIS; dane i sam projekt są zapisane w PostgreSQL.
from __future__ import annotations

# Biblioteki opcji uruchomienia, obliczeń i budowy adresu projektu.
import argparse
import json
import math
import os
from decimal import Decimal
from pathlib import Path
from urllib.parse import quote, urlencode

# Uruchomienie bibliotek GIS w tle, bez widocznego okna QGIS.
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

# Narzędzia tworzenia warstw, stylów, projektu i obrazu kontrolnego.
from qgis.PyQt.QtCore import QSize
from qgis.PyQt.QtGui import QColor, QImage, QPainter, QFont
from qgis.core import (
    QgsApplication, QgsCoordinateReferenceSystem,
    QgsCoordinateTransform, QgsDataSourceUri, QgsFeatureRequest, QgsFillSymbol,
    QgsLayerTreeModel,
    QgsMapRendererParallelJob, QgsMapSettings, QgsMapThemeCollection, QgsProject,
    QgsProviderRegistry, QgsReferencedRectangle, QgsVectorLayer,
    QgsWkbTypes, QgsSymbolLayer, QgsExpression, QgsExpressionContext, QgsFeature,
)

# Import stylu działa zarówno przy starcie modułu, jak i samego pliku.
if __package__:
    from .iop_style import renderer
else:
    from iop_style import renderer


# Przygotowanie kompletnego projektu mapy IOP.
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    # Parametry połączenia oraz nazwa miejsca zapisu projektu.
    parser.add_argument('--host', default='localhost')
    parser.add_argument('--port', default='5434')
    parser.add_argument('--database', default='psip')
    parser.add_argument('--user', default='psip')
    parser.add_argument('--project-schema', default='qgis')
    parser.add_argument('--project-name', default='IOP_Warszawa_H3_7_8_9')
    parser.add_argument('--preview-dir', type=Path)
    args = parser.parse_args()
    # Hasło pochodzi ze zmiennej procesu.
    password = os.environ['PGPASSWORD']
    # Inicjalizacja QGIS bez otwierania programu okienkowego.
    app = QgsApplication([], False)
    app.initQgis()
    # Utworzenie projektu i ustawienie układu mapy.
    project = QgsProject.instance()
    project.setTitle('Warszawa — IOP H3 7, 8, 9 — czerwony, biały, zielony — PostgreSQL')
    crs = QgsCoordinateReferenceSystem('EPSG:3857')
    project.setCrs(crs)
    project.setBackgroundColor(QColor('white'))

    # Wspólny odczyt wskazanej tabeli lub widoku z bazy.
    def layer(table, name, schema='viz', srid=3857):
        uri = QgsDataSourceUri()
        # Adres serwera i dane logowania do PostgreSQL.
        uri.setConnection(args.host, args.port, args.database, args.user, password)
        # Wskazanie schematu, tabeli, geometrii i identyfikatora obiektu.
        uri.setDataSource(schema, table, 'geom', '', 'id')
        uri.setSrid(str(srid))
        uri.setWkbType(QgsWkbTypes.MultiPolygon)
        # Tworzenie warstwy połączenia PostgreSQL.
        result = QgsVectorLayer(uri.uri(False), name, 'postgres')
        # Kontrola źródła danych i oczekiwanego układu.
        if not result.isValid() or result.crs().authid() != f'EPSG:{srid}':
            raise RuntimeError(f'Invalid PostgreSQL layer {schema}.{table}')
        return result

    # Korzeń listy warstw projektu.
    root = project.layerTreeRoot()
    # Osobna grupa dla skali pełnej.
    full = root.addGroup('IOP | skala −1…+1 | 0=biały | krok 0,01')
    # Druga grupa dla skali szczegółowej.
    detail = root.addGroup('IOP | szczegóły | wspólna skala z zakresu danych')
    # Dwa zestawy warstw korzystają z tych samych danych, ale innych stylów.
    layers = {'full': {}, 'detail': {}}
    summary = {}
    minimum, maximum = math.inf, -math.inf
    # Przygotowanie każdej z trzech rozdzielczości.
    for resolution in (7, 8, 9):
        item = layer(f'iop_h3_{resolution}', f'H3 {resolution} — IOP — PostgreSQL')
        # Do sprawdzenia zakresu potrzebna jest sama kolumna IOP.
        request = QgsFeatureRequest().setSubsetOfAttributes(['iop'], item.fields()).setFlags(QgsFeatureRequest.NoGeometry)
        values = [float(feature['iop']) for feature in item.getFeatures(request)]
        # Każdy wynik musi być skończoną liczbą z przedziału -1..1.
        if not values or any(not math.isfinite(v) or not -1 <= v <= 1 for v in values):
            raise RuntimeError(f'Invalid IOP values: H3 {resolution}')
        minimum, maximum = min(minimum, min(values)), max(maximum, max(values))
        # Zapamiętanie liczby obiektów i zakresu do raportu.
        summary[resolution] = {'rows': len(values), 'min': min(values), 'max': max(values)}
        # Pełna skala ma 200 przedziałów, czyli krok 0,01.
        item.setRenderer(renderer(Decimal('-1'), Decimal('1'), 200))
        layers['full'][resolution] = item
    # Wspólna granica szczegółów obejmuje wyniki wszystkich siatek.
    detail_limit = max(Decimal('0.01'), Decimal(str(math.ceil(max(abs(minimum), abs(maximum)) * 100) / 100)))
    detail_lower, detail_upper = -detail_limit, detail_limit
    # Liczba klas dla kroku 0,005.
    detail_classes = int((detail_upper - detail_lower) / Decimal('0.005'))
    detail.setName(f'IOP | szczegóły {detail_lower}…+{detail_upper} | 0=biały | krok 0,005')
    # Przygotowanie każdej z trzech rozdzielczości.
    for resolution in (7, 8, 9):
        # Dodatkowa warstwa z tą samą tabelą źródłową do widoku szczegółowego.
        layers['detail'][resolution] = layer(f'iop_h3_{resolution}', f'H3 {resolution} — IOP — PostgreSQL')
        layers['detail'][resolution].setRenderer(renderer(detail_lower, detail_upper, detail_classes))
    # Dodawanie obu zestawów do właściwych grup projektu.
    for mode, group in [('full', full), ('detail', detail)]:
        # Przygotowanie każdej z trzech rozdzielczości.
        for resolution in (7, 8, 9):
            item = layers[mode][resolution]
            # Czytelne podpisy pól nie zmieniają nazw kolumn w bazie.
            # Czytelne podpisy pól nie zmieniają ich prawdziwych nazw w bazie.
            for field in item.fields():
                name = field.name()
                # Kolumny normalizacji dostają opis zakresu 0..1.
                if name.endswith('_norm'):
                    alias = name[:-5].upper() + ' — normalizacja [0,1]'
                # Kolumny wag dostają opis zakresu -1..1.
                elif name.endswith('_waga'):
                    alias = name[:-5].upper() + ' — waga [−1,1]'
                # Surowe miary mają jednostkę wynikającą z typu geometrii.
                elif name.endswith(('_a', '_l', '_p')):
                    alias = name.upper() + ' [' + {'a': 'm²', 'l': 'm', 'p': 'liczba'}[name[-1]] + ']'
                elif name == 'iop':
                    alias = 'IOP — współczynnik przejezdności'
                else:
                    continue
                item.setFieldAlias(item.fields().indexFromName(name), alias)
            # Właściwość rozróżnia pełny i szczegółowy styl po zapisaniu projektu.
            item.setCustomProperty('iop_display_scale', mode)
            project.addMapLayer(item, False)
            node = group.addLayer(item)
            # W każdej grupie początkowo wybrana jest rozdzielczość H3 8.
            node.setItemVisibilityChecked(resolution == 8)
            node.setExpanded(False)
        # W grupie można wyświetlać jedną siatkę naraz.
        group.setIsMutuallyExclusive(True, 1)

    # Odczyt granicy Warszawy.
    boundary = layer('powiat', 'Granica Warszawy — PostgreSQL', 'grid', 2180)
    # Sam obrys granicy bez zasłaniania heksagonów wypełnieniem.
    boundary.renderer().setSymbol(QgsFillSymbol.createSimple({
        'style': 'no', 'outline_color': '#4d4d4d', 'outline_width': '0.3',
    }))
    project.addMapLayer(boundary, False)
    # Umieszczenie obrysu nad siatkami.
    root.insertLayer(0, boundary).setExpanded(False)
    # Przeliczenie zasięgu powiatu na układ wyświetlania.
    extent = QgsCoordinateTransform(boundary.crs(), crs, project.transformContext()).transformBoundingBox(boundary.extent())
    # Margines wokół powiatu przy pierwszym otwarciu.
    extent.scale(1.08)
    project.viewSettings().setDefaultViewExtent(QgsReferencedRectangle(extent, crs))
    model = QgsLayerTreeModel(root)

    # Pomocnicze ustawienie widocznej skali i rozdzielczości.
    def select(mode, resolution):
        for name, group in [('full', full), ('detail', detail)]:
            for r, item in layers[name].items():
                root.findLayer(item.id()).setItemVisibilityChecked(r == resolution)
            # Zaznaczenie dziecka może włączyć rodzica, dlatego stan grupy ustawiamy na końcu.
            group.setItemVisibilityChecked(name == mode)

    # Zapisanie sześciu gotowych widoków, po trzy na każdy rodzaj skali.
    for mode, scale_name in [('full', 'skala −1…+1'), ('detail', 'szczegóły')]:
        # Przygotowanie każdej z trzech rozdzielczości.
        for resolution in (7, 8, 9):
            select(mode, resolution)
            project.mapThemeCollection().insert(f'H3 {resolution} | {scale_name}',
                QgsMapThemeCollection.createThemeFromCurrentState(root, model))
    # Domyślny widok po otwarciu projektu.
    select('detail', 8)
    full.setExpanded(False)
    detail.setExpanded(True)

    # W PostgreSQL zapisujemy także sam projekt z ustawieniami mapy.
    # Przygotowanie połączenia do zapisania samej konfiguracji projektu w bazie.
    connection_uri = QgsDataSourceUri()
    connection_uri.setConnection(args.host, args.port, args.database, args.user, password)
    connection = QgsProviderRegistry.instance().providerMetadata('postgres').createConnection(connection_uri.uri(False), {})
    # Zabezpieczenie nazwy schematu przed nieprawidłowym wstawieniem do SQL.
    schema = '"' + args.project_schema.replace('"', '""') + '"'
    connection.executeSql(f'CREATE SCHEMA IF NOT EXISTS {schema}')
    # Zakodowanie parametrów identyfikujących projekt w adresie.
    query = urlencode({'dbname': args.database, 'schema': args.project_schema, 'project': args.project_name})
    # Adres zapisu projektu zawiera połączenie; nie należy go ujawniać w logach.
    storage_uri = f'postgresql://{quote(args.user, safe="")}:{quote(password, safe="")}@{args.host}:{args.port}?{query}'
    # Zapis projektu obejmuje ustawienia mapy, warstw i stylów.
    if not project.write(storage_uri):
        raise RuntimeError('Cannot save QGIS project in PostgreSQL')

    # Sprawdzenie zapisanych źródeł i stylów przez ponowny odczyt projektu.
    # Odczyt projektu od nowa pozwala sprawdzić rzeczywiście zapisaną wersję.
    project.clear()
    if not project.read(storage_uri):
        raise RuntimeError('Cannot reload QGIS project from PostgreSQL')
    # Po odczycie oczekujemy sześciu warstw H3, czyli dwóch stylów razy trzy siatki.
    restored = [l for l in project.mapLayers().values() if l.name().startswith('H3 ')]
    if len(restored) != 6:
        raise RuntimeError('Incomplete stored project')
    # Każda warstwa ma nadal czytać PostgreSQL bez lokalnej kopii danych.
    for item in project.mapLayers().values():
        if not item.isValid() or item.providerType() != 'postgres':
            raise RuntimeError('Project must contain only live PostgreSQL layers')
    for item in restored:
        ranges = item.renderer().ranges()
        mode = item.customProperty('iop_display_scale')
        # Oczekiwana liczba klas i granice zależą od rodzaju skali.
        expected = (-1., 1., 200) if mode == 'full' else (float(detail_lower), float(detail_upper), detail_classes)
        if (ranges[0].lowerValue(), ranges[-1].upperValue(), len(ranges)) != expected:
            raise RuntimeError('Stored classification changed')
        # Kontrola kolorów krańcowych po ponownym otwarciu.
        if ranges[0].symbol().color().name() != '#ff0000' or ranges[-1].symbol().color().name() != '#008000':
            raise RuntimeError('Stored endpoint colors changed')
        if item.renderer().sourceColorRamp().color(0.5).name() != '#ffffff':
            raise RuntimeError('The zero color anchor must be white')
        # Sztuczny obiekt z IOP równym zero służy do kontroli koloru białego.
        zero = QgsFeature(item.fields())
        zero['iop'] = 0.0
        # Przygotowanie danych, na których wykona się wyrażenie koloru.
        context = QgsExpressionContext()
        context.setFields(item.fields())
        context.setFeature(zero)
        # Sprawdzenie klas obejmujących dokładnie zero.
        touching_zero = [r for r in ranges if r.lowerValue() <= 0 <= r.upperValue()]
        for interval in touching_zero:
            prop = interval.symbol().symbolLayer(0).dataDefinedProperties().property(QgsSymbolLayer.PropertyFillColor)
            if not prop.isActive() or QgsExpression(prop.expressionString()).evaluate(context) != '#ffffff':
                raise RuntimeError('An IOP of exactly zero must render white')
        # Kontrola, czy przedziały skali mają jednakową szerokość.
        step = (expected[1] - expected[0]) / expected[2]
        if any(abs(r.upperValue() - r.lowerValue() - step) > 1e-12 for r in ranges):
            raise RuntimeError('Intervals are not equal')
    # Sprawdzenie początkowo widocznej siatki H3 8.
    visible_maps = [l for l in restored if project.layerTreeRoot().findLayer(l.id()).isVisible()]
    if len(visible_maps) != 1 or not visible_maps[0].name().startswith('H3 8 ') or visible_maps[0].customProperty('iop_display_scale') != 'detail':
        raise RuntimeError('Default view must show H3 8 with the detailed scale')

    # Opcjonalne przygotowanie obrazu porównawczego obu skal.
    if args.preview_dir:
        args.preview_dir.mkdir(parents=True, exist_ok=True)
        # Obraz kontrolny rysujemy z tych samych warstw PostgreSQL.
        # Duży obraz pomieści sześć widoków obok siebie.
        sheet = QImage(1800, 1240, QImage.Format_ARGB32)
        sheet.fill(QColor('white'))
        images = []
        # Wybór tej samej granicy dla wszystkich widoków kontrolnych.
        bound = next(l for l in project.mapLayers().values() if l.name().startswith('Granica'))
        # Wiersze obrazu odpowiadają skalom, a kolumny rozdzielczościom.
        for row, mode in enumerate(('full', 'detail')):
            for col, resolution in enumerate((7, 8, 9)):
                item = next(l for l in restored if l.name().startswith(f'H3 {resolution} ') and l.customProperty('iop_display_scale') == mode)
                # Ustawienie warstw, zasięgu, tła i rozmiaru pojedynczej mapki.
                settings = QgsMapSettings()
                settings.setLayers([bound, item])
                settings.setDestinationCrs(crs)
                settings.setExtent(extent)
                settings.setOutputSize(QSize(600, 560))
                settings.setBackgroundColor(QColor('white'))
                # Narysowanie mapy w tle i oczekiwanie na zakończenie.
                job = QgsMapRendererParallelJob(settings)
                job.start()
                job.waitForFinished()
                # Błąd rysowania przerywa tworzenie obrazu kontrolnego.
                if job.errors():
                    raise RuntimeError(str(job.errors()))
                text = f'H3 {resolution} | ' + ('skala -1 do +1, krok 0,01' if mode == 'full' else f'szczegóły {detail_lower} do {detail_upper}')
                # Zachowanie gotowego obrazu wraz z podpisem.
                images.append((row, col, job.renderedImage(), text))
        # Łączenie sześciu mapek na jednym arkuszu.
        painter = QPainter(sheet)
        font = QFont('Arial')
        font.setPixelSize(18)
        painter.setFont(font)
        painter.setPen(QColor('#222222'))
        # Wstawienie każdej mapki i jej podpisu w odpowiednie miejsce.
        for row, col, rendered, label in images:
            painter.drawImage(col * 600, row * 620 + 40, rendered)
            painter.drawText(col * 600 + 20, row * 620 + 28, label)
        painter.end()
        # Zapis arkusza jako obrazu PNG.
        if not sheet.save(str(args.preview_dir / 'IOP_H3_porownanie.png')):
            raise RuntimeError('Cannot save diagnostic rendering')
    # Raport zawiera sprawdzone zakresy, liczbę obiektów i wynik ponownego odczytu.
    print(json.dumps({'project_storage': 'PostgreSQL', 'project_schema': args.project_schema,
        'project_name': args.project_name, 'data_provider': 'postgres', 'host': args.host,
        'port': args.port, 'crs': project.crs().authid(), 'layers': summary,
        'main_scale': {'min': -1, 'max': 1, 'classes': 200, 'interval': .01},
        'detail_scale': {'min': str(detail_lower), 'max': str(detail_upper), 'classes': detail_classes, 'interval': .005},
        'color_anchors': {'negative': '#ff0000', 'zero': '#ffffff', 'positive': '#008000'},
        'default_view': 'H3 8 | detailed scale', 'exact_zero_color_verified': True,
        'round_trip_validation': True}, ensure_ascii=False, indent=2))


# Start generatora projektu po bezpośrednim wywołaniu.
if __name__ == '__main__':
    main()
