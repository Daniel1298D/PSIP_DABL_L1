"""Generate full H3 cells intersecting a county and their clipped geometries."""

# Odczyt opcji uruchomienia i zapis wyniku do pliku.
import argparse
import json
from pathlib import Path

# H3 tworzy siatkę, GDAL przelicza układy, a Shapely wykonuje operacje na geometrii.
import h3
from osgeo import gdal, ogr, osr
from shapely.geometry import MultiPolygon, Polygon, mapping, shape
from shapely.ops import unary_union
from shapely.wkb import loads as load_wkb

# Domyślne poziomy szczegółowości, gdy nie podano własnej listy.
DEFAULT_RESOLUTIONS = (6, 7, 8, 9)


# Zamiana tekstu, np. 7,8,9, na uporządkowaną listę bez powtórzeń.
def parse_resolutions(value):
    try:
        # Podział po przecinku, zamiana na liczby i usunięcie duplikatów.
        resolutions = tuple(sorted(set(int(x.strip()) for x in value.split(','))))
    except ValueError as exc:
        raise ValueError('Resolutions must be comma-separated integers') from exc
    # Sprawdzenie dozwolonego zakresu rozdzielczości.
    if not resolutions or any(r < 0 or r > 10 for r in resolutions):
        raise ValueError('Use resolutions 0..10; higher values need a resource review')
    return resolutions


# Odczyt granicy powiatu z pliku wejściowego.
def read_county(path):
    # Błędy GDAL i OGR mają zgłaszać wyjątki, które można przechwycić.
    gdal.UseExceptions()
    ogr.UseExceptions()
    # Otwarcie zestawu danych SHP.
    dataset = ogr.Open(str(path))
    if dataset is None:
        raise ValueError(f'Cannot open county dataset: {path}')
    layer = dataset.GetLayer(0)
    # Odczyt układu z pliku .prj.
    source_crs = layer.GetSpatialRef()
    if source_crs is None:
        raise ValueError('Dataset CRS is missing; supply the .prj file')
    source_crs = source_crs.Clone()
    # Ustawienie kolejności osi typowej dla GIS: x, y.
    source_crs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    target_crs = osr.SpatialReference()
    # WGS84 jest potrzebny bibliotece H3 do wyznaczania komórek.
    target_crs.ImportFromEPSG(4326)
    target_crs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    # Przygotowanie przeliczenia ze źródłowego układu na EPSG:4326.
    transform = osr.CoordinateTransformation(source_crs, target_crs)
    polygons = []
    # Przejście przez wszystkie części granicy w pliku.
    for feature in layer:
        raw = feature.GetGeometryRef()
        if raw is None:
            raise ValueError('County feature has no geometry')
        # Kopia geometrii pozwala ją przeliczyć bez modyfikowania źródła.
        geometry = raw.Clone()
        geometry.Transform(transform)
        # Zamiana geometrii OGR na obiekt Shapely.
        polygon = shape(json.loads(geometry.ExportToJson()))
        # Kontrola, czy granica jest poprawnym, niepustym poligonem.
        if polygon.is_empty or not polygon.is_valid or polygon.geom_type not in ('Polygon', 'MultiPolygon'):
            raise ValueError('County must be a valid, non-empty Polygon/MultiPolygon')
        polygons.append(polygon)
    if not polygons:
        raise ValueError('County dataset is empty')
    # Połączenie części powiatu w jeden obszar.
    county = unary_union(polygons)
    minx, miny, maxx, maxy = county.bounds
    # Sprawdzenie, czy wynikowe współrzędne mieszczą się w zakresie WGS84.
    if not (-180 <= minx <= maxx <= 180 and -90 <= miny <= maxy <= 90):
        raise ValueError('Invalid WGS84 coordinate bounds')
    return county


