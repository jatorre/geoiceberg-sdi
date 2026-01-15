"""
Static Iceberg REST Catalog generation.

This module generates static JSON files that implement a read-only Iceberg REST catalog.
The generated files can be hosted on any static file server (GCS, S3, Nginx, etc.)
and consumed by Iceberg clients like DuckDB, Spark, or Trino.

REST Catalog Endpoints (implemented as static files):
- /v1/config - Catalog configuration
- /v1/{prefix}/namespaces - List namespaces
- /v1/{prefix}/namespaces/{namespace} - Get namespace details
- /v1/{prefix}/namespaces/{namespace}/tables - List tables in namespace
- /v1/{prefix}/namespaces/{namespace}/tables/{table} - Load table (returns metadata)
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq


@dataclass
class IcebergTable:
    """Represents an Iceberg table to be added to the catalog."""

    name: str
    parquet_path: str  # Path to the GeoParquet file (relative to data root)
    schema: dict  # Arrow schema converted to Iceberg format
    num_rows: int
    file_size_bytes: int


def _arrow_type_to_iceberg(arrow_type) -> dict:
    """Convert PyArrow type to Iceberg type representation."""
    # Handle primitive types
    if pa.types.is_boolean(arrow_type):
        return {"type": "boolean"}
    if pa.types.is_int8(arrow_type) or pa.types.is_int16(arrow_type):
        return {"type": "int"}
    if pa.types.is_int32(arrow_type):
        return {"type": "int"}
    if pa.types.is_int64(arrow_type):
        return {"type": "long"}
    if pa.types.is_uint8(arrow_type) or pa.types.is_uint16(arrow_type):
        return {"type": "int"}
    if pa.types.is_uint32(arrow_type):
        return {"type": "long"}
    if pa.types.is_uint64(arrow_type):
        return {"type": "long"}
    if pa.types.is_float16(arrow_type) or pa.types.is_float32(arrow_type):
        return {"type": "float"}
    if pa.types.is_float64(arrow_type):
        return {"type": "double"}
    if pa.types.is_string(arrow_type) or pa.types.is_large_string(arrow_type):
        return {"type": "string"}
    if pa.types.is_binary(arrow_type) or pa.types.is_large_binary(arrow_type):
        return {"type": "binary"}
    if pa.types.is_date(arrow_type):
        return {"type": "date"}
    if pa.types.is_timestamp(arrow_type):
        return {"type": "timestamp"}
    if pa.types.is_time(arrow_type):
        return {"type": "time"}

    # Handle nested types
    if pa.types.is_list(arrow_type):
        element_type = _arrow_type_to_iceberg(arrow_type.value_type)
        return {
            "type": "list",
            "element-id": 100,
            "element": element_type.get("type", "string"),
            "element-required": False,
        }

    if pa.types.is_struct(arrow_type):
        fields = []
        for i, field in enumerate(arrow_type):
            field_type = _arrow_type_to_iceberg(field.type)
            fields.append({
                "id": 200 + i,
                "name": field.name,
                "required": not field.nullable,
                "type": field_type.get("type", "string"),
            })
        return {"type": "struct", "fields": fields}

    if pa.types.is_map(arrow_type):
        return {
            "type": "map",
            "key-id": 300,
            "key": "string",
            "value-id": 301,
            "value": "string",
            "value-required": False,
        }

    # Default fallback
    return {"type": "string"}


def _arrow_schema_to_iceberg(schema) -> dict:
    """Convert PyArrow schema to Iceberg schema format."""
    fields = []
    for i, field in enumerate(schema):
        iceberg_type = _arrow_type_to_iceberg(field.type)
        fields.append({
            "id": i + 1,
            "name": field.name,
            "required": not field.nullable,
            "type": iceberg_type.get("type", "string"),
        })

    return {
        "type": "struct",
        "schema-id": 0,
        "fields": fields,
    }


def create_table_metadata(
    table: IcebergTable,
    data_base_url: str,
    table_uuid: str | None = None,
) -> dict:
    """
    Create Iceberg table metadata JSON.

    Args:
        table: IcebergTable with schema and file info
        data_base_url: Base URL where data files are stored
        table_uuid: Optional UUID for the table (generated if not provided)

    Returns:
        Iceberg table metadata dict
    """
    table_uuid = table_uuid or str(uuid.uuid4())
    current_time_ms = int(time.time() * 1000)

    metadata = {
        "format-version": 2,
        "table-uuid": table_uuid,
        "location": f"{data_base_url.rstrip('/')}/{table.name}",
        "last-sequence-number": 1,
        "last-updated-ms": current_time_ms,
        "last-column-id": len(table.schema.get("fields", [])),
        "current-schema-id": 0,
        "schemas": [table.schema],
        "default-spec-id": 0,
        "partition-specs": [{"spec-id": 0, "fields": []}],  # Unpartitioned
        "last-partition-id": 999,
        "default-sort-order-id": 0,
        "sort-orders": [{"order-id": 0, "fields": []}],
        "properties": {
            "created-at": str(current_time_ms),
            "geoparquet.source": "geoiceberg-sdi",
        },
        "current-snapshot-id": 1,
        "refs": {"main": {"snapshot-id": 1, "type": "branch"}},
        "snapshots": [
            {
                "snapshot-id": 1,
                "sequence-number": 1,
                "timestamp-ms": current_time_ms,
                "summary": {
                    "operation": "append",
                    "added-data-files": "1",
                    "added-records": str(table.num_rows),
                    "added-files-size": str(table.file_size_bytes),
                    "total-records": str(table.num_rows),
                    "total-files-size": str(table.file_size_bytes),
                    "total-data-files": "1",
                },
                "manifest-list": f"{data_base_url.rstrip('/')}/data/{table.name}/metadata/snap-1-manifest-list.avro",
                "schema-id": 0,
            }
        ],
        "snapshot-log": [{"snapshot-id": 1, "timestamp-ms": current_time_ms}],
        "metadata-log": [],
    }

    return metadata


def create_catalog_config(prefix: str = "catalog") -> dict:
    """Create the /v1/config response."""
    return {
        "defaults": {},
        "overrides": {},
        "endpoints": [
            f"GET /v1/{prefix}/namespaces",
            f"GET /v1/{prefix}/namespaces/{{namespace}}",
            f"GET /v1/{prefix}/namespaces/{{namespace}}/tables",
            f"GET /v1/{prefix}/namespaces/{{namespace}}/tables/{{table}}",
        ],
    }


def create_namespaces_list(namespaces: list[str]) -> dict:
    """Create the /v1/{prefix}/namespaces response."""
    return {"namespaces": [[ns] for ns in namespaces]}


def create_namespace_detail(namespace: str, properties: dict | None = None) -> dict:
    """Create the /v1/{prefix}/namespaces/{namespace} response."""
    return {"namespace": [namespace], "properties": properties or {}}


def create_tables_list(tables: list[str], namespace: str) -> dict:
    """Create the /v1/{prefix}/namespaces/{namespace}/tables response."""
    return {"identifiers": [{"namespace": [namespace], "name": t} for t in tables]}


def create_load_table_response(
    table: IcebergTable,
    metadata: dict,
    metadata_location: str,
) -> dict:
    """Create the /v1/{prefix}/namespaces/{namespace}/tables/{table} response."""
    return {
        "metadata-location": metadata_location,
        "metadata": metadata,
        "config": {},
    }


def generate_static_catalog(
    tables: list[IcebergTable],
    output_dir: str,
    namespace: str = "default",
    prefix: str = "catalog",
    data_base_url: str | None = None,
    verbose: bool = False,
) -> dict[str, str]:
    """
    Generate all static JSON files for an Iceberg REST catalog.

    Creates two output structures:
    1. A directory structure for local development/testing
    2. A flat `gcs/` directory with URL-path filenames for static hosting

    Args:
        tables: List of IcebergTable objects to include
        output_dir: Directory to write the catalog files
        namespace: Namespace name for all tables
        prefix: URL prefix for the catalog (default: "catalog")
        data_base_url: Base URL where data files will be served from
        verbose: Whether to print debug output

    Returns:
        Dict mapping endpoint paths to file paths
    """
    output_path = Path(output_dir)

    if data_base_url is None:
        data_base_url = str(output_path.absolute())

    files_created = {}

    # Create directory structure for local development
    v1_dir = output_path / "v1"
    catalog_dir = v1_dir / prefix
    ns_dir = catalog_dir / "namespaces"
    ns_detail_dir = ns_dir / namespace
    tables_dir = ns_detail_dir / "tables"

    for d in [v1_dir, catalog_dir, ns_dir, ns_detail_dir, tables_dir]:
        d.mkdir(parents=True, exist_ok=True)

    # Create GCS-ready flat directory
    gcs_dir = output_path / "gcs"
    gcs_dir.mkdir(parents=True, exist_ok=True)

    # Track GCS objects to create
    gcs_objects = {}

    def write_endpoint(url_path: str, data: dict, local_path: Path):
        """Write endpoint to local dir and track for GCS."""
        with open(local_path, "w") as f:
            json.dump(data, f, indent=2)
        gcs_objects[url_path] = data
        files_created[url_path] = str(local_path)
        if verbose:
            print(f"Created {local_path}")

    # 1. /v1/config
    config_data = create_catalog_config(prefix)
    write_endpoint("/v1/config", config_data, v1_dir / "config")

    # 2. /v1/{prefix}/namespaces
    namespaces_data = create_namespaces_list([namespace])
    write_endpoint(f"/v1/{prefix}/namespaces", namespaces_data, ns_dir / "__list__")

    # 3. /v1/{prefix}/namespaces/{namespace}
    ns_detail_data = create_namespace_detail(namespace)
    write_endpoint(
        f"/v1/{prefix}/namespaces/{namespace}", ns_detail_data, ns_detail_dir / "__detail__"
    )

    # 4. /v1/{prefix}/namespaces/{namespace}/tables
    table_names = [t.name for t in tables]
    tables_list_data = create_tables_list(table_names, namespace)
    write_endpoint(
        f"/v1/{prefix}/namespaces/{namespace}/tables",
        tables_list_data,
        ns_detail_dir / "tables__list__",
    )

    # 5. For each table
    for table in tables:
        if verbose:
            print(f"Creating catalog entry for {table.name}...")

        table_uuid = str(uuid.uuid4())
        metadata = create_table_metadata(table, data_base_url, table_uuid)
        metadata_location = f"{data_base_url.rstrip('/')}/data/{table.name}/metadata/v1.metadata.json"
        load_response = create_load_table_response(table, metadata, metadata_location)

        write_endpoint(
            f"/v1/{prefix}/namespaces/{namespace}/tables/{table.name}",
            load_response,
            tables_dir / table.name,
        )

        # Write standalone metadata file
        metadata_dir = output_path / "data" / table.name / "metadata"
        metadata_dir.mkdir(parents=True, exist_ok=True)
        metadata_file = metadata_dir / "v1.metadata.json"
        with open(metadata_file, "w") as f:
            json.dump(metadata, f, indent=2)

        gcs_objects[f"/data/{table.name}/metadata/v1.metadata.json"] = metadata

        if verbose:
            print(f"Created {metadata_file}")

    # Write GCS manifest and individual files
    manifest_path = gcs_dir / "manifest.json"
    with open(manifest_path, "w") as f:
        json.dump({
            "endpoints": list(gcs_objects.keys()),
            "description": "Static Iceberg REST catalog manifest",
        }, f, indent=2)

    for url_path, data in gcs_objects.items():
        safe_name = url_path.lstrip("/").replace("/", "__") + ".json"
        file_path = gcs_dir / safe_name
        with open(file_path, "w") as f:
            json.dump(data, f, indent=2)
        if verbose:
            print(f"Created GCS file: {file_path}")

    print(f"Generated static catalog with {len(tables)} tables")
    return files_created


def parquet_to_iceberg_table(
    parquet_path: str,
    table_name: str | None = None,
    relative_path: str | None = None,
) -> IcebergTable:
    """
    Create an IcebergTable from a GeoParquet file.

    Args:
        parquet_path: Path to the GeoParquet file
        table_name: Name for the table (default: filename without extension)
        relative_path: Relative path for the parquet file in the catalog

    Returns:
        IcebergTable ready for catalog generation
    """
    path = Path(parquet_path)

    if table_name is None:
        table_name = path.stem

    # Sanitize table name
    table_name = table_name.lower().replace(" ", "_").replace("-", "_")
    table_name = "".join(c for c in table_name if c.isalnum() or c == "_")

    file_size = path.stat().st_size
    pf = pq.ParquetFile(parquet_path)
    schema = pf.schema_arrow
    num_rows = pf.metadata.num_rows
    iceberg_schema = _arrow_schema_to_iceberg(schema)

    if relative_path is None:
        relative_path = f"data/{table_name}/{path.name}"

    return IcebergTable(
        name=table_name,
        parquet_path=relative_path,
        schema=iceberg_schema,
        num_rows=num_rows,
        file_size_bytes=file_size,
    )
