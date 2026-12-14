import sys
import time
from pathlib import Path

import numpy as np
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

# UK administrative boundary vector
UK_BOUNDARY = config.ACTI_DIR / "uk_admin_boundary_py_ons.gpkg"

# Intermediate files
EFFIS_TMP = config.WORK_DIR / "effis_intermediate.tif"
BOUNDARY_TMP = config.WORK_DIR / "effis_boundary_mask.tif"

EFFIS_VECTOR_TMP = config.WORK_DIR / "effis_reprojected.gpkg"
BOUNDARY_VECTOR_TMP = config.WORK_DIR / "effis_boundary_reprojected.gpkg"

# Final output
EFFIS_OUT = config.ACTI_DIR / "uk_modis_fires_ras_effis.tif"

ATTRIBUTE_FIELD = "AREA_HA"
RASTER_FIELD = "EFFIS_VAL"

NODATA = -9999.0
BLOCK_SIZE = 1024

# --------------------------------------------------
# CONVERT AREA_HA FROM TEXT TO NUMBERIC
# --------------------------------------------------

def convert_attribute_to_integer(layer, field_name):
    """
    Convert a text attribute to integer values, rounded to nearest integer.
    Invalid or empty values become NULL.
    """

    source_index = layer.GetLayerDefn().GetFieldIndex(field_name)

    if source_index < 0:
        raise ValueError(f"Field '{field_name}' not found.")

    output_field = "EFFIS_VAL"

    # Remove the output field if it already exists
    output_index = layer.GetLayerDefn().GetFieldIndex(output_field)

    if output_index >= 0:
        layer.DeleteField(output_index)

    # Create a new integer field
    new_field = ogr.FieldDefn(output_field, ogr.OFTInteger)
    layer.CreateField(new_field)

    output_index = layer.GetLayerDefn().GetFieldIndex(output_field)

    layer.ResetReading()

    for feature in layer:

        raw_value = feature.GetField(field_name)

        try:
            if raw_value is None or str(raw_value).strip() == "":
                raise ValueError("Empty value")

            value = float(str(raw_value).strip().replace(",", ""))

            # Round positive hectare values to nearest integer
            integer_value = int(np.floor(value + 0.5))

            feature.SetField(output_index, integer_value)

        except (TypeError, ValueError):
            feature.SetFieldNull(output_index)

        layer.SetFeature(feature)

    layer.ResetReading()

    return output_field

# --------------------------------------------------
# MAIN PROCESS
# --------------------------------------------------

def main():

    start_time = time.perf_counter()

    print("\nEFFIS POLYGON PROCESSING")
    print("-" * 50)

    config.WORK_DIR.mkdir(parents=True, exist_ok=True)
    config.ACTI_DIR.mkdir(parents=True, exist_ok=True)

    # ----------------------------------------------
    # CHECK INPUTS
    # ----------------------------------------------

    for path in (EFFIS_SRC, UK_BOUNDARY):

        if not path.exists():
            raise FileNotFoundError(path)

    # ----------------------------------------------
    # CHECK OUTPUTS
    # ----------------------------------------------

    output_files = [
        EFFIS_OUT,
        EFFIS_TMP,
        BOUNDARY_TMP,
        EFFIS_VECTOR_TMP,
        BOUNDARY_VECTOR_TMP
    ]

    for path in output_files:

        if path.exists():

            if not config.OVERWRITE:
                raise FileExistsError(path)

            path.unlink()

    # ----------------------------------------------
    # DEFINE OUTPUT GRID FROM CONFIG
    # ----------------------------------------------

    print("\nDEFINING UK 10M GRID")

    width = round(
        (config.XMAX - config.XMIN) / config.GRID_SIZE
    )

    height = round(
        (config.YMAX - config.YMIN) / config.GRID_SIZE
    )

    print(f"Extent:      {config.XMIN}, {config.YMIN}, "
          f"{config.XMAX}, {config.YMAX}")

    print(f"Resolution:  {config.GRID_SIZE} m")
    print(f"Width:       {width:,}")
    print(f"Height:      {height:,}")

    geotransform = (
        config.XMIN,
        config.GRID_SIZE,
        0,
        config.YMAX,
        0,
        -config.GRID_SIZE
    )

    # ----------------------------------------------
    # DEFINE OUTPUT CRS
    # ----------------------------------------------

    target_srs = osr.SpatialReference()
    target_srs.SetFromUserInput(str(config.OUT_CRS))

    target_wkt = target_srs.ExportToWkt()

    # ----------------------------------------------
    # REPROJECT EFFIS VECTOR
    # ----------------------------------------------

    print("\nPREPARING EFFIS VECTOR")

    translated = gdal.VectorTranslate(
        str(EFFIS_VECTOR_TMP),
        str(EFFIS_SRC),
        options = gdal.VectorTranslateOptions(
            format="GPKG",
            dstSRS=config.OUT_CRS,
            layerName="modis.ba.poly",
            layerCreationOptions=["GEOMETRY_NAME=geom"],
            reproject=True,
            geometryType="PROMOTE_TO_MULTI"
        )
    )

    if translated is None:
        raise RuntimeError("EFFIS vector reprojection failed.")

    translated = None

    vector = ogr.Open(str(EFFIS_VECTOR_TMP), 1)
    layer = vector.GetLayer()

    # Check attribute
    layer_defn = layer.GetLayerDefn()

    field_names = [
        layer_defn.GetFieldDefn(i).GetName()
        for i in range(layer_defn.GetFieldCount())
    ]

    print(f"Available fields: {field_names}")

    if ATTRIBUTE_FIELD not in field_names:
        raise ValueError(
            f"Attribute '{ATTRIBUTE_FIELD}' not found. "
            f"Available fields: {field_names}"
        )

    field_index = layer_defn.GetFieldIndex(ATTRIBUTE_FIELD)

    field_type = layer_defn.GetFieldDefn(field_index).GetType()

    print(f"\nConverting {ATTRIBUTE_FIELD} to integer values...")

    RASTER_FIELD = convert_attribute_to_integer(
        layer,
        ATTRIBUTE_FIELD
    )

    print(f"Rasterising field: {RASTER_FIELD}")

