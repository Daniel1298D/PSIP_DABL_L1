# Lekki Linux jest podstawą kontenera przetwarzania danych.
FROM debian:bookworm-slim

# Instalacja Pythona oraz GDAL potrzebnego do SHP, GML i układów współrzędnych.
RUN apt-get update \
    && apt-get install -y --no-install-recommends python3 gdal-bin python3-gdal python3-venv \
    && rm -rf /var/lib/apt/lists/*

# Dalsze polecenia działają w folderze /app.
WORKDIR /app

# Środowisko Pythona korzysta także z systemowych pakietów GDAL.
RUN python3 -m venv --system-site-packages /opt/venv
# Programy Python i pip mają pochodzić z utworzonego środowiska.
ENV PATH="/opt/venv/bin:$PATH"
# Najpierw kopiujemy listę pakietów, żeby Docker mógł korzystać z poprzedniej instalacji.
COPY app/requirements.txt /app/requirements.txt
# Instalacja wersji pakietów podanych w requirements.txt.
RUN pip install --no-cache-dir -r requirements.txt
# Dodanie kodu programu do obrazu.
COPY app/ /app/
# Dodanie granicy powiatu do kontenera.
COPY data/ /data/
# Domyślnie kontener generuje siatkę i zapisuje ją do bazy.
CMD ["python", "/app/load.py"]
