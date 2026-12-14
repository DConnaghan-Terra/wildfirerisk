import sys
import time
import math
from pathlib import Path

from osgeo import gdal, ogr, osr

# Locate config.py
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config

gdal.UseExceptions()
ogr.UseExceptions()

# --------------------------------------------------
# SETTINGS
# --------------------------------------------------

EFFIS_DIR = config.ORIG_DIR / "010103_Effis"
EFFIS_SRC = EFFIS_DIR / "modis.ba.poly.shp"

UK_BOUNDARY = config.ACTI_DIR / "uk_admin_boundary_py_ons.gpkg"

# Temporary clipped vector; no intermediate rasters are created.
CLIPPED_VECTOR_TMP = config.WORK_DIR / "effis_uk_clipped.gpkg"

EFFIS_OUT = config.ACTI_DIR / "uk_modis_fires_ras_effis.tif"

ATTRIBUTE_FIELD = "AREA_HA"
RASTER_FIELD = "EFFIS_VAL"

# Zero is used as NoData so unwritten sparse GeoTIFF tiles need not
# be physically initialised. See note in the completion message.
NODATA = 0

# Progress reporting interval
PROGRESS_INTERVAL = 1000


def make_mbr_polygon(target_srs):
    """Create the configured MBR as a polygon in the output CRS."""
    ring = ogr.Geometry(ogr.wkbLinearRing)
    ring.AddPoint(config.XMIN, config.YMIN)
    ring.AddPoint(config.XMAX, config.YMIN)
    ring.AddPoint(config.XMAX, config.YMAX)
    ring.AddPoint(config.XMIN, config.YMAX)
    ring.AddPoint(config.XMIN, config.YMIN)

    polygon = ogr.Geometry(ogr.wkbPolygon)
    polygon.AddGeometry(ring)
    polygon.AssignSpatialReference(target_srs)
    return polygon


def transform_geometry(geometry, coordinate_transform):
    """Clone and transform a geometry, repairing it if needed."""
    result = geometry.Clone()

    if result.Transform(coordinate_transform) != 0:
        raise RuntimeError("Geometry coordinate transformation failed.")

    if not result.IsValid():
        result = result.MakeValid()

    if result is None or result.IsEmpty():
        return None

    return result


def parse_area_ha(raw_value):
    """Convert text AREA_HA to a rounded integer; return None if invalid."""
    if raw_value is None:
        return None

    text_value = str(raw_value).strip()
    if not text_value:
        return None

    # EFFIS values are expected to use a decimal point.
    value = float(text_value.replace(",", ""))

    if not math.isfinite(value):
        return None

    # Conventional rounding for positive area values.
    if value >= 0:
        return int(math.floor(value + 0.5))

    return int(math.ceil(value - 0.5))


def delete_gpkg(path):
    """Remove a GeoPackage and its common SQLite sidecar files."""
    for candidate in (
        path,
        Path(str(path) + "-wal"),
        Path(str(path) + "-shm"),
        Path(str(path) + "-journal"),
    ):
        if candidate.exists():
            candidate.unlink()


def build_uk_clip_geometry(boundary_path, target_srs, mbr_polygon):
    """
    Read and union the UK boundary polygons in the target CRS,
    then intersect the union with the configured MBR.
    """
    print("\nREADING UK ADMINISTRATIVE BOUNDARY")

    boundary_ds = ogr.Open(str(boundary_path), 0)
    if boundary_ds is None:
        raise RuntimeError(f"Could not open UK boundary: {boundary_path}")

    boundary_layer = boundary_ds.GetLayer(0)
    boundary_srs = boundary_layer.GetSpatialRef()

    if boundary_srs is None:
        raise ValueError("UK boundary layer has no defined CRS.")

    boundary_srs = boundary_srs.Clone()
    boundary_srs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)

    target_to_boundary = osr.CoordinateTransformation(
        target_srs, boundary_srs
    )

    # Transform the MBR into the boundary layer CRS to limit boundary reads.
    mbr_in_boundary_crs = mbr_polygon.Clone()
    mbr_in_boundary_crs.Transform(target_to_boundary)
    boundary_layer.SetSpatialFilter(mbr_in_boundary_crs)

    boundary_to_target = osr.CoordinateTransformation(
        boundary_srs, target_srs
    )

    union_geometry = None
    boundary_count = 0

    boundary_layer.ResetReading()
    for feature in boundary_layer:
        source_geometry = feature.GetGeometryRef()
        if source_geometry is None:
            continue

        geometry = transform_geometry(source_geometry, boundary_to_target)
        if geometry is None:
            continue

        if union_geometry is None:
            union_geometry = geometry
        else:
            union_geometry = union_geometry.Union(geometry)

        boundary_count += 1

    boundary_layer.SetSpatialFilter(None)
    boundary_ds = None

    if union_geometry is None or union_geometry.IsEmpty():
        raise RuntimeError(
            "No UK boundary geometry was found within the configured MBR."
        )

    print(f"Boundary features used: {boundary_count:,}")

    # Ensure the clipping geometry cannot extend beyond the configured MBR.
    clip_geometry = union_geometry.Intersection(mbr_polygon)

    if clip_geometry is None or clip_geometry.IsEmpty():
        raise RuntimeError("UK boundary does not intersect the configured MBR.")

    if not clip_geometry.IsValid():
        clip_geometry = clip_geometry.MakeValid()

    return clip_geometry


