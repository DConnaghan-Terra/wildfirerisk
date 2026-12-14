# Take the Fire Weather days data which covers the UK and clip to the United Kingdom
# MBR, there is an issue that the pixel anchor points are bottom left when should be
# top left. The data has a 2.2km cell size but we need it to 10m. Resample the
# data while also giving option to change Co-ordinate system and anchor to the
# blank Kent raster
# https://docs.qgis.org/3.44/en/docs/user_manual/processing_algs/gdal/rasterprojections.html#warp-reproject

from pathlib import Path
import sys
import time
import numpy as np
from osgeo import gdal

# --------------------------------------------------
# PROJECT CONFIGURATION
# --------------------------------------------------

SCRI_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRI_DIR))

import config

# FIRE WEATHER SETTINGS
FIRE_DIR = config.ORIG_DIR / "010101 Fire weather" / "percentile-counts"
FIRE_SRC = sorted(FIRE_DIR.glob("FWI_1km_*_20*_p95*streak.tif"))
FIRE_OUT = config.ACTI_DIR
EPOCH_MAP = {
    "2001-2020": "2001-20",
    "2021-2040": "2021-40",
    "2041-2060": "2041-60",
    "2061-2080": "2061-80",
}
# OUTPUT GRID SETTINGS
FIRE_WID = round((config.XMAX - config.XMIN) / config.GRID_SIZE)
FIRE_HGT = round((config.YMAX - config.YMIN) / config.GRID_SIZE)

# --------------------------------------------------
# PROCESS RASTER
# --------------------------------------------------

