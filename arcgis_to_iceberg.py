#!/usr/bin/env python3
"""
Convert all layers from an ArcGIS FeatureServer to a static Iceberg catalog.

This script:
1. Discovers all layers from an ArcGIS FeatureServer/MapServer
2. Converts each layer to GeoParquet using the `gpio` CLI
3. Generates a static Iceberg REST catalog
4. Optionally uploads to GCS

Usage:
    python arcgis_to_iceberg.py <service_url> <output_dir> [options]

Example:
    python arcgis_to_iceberg.py \
        "https://services.arcgis.com/.../FeatureServer" \
        ./output \
        --data-base-url "https://storage.googleapis.com/my-bucket"
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import httpx

from iceberg_catalog import (
    add_iceberg_field_ids,
    generate_static_catalog,
    parquet_to_iceberg_table,
)


@dataclass
class ArcGISLayerInfo:
    """Information about an ArcGIS layer."""
    id: int
    name: str
    geometry_type: str | None


@dataclass
class ArcGISServiceInfo:
    """Information about an ArcGIS service."""
    name: str
    service_url: str
    layers: list[ArcGISLayerInfo]


def get_service_info(service_url: str, token: str | None = None, verbose: bool = False) -> ArcGISServiceInfo:
    """
    Discover all layers from an ArcGIS FeatureServer/MapServer.

    Args:
        service_url: URL to the FeatureServer or MapServer (without layer ID)
        token: Optional authentication token
        verbose: Print debug output

    Returns:
        ArcGISServiceInfo with list of available layers
    """
    # Clean up URL
    service_url = service_url.rstrip("/")
    service_url = re.sub(r"/(FeatureServer|MapServer)/\d+$", r"/\1", service_url)

    if verbose:
        print(f"Discovering layers from {service_url}")

    params = {"f": "json"}
    if token:
        params["token"] = token

    with httpx.Client(timeout=60.0) as client:
        response = client.get(service_url, params=params)
        response.raise_for_status()
        data = response.json()

    if "error" in data:
        raise RuntimeError(f"ArcGIS error: {data['error']}")

    layers = []
    for layer in data.get("layers", []):
        layers.append(ArcGISLayerInfo(
            id=layer.get("id"),
            name=layer.get("name"),
            geometry_type=layer.get("geometryType"),
        ))

    service_name = (
        data.get("serviceDescription") or
        data.get("documentInfo", {}).get("Title") or
        "Unknown Service"
    )

    if verbose:
        print(f"Found {len(layers)} layers")
        for layer in layers:
            print(f"  Layer {layer.id}: {layer.name} ({layer.geometry_type})")

    return ArcGISServiceInfo(
        name=service_name,
        service_url=service_url,
        layers=layers,
    )


def sanitize_name(name: str) -> str:
    """Convert a name to a safe filename."""
    safe = name.lower().replace(" ", "_").replace("-", "_")
    return "".join(c for c in safe if c.isalnum() or c == "_")


def convert_layer(
    layer_url: str,
    output_path: Path,
    token: str | None = None,
    verbose: bool = False,
) -> bool:
    """
    Convert a single ArcGIS layer to GeoParquet using gpio CLI.

    Args:
        layer_url: Full URL to the layer (with layer ID)
        output_path: Path to write the parquet file
        token: Optional authentication token
        verbose: Print debug output

    Returns:
        True if successful, False otherwise
    """
    cmd = ["gpio", "extract", "arcgis", layer_url, str(output_path)]

    if token:
        cmd.extend(["--token", token])

    if verbose:
        cmd.append("--verbose")

    try:
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            print(f"  Error: {result.stderr}")
            return False
        if verbose and result.stdout:
            print(result.stdout)
        return True
    except FileNotFoundError:
        print("Error: 'gpio' command not found. Install geoparquet-io first.")
        print("  pip install geoparquet-io")
        sys.exit(1)


def generate_upload_script(
    gcs_dir: Path,
    converted_files: list[dict],
    gcs_bucket: str | None = None,
) -> Path:
    """Generate a shell script to upload files to GCS."""
    upload_script = gcs_dir / "upload_to_gcs.sh"

    with open(upload_script, "w") as f:
        f.write("#!/bin/bash\n")
        f.write("# Upload static Iceberg catalog to GCS\n")
        f.write("# Usage: ./upload_to_gcs.sh gs://your-bucket/path\n\n")
        f.write('GCS_BUCKET="${1:-gs://your-bucket/iceberg}"\n')
        f.write('TOKEN=$(gcloud auth print-access-token)\n\n')

        f.write("# Upload catalog endpoints using GCS API (for exact object naming)\n")
        for json_file in gcs_dir.glob("*.json"):
            if json_file.name == "manifest.json":
                continue
            url_path = json_file.stem.replace("__", "/")
            f.write(f'''
curl -X POST \\
  -H "Authorization: Bearer $TOKEN" \\
  -H "Content-Type: application/json" \\
  --data-binary @"{json_file}" \\
  "https://storage.googleapis.com/upload/storage/v1/b/${{GCS_BUCKET#gs://}}/o?uploadType=media&name={url_path}" > /dev/null 2>&1
echo "Uploaded {url_path}"
''')

        f.write("\n# Upload parquet files\n")
        for file_info in converted_files:
            src_path = file_info["path"]
            dest_path = f"data/{file_info['name']}/{file_info['name']}.parquet"
            f.write(f'gsutil cp "{src_path}" "$GCS_BUCKET/{dest_path}"\n')

        f.write('\necho "Upload complete!"\n')
        f.write('echo "Catalog URL: $GCS_BUCKET/v1/config"\n')

    os.chmod(upload_script, 0o755)
    return upload_script


def main():
    parser = argparse.ArgumentParser(
        description="Convert ArcGIS FeatureServer to static Iceberg catalog",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s https://services.arcgis.com/.../FeatureServer ./output
  %(prog)s https://services.arcgis.com/.../FeatureServer ./output --gcs-bucket gs://my-bucket
  %(prog)s https://services.arcgis.com/.../FeatureServer ./output --layers 0,1,5
        """
    )

    parser.add_argument("service_url", help="ArcGIS FeatureServer/MapServer URL")
    parser.add_argument("output_dir", help="Output directory")
    parser.add_argument("--token", help="ArcGIS authentication token")
    parser.add_argument("--namespace", default="default", help="Iceberg namespace name")
    parser.add_argument("--catalog-prefix", default="catalog", help="Catalog URL prefix")
    parser.add_argument("--data-base-url", help="Base URL for data files in catalog metadata")
    parser.add_argument("--gcs-bucket", help="GCS bucket to upload to (e.g., gs://bucket/path)")
    parser.add_argument("--layers", help="Comma-separated layer IDs to convert (default: all)")
    parser.add_argument("-v", "--verbose", action="store_true", help="Verbose output")

    args = parser.parse_args()

    output_path = Path(args.output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    data_dir = output_path / "data"
    data_dir.mkdir(exist_ok=True)

    # Discover layers
    print("Discovering layers from ArcGIS server...")
    try:
        service_info = get_service_info(args.service_url, args.token, args.verbose)
    except Exception as e:
        print(f"Error discovering layers: {e}")
        sys.exit(1)

    print(f"Service: {service_info.name}")
    print(f"Found {len(service_info.layers)} layers")

    # Filter layers if specified
    layers_to_convert = service_info.layers
    if args.layers:
        layer_ids = {int(lid.strip()) for lid in args.layers.split(",")}
        layers_to_convert = [l for l in layers_to_convert if l.id in layer_ids]
        print(f"Filtering to {len(layers_to_convert)} specified layers")

    if not layers_to_convert:
        print("No layers to convert")
        sys.exit(1)

    # Convert each layer
    converted_files = []
    for layer in layers_to_convert:
        # Skip non-geometry layers
        if not layer.geometry_type or layer.geometry_type == "esriGeometryNull":
            print(f"Skipping layer {layer.id} ({layer.name}): no geometry")
            continue

        print(f"Converting layer {layer.id}: {layer.name} ({layer.geometry_type})...")

        layer_url = f"{service_info.service_url}/{layer.id}"
        safe_name = sanitize_name(layer.name)

        layer_dir = data_dir / safe_name
        layer_dir.mkdir(exist_ok=True)
        parquet_file = layer_dir / f"{safe_name}.parquet"

        if convert_layer(layer_url, parquet_file, args.token, args.verbose):
            converted_files.append({
                "name": safe_name,
                "path": str(parquet_file),
            })
            print(f"  Converted to {parquet_file}")
        else:
            print(f"  Failed to convert layer {layer.id}")

    if not converted_files:
        print("No layers were successfully converted")
        sys.exit(1)

    # Generate Iceberg catalog
    print("\nGenerating Iceberg catalog...")
    iceberg_tables = []
    for file_info in converted_files:
        try:
            # Add Iceberg field IDs to parquet file (required for DuckDB compatibility)
            add_iceberg_field_ids(file_info["path"])
            table = parquet_to_iceberg_table(
                file_info["path"],
                table_name=file_info["name"],
                relative_path=f"data/{file_info['name']}/{file_info['name']}.parquet",
            )
            iceberg_tables.append(table)
        except Exception as e:
            print(f"Error creating catalog entry for {file_info['name']}: {e}")

    # Determine data base URL
    data_url = args.data_base_url
    if args.gcs_bucket and not data_url:
        data_url = args.gcs_bucket.replace("gs://", "https://storage.googleapis.com/")
    if not data_url:
        data_url = str(output_path.absolute())

    generate_static_catalog(
        tables=iceberg_tables,
        output_dir=str(output_path),
        namespace=args.namespace,
        prefix=args.catalog_prefix,
        data_base_url=data_url,
        verbose=args.verbose,
    )

    # Generate upload script
    gcs_dir = output_path / "gcs"
    upload_script = generate_upload_script(gcs_dir, converted_files, args.gcs_bucket)
    print(f"Generated upload script: {upload_script}")

    # Upload to GCS if specified
    if args.gcs_bucket:
        print(f"\nUploading to {args.gcs_bucket}...")
        result = subprocess.run(
            ["bash", str(upload_script), args.gcs_bucket],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            print(f"Upload error: {result.stderr}")
        else:
            print(result.stdout)
            print(f"Uploaded to {args.gcs_bucket}")

    # Summary
    print(f"\n{'='*50}")
    print(f"Created Iceberg catalog with {len(iceberg_tables)} tables")
    print(f"Local catalog: {output_path}/v1/")
    print(f"GCS files: {output_path}/gcs/")
    print(f"Data files: {output_path}/data/")
    if args.gcs_bucket:
        public_url = args.gcs_bucket.replace("gs://", "https://storage.googleapis.com/")
        print(f"Catalog URL: {public_url}/v1/config")


if __name__ == "__main__":
    main()