def create_clipped_effis_vector(
    source_path,
    output_path,
    clip_geometry_target,
    target_srs,
):
    """
    Read EFFIS features, spatially filter them using the UK/MBR envelope,
    transform candidate geometries, intersect them with the UK boundary,
    and write only clipped features to a temporary GeoPackage.
    """
    print("\nCLIPPING EFFIS POLYGONS TO UK BOUNDARY")

    source_ds = ogr.Open(str(source_path), 0)
    if source_ds is None:
        raise RuntimeError(f"Could not open EFFIS source: {source_path}")

    source_layer = source_ds.GetLayer(0)
    source_srs = source_layer.GetSpatialRef()

    if source_srs is None:
        raise ValueError("EFFIS source layer has no defined CRS.")

    source_srs = source_srs.Clone()
    source_srs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)

    source_defn = source_layer.GetLayerDefn()
    source_field_names = [
        source_defn.GetFieldDefn(i).GetName()
        for i in range(source_defn.GetFieldCount())
    ]

    print(f"Available fields: {source_field_names}")

    if ATTRIBUTE_FIELD not in source_field_names:
        raise ValueError(
            f"Attribute '{ATTRIBUTE_FIELD}' not found. "
            f"Available fields: {source_field_names}"
        )

    source_to_target = osr.CoordinateTransformation(
        source_srs, target_srs
    )
    target_to_source = osr.CoordinateTransformation(
        target_srs, source_srs
    )

    # Spatial filtering is performed in the source layer CRS. This limits
    # the EFFIS features that need to be transformed and intersected.
    clip_geometry_source = clip_geometry_target.Clone()
    clip_geometry_source.Transform(target_to_source)
    source_layer.SetSpatialFilter(clip_geometry_source)

    candidate_count = source_layer.GetFeatureCount()
    print(f"EFFIS candidate features within UK/MBR envelope: {candidate_count:,}")

    delete_gpkg(output_path)

    gpkg_driver = ogr.GetDriverByName("GPKG")
    output_ds = gpkg_driver.CreateDataSource(str(output_path))
    if output_ds is None:
        raise RuntimeError(f"Could not create temporary GeoPackage: {output_path}")

    output_layer = output_ds.CreateLayer(
        "effis_uk_clipped",
        srs=target_srs,
        geom_type=ogr.wkbMultiPolygon,
        options=["GEOMETRY_NAME=geom"],
    )

    # Copy original attributes, then append the integer raster attribute.
    for field_index in range(source_defn.GetFieldCount()):
        field_defn = source_defn.GetFieldDefn(field_index)
        if output_layer.CreateField(field_defn) != 0:
            raise RuntimeError(
                f"Could not create output field: {field_defn.GetName()}"
            )

    if output_layer.CreateField(
        ogr.FieldDefn(RASTER_FIELD, ogr.OFTInteger)
    ) != 0:
        raise RuntimeError(f"Could not create field {RASTER_FIELD}.")

    output_defn = output_layer.GetLayerDefn()
    raster_field_index = output_defn.GetFieldIndex(RASTER_FIELD)

    written_count = 0
    skipped_count = 0
    processed_count = 0

    source_layer.ResetReading()

    for source_feature in source_layer:
        processed_count += 1

        source_geometry = source_feature.GetGeometryRef()
        if source_geometry is None:
            skipped_count += 1
            continue

        try:
            area_value = parse_area_ha(
                source_feature.GetField(ATTRIBUTE_FIELD)
            )
        except (TypeError, ValueError, OverflowError):
            area_value = None

        if area_value is None:
            skipped_count += 1
            continue

        geometry_target = transform_geometry(
            source_geometry, source_to_target
        )
        if geometry_target is None:
            skipped_count += 1
            continue

        clipped_geometry = geometry_target.Intersection(
            clip_geometry_target
        )

        if clipped_geometry is None or clipped_geometry.IsEmpty():
            skipped_count += 1
            continue

        if not clipped_geometry.IsValid():
            clipped_geometry = clipped_geometry.MakeValid()

        if clipped_geometry is None or clipped_geometry.IsEmpty():
            skipped_count += 1
            continue

        flat_type = ogr.GT_Flatten(clipped_geometry.GetGeometryType())

        if flat_type == ogr.wkbPolygon:
            clipped_geometry = ogr.ForceToMultiPolygon(clipped_geometry)
        elif flat_type != ogr.wkbMultiPolygon:
            # Ignore non-polygonal results, if any.
            skipped_count += 1
            continue

        output_feature = ogr.Feature(output_defn)

        # Copy source attributes by field index; the new raster field is last.
        for field_index in range(source_defn.GetFieldCount()):
            if source_feature.IsFieldSetAndNotNull(field_index):
                output_feature.SetField(
                    field_index,
                    source_feature.GetField(field_index)
                )

        output_feature.SetField(raster_field_index, area_value)
        output_feature.SetGeometry(clipped_geometry)

        if output_layer.CreateFeature(output_feature) != 0:
            raise RuntimeError("Could not write clipped EFFIS feature.")

        output_feature = None
        written_count += 1

        if processed_count % PROGRESS_INTERVAL == 0:
            print(
                f"Processed {processed_count:,} candidates; "
                f"written {written_count:,}"
            )

    source_layer.SetSpatialFilter(None)
    source_ds = None
    output_ds.FlushCache()
    output_ds = None

    print(f"Candidates processed: {processed_count:,}")
    print(f"Clipped features written: {written_count:,}")
    print(f"Features skipped: {skipped_count:,}")

    if written_count == 0:
        raise RuntimeError("No EFFIS polygons intersected the UK boundary.")

    return written_count