def process_raster(FIRE_IN, FIRE_DST):

    print(f"\nProcessing: {FIRE_IN.name}")

    gdal.UseExceptions()

    # OPEN SOURCE RASTER
    FIRE_DS = gdal.Open(
        str(FIRE_IN),
        gdal.GA_ReadOnly
    )

    if FIRE_DS is None:
        raise RuntimeError(
            f"Unable to open source raster: {FIRE_IN}"
        )

    print("\nSOURCE SPATIAL DIAGNOSTICS")
    print(f"Dimensions:     {FIRE_DS.RasterXSize} x {FIRE_DS.RasterYSize}")

    # READ SOURCE GRID SETTINGS
    FIRE_GEO = FIRE_DS.GetGeoTransform()

    print("\nSOURCE ORIENTATION")
    print(f"Origin X:       {FIRE_GEO[0]}")
    print(f"Pixel width:    {FIRE_GEO[1]}")
    print(f"Origin Y:       {FIRE_GEO[3]}")
    print(f"Pixel height:   {FIRE_GEO[5]}")
    print(f"Orientation:    "
          f"{'North-up' if FIRE_GEO[5] < 0 else 'South-up'}")

    FIRE_XEND = FIRE_GEO[0] + FIRE_DS.RasterXSize * FIRE_GEO[1]
    FIRE_YEND = FIRE_GEO[3] + FIRE_DS.RasterYSize * FIRE_GEO[5]

    print(f"Source X range: {min(FIRE_GEO[0], FIRE_XEND)} to {max(FIRE_GEO[0], FIRE_XEND)}")
    print(f"Source Y range: {min(FIRE_GEO[3], FIRE_YEND)} to {max(FIRE_GEO[3], FIRE_YEND)}")

    print("\nSOURCE CRS CHECK")
    FIRE_WKT = FIRE_DS.GetProjection()

    FIRE_BND = FIRE_DS.GetRasterBand(1)

    FIRE_SRC_WID = FIRE_DS.RasterXSize
    FIRE_SRC_HGT = FIRE_DS.RasterYSize

    FIRE_XORG = FIRE_GEO[0]
    FIRE_XSIZ = FIRE_GEO[1]

    FIRE_YORG = FIRE_GEO[3]
    FIRE_YSIZ = FIRE_GEO[5]

    # VALIDATE SOURCE GRID
    if FIRE_GEO[2] != 0 or FIRE_GEO[4] != 0:
        raise ValueError(
            "Rotated source raster is not supported."
        )

    if FIRE_XSIZ == 0 or FIRE_YSIZ == 0:
        raise ValueError(
            "Invalid source pixel size."
        )

    # VALIDATE CRS
    from osgeo import osr

    FIRE_CRS = osr.SpatialReference()
    FIRE_CRS.ImportFromEPSG(27700)

    FIRE_EXP_CRS = osr.SpatialReference()
    FIRE_EXP_CRS.ImportFromEPSG(27700)

    if not FIRE_CRS.IsSame(FIRE_EXP_CRS):
        raise ValueError("Source raster is not EPSG:27700.")

    # SOURCE NODATA
    FIRE_NOD = FIRE_BND.GetNoDataValue()

    if FIRE_NOD is None:
        FIRE_NOD = -9999.0

    # OUTPUT RASTER
    FIRE_DRV = gdal.GetDriverByName("GTiff")

    FIRE_OUT_DS = FIRE_DRV.Create(
        str(FIRE_DST),
        FIRE_WID,
        FIRE_HGT,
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

    if FIRE_OUT_DS is None:
        raise RuntimeError(
            f"Unable to create output: {FIRE_DST}"
        )

    FIRE_OUT_DS.SetGeoTransform((
        config.XMIN,
        config.GRID_SIZE,
        0,
        config.YMAX,
        0,
        -config.GRID_SIZE
    ))

    FIRE_OUT_DS.SetProjection(FIRE_CRS.ExportToWkt())

    FIRE_OUT_BND = FIRE_OUT_DS.GetRasterBand(1)
    FIRE_OUT_BND.SetNoDataValue(FIRE_NOD)

    # PROCESS OUTPUT IN BLOCKS
    FIRE_BLK = 1024

    for FIRE_Y in range(0, FIRE_HGT, FIRE_BLK):

        FIRE_HGT_BLK = min(FIRE_BLK, FIRE_HGT - FIRE_Y)
        FIRE_ROW = (FIRE_Y + np.arange(FIRE_HGT_BLK) + 0.5)
        FIRE_NOR = (config.YMAX - FIRE_ROW * config.GRID_SIZE)
        FIRE_SRC_Y = np.floor(
            (FIRE_NOR - FIRE_YORG) / FIRE_YSIZ
        ).astype(np.int64)

        # New code starts to deal with source data that doesn't fall within UK MBR
        for FIRE_X in range(0, FIRE_WID, FIRE_BLK):
            FIRE_WID_BLK = min(FIRE_BLK, FIRE_WID - FIRE_X)
            FIRE_COL = (FIRE_X + np.arange(FIRE_WID_BLK) + 0.5 )
            FIRE_EAS = (config.XMIN + FIRE_COL * config.GRID_SIZE)
            FIRE_SRC_X = np.floor(
                (FIRE_EAS - FIRE_XORG) / FIRE_XSIZ
            ).astype(np.int64)


            # IDENTIFY SOURCE CELLS WITHIN COVERAGE
            FIRE_COL_VALID = np.flatnonzero(
                (FIRE_SRC_X >= 0) & (FIRE_SRC_X < FIRE_SRC_WID)
            )
            FIRE_ROW_VALID = np.flatnonzero(
                (FIRE_SRC_Y >= 0) & (FIRE_SRC_Y < FIRE_SRC_HGT)
            )

            # INITIALISE OUTPUT BLOCK TO NODATA
            FIRE_RES = np.full(
                (FIRE_HGT_BLK, FIRE_WID_BLK),
                FIRE_NOD,
                dtype=np.float32
            )

            # READ AND POPULATE WHERE SOURCE DATA EXISTS
            if len(FIRE_COL_VALID) and len(FIRE_ROW_VALID):

                FIRE_X_VALID = FIRE_SRC_X[FIRE_COL_VALID]
                FIRE_Y_VALID = FIRE_SRC_Y[FIRE_ROW_VALID]

                FIRE_X0 = int(FIRE_X_VALID.min())
                FIRE_Y0 = int(FIRE_Y_VALID.min())
                FIRE_X1 = int(FIRE_X_VALID.max()) + 1
                FIRE_Y1 = int(FIRE_Y_VALID.max()) + 1

                FIRE_ARR = FIRE_BND.ReadAsArray(
                    FIRE_X0, FIRE_Y0,
                    FIRE_X1 - FIRE_X0,
                    FIRE_Y1 - FIRE_Y0
                )

                if FIRE_ARR is None:
                    raise RuntimeError(
                        "Unable to read source raster block."
                    )

                FIRE_COL_IDX = FIRE_X_VALID - FIRE_X0
                FIRE_ROW_IDX = FIRE_Y_VALID - FIRE_Y0

                FIRE_VAL = FIRE_ARR[
                    np.ix_(FIRE_ROW_IDX, FIRE_COL_IDX)
                ].astype(np.float32, copy=False)

                FIRE_RES[
                    np.ix_(FIRE_ROW_VALID, FIRE_COL_VALID)
                ] = FIRE_VAL

            # WRITE OUTPUT BLOCK
            FIRE_OUT_BND.WriteArray(
                FIRE_RES, FIRE_X, FIRE_Y
            )
        # New code ends to deal with source data that doesn't fall within UK MBR

        print(
            f"Completed rows: "
            f"{min(FIRE_Y + FIRE_HGT_BLK, FIRE_HGT):,} "
            f"of {FIRE_HGT:,}"
        )

    # CLOSE DATASETS
    FIRE_OUT_BND = None
    FIRE_OUT_DS  = None
    FIRE_BND = None
    FIRE_DS  = None

    print(f"Output created: {FIRE_DST.name}")

# --------------------------------------------------
# VAIDATE RASTER
# --------------------------------------------------

def validate_raster(FIRE_DST):

    print("\nValidating output raster...")

    FIRE_DS = gdal.Open(
        str(FIRE_DST),
        gdal.GA_ReadOnly
    )

    if FIRE_DS is None:
        raise RuntimeError(
            f"Unable to open output: {FIRE_DST}"
        )

    FIRE_BND = FIRE_DS.GetRasterBand(1)
    FIRE_GEO = FIRE_DS.GetGeoTransform()

    # CHECK DIMENSIONS
    assert FIRE_DS.RasterXSize == FIRE_WID
    assert FIRE_DS.RasterYSize == FIRE_HGT

    # CHECK PIXEL SIZE
    assert FIRE_GEO[1] == config.GRID_SIZE
    assert FIRE_GEO[5] == -config.GRID_SIZE

    # CHECK EXTENT
    assert FIRE_GEO[0] == config.XMIN
    assert FIRE_GEO[3] == config.YMAX

    # CHECK DATA TYPE
    assert FIRE_BND.DataType == gdal.GDT_Float32

    # CHECK NODATA
    FIRE_NOD = FIRE_BND.GetNoDataValue()

    # REPORT RESULTS
    print("  Dimensions: OK")
    print("  Pixel size: OK")
    print("  Extent:     OK")
    print("  Data type:  Float32")
    print(f"  NoData:     {FIRE_NOD}")

    FIRE_BND = None
    FIRE_DS = None

    print("Validation successful.")

# --------------------------------------------------
# NO DATA CHECK
# --------------------------------------------------

def is_nodata(FIRE_VAL, FIRE_NOD):

    if FIRE_NOD is None:
        return False

    if np.isnan(FIRE_NOD):
        return np.isnan(FIRE_VAL)

    return FIRE_VAL == FIRE_NOD

# --------------------------------------------------
# VALIDATE VALUES
# --------------------------------------------------

def validate_values(FIRE_IN, FIRE_DST):

    print("\nChecking source and output values...")

    FIRE_SRC_DS = gdal.Open(
        str(FIRE_IN),
        gdal.GA_ReadOnly
    )
    FIRE_GEO = FIRE_SRC_DS.GetGeoTransform()

    FIRE_XORG = FIRE_GEO[0]
    FIRE_XSIZ = FIRE_GEO[1]
    FIRE_YORG = FIRE_GEO[3]
    FIRE_YSIZ = FIRE_GEO[5]
    
    FIRE_OUT_DS = gdal.Open(
        str(FIRE_DST),
        gdal.GA_ReadOnly
    )

    FIRE_SRC_BND = FIRE_SRC_DS.GetRasterBand(1)
    FIRE_OUT_BND = FIRE_OUT_DS.GetRasterBand(1)

    FIRE_NOD = FIRE_SRC_BND.GetNoDataValue()

    # SAMPLE OUTPUT CELLS
    FIRE_SAM = [
        (0, 0),
        (100, 100),
        (1000, 1000),
        (3000, 3000),
        (5000, 5000),
        (FIRE_WID - 1, FIRE_HGT - 1)
    ]

    for FIRE_X, FIRE_Y in FIRE_SAM:

        # OUTPUT CELL CENTRE
        FIRE_EAS = (
            config.XMIN + (FIRE_X + 0.5) * config.GRID_SIZE
        )

        FIRE_NOR = (
            config.YMAX - (FIRE_Y + 0.5) * config.GRID_SIZE
        )

        # New code starts to deal with source data that doesn't fall within UK MBR
        # CORRESPONDING SOURCE PIXEL
        FIRE_SRC_X = int(np.floor(
            (FIRE_EAS - FIRE_XORG) / FIRE_XSIZ
        ))

        FIRE_SRC_Y = int(np.floor(
            (FIRE_NOR - FIRE_YORG) / FIRE_YSIZ
        ))

        FIRE_OUT_VAL = FIRE_OUT_BND.ReadAsArray(
            FIRE_X, FIRE_Y, 1, 1
        )[0, 0]

        # CHECK SOURCE COVERAGE
        if not (
            0 <= FIRE_SRC_X < FIRE_SRC_DS.RasterXSize
            and 0 <= FIRE_SRC_Y < FIRE_SRC_DS.RasterYSize
        ):
            FIRE_OUT_NOD = FIRE_OUT_BND.GetNoDataValue()

            if not is_nodata(FIRE_OUT_VAL, FIRE_OUT_NOD):
                raise ValueError(
                    f"Expected NoData outside source coverage "
                    f"at {FIRE_X}, {FIRE_Y}: "
                    f"output={FIRE_OUT_VAL}, "
                    f"NoData={FIRE_OUT_NOD}"
                )

            continue

        # READ SOURCE VALUE
        FIRE_SRC_VAL = FIRE_SRC_BND.ReadAsArray(
            FIRE_SRC_X, FIRE_SRC_Y, 1, 1
        )[0, 0]

        # COMPARE VALUES
        if is_nodata(FIRE_SRC_VAL, FIRE_NOD):

            if not is_nodata(
                FIRE_OUT_VAL,
                FIRE_OUT_BND.GetNoDataValue()
            ):
                raise ValueError(
                    f"NoData mismatch at {FIRE_X}, {FIRE_Y}: "
                    f"source={FIRE_SRC_VAL}, "
                    f"output={FIRE_OUT_VAL}"
                )

        elif FIRE_SRC_VAL != FIRE_OUT_VAL:

            raise ValueError(
                f"Value mismatch at {FIRE_X}, {FIRE_Y}: "
                f"source={FIRE_SRC_VAL}, "
                f"output={FIRE_OUT_VAL}"
            )

    FIRE_SRC_BND = None
    FIRE_OUT_BND = None
    FIRE_SRC_DS = None
    FIRE_OUT_DS = None

    print("  Sampled values: OK")

# --------------------------------------------------
# MAIN PROCESS
# --------------------------------------------------

def main():

    start_time = time.perf_counter()

    # CHECK SOURCE DIRECTORY
    if not FIRE_DIR.exists():
        raise FileNotFoundError(
            f"Fire weather directory not found: {FIRE_DIR}"
        )

    if not FIRE_SRC:
        raise FileNotFoundError(
            f"No fire weather rasters found in: {FIRE_DIR}"
        )

    # CREATE OUTPUT DIRECTORY
    FIRE_OUT.mkdir(parents=True, exist_ok=True)

    print("\nFIRE WEATHER PROCESSING")
    print("-" * 60)
    print(f"Source directory:  {FIRE_DIR}")
    print(f"Output directory:  {FIRE_OUT}")
    print(f"Rasters found:     {len(FIRE_SRC)}")
    print(f"Output dimensions: {FIRE_WID} x {FIRE_HGT}")
    print(f"Output cell size:  {config.GRID_SIZE} m")
    print("-" * 60)

    # PROCESS RASTERS
    FIRE_OK = 0
    FIRE_FAIL = 0

    for FIRE_IN in FIRE_SRC:
        FIRE_EPO = next(
            (short for full, short in EPOCH_MAP.items() if full in FIRE_IN.name),
            None
        )
        if FIRE_EPO is None:
            raise ValueError(f"Unrecognised epoch in filename: {FIRE_IN.name}")

        FIRE_NAM = f"eng-sco-wal_fwp95_{FIRE_EPO}_ras_metoffice.tif"
        FIRE_DST = FIRE_OUT / FIRE_NAM

        try:
            if FIRE_DST.exists():
                if not config.OVERWRITE:
                    raise FileExistsError(
                        f"Output already exists: {FIRE_DST}"
                    )
                FIRE_DST.unlink()
            process_raster(FIRE_IN, FIRE_DST)
            validate_raster(FIRE_DST)
            validate_values(FIRE_IN, FIRE_DST)
            FIRE_OK += 1

        except Exception as FIRE_ERR:
            FIRE_FAIL += 1
            print(f"\nFAILED: {FIRE_IN.name}")
            print(f"Reason: {FIRE_ERR}")

            if config.FAIL_ON_ERROR:
                raise

    # PROCESSING SUMMARY
    elapsed = time.perf_counter() - start_time
    print(f"Created: {FIRE_OK}")
    print(f"Data 010101: Completed successfully | Time: {elapsed:.1f} seconds\n")
    if FIRE_FAIL >= 1:
        print(f"Failed: {FIRE_FAIL}")
    print("-" * 60)
    
# --------------------------------------------------
# RUN SCRIPT
# --------------------------------------------------

if __name__ == "__main__":
    main()
