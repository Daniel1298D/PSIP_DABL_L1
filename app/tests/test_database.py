"""Opt-in integration checks against the test database only."""

# Biblioteki do testów i tymczasowej podmiany funkcji generatora.
import os
import unittest
from unittest.mock import patch

import psycopg
from shapely.geometry import MultiPolygon

import load


# Test bazy uruchamia się tylko po jawnym ustawieniu RUN_DB_INTEGRATION=1.
@unittest.skipUnless(os.getenv('RUN_DB_INTEGRATION') == '1', 'Opt-in database integration test')
# Kontrola powtarzalności importu i wycofywania błędnego zapisu.
class DatabaseTests(unittest.TestCase):
    # Pobranie liczby komórek i skrótu ich geometrii do późniejszego porównania.
    def snapshot(self):
        with psycopg.connect(host=os.getenv('PGHOST', 'postgis'), port=os.getenv('PGPORT', '5432'),
                             user=os.environ['POSTGRES_USER'], password=os.environ['POSTGRES_PASSWORD'],
                             dbname=os.environ['POSTGRES_DB']) as conn:
            return conn.execute('''SELECT resolution,count(*),
                md5(string_agg(h3_index || ST_AsEWKT(geom_clipped), ',' ORDER BY h3_index))
                FROM grid.h3_cells GROUP BY resolution ORDER BY resolution''').fetchall()

    # Ponowny poprawny import ma dawać te same wyniki.
    def test_repeat_load_and_failure_rollback(self):
        load.main()
        # Zapamiętanie stanu po pierwszym poprawnym imporcie.
        before = self.snapshot()
        load.main()
        self.assertEqual(before, self.snapshot())
        # Zachowanie właściwego generatora przed jego podmianą w teście.
        original = load.generate_grid

        # Specjalnie wstawiamy jedną pustą geometrię, żeby sprawdzić obsługę błędu.
        def invalid_grid(*args, **kwargs):
            for i, (res, cell, full, clipped) in enumerate(original(*args, **kwargs)):
                yield res, cell, full, MultiPolygon() if i == 0 else clipped

        # Tylko na czas testu zastępujemy generator wersją z błędem.
        with patch.object(load, 'generate_grid', invalid_grid):
            # Baza powinna odrzucić zapis naruszający warunek poprawności.
            with self.assertRaises(psycopg.errors.CheckViolation):
                load.main()
        # Po błędzie nadal ma istnieć poprzednia, poprawna siatka.
        self.assertEqual(before, self.snapshot(), 'Failed reload must preserve the previous grid')
