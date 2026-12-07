"""Shared connection and logging for the test-only BDOT pipeline."""
# Zmienne uruchomieniowe zawierają ustawienia docelowej bazy.
import os
import psycopg


# Wspólne otwieranie połączenia dla importu, agregacji i kontroli danych.
def connect():
    # Ta część laboratorium dopuszcza przetwarzanie tylko w środowisku env-test.
    if os.getenv('TARGET_ENVIRONMENT') != 'env-test':
        raise ValueError('This BDOT pipeline is restricted to TARGET_ENVIRONMENT=env-test')
    # Połączenie korzysta z nazwy hosta, portu i danych podanych przy uruchomieniu.
    return psycopg.connect(host=os.getenv('PGHOST', 'postgis'),
                           port=os.getenv('PGPORT', '5432'),
                           user=os.environ['POSTGRES_USER'],
                           password=os.environ['POSTGRES_PASSWORD'],
                           dbname=os.environ['POSTGRES_DB'], connect_timeout=15)


# Wspólne wypisywanie informacji o postępie.
def log(message):
    # flush pokazuje komunikat od razu, także w logach Dockera.
    print(message, flush=True)
