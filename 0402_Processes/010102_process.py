
import sys
import time
from pathlib import Path

import numpy as np
from osgeo import gdal

# Locate config.py
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config

gdal.UseExceptions()

# --------------------------------------------------
# SETTINGS
# --------------------------------------------------

LCM_DIR = config.ORIG_DIR / "010102 Land cover" / "20261104"
LCM_SRC = LCM_DIR / "gblcm2024_10m_clipped.tif"

FUEL_TMP = config.WORK_DIR / "kent_land_cover_clip_intermediate.tif"
FUEL_OUT = config.ACTI_DIR / "kent_fuel_reclass0-2_ras_ceh.tif"

NODATA = 255
BLOCK_SIZE = 1024

# Reclassification lookup
FUEL_TABLE = [
    (1, 1, 2),
    (2, 2, 4),
    (3, 3, 8),
    (4, 4, 2),
    (5, 6, 4),
    (7, 7, 8),
    (8, 8, 4),
    (9, 9, 16),
    (10, 10, 8),
    (11, 11, 2),
    (12, 20, 0),
    (21, 22, 1),
]

# --------------------------------------------------
# MAIN PROCESS
# --------------------------------------------------

def main():

    start_time = time.perf_counter()

    print("\nLAND COVER PROCESSING")
    print("-" * 50)

    config.WORK_DIR.mkdir(parents=True, exist_ok=True)
    config.ACTI_DIR.mkdir(parents=True, exist_ok=True)

    if not LCM_SRC.exists():
        raise FileNotFoundError(LCM_SRC)

    if FUEL_OUT.exists():
        if not config.OVERWRITE:
            raise FileExistsError(FUEL_OUT)
        FUEL_OUT.unlink()

##    if FUEL_TMP.exists():
##        FUEL_TMP.unlink()

    # ----------------------------------------------
    # CLIP AND ALIGN SOURCE RASTER
    # ----------------------------------------------

    print("\nCLIPPING SOURCE RASTER")

    width = round((config.XMAX - config.XMIN) / config.GRID_SIZE)
    height = round((config.YMAX - config.YMIN) / config.GRID_SIZE)

    clipped = gdal.Warp(
        str(FUEL_TMP),
        str(LCM_SRC),
        format="GTiff",
        outputBounds=(
            config.XMIN,
            config.YMIN,
            config.XMAX,
            config.YMAX
        ),
        width=width,
        height=height,
        dstSRS=config.OUT_CRS,
        resampleAlg=gdal.GRA_NearestNeighbour,
        creationOptions=[
            "TILED=YES",
            "COMPRESS=DEFLATE",
            "BIGTIFF=IF_SAFER"
        ]
    )

    if clipped is None:
        raise RuntimeError("Raster clipping failed.")

    print("Clipping completed.")

    # ----------------------------------------------
    # PREPARE RECLASSIFICATION
    # ----------------------------------------------

    print("\nRECLASSIFYING RASTER")

    src_band = clipped.GetRasterBand(1)

    driver = gdal.GetDriverByName("GTiff")
    output = driver.Create(
        str(FUEL_OUT),
        width,
        height,
        1,
        gdal.GDT_Byte,
        options=[
            "TILED=YES",
            "BLOCKXSIZE=512",
            "BLOCKYSIZE=512",
            "COMPRESS=DEFLATE",
            "BIGTIFF=IF_SAFER"
        ]
    )

    output.SetGeoTransform(clipped.GetGeoTransform())
    output.SetProjection(clipped.GetProjection())

    out_band = output.GetRasterBand(1)
    out_band.SetNoDataValue(NODATA)

    # Lookup table: unmatched values become NoData
    lookup = np.full(256, NODATA, dtype=np.uint8)

    for minimum, maximum, value in FUEL_TABLE:
        lookup[minimum:maximum + 1] = value

    # ----------------------------------------------
    # PROCESS IN BLOCKS
    # ----------------------------------------------

    for yoff in range(0, height, BLOCK_SIZE):

        rows = min(BLOCK_SIZE, height - yoff)

        data = src_band.ReadAsArray(
            0, yoff, width, rows
        )

        result = lookup[data]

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
    clipped = None

    # ----------------------------------------------
    # VALIDATE OUTPUT
    # ----------------------------------------------

    print("\nVALIDATING OUTPUT")

    check = gdal.Open(str(FUEL_OUT))

    if check is None:
        raise RuntimeError("Could not open output raster.")

    band = check.GetRasterBand(1)

    if check.RasterXSize != width or check.RasterYSize != height:
        raise RuntimeError("Output dimensions are incorrect.")

    if band.GetNoDataValue() != NODATA:
        raise RuntimeError("Output NoData value is incorrect.")

    print(f"Dimensions: {check.RasterXSize} x {check.RasterYSize}")
    print(f"Data type:  {gdal.GetDataTypeName(band.DataType)}")
    print(f"NoData:     {band.GetNoDataValue()}")

    check = None

    # ----------------------------------------------
    # CLEAN UP
    # ----------------------------------------------

    if FUEL_TMP.exists():
        FUEL_TMP.unlink()

    elapsed = time.perf_counter() - start_time

    print(f"\nOutput created: {FUEL_OUT.name}")
    print(f"PROCESS COMPLETED SUCCESSFULLY | {elapsed:.1f} seconds")

# --------------------------------------------------
# RUN SCRIPT
# --------------------------------------------------

if __name__ == "__main__":
    main()
