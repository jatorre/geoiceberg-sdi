# GeoIceberg SDI

Convert ArcGIS FeatureServer to a static Iceberg REST catalog with GeoParquet data.

## Overview

This tool discovers all layers from an ArcGIS FeatureServer/MapServer, converts each to optimized GeoParquet using `geoparquet-io`, and generates a static Iceberg REST catalog that can be hosted on GCS, S3, or any static file server.

## Requirements

- Python 3.10+
- `geoparquet-io` CLI with `gpio convert arcgis` command
- `httpx` for ArcGIS API requests
- `gcloud` CLI (for GCS upload)

## Installation

```bash
# Clone this repo
git clone <repo-url>
cd geoiceberg-sdi

# Install dependencies (using uv)
uv sync

# Install geoparquet-io from local development version
# (until arcgis support is released to PyPI)
uv add /path/to/geoparquet-io

# Or once released to PyPI:
# uv add geoparquet-io
```

## Usage

```bash
# Convert all layers from an ArcGIS server
python arcgis_to_iceberg.py \
  "https://services.arcgis.com/.../FeatureServer" \
  ./output \
  --data-base-url "https://storage.googleapis.com/my-bucket"

# Convert and upload to GCS
python arcgis_to_iceberg.py \
  "https://services.arcgis.com/.../FeatureServer" \
  ./output \
  --gcs-bucket "gs://my-bucket/iceberg"

# Convert specific layers only
python arcgis_to_iceberg.py \
  "https://services.arcgis.com/.../FeatureServer" \
  ./output \
  --layers 0,1,5
```

## Output Structure

```
output/
├── v1/                              # Local catalog files
│   ├── config
│   └── catalog/namespaces/...
├── gcs/                             # GCS-ready files + upload script
│   ├── upload_to_gcs.sh
│   └── *.json
└── data/
    └── <table_name>/
        ├── <table_name>.parquet     # GeoParquet file
        └── metadata/v1.metadata.json
```

## Iceberg REST Endpoints

The catalog implements these read-only endpoints:
- `GET /v1/config` - Catalog configuration
- `GET /v1/catalog/namespaces` - List namespaces
- `GET /v1/catalog/namespaces/{namespace}` - Namespace details
- `GET /v1/catalog/namespaces/{namespace}/tables` - List tables
- `GET /v1/catalog/namespaces/{namespace}/tables/{table}` - Load table metadata

## Testing with DuckDB

```sql
-- Read GeoParquet directly from GCS
SELECT * FROM read_parquet('https://storage.googleapis.com/my-bucket/data/layer_name/layer_name.parquet');
```
