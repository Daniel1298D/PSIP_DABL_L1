"""Download official Warsaw BDOT10K and atomically import all classes in EPSG:2180."""
# Biblioteki pobierania archiwum, odczytu GML i zapisu do PostGIS.
import argparse
import hashlib
import json
import re
import urllib.request
import zipfile
from pathlib import Path

from osgeo import gdal, ogr, osr
from psycopg import sql

from python.bdot_common import connect, log

# Oficjalna paczka BDOT10K dla Warszawy, kod powiatu 1465.
SOURCE_URL = 'https://opendata.geoportal.gov.pl/bdot10k/schemat2021/14/1465_GML.zip'


# Pobranie archiwum, jeśli nie jest już zapisane w pamięci podręcznej.
def download(path):
    # Przygotowanie folderu na pobrane dane.
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        # Nieukończone pobranie ma osobną nazwę pliku.
        temporary = path.with_suffix('.download')
        # Otwieramy połączenie do źródła i plik docelowy.
        with urllib.request.urlopen(SOURCE_URL, timeout=120) as response, temporary.open('wb') as output:
            # Czytanie paczki porcjami po około 1 MB.
            while chunk := response.read(1024*1024):
                output.write(chunk)
        with zipfile.ZipFile(temporary) as archive:
            # Kontrola spójności ZIP przed przyjęciem pobrania.
            if archive.testzip():
                raise ValueError('Downloaded archive failed CRC validation')
        # Dopiero poprawne archiwum dostaje końcową nazwę.
        temporary.replace(path)
    return path


