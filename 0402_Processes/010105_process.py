# This is provided as tiles of varying coverage and size but within the UK.
# Merge all available tiles, then reproject and align to the configured
# 10m grid and project extent.

from pathlib import Path
import sys
from osgeo import gdal, osr

# --------------------------------------------------
# PROJECT CONFIGURATION
# --------------------------------------------------

SCRI_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRI_DIR))
import config

gdal.UseExceptions()

# TREE COVER DENSITY SETTINGS
TCD_DIR = config.ORIG_DIR / "010105 Copenicus"

# Automatically find all TIFF files in the source folder
TCD_SRC = sorted(TCD_DIR.glob("*.tif"))

TCD_OUT = config.ACTI_DIR / "uk_treecover_density_ras_copernicus.tif"
TCD_VRT = config.WORK_DIR / "uk_treecover_density_merge.vrt"

# OUTPUT SETTINGS
TCD_WID = round((config.XMAX - config.XMIN) / config.GRID_SIZE)
TCD_HGT = round((config.YMAX - config.YMIN) / config.GRID_SIZE)

# --------------------------------------------------
# MAIN PROCESS
# --------------------------------------------------

def main():

    print("\nCOPERNICUS TREE COVER DENSITY")
    print("-" * 50)

    # CHECK INPUTS
    if not TCD_DIR.exists():
        raise FileNotFoundError(f"Source folder not found: {TCD_DIR}")

    if not TCD_SRC:
        raise FileNotFoundError(f"No TIFF files found in: {TCD_DIR}")

    print(f"\nFound {len(TCD_SRC)} source TIFF files:")

    for TCD_IN in TCD_SRC:
        print(f"  {TCD_IN.name}")

    config.ACTI_DIR.mkdir(parents=True, exist_ok=True)
    config.WORK_DIR.mkdir(parents=True, exist_ok=True)

    # CHECK OVERWRITE
    if TCD_OUT.exists():
        if config.OVERWRITE:
            TCD_OUT.unlink()
        else:
            raise FileExistsError(f"Output already exists: {TCD_OUT}")

    TCD_VRT_DS = None
    TCD_OUT_DS = None

    try:

        # PROCESS 1: MERGE TILES
        print("\nMerging source tiles...")

        if TCD_VRT.exists():
            TCD_VRT.unlink()

        TCD_VRT_DS = gdal.BuildVRT(
            str(TCD_VRT),
            [str(TCD_IN) for TCD_IN in TCD_SRC]
        )

        if TCD_VRT_DS is None:
            raise RuntimeError("Raster merge failed.")

        TCD_VRT_DS = None

        print("Merge completed.")

        # PROCESS 2: REPROJECT AND ALIGN
        print("\nReprojecting and aligning raster...")

        TCD_OUT_DS = gdal.Warp(
            str(TCD_OUT),
            str(TCD_VRT),
            dstSRS=config.OUT_CRS,
            outputBounds=[
                config.XMIN,
                config.YMIN,
                config.XMAX,
                config.YMAX
            ],
            width=TCD_WID,
            height=TCD_HGT,
            resampleAlg="near",
            outputType=gdal.GDT_Byte,
            dstNodata=255,
            creationOptions=[
                "TILED=YES",
                "BLOCKXSIZE=512",
                "BLOCKYSIZE=512",
                "COMPRESS=DEFLATE",
                "BIGTIFF=IF_SAFER"
            ]
        )

        if TCD_OUT_DS is None:
            raise RuntimeError("Raster reprojection failed.")

        TCD_OUT_DS = None

        print(f"Output created: {TCD_OUT.name}")

        # VALIDATE OUTPUT
        print("\nValidating output...")

        TCD_CHK = gdal.Open(str(TCD_OUT), gdal.GA_ReadOnly)

        if TCD_CHK is None:
            raise RuntimeError("Unable to reopen output raster.")

        TCD_GEO = TCD_CHK.GetGeoTransform()
        TCD_BND = TCD_CHK.GetRasterBand(1)

        TCD_EXP_GEO = (
            config.XMIN,
            config.GRID_SIZE,
            0,
            config.YMAX,
            0,
            -config.GRID_SIZE
        )

        if TCD_CHK.RasterXSize != TCD_WID:
            raise ValueError("Incorrect output width.")

        if TCD_CHK.RasterYSize != TCD_HGT:
            raise ValueError("Incorrect output height.")

        if any(
            abs(TCD_GEO[i] - TCD_EXP_GEO[i]) > 0.000001
            for i in range(6)
        ):
            raise ValueError("Incorrect output grid.")

        if TCD_BND.DataType != gdal.GDT_Byte:
            raise ValueError("Output is not Byte data type.")

        if TCD_BND.GetNoDataValue() != 255:
            raise ValueError("Incorrect output NoData value.")

        TCD_CRS = TCD_CHK.GetSpatialRef()
        TCD_EXP_CRS = osr.SpatialReference()
        TCD_EXP_CRS.ImportFromEPSG(27700)

        if not TCD_CRS.IsSame(TCD_EXP_CRS):
            raise ValueError("Output CRS is not EPSG:27700.")

        TCD_CHK = None

        print("  Dimensions: OK")
        print("  Grid alignment: OK")
        print("  CRS: EPSG:27700")
        print("  Data type: Byte")
        print("  NoData: 255")
        print("\nValidation successful.")

    except Exception:
        if TCD_OUT_DS is not None:
            TCD_OUT_DS = None

        if TCD_OUT.exists():
            TCD_OUT.unlink()

        raise

    finally:
        TCD_VRT_DS = None
        TCD_OUT_DS = None

        if TCD_VRT.exists():
            TCD_VRT.unlink()
            print("Temporary VRT deleted.")

    print("\nPROCESS COMPLETED")


# --------------------------------------------------
# RUN SCRIPT
# --------------------------------------------------

if __name__ == "__main__":
    main()
