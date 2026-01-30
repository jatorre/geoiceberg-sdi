#!/usr/bin/env python3
"""
SDI Catalog Generator - Create STAC + ISO 19115 Iceberg catalogs with Raquet assets.

This script generates static Iceberg REST catalogs that combine:
- STAC (SpatioTemporal Asset Catalog) for discovery
- ISO 19115 metadata for SDI compliance
- Raquet files as raster data assets

Usage:
    python sdi_catalog.py --config config.yaml --output ./catalog --base-url https://storage.googleapis.com/bucket/catalog
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

try:
    import yaml
    HAS_YAML = True
except ImportError:
    HAS_YAML = False

from iceberg_catalog import (
    generate_sdi_catalog,
    extract_raquet_metadata,
)


def load_config(config_path: str) -> dict:
    """Load configuration from YAML or JSON file."""
    path = Path(config_path)

    with open(path) as f:
        if path.suffix in (".yaml", ".yml"):
            if not HAS_YAML:
                raise ImportError("PyYAML is required for YAML config files. Install with: pip install pyyaml")
            return yaml.safe_load(f)
        else:
            return json.load(f)


def create_example_config() -> dict:
    """Create an example configuration structure."""
    return {
        "collections": [
            {
                "name": "imagery",
                "title": "Satellite Imagery Collection",
                "items": [
                    {
                        "id": "europe_rgb_2024",
                        "title": "Europe RGB Composite 2024",
                        "asset_path": "/path/to/europe.parquet",
                        "stac_info": {
                            "datetime": "2024-01-15T00:00:00Z",
                            "bbox": [0, 40, 45, 67],
                        },
                        "iso_info": {
                            "abstract": "4-band RGB+Alpha satellite imagery covering Europe",
                            "topic_category": "imageryBaseMapsEarthCover",
                            "keywords": ["satellite", "rgb", "europe"],
                            "spatial_representation": "grid",
                            "reference_system": "EPSG:3857",
                            "format_name": "Raquet",
                            "license": "CC-BY-4.0",
                            "contact_organization": "CARTO",
                            "contact_email": "support@carto.com",
                            "contact_role": "distributor",
                            "lineage": "Generated from Sentinel-2 imagery",
                        },
                    }
                ],
            },
            {
                "name": "elevation",
                "title": "Digital Elevation Models",
                "items": [
                    {
                        "id": "world_dem",
                        "title": "World Digital Elevation Model",
                        "asset_path": "/path/to/dem.parquet",
                        "stac_info": {
                            "bbox": [-180, -90, 180, 90],
                        },
                        "iso_info": {
                            "abstract": "Global elevation data derived from SRTM",
                            "topic_category": "elevation",
                            "keywords": ["dem", "elevation", "terrain"],
                            "spatial_representation": "grid",
                            "reference_system": "EPSG:4326",
                            "format_name": "Raquet",
                            "license": "CC0-1.0",
                        },
                    }
                ],
            },
        ]
    }


def main():
    parser = argparse.ArgumentParser(
        description="Generate STAC + ISO 19115 Iceberg catalogs with Raquet assets",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Generate catalog from config file
  python sdi_catalog.py --config sdi_config.yaml --output ./sdi_catalog --base-url https://storage.googleapis.com/mybucket/catalog

  # Print example config
  python sdi_catalog.py --example-config

  # Generate catalog for a single raquet file (quick test)
  python sdi_catalog.py --quick-test /path/to/file.parquet --output ./test_catalog --base-url https://storage.googleapis.com/mybucket
        """,
    )

    parser.add_argument(
        "--config", "-c",
        type=str,
        help="Path to YAML/JSON configuration file",
    )
    parser.add_argument(
        "--output", "-o",
        type=str,
        default="./sdi_catalog",
        help="Output directory for catalog files (default: ./sdi_catalog)",
    )
    parser.add_argument(
        "--base-url", "-u",
        type=str,
        required=False,
        help="Base URL where catalog will be served (e.g., https://storage.googleapis.com/bucket/catalog)",
    )
    parser.add_argument(
        "--example-config",
        action="store_true",
        help="Print example configuration and exit",
    )
    parser.add_argument(
        "--quick-test",
        type=str,
        help="Quick test with a single raquet file",
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Print verbose output",
    )

    args = parser.parse_args()

    # Print example config
    if args.example_config:
        example = create_example_config()
        if HAS_YAML:
            print(yaml.dump(example, default_flow_style=False, sort_keys=False))
        else:
            print(json.dumps(example, indent=2))
        return 0

    # Quick test mode
    if args.quick_test:
        raquet_path = Path(args.quick_test)
        if not raquet_path.exists():
            print(f"Error: File not found: {raquet_path}", file=sys.stderr)
            return 1

        base_url = args.base_url or f"file://{Path(args.output).absolute()}"

        # Extract metadata from raquet file
        metadata = extract_raquet_metadata(str(raquet_path))
        raquet_info = metadata.get("raquet_info", {})
        stac_info = metadata.get("stac_info", {})

        config = {
            "collections": [
                {
                    "name": "test",
                    "title": "Test Collection",
                    "items": [
                        {
                            "id": raquet_path.stem,
                            "title": f"Test: {raquet_path.stem}",
                            "asset_path": str(raquet_path),
                            "stac_info": stac_info,
                            "iso_info": {
                                "abstract": f"Test dataset from {raquet_path.name}",
                                "topic_category": "imageryBaseMapsEarthCover",
                                "format_name": "Raquet",
                                "spatial_representation": "grid",
                            },
                            "raquet_info": raquet_info,
                        }
                    ],
                }
            ]
        }

        print(f"Quick test with: {raquet_path}")
        print(f"Output: {args.output}")
        print(f"Base URL: {base_url}")

        generate_sdi_catalog(
            collections=config["collections"],
            output_dir=args.output,
            data_base_url=base_url,
            verbose=args.verbose,
        )

        print(f"\nCatalog generated at: {args.output}")
        print(f"\nTo query items table:")
        print(f'  iceberg_scan("{base_url}/data/test/items/metadata/v1.metadata.json")')
        print(f"\nTo query raquet data:")
        print(f'  read_raquet("{base_url}/data/test/{raquet_path.stem}/{raquet_path.stem}.parquet")')

        return 0

    # Normal mode - require config
    if not args.config:
        parser.print_help()
        print("\nError: --config is required (or use --quick-test for testing)", file=sys.stderr)
        return 1

    config_path = Path(args.config)
    if not config_path.exists():
        print(f"Error: Config file not found: {config_path}", file=sys.stderr)
        return 1

    config = load_config(str(config_path))

    if "collections" not in config:
        print("Error: Config must have 'collections' key", file=sys.stderr)
        return 1

    base_url = args.base_url or f"file://{Path(args.output).absolute()}"

    print(f"Generating SDI catalog...")
    print(f"  Config: {args.config}")
    print(f"  Output: {args.output}")
    print(f"  Base URL: {base_url}")
    print(f"  Collections: {len(config['collections'])}")

    generate_sdi_catalog(
        collections=config["collections"],
        output_dir=args.output,
        data_base_url=base_url,
        verbose=args.verbose,
    )

    print(f"\nCatalog generated successfully!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