# Import wszystkich klas BDOT10K do schematu bdot.
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    # Można podać inne miejsce przechowywania archiwum.
    parser.add_argument('--archive', type=Path, default=Path('/cache/1465_GML.zip'))
    args = parser.parse_args()
    path = download(args.archive).resolve()
    # SHA256 pozwala później rozpoznać dokładną wersję użytej paczki.
    checksum = hashlib.sha256(path.read_bytes()).hexdigest()
    gdal.UseExceptions()
    ogr.UseExceptions()
    # Odczyt GML bez rozwiązywania odsyłaczy do innych elementów.
    gdal.SetConfigOption('GML_SKIP_RESOLVE_ELEMS', 'ALL')
    # Przygotowanie EPSG:2180 jako wspólnego układu wszystkich tabel BDOT.
    target = osr.SpatialReference()
    target.ImportFromEPSG(2180)
    target.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    # Wyszukanie plików klas powierzchniowych, liniowych i punktowych w ZIP.
    with zipfile.ZipFile(path) as archive:
        members = sorted(n for n in archive.namelist()
                         if re.search(r'__OT_[A-Z0-9]+_[ALP]\.xml$', n))
    # Pusta lista oznacza, że paczka nie zawiera oczekiwanych danych.
    if not members:
        raise ValueError('No BDOT class files found in archive')
    # Cały import odbywa się w jednej transakcji.
    with connect() as conn:
        with conn.cursor() as cur:
            # Blokada zapobiega równoczesnemu importowi i agregacji tych samych danych.
            cur.execute('SELECT pg_advisory_xact_lock(72480124)')
            cur.execute('CREATE SCHEMA IF NOT EXISTS bdot')
            # Katalog przechowuje nazwy klas, jednostki, liczby obiektów i informacje o źródle.
            cur.execute('''CREATE TABLE IF NOT EXISTS bdot.layer_catalog (
                layer_name text PRIMARY KEY, metric_column text UNIQUE NOT NULL,
                dimension integer NOT NULL, unit text NOT NULL, source_count bigint NOT NULL,
                invalid_repaired bigint NOT NULL, empty_count bigint NOT NULL,
                source_url text NOT NULL, sha256 text NOT NULL, loaded_at timestamptz NOT NULL DEFAULT now())''')
            # Oddzielny import dla każdej klasy znalezionej w paczce.
            for member in members:
                # Wyodrębnienie nazwy klasy z nazwy pliku GML.
                name = re.search(r'__(OT_[A-Z0-9]+_[ALP])\.xml$', member).group(1).lower()
                # A oznacza poligony, L linie, a P punkty; PostGIS używa dla nich kodów 3, 2, 1.
                dimension = {'a':3, 'l':2, 'p':1}[name[-1]]
                unit = {3:'m2', 2:'m', 1:'count'}[dimension]
                # Bezpieczne wstawienie nazwy schematu i tabeli do zapytania SQL.
                table = sql.Identifier('bdot', name)
                # Każda klasa ma własną tabelę geometrii i oryginalnych atrybutów.
                cur.execute(sql.SQL('''CREATE TABLE IF NOT EXISTS {} (
                    feature_id bigint PRIMARY KEY, source_id text,
                    attributes jsonb NOT NULL, geom geometry(Geometry,2180) NOT NULL)''').format(table))
                # Usunięcie poprzedniej wersji tej klasy w ramach bieżącej transakcji.
                cur.execute(sql.SQL('DELETE FROM {}').format(table))
                # Odczyt GML bez wypakowywania całego ZIP na dysk.
                dataset = ogr.Open(f'/vsizip/{path}/{member}')
                if dataset is None:
                    raise ValueError(f'Cannot parse {member}')
                count = 0
                if dataset.GetLayerCount():
                    layer = dataset.GetLayer(0)
                    # Sprawdzenie układu zapisanej geometrii.
                    source = layer.GetSpatialRef()
                    if source is None:
                        raise ValueError(f'Missing CRS for {name}')
                    source = source.Clone()
                    source.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
                    # Przygotowanie przeliczenia źródłowego układu na EPSG:2180.
                    transform = osr.CoordinateTransformation(source, target)
                    # Szybki seryjny zapis obiektów metodą COPY.
                    with cur.copy(sql.SQL('COPY {} (feature_id,source_id,attributes,geom) FROM STDIN').format(table)) as copy:
                        # Przejście przez obiekty jednej klasy.
                        for feature in layer:
                            geometry = feature.GetGeometryRef()
                            if geometry is None:
                                raise ValueError(f'Missing geometry in {name}')
                            # Kopia geometrii przed przeliczeniem współrzędnych.
                            geometry = geometry.Clone()
                            geometry.Transform(transform)
                            # Usunięcie trzeciej współrzędnej z geometrii do analiz dwuwymiarowych.
                            geometry.FlattenTo2D()
                            # Zachowanie oryginalnych atrybutów obiektu jako JSON.
                            attributes = feature.items()
                            count += 1
                            # Zapis numeru, identyfikatora źródłowego, atrybutów i geometrii.
                            copy.write_row((count, attributes.get('gml_id'),
                                            json.dumps(attributes, ensure_ascii=False, default=str),
                                            'SRID=2180;' + geometry.ExportToWkt()))
                cur.execute(sql.SQL('SELECT count(*) FROM {} WHERE NOT ST_IsValid(geom)').format(table))
                # Liczba geometrii wymagających naprawy przed dalszą analizą.
                repaired = cur.fetchone()[0]
                # Naprawa geometrii i zachowanie części właściwego typu.
                cur.execute(sql.SQL('''UPDATE {} SET geom=ST_Multi(ST_CollectionExtract(ST_MakeValid(geom),%s))''').format(table), (dimension,))
                cur.execute(sql.SQL('SELECT count(*) FROM {} WHERE ST_IsEmpty(geom)').format(table))
                # Liczba geometrii pustych po przetworzeniu.
                empty = cur.fetchone()[0]
                # Indeks przestrzenny ułatwia późniejsze łączenie obiektów z heksagonami.
                cur.execute(sql.SQL('CREATE INDEX IF NOT EXISTS {} ON {} USING gist(geom)').format(
                    sql.Identifier(name+'_geom_idx'), table))
                # Aktualizacja statystyk używanych przez bazę przy wyborze sposobu wykonania zapytań.
                cur.execute(sql.SQL('ANALYZE {}').format(table))
                # Zapis podsumowania i śladu pochodzenia danych tej klasy.
                cur.execute('''INSERT INTO bdot.layer_catalog
                    (layer_name,metric_column,dimension,unit,source_count,invalid_repaired,empty_count,source_url,sha256)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT(layer_name) DO UPDATE SET source_count=excluded.source_count,
                    invalid_repaired=excluded.invalid_repaired,empty_count=excluded.empty_count,
                    sha256=excluded.sha256,loaded_at=now()''',
                            (name,name[3:],dimension,unit,count,repaired,empty,SOURCE_URL,checksum))
                log(f'Imported {name}: {count} objects; repaired={repaired}; empty={empty}')
            cur.execute('SELECT sum(source_count),count(*) FROM bdot.layer_catalog')
            # Podsumowanie liczby obiektów i klas po zakończeniu importu.
            total, layers = cur.fetchone()
    log(f'COMMITTED BDOT: {layers} classes, {total} objects, EPSG:2180, SHA256={checksum}')


# Uruchomienie importera z terminala lub kontenera.
if __name__ == '__main__':
    main()
