# Take the Land Cover data from ceh and clip to kent extent
# Take the Land Cover data from ceh and reclassify based on classes defined by
# Steve Buss. He has done this work and unsure which QGIS process used

from pathlib import Path
import os
import sys
from osgeo import gdal
from qgis.core import QgsApplication, QgsRasterLayer
sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)

# --------------------------------------------------
# PROJECT CONFIGURATION
# --------------------------------------------------

SCRI_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRI_DIR))

import config

# LAND COVER SETTINGS
LCM_DIR = config.ORIG_DIR / "010102 Land cover" / "20261104"
LCM_SRC = LCM_DIR / "gblcm2024_10m_clipped.tif"
LCM_OUT = config.ACTI_DIR / "kent_land_cover_ras_ceh.tif"
FUEL_OUT = config.ACTI_DIR / "kent_fuel_reclass0-2_ras_ceh.tif"

# --------------------------------------------------
# RECLASSIFICATION TABLE
# --------------------------------------------------

FUEL_TABLE = [
    1,  1,  2,
    2,  2,  4,
    3,  3,  8,
    4,  4,  2,
    5,  6,  4,
    7,  7,  8,
    8,  8,  4,
    9,  9,  16,
    10, 10, 8,
    11, 11, 2,
    12, 20, 0,
    21, 22, 1
]

# --------------------------------------------------
# MAIN PROCESS
# --------------------------------------------------

def main():

    # INPUT AND OUTPUT
    FUEL_SRC = LCM_SRC