def rasterise_clipped_effis(
    clipped_vector_path,
    output_path,
    width,
    height,
    geotransform,
    target_wkt,
):
    """Rasterise clipped EFFIS polygons directly onto the final 10 m grid."""
    print("\nRASTERISING CLIPPED EFFIS POLYGONS")

    vector_ds = ogr.Open(str(clipped_vector_path), 0)
    if vector_ds is None:
        raise RuntimeError(
            f"Could not open clipped EFFIS vector: {clipped_vector_path}"
        )

    vector_layer = vector_ds.GetLayer(0)

    driver = gdal.GetDriverByName("GTiff")
    raster_ds = driver.Create(
        str(output_path),
        width,
        height,
        1,
        gdal.GDT_Int32,
        options=[
            "TILED=YES",
            "BLOCKXSIZE=512",
            "BLOCKYSIZE=512",
            "COMPRESS=DEFLATE",
            "PREDICTOR=2",
            "BIGTIFF=YES",
            "SPARSE_OK=TRUE",
            "NUM_THREADS=ALL_CPUS",
        ],
    )

    if raster_ds is None:
        raise RuntimeError(f"Could not create output raster: {output_path}")

    raster_ds.SetGeoTransform(geotransform)
    raster_ds.SetProjection(target_wkt)

    band = raster_ds.GetRasterBand(1)
    band.SetNoDataValue(NODATA)

    # Do not Fill() the raster: with SPARSE_OK and NoData=0, unwritten
    # tiles are already zero and need not be written to disk.
    result = gdal.RasterizeLayer(
        raster_ds,
        [1],
        vector_layer,
        options=[f"ATTRIBUTE={RASTER_FIELD}"],
    )

    if result != 0:
        raise RuntimeError("EFFIS rasterisation failed.")

    band.FlushCache()
    raster_ds.FlushCache()

    raster_ds = None
    vector_ds = None

    print("Rasterisation completed.")


