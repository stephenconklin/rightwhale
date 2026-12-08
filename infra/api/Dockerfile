FROM python:3.12.16-slim
# libexpat1: needed by rasterio's bundled GDAL (the slim image lacks it). rasterio clips the COGs for the area data ZIP
# (clip.py; cloud-native workstream R); its wheel bundles GDAL, so nothing else is installed.
RUN apt-get update && apt-get install -y --no-install-recommends libexpat1 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir "fastapi==0.115.*" "uvicorn[standard]==0.32.*" "psycopg[binary]==3.2.*" "psycopg-pool==3.2.*" "rasterio==1.5.2"
WORKDIR /app
COPY app.py area_analysis.py credits.py cogs.py clip.py sources.csv obis_datasets.csv pmtiles.json /app/
COPY static /app/static
RUN chmod -R a+rX /app
USER nobody
EXPOSE 8080
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8080", "--workers", "3"]