#    FUEL_OUT = config.FUEL_OUT
    FUEL_TMP = config.WORK_DIR / "kent_land_cover_clip_intermediate.tif"
    config.WORK_DIR.mkdir(parents=True, exist_ok=True)

    if FUEL_TMP.exists():
        FUEL_TMP.unlink()

    # CHECK INPUT
    if not FUEL_SRC.exists():
        raise FileNotFoundError(
            f"Source raster not found: {FUEL_SRC}"
        )

    # CHECK OUTPUT
    FUEL_OUT.parent.mkdir(parents=True, exist_ok=True)

    if FUEL_OUT.exists():

        if not config.OVERWRITE:
            raise FileExistsError(
                f"Output already exists: {FUEL_OUT}"
            )
        FUEL_OUT.unlink()

    # INITIALISE GDAL
    gdal.UseExceptions()

    # INITIALISE QGIS
    QgsApplication.setPrefixPath(
        str(config.QGIS_PREFIX),
        True
    )

    QGIS_APP = QgsApplication([], False)
    QGIS_APP.initQgis()

    sys.path.append(
        str(config.QGIS_PREFIX / "python" / "plugins")
    )

    try:
        import processing
        from processing.core.Processing import Processing
        Processing.initialize()

        # ------------------------------------------
        # SOURCE RASTER INFORMATION
        # ------------------------------------------

        FUEL_DS = gdal.Open(str(FUEL_SRC))

        if FUEL_DS is None:
            raise RuntimeError(
                f"Could not open source raster: {FUEL_SRC}"
            )

        print("\nSOURCE RASTER")
        print(f"File: {FUEL_SRC}")
        print(
            f"Dimensions: "
            f"{FUEL_DS.RasterXSize} x {FUEL_DS.RasterYSize}"
        )
        print(
            f"Data type: "
            f"{gdal.GetDataTypeName(FUEL_DS.GetRasterBand(1).DataType)}"
        )
        print(
            f"NoData: "
            f"{FUEL_DS.GetRasterBand(1).GetNoDataValue()}"
        )

        FUEL_DS = None

        # ------------------------------------------
        # CLIP SETTINGS
        # ------------------------------------------

        FUEL_WID = round(
            (config.XMAX - config.XMIN) / config.GRID_SIZE
        )

        FUEL_HGT = round(
            (config.YMAX - config.YMIN) / config.GRID_SIZE
        )

        print("\nCLIP SETTINGS")
        print(f"CRS: {config.OUT_CRS}")
        print(f"Grid size: {config.GRID_SIZE} m")
        print(f"Extent: {config.XMIN}, {config.YMIN}, "
              f"{config.XMAX}, {config.YMAX}")
        print(f"Dimensions: {FUEL_WID} x {FUEL_HGT}")

        # ------------------------------------------
        # CLIP RASTER
        # ------------------------------------------

        print("\nCLIPPING SOURCE RASTER")

        print("DEBUG: Starting GDAL Warp", flush=True)
        FUEL_CLP = gdal.Warp(
            str(FUEL_TMP),
            str(FUEL_SRC),
            format="GTiff",
            outputBounds=(
                config.XMIN,
                config.YMIN,
                config.XMAX,
                config.YMAX
            ),
            width=FUEL_WID,
            height=FUEL_HGT,
            dstSRS=config.OUT_CRS,
            resampleAlg=gdal.GRA_NearestNeighbour,
            creationOptions=[
                "TILED=YES",
                "COMPRESS=DEFLATE",
                "BIGTIFF=IF_SAFER"
            ]
        )

        print("DEBUG: GDAL Warp completed", flush=True)
        if FUEL_CLP is None:
            raise RuntimeError("Raster clipping failed.")

        print(f"Clipped raster: {FUEL_TMP}")
        print("Clipping complete.")

        # ------------------------------------------
        # RECLASSIFY RASTER
        # ------------------------------------------

        print("\nRECLASSIFYING RASTER")

        print("DEBUG: Starting native:reclassifybytable", flush=True)
        # Load clipped raster into QGIS
        FUEL_LYR = QgsRasterLayer(
            str(FUEL_TMP),
            "FUEL_CLP",
            "gdal"
        )

        # Validate QGIS raster layer
        print(f"Temporary file exists: {FUEL_TMP.exists()}")
        print(f"QGIS layer valid: {FUEL_LYR.isValid()}")

        if not FUEL_LYR.isValid():
            raise RuntimeError(
                f"QGIS could not load clipped raster: {FUEL_TMP}"
            )

        print(f"Raster provider: {FUEL_LYR.providerType()}")
        print(f"Raster CRS: {FUEL_LYR.crs().authid()}")

        # Reclassification parameters
        FUEL_PARAMS = {
            "INPUT_RASTER": FUEL_LYR,
            "RASTER_BAND": 1,
            "TABLE": FUEL_TABLE,
            "NO_DATA": 255,
            "RANGE_BOUNDARIES": 2,
            "NODATA_FOR_MISSING": True,
            "DATA_TYPE": 0,
            "CREATE_OPTIONS": (
                "TILED=YES|"
                "BLOCKXSIZE=512|"
                "BLOCKYSIZE=512|"
                "COMPRESS=DEFLATE|"
                "BIGTIFF=IF_SAFER"
            ),
            "OUTPUT": str(FUEL_OUT)
        }

        FUEL_RESULT = processing.run(
            "native:reclassifybytable",
            FUEL_PARAMS
        )
        print("Reclassification complete.")
        print("DEBUG: QGIS reclassification completed", flush=True)

        # Release QGIS raster layer
        FUEL_LYR = None

        # ------------------------------------------
        # CHECK OUTPUT
        # ------------------------------------------

        FUEL_DS = gdal.Open(str(FUEL_OUT))

        if FUEL_DS is None:
            raise RuntimeError(
                f"Could not open output raster: {FUEL_OUT}"
            )
        FUEL_BAND = FUEL_DS.GetRasterBand(1)

        print("\nOUTPUT RASTER")
        print(f"File: {FUEL_OUT}")
        print(
            f"Dimensions: "
            f"{FUEL_DS.RasterXSize} x {FUEL_DS.RasterYSize}"
        )
        print(
            f"Data type: "
            f"{gdal.GetDataTypeName(FUEL_BAND.DataType)}"
        )
        print(f"NoData: {FUEL_BAND.GetNoDataValue()}")
        print(f"Processing result: {FUEL_RESULT}")

        FUEL_DS = None

        print("\nPROCESS COMPLETED SUCCESSFULLY")

    finally:
        # Release QGIS raster layer
        if "FUEL_LYR" in locals():
            FUEL_LYR = None

        # Release GDAL dataset
        if "FUEL_CLP" in locals():
            FUEL_CLP = None

            print("DEBUG: Starting QGIS shutdown", flush=True)
            QGIS_APP.exitQgis()
            print("DEBUG: QGIS shutdown completed", flush=True)

##        # Close QGIS
##        QGIS_APP.exitQgis()

##        # Delete intermediate raster
##        if FUEL_TMP.exists():
##            FUEL_TMP.unlink()
##            print(f"Temporary file deleted: {FUEL_TMP}")

# --------------------------------------------------
# RUN SCRIPT
# --------------------------------------------------

if __name__ == "__main__":
    main()
    print("DEBUG: Main function returned", flush=True)
    os._exit(0)
##if __name__ == "__main__":
##    main()
