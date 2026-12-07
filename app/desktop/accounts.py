"""Single local account for the GeoAnaliza desktop application."""

# Biblioteki do zamykania połączeń, zabezpieczania hasła i lokalnej bazy SQLite.
from contextlib import closing
import hashlib
import hmac
from pathlib import Path
import secrets
import sqlite3


# Obsługa jednego konta lokalnego służącego do logowania w aplikacji.
class Accounts:
    # Przygotowanie pliku konta i tabeli przy pierwszym uruchomieniu.
    def __init__(self, path: Path):
        self.path = path
        # Utworzenie folderu na konto, jeśli jeszcze go nie ma.
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Połączenie zamknie się automatycznie, a poprawny zapis zostanie zatwierdzony.
        with closing(sqlite3.connect(path)) as db, db:
            # Tabela przechowuje nazwę, losowy dodatek do hasła i wynik jego przetworzenia.
            db.execute('''CREATE TABLE IF NOT EXISTS account (
                id INTEGER PRIMARY KEY CHECK (id = 1), username TEXT NOT NULL,
                salt BLOB NOT NULL, password_hash BLOB NOT NULL)''')

    # Odczyt zapisanego konta lub zwrócenie None, gdy konto jeszcze nie istnieje.
    def record(self):
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute('SELECT username, salt, password_hash FROM account WHERE id = 1').fetchone()

    @staticmethod
    # Obliczenie skrótu hasła razem z losową solą przy użyciu scrypt.
    def derive(password, salt):
        return hashlib.scrypt(password.encode('utf-8'), salt=salt, n=16384, r=8, p=1, dklen=32)

    # Tworzenie nowego konta po sprawdzeniu długości nazwy i hasła.
    def create(self, username, password):
        if not 3 <= len(username) <= 64 or not 8 <= len(password) <= 256:
            raise ValueError('Nazwa użytkownika musi mieć 3–64 znaki, a hasło 8–256 znaków.')
        # Wylosowanie osobnej soli, która utrudnia porównywanie gotowych skrótów haseł.
        salt = secrets.token_bytes(16)
        # Przygotowanie skrótu do zapisania zamiast jawnego hasła.
        digest = self.derive(password, salt)
        with closing(sqlite3.connect(self.path)) as db, db:
            # Zapis konta parametrami SQL, bez wklejania hasła do treści zapytania.
            result = db.execute('INSERT OR IGNORE INTO account VALUES (1, ?, ?, ?)', (username, salt, digest))
            # Odrzucenie tworzenia drugiego konta, gdy pierwsze już istnieje.
            if result.rowcount != 1:
                raise ValueError('Konto już istnieje. Przejdź do logowania.')

    # Sprawdzenie danych wpisanych podczas logowania.
    def verify(self, username, password):
        record = self.record()
        # Brak konta lub zbyt długie hasło kończy próbę logowania.
        if record is None or len(password) > 256:
            return False
        saved_name, salt, digest = record
        # Porównanie skrótów w sposób ograniczający ujawnianie informacji przez czas odpowiedzi.
        matches = hmac.compare_digest(self.derive(password, salt), digest)
        # Logowanie udaje się tylko przy zgodnym haśle i nazwie użytkownika.
        return matches and username == saved_name