def main():
    start_time = time.perf_counter()

    print("\nEFFIS UK POLYGON PROCESSING")
    print("-" * 60)

    config.WORK_DIR.mkdir(parents=True, exist_ok=True)
    config.ACTI_DIR.mkdir(parents=True, exist_ok=True)

    for path in (EFFIS_SRC, UK_BOUNDARY):
        if not path.exists():
            raise FileNotFoundError(path)

    if EFFIS_OUT.exists() or CLIPPED_VECTOR_TMP.exists():
        if not config.OVERWRITE:
            existing = EFFIS_OUT if EFFIS_OUT.exists() else CLIPPED_VECTOR_TMP
            raise FileExistsError(existing)

    if EFFIS_OUT.exists():
        EFFIS_OUT.unlink()

    delete_gpkg(CLIPPED_VECTOR_TMP)

    # Define the exact configured output grid.
    width_float = (
        (config.XMAX - config.XMIN) / config.GRID_SIZE
    )
    height_float = (
        (config.YMAX - config.YMIN) / config.GRID_SIZE
    )

    width = round(width_float)
    height = round(height_float)

    if abs(width - width_float) > 1e-8 or abs(height - height_float) > 1e-8:
        raise ValueError(
            "Configured extent is not an exact multiple of GRID_SIZE."
        )

    print("\nOUTPUT GRID")
    print(f"Extent:      {config.XMIN}, {config.YMIN}, "
          f"{config.XMAX}, {config.YMAX}")
    print(f"Resolution:  {config.GRID_SIZE} m")
    print(f"Width:       {width:,}")
    print(f"Height:      {height:,}")
    print(f"Pixel count: {width * height:,}")

    geotransform = (
        config.XMIN,
        config.GRID_SIZE,
        0,
        config.YMAX,
        0,
        -config.GRID_SIZE,
    )

    target_srs = osr.SpatialReference()
    target_srs.SetFromUserInput(str(config.OUT_CRS))
    target_srs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    target_wkt = target_srs.ExportToWkt()

    # Build one UK clipping geometry, limited to the configured MBR.
    mbr_polygon = make_mbr_polygon(target_srs)
    clip_geometry = build_uk_clip_geometry(
        UK_BOUNDARY,
        target_srs,
        mbr_polygon,
    )

    # Clip vector features first, and convert AREA_HA while writing.
    create_clipped_effis_vector(
        EFFIS_SRC,
        CLIPPED_VECTOR_TMP,
        clip_geometry,
        target_srs,
    )

    # Create only one raster: the final project-aligned raster.
    rasterise_clipped_effis(
        CLIPPED_VECTOR_TMP,
        EFFIS_OUT,
        width,
        height,
        geotransform,
        target_wkt,
    )

    # Validate output metadata.
    print("\nVALIDATING OUTPUT")

    check = gdal.Open(str(EFFIS_OUT), gdal.GA_ReadOnly)
    if check is None:
        raise RuntimeError("Could not reopen final raster.")

    band = check.GetRasterBand(1)

    if check.RasterXSize != width or check.RasterYSize != height:
        raise RuntimeError("Output dimensions are incorrect.")

    if band.DataType != gdal.GDT_Int32:
        raise RuntimeError("Output raster is not Int32.")

    if band.GetNoDataValue() != NODATA:
        raise RuntimeError("Output NoData value is incorrect.")

    print(f"Dimensions: {check.RasterXSize:,} x {check.RasterYSize:,}")
    print(f"Data type:  {gdal.GetDataTypeName(band.DataType)}")
    print(f"NoData:     {band.GetNoDataValue()}")
    print(f"Attribute:  {ATTRIBUTE_FIELD} -> {RASTER_FIELD}")
    check = None

    # Remove temporary clipped vector after successful validation.
    if CLIPPED_VECTOR_TMP.exists():
        delete_gpkg(CLIPPED_VECTOR_TMP)

    elapsed = time.perf_counter() - start_time

    print(f"\nOutput created: {EFFIS_OUT}")
    print(f"PROCESS COMPLETED SUCCESSFULLY | {elapsed:.1f} seconds")


if __name__ == "__main__":
    main()