##    if field_type not in (
##        ogr.OFTInteger,
##        ogr.OFTInteger64,
##        ogr.OFTReal
##    ):
##        raise ValueError(
##            f"Attribute '{ATTRIBUTE_FIELD}' must be numeric."
##        )

    # ----------------------------------------------
    # REPROJECT UK BOUNDARY VECTOR
    # ----------------------------------------------

    print("\nPREPARING UK ADMINISTRATIVE BOUNDARY")

    translated = gdal.VectorTranslate(
        str(BOUNDARY_VECTOR_TMP),
        str(UK_BOUNDARY),
        options=gdal.VectorTranslateOptions(
            format="GPKG",
            dstSRS=str(config.OUT_CRS)
        )
    )

    if translated is None:
        raise RuntimeError("UK boundary reprojection failed.")

    translated = None

    boundary_vector = ogr.Open(str(BOUNDARY_VECTOR_TMP))
    boundary_layer = boundary_vector.GetLayer()

    # ----------------------------------------------
    # CREATE EFFIS RASTER
    # ----------------------------------------------

    print("\nRASTERISING EFFIS ATTRIBUTE")

    driver = gdal.GetDriverByName("GTiff")

    effis_raster = driver.Create(
        str(EFFIS_TMP),
        width,
        height,
        1,
        gdal.GDT_Float32,
        options=[
            "TILED=YES",
            "BLOCKXSIZE=512",
            "BLOCKYSIZE=512",
            "COMPRESS=DEFLATE",
            "BIGTIFF=IF_SAFER"
        ]
    )

    effis_raster.SetGeoTransform(geotransform)
    effis_raster.SetProjection(target_wkt)

    effis_band = effis_raster.GetRasterBand(1)

    effis_band.SetNoDataValue(NODATA)
    effis_band.Fill(NODATA)

    result = gdal.RasterizeLayer(
        effis_raster,
        [1],
        layer,
        options=[f"ATTRIBUTE={RASTER_FIELD}"]
    )

    if result != 0:
        raise RuntimeError("EFFIS rasterisation failed.")

    effis_band.FlushCache()
    effis_raster.FlushCache()

    effis_raster = None

    print("EFFIS rasterisation completed.")

    # ----------------------------------------------
    # CREATE UK BOUNDARY MASK
    # ----------------------------------------------

    print("\nRASTERISING UK BOUNDARY MASK")

    mask_raster = driver.Create(
        str(BOUNDARY_TMP),
        width,
        height,
        1,
        gdal.GDT_Byte,
        options=[
            "TILED=YES",
            "COMPRESS=DEFLATE",
            "BIGTIFF=IF_SAFER"
        ]
    )

    mask_raster.SetGeoTransform(geotransform)
    mask_raster.SetProjection(target_wkt)

    mask_band = mask_raster.GetRasterBand(1)

    mask_band.SetNoDataValue(0)
    mask_band.Fill(0)

    result = gdal.RasterizeLayer(
        mask_raster,
        [1],
        boundary_layer,
        burn_values=[1]
    )

    if result != 0:
        raise RuntimeError("UK boundary rasterisation failed.")

    mask_band.FlushCache()
    mask_raster.FlushCache()

    mask_raster = None

    print("UK boundary mask completed.")

    # ----------------------------------------------
    # RELEASE VECTOR DATASETS
    # ----------------------------------------------

    vector = None
    layer = None

    boundary_vector = None
    boundary_layer = None

    # ----------------------------------------------
    # CLIP EFFIS TO UK BOUNDARY
    # ----------------------------------------------

    print("\nCLIPPING EFFIS TO UK BOUNDARY")

    source = gdal.Open(str(EFFIS_TMP))
    mask = gdal.Open(str(BOUNDARY_TMP))

    src_band = source.GetRasterBand(1)
    mask_band = mask.GetRasterBand(1)

    output = driver.Create(
        str(EFFIS_OUT),
        width,
        height,
        1,
        gdal.GDT_Float32,
        options=[
            "TILED=YES",
            "BLOCKXSIZE=512",
            "BLOCKYSIZE=512",
            "COMPRESS=DEFLATE",
            "BIGTIFF=IF_SAFER"
        ]
    )

    output.SetGeoTransform(geotransform)
    output.SetProjection(target_wkt)

    out_band = output.GetRasterBand(1)
    out_band.SetNoDataValue(NODATA)

    # Process in blocks
    for yoff in range(0, height, BLOCK_SIZE):

        rows = min(BLOCK_SIZE, height - yoff)

        data = src_band.ReadAsArray(
            0, yoff, width, rows
        )

        boundary_data = mask_band.ReadAsArray(
            0, yoff, width, rows
        )

        valid = (
            (boundary_data == 1)
            & (data != NODATA)
        )

        result = np.where(
            valid,
            data,
            NODATA
        ).astype(np.float32)

        out_band.WriteArray(result, 0, yoff)

        print(
            f"Completed rows: {yoff + rows:,} of {height:,}"
        )

    out_band.FlushCache()
    output.FlushCache()

    # ----------------------------------------------
    # RELEASE DATASETS
    # ----------------------------------------------

    output = None
    source = None
    mask = None

    # ----------------------------------------------
    # VALIDATE OUTPUT
    # ----------------------------------------------

    print("\nVALIDATING OUTPUT")

    check = gdal.Open(str(EFFIS_OUT))

    if check is None:
        raise RuntimeError("Could not open final raster.")

    check_band = check.GetRasterBand(1)

    if check.RasterXSize != width or check.RasterYSize != height:
        raise RuntimeError("Output dimensions are incorrect.")

    if check_band.GetNoDataValue() != NODATA:
        raise RuntimeError("Output NoData value is incorrect.")

    print(f"Dimensions: {check.RasterXSize} x {check.RasterYSize}")
    print(f"Data type:  {gdal.GetDataTypeName(check_band.DataType)}")
    print(f"NoData:     {check_band.GetNoDataValue()}")
    print(f"Source attribute: {ATTRIBUTE_FIELD}")
    print(f"Raster field:     {RASTER_FIELD}")
    print("Raster values:    Integer-valued hectares")
    check = None

    # ----------------------------------------------
    # CLEAN UP
    # ----------------------------------------------

    for path in (
        EFFIS_TMP,
        BOUNDARY_TMP,
        EFFIS_VECTOR_TMP,
        BOUNDARY_VECTOR_TMP
    ):

        if path.exists():
            path.unlink()

    elapsed = time.perf_counter() - start_time

    print(f"\nOutput created: {EFFIS_OUT.name}")

    print(
        f"PROCESS COMPLETED SUCCESSFULLY | {elapsed:.1f} seconds"
    )


# --------------------------------------------------
# RUN SCRIPT
# --------------------------------------------------

if __name__ == "__main__":
    main()
