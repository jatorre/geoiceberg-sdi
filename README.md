# GeoIceberg SDI Experiment

> An experimental Spatial Data Infrastructure (SDI) exploring cloud-native geospatial data publishing using Apache Iceberg, Parquet formats, and modern data lakehouse patterns.

**Status:** Experimental / Proof of Concept

## What is this?

This is an exploration of where the [Portolan](https://github.com/cartodb/portolan) open source project could go. We're testing ideas for a next-generation geospatial data catalog that is:

- **Interoperable** - Works with the broader analytics ecosystem (DuckDB, Spark, Trino, BigQuery, etc.)
- **Scalable** - Cloud-native architecture using object storage and columnar formats
- **Sovereign** - Can be hosted on any cloud (AWS, GCP, Azure) or on-premises
- **AI-Ready** - Designed for agent-based workflows and semantic enrichment
- **Cost-Effective** - Static files on object storage, no always-on servers required

## Architecture

```
                                    ┌─────────────────────────────────────┐
                                    │          Object Storage             │
                                    │    (S3 / GCS / MinIO / Azure)       │
                                    ├─────────────────────────────────────┤
┌──────────────┐                    │                                     │
│ geoparquet-io├──┐                 │  /warehouse/                        │
└──────────────┘  │                 │    ├── manifest.json                │
                  │   ┌─────────┐   │    ├── public/                      │
┌──────────────┐  ├──►│ sdi CLI ├──►│    │   └── {collection}/            │
│   raquet-io  ├──┤   └─────────┘   │    │       └── data/{collection}/   │
└──────────────┘  │                 │    │           ├── items/           │
                  │                 │    │           │   ├── items.parquet│
┌──────────────┐  │                 │    │           │   └── metadata/    │
│ Other sources├──┘                 │    │           └── {asset}.parquet  │
└──────────────┘                    │    ├── private/                     │
                                    │    │   └── {tenant}/{collection}/   │
                                    │    └── index.html  (Web UI)         │
                                    └─────────────────────────────────────┘
                                                      │
                                                      ▼
                                    ┌─────────────────────────────────────┐
                                    │           Query Engines             │
                                    │  DuckDB / Spark / Trino / BigQuery  │
                                    └─────────────────────────────────────┘
```

## Key Components

### Data Formats

- **[GeoParquet](https://geoparquet.org/)** - Vector geospatial data in Parquet format
- **[Raquet](https://github.com/cartodb/raquet)** - Raster data in Parquet using QUADBIN indexing
- **Apache Iceberg** - Table format for metadata and catalog structure

### Metadata Standards

We combine multiple metadata standards:

- **STAC** (SpatioTemporal Asset Catalog) - For discovery and search
- **ISO 19115** - For SDI compliance and governance
- **Custom extensions** - For Raquet-specific attributes (bands, compression, block size)

### Tools Used

- **[geoparquet-io](https://github.com/cartodb/geoparquet-io)** - Convert vector data to GeoParquet
- **[raquet-io](https://github.com/cartodb/raquet-io)** - Convert raster data to Raquet format
- **[PyIceberg](https://py.iceberg.apache.org/)** - Generate Iceberg catalog metadata
- **[DuckDB](https://duckdb.org/)** - Query engine (including WASM for browser)

## Getting Started

### Prerequisites

```bash
# Install uv (Python package manager)
curl -LsSf https://astral.sh/uv/install.sh | sh

# Clone the repository
git clone https://github.com/jatorre/geoiceberg-sdi.git
cd geoiceberg-sdi

# Install dependencies
uv sync
```

### Initialize a Local Catalog

```bash
# Start MinIO for local S3-compatible storage
docker run -d -p 9000:9000 -p 9001:9001 \
  -e MINIO_ROOT_USER=minioadmin \
  -e MINIO_ROOT_PASSWORD=minioadmin123 \
  minio/minio server /data --console-address :9001

# Initialize the SDI catalog
uv run python sdi.py init

# Check status
uv run python sdi.py status
```

### Add Datasets

```bash
# Add a public raster dataset (Raquet format)
uv run python sdi.py dataset add /path/to/raster.parquet \
  --public \
  --collection climate \
  --title "Sea Surface Temperature" \
  --abstract "Global SST data from satellite observations"

# Add a public vector dataset (GeoParquet)
uv run python sdi.py dataset add /path/to/boundaries.parquet \
  --public \
  --collection boundaries \
  --title "Administrative Boundaries"

# List all datasets
uv run python sdi.py dataset list
```

### Access the Web UI

The catalog includes a client-side web UI that runs entirely in the browser using DuckDB WASM:

```bash
# Open in browser
open http://127.0.0.1:9000/warehouse/index.html
```

Features:
- Browse all public datasets
- View metadata (STAC + ISO 19115)
- Copy DuckDB query examples
- Deep linking support (`#/dataset/{id}`)

### Query with DuckDB

```sql
-- Query dataset metadata
SELECT id, title, abstract, bbox_west, bbox_south, bbox_east, bbox_north
FROM read_parquet('http://localhost:9000/warehouse/public/climate/data/climate/items/items.parquet');

-- Query raster data (requires raquet extension)
LOAD raquet;
SELECT
    quadbin_to_tile(block) as tile,
    octet_length(band_1) as band_size
FROM read_raquet('http://localhost:9000/warehouse/public/climate/data/climate/sea_surface_temp.parquet')
WHERE block > 0
LIMIT 10;
```

## CLI Reference

```bash
# Catalog management
uv run python sdi.py init                    # Initialize catalog structure
uv run python sdi.py status                  # Show catalog status

# Dataset management
uv run python sdi.py dataset add <file>      # Add a dataset
uv run python sdi.py dataset list            # List all datasets
uv run python sdi.py manifest update         # Regenerate manifest.json

# User management (for private datasets)
uv run python sdi.py user add <username>     # Create a user/tenant
uv run python sdi.py user list               # List users
uv run python sdi.py user remove <username>  # Remove a user

# Access control
uv run python sdi.py access grant <user> <collection>   # Grant access
uv run python sdi.py access revoke <user> <collection>  # Revoke access
uv run python sdi.py access list                        # List permissions
```

## Design Principles

### CLI-First, Agent-Ready

The project prioritizes CLI interfaces over graphical UIs. This makes it:
- Scriptable and automatable
- Easy to integrate with CI/CD pipelines
- **Ready for AI agent orchestration**

Instead of building admin dashboards, we envision AI agents managing the catalog through the CLI. The structured commands and predictable outputs are designed for both human and machine consumption.

### Static Files as the "API"

The entire catalog is static files on object storage:
- No always-on API servers required
- Infinitely scalable reads (object storage handles concurrency)
- Cost-effective (pay only for storage and egress)
- Easy to replicate, backup, and mirror
- Works with CDNs for global distribution

### Metadata for AI

We're exploring integration with semantic web standards to:
- Enrich datasets with semantic annotations
- Enable natural language discovery
- Support AI-powered data understanding
- Make geospatial data more accessible to LLMs

Potential areas of exploration:
- [Open Semantics](https://opensemanticsearch.org/) integration
- Schema.org vocabularies for geospatial data
- Knowledge graph generation from metadata

## Future Explorations

This experiment is ongoing. Areas we want to explore:

- [ ] **Metrics Collection** - Usage analytics without server-side code (client-side telemetry)
- [ ] **Better Authentication** - OAuth/OIDC integration for private datasets
- [ ] **Metadata Harvesting** - Automatic extraction from source data files
- [ ] **Semantic Enrichment** - AI-powered metadata generation and tagging
- [ ] **Federation** - Connecting multiple SDI instances
- [ ] **Versioning** - Leveraging Iceberg's time-travel capabilities
- [ ] **Change Data Capture** - Streaming updates to datasets
- [ ] **Agent Workflows** - AI agents for data curation and quality control

## Live Demo

A demo deployment is available at:

**https://storage.googleapis.com/geoiceberg-sdi/warehouse/index.html**

Example deep links:
- [Sea Surface Temperature](https://storage.googleapis.com/geoiceberg-sdi/warehouse/index.html#/dataset/sea_surface_temp)
- [Europe Imagery](https://storage.googleapis.com/geoiceberg-sdi/warehouse/index.html#/dataset/europe_imagery)
- [Deforestation Carbon](https://storage.googleapis.com/geoiceberg-sdi/warehouse/index.html#/dataset/deforest_carbon)

## Project Structure

```
geoiceberg-sdi/
├── sdi.py                 # Main CLI tool
├── iceberg_catalog.py     # Static Iceberg catalog generator
├── sdi_catalog.py         # SDI catalog with STAC+ISO metadata
├── web/
│   └── index.html         # Browser-based catalog UI (DuckDB WASM)
├── pyproject.toml         # Python dependencies
└── README.md
```

## Related Projects

- [Portolan](https://github.com/cartodb/portolan) - The parent project this experiment feeds into
- [GeoParquet](https://geoparquet.org/) - Geospatial Parquet specification
- [Raquet](https://github.com/cartodb/raquet) - Raster data in Parquet
- [geoparquet-io](https://github.com/cartodb/geoparquet-io) - Tools for working with GeoParquet
- [raquet-io](https://github.com/cartodb/raquet-io) - Tools for working with Raquet
- [STAC](https://stacspec.org/) - SpatioTemporal Asset Catalog specification
- [Apache Iceberg](https://iceberg.apache.org/) - Open table format

## Contributing

This is an experimental project. Ideas, feedback, and contributions are welcome!

Open an issue to discuss ideas or submit a PR.

## License

MIT License - See [LICENSE](LICENSE) for details.
