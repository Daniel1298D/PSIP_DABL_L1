"""Hand-calculated PostGIS fixtures for the normalization and IOP definition."""
# Testy konfiguracji wag i sposobu obliczania IOP.
import os
import unittest

from psycopg import sql
from python.bdot_common import connect
from python.calculate_iop import DEFAULT_WEIGHTS, create_result, load_weights


# Sprawdzenie kompletności konfiguracji i wybranych wag użytkownika.
class ConfigTests(unittest.TestCase):
    def test_complete_inventory_and_user_weights(self):
        _, weights, _ = load_weights(DEFAULT_WEIGHTS)
        # Każda z 73 klas BDOT musi mieć przypisaną wagę.
        self.assertEqual(len(weights), 73)
        # Kontrola konkretnych wartości dla budynków, lasów, wód i dróg.
        for column, expected in {'bubd_a': -.8, 'ptlz_a': -.8, 'ptwp_a': -1., 'skdr_l': .7, 'skjz_l': .7}.items():
            self.assertEqual(weights[column]['weight'], expected)


# Obliczenia na PostGIS wykonujemy po włączeniu RUN_IOP_INTEGRATION.
@unittest.skipUnless(os.getenv('RUN_IOP_INTEGRATION') == '1', 'Opt-in PostGIS IOP test')
class IopTests(unittest.TestCase):
    # Próba normalizacji przez maksimum i zachowania pustych oraz neutralnych kryteriów.
    def test_positive_minimum_integer_metric_zero_maximum_and_neutral_weight(self):
        # Wartości 5 i 10 mają dać normalizację 0,5 oraz 1.
        # Dzielnik obejmuje także kryterium puste i to z wagą zero.
        # Mały zestaw czterech kryteriów pozwala ręcznie policzyć wynik.
        criteria = {c: {'weight': w} for c, w in [('building', -.8), ('road', .7), ('empty', -1.), ('neutral', 0.)]}
        with connect() as conn:
            with conn.cursor() as cur:
                # Dwa obiekty z prostymi miarami, potrzebne do sprawdzenia wzoru.
                cur.execute('''CREATE TEMP TABLE source_fixture(id bigint,h3_index text,
                    building double precision,road bigint,empty double precision,neutral double precision,
                    geom geometry(MultiPolygon,2180));
                    INSERT INTO source_fixture VALUES
                    (1,'cell1',5,10,0,7,ST_Multi(ST_MakeEnvelope(0,0,1,1,2180))),
                    (2,'cell2',10,0,0,7,ST_Multi(ST_MakeEnvelope(1,0,2,1,2180)))''')
                # Wywołanie tej samej funkcji, która buduje wyniki prawdziwego zadania.
                count, stats = create_result(cur, sql.Identifier('source_fixture'), sql.Identifier('pg_temp', 'iop_fixture'), criteria)
                self.assertEqual(count, 2)
                # Pusta klasa ma maksimum i liczbę niezerowych komórek równe zero.
                self.assertEqual(stats['empty'], (0., 0))
                cur.execute('SELECT building_norm,road_norm,empty_norm,neutral_norm,iop FROM iop_fixture ORDER BY id')
                rows = cur.fetchall()
                # Sprawdzenie normalizacji, np. 5 z maksimum 10 daje 0,5.
                self.assertEqual(rows[0][:4], (.5, 1., 0., 1.))
                self.assertEqual(rows[1][:4], (1., 0., 0., 1.))
                # Wynik IOP powinien zgadzać się z ręcznym obliczeniem.
                self.assertAlmostEqual(rows[0][4], .075)
                # Wynik IOP powinien zgadzać się z ręcznym obliczeniem.
                self.assertAlmostEqual(rows[1][4], -.2)
                # Całkowicie puste miary muszą dać same zera, również w IOP.
                cur.execute('UPDATE source_fixture SET building=0,road=0,neutral=0')
                create_result(cur, sql.Identifier('source_fixture'), sql.Identifier('pg_temp', 'zero_fixture'), criteria)
                cur.execute('SELECT count(*) FROM zero_fixture WHERE building_norm<>0 OR road_norm<>0 OR empty_norm<>0 OR neutral_norm<>0 OR iop<>0')
                self.assertEqual(cur.fetchone()[0], 0)
                # Dla innej siatki ponownie wyznaczamy jej własne maksimum.
                # Inna rozdzielczość używa własnego maksimum, więc 5 podzielone przez 5 daje 1.
                cur.execute('UPDATE source_fixture SET building=5')
                create_result(cur, sql.Identifier('source_fixture'), sql.Identifier('pg_temp', 'other_resolution_fixture'), criteria)
                cur.execute('SELECT min(building_norm),max(building_norm) FROM other_resolution_fixture')
                self.assertEqual(cur.fetchone(), (1., 1.))
                # NULL, liczba ujemna, nieskończoność i NaN mają zostać odrzucone.
                for invalid in (None, -1., float('inf'), float('nan')):
                    cur.execute('UPDATE source_fixture SET building=%s WHERE id=1', (invalid,))
                    with self.assertRaisesRegex(ValueError, 'Invalid source metric'):
                        create_result(cur, sql.Identifier('source_fixture'), sql.Identifier('pg_temp', 'bad_fixture'), criteria)


# Start testów z tego pliku.
if __name__ == '__main__':
    unittest.main()