# Wybranie z wyniku przecięcia wyłącznie części powierzchniowych.
def polygon_parts(geometry):
    if isinstance(geometry, Polygon):
        return [geometry] if geometry.area > 0 else []
    # Rekurencyjne przejście przez zbiory geometrii.
    if hasattr(geometry, 'geoms'):
        return [part for child in geometry.geoms for part in polygon_parts(child)]
    return []


# Przeliczanie geometrii między wskazanymi układami.
def project_geometry(geometry, source_epsg=4326, target_epsg=2180):
    source, target = osr.SpatialReference(), osr.SpatialReference()
    # Przygotowanie układu wejściowego i wyjściowego.
    source.ImportFromEPSG(source_epsg)
    target.ImportFromEPSG(target_epsg)
    for crs in (source, target):
        crs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    # WKB przenosi geometrię Shapely do GDAL.
    raw = ogr.CreateGeometryFromWkb(geometry.wkb)
    # Właściwe przeliczenie współrzędnych.
    raw.Transform(osr.CoordinateTransformation(source, target))
    return load_wkb(bytes(raw.ExportToWkb()))


# Generowanie pełnych heksagonów oraz ich części wewnątrz powiatu.
def generate_grid(county, resolutions=DEFAULT_RESOLUTIONS, output_epsg=4326):
    """Yield (resolution, H3 id, full polygon, clipped multipolygon).

    Overlap mode includes boundary cells even with centers outside the county.
    GeoJSON uses longitude/latitude; H3 boundaries use latitude/longitude.
    """
    # Przygotowanie granicy w formacie wymaganym przez H3.
    h3_shape = h3.geo_to_h3shape(mapping(county))
    # Do przycinania przeliczamy granicę na taki sam układ jak heksagony.
    clip_county = county if output_epsg == 4326 else project_geometry(county, target_epsg=output_epsg)
    for resolution in resolutions:
        # Tryb overlap uwzględnia komórki przecinające granicę, także ze środkiem poza powiatem.
        cells = sorted(h3.h3shape_to_cells_experimental(h3_shape, resolution, contain='overlap'))
        if not cells:
            raise ValueError(f'No cells generated for resolution {resolution}')
        for cell in cells:
            # H3 zwraca szerokość i długość; dla poligonu zamieniamy kolejność na długość i szerokość.
            full = Polygon([(lng, lat) for lat, lng in h3.cell_to_boundary(cell)])
            # W pracy z bazą heksagony są przed przycinaniem przeliczane na EPSG:2180.
            if output_epsg != 4326:
                full = project_geometry(full, target_epsg=output_epsg)
            # Przecięcie pełnego heksagonu z granicą powiatu.
            clipped_parts = polygon_parts(full.intersection(clip_county))
            if clipped_parts:
                # Zwrócenie jednego wyniku: poziomu, identyfikatora, pełnej i przyciętej geometrii.
                yield resolution, cell, full, MultiPolygon(clipped_parts)


# Pomocniczy start z terminala do zapisania siatki jako GeoJSON.
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    # Wskazanie pliku powiatu, poziomów H3 i pliku wyjściowego.
    parser.add_argument('--input', type=Path, default=Path('/data/powiat.shp'))
    parser.add_argument('--resolutions', default='6,7,8,9')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    county = read_county(args.input)
    features = []
    for resolution, cell, full, clipped in generate_grid(county, parse_resolutions(args.resolutions)):
        # Każdy obiekt ma geometrię i atrybuty identyfikujące komórkę.
        features.append({'type': 'Feature', 'properties': {'h3_index': cell, 'resolution': resolution},
                         'geometry': mapping(clipped)})
    # Zapisanie przygotowanych komórek do GeoJSON.
    args.output.write_text(json.dumps({'type': 'FeatureCollection', 'features': features}), encoding='utf-8')
    print(f'Wrote {len(features)} clipped cells to {args.output}')


# Uruchomienie programu, gdy ten plik jest wywołany bezpośrednio.
if __name__ == '__main__':
    main()
