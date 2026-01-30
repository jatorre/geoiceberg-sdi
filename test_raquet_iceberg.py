#!/usr/bin/env python3
"""
Test loading raquet files into an Iceberg catalog.

Raquet files use standard Parquet types (uint64, string, binary) without
geometry columns, so they should work better with Iceberg than GeoParquet.
"""

import shutil
from pathlib import Path

from iceberg_catalog import (
    add_iceberg_field_ids,
    generate_static_catalog,
    parquet_to_iceberg_table,
)

# Use the europe.parquet example from raquet project
RAQUET_FILE = Path("/Users/jatorre/workspace/raquet/examples/europe.parquet")
OUTPUT_DIR = Path("/Users/jatorre/workspace/geoiceberg-sdi/test_raquet_catalog")


def main():
    # Clean up previous test
    if OUTPUT_DIR.exists():
        shutil.rmtree(OUTPUT_DIR)
    OUTPUT_DIR.mkdir(parents=True)

    # Copy raquet file to catalog data directory
    data_dir = OUTPUT_DIR / "data" / "europe_raster"
    data_dir.mkdir(parents=True)
    dest_parquet = data_dir / "europe_raster.parquet"
    shutil.copy(RAQUET_FILE, dest_parquet)

    print(f"Copied {RAQUET_FILE} to {dest_parquet}")

    # Add Iceberg field IDs to the parquet file
    print("Adding Iceberg field IDs...")
    add_iceberg_field_ids(dest_parquet)

    # Create IcebergTable from the raquet file
    print("Creating IcebergTable...")
    table = parquet_to_iceberg_table(
        str(dest_parquet),
        table_name="europe_raster",
    )

    print(f"Table: {table.name}")
    print(f"Rows: {table.num_rows}")
    print(f"Size: {table.file_size_bytes} bytes")
    print(f"Schema: {table.schema}")

    # Generate static catalog
    print("\nGenerating static Iceberg catalog...")
    data_base_url = f"file://{OUTPUT_DIR}"

    generate_static_catalog(
        tables=[table],
        output_dir=str(OUTPUT_DIR),
        namespace="default",
        prefix="catalog",
        data_base_url=data_base_url,
        verbose=True,
    )

    print(f"\nCatalog created at: {OUTPUT_DIR}")
    print(f"\nTo test with DuckDB:")
    print(f"""
import duckdb

con = duckdb.connect()
con.install_extension('iceberg')
con.load_extension('iceberg')

# Query the table directly
result = con.execute(\"\"\"
    SELECT * FROM iceberg_scan('{data_base_url}/data/europe_raster/metadata/v1.metadata.json')
    LIMIT 5
\"\"\").fetchall()
print(result)
""")


if __name__ == "__main__":
    main()
