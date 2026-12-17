
from osgeo import gdal
from pathlib import Path

# =========================================================
# PROJECT DIRECTORIES
# =========================================================

PROJ_DIR = Path(__file__).resolve().parents[2]

DATA_DIR = PROJ_DIR / "01_Data"
SCRI_DIR = PROJ_DIR / "04_Scripts" / "wildfirerisk"

ORIG_DIR = DATA_DIR / "0101_Original"
WORK_DIR = DATA_DIR / "0102_Working"
ACTI_DIR = DATA_DIR / "0103_Active"
RESU_DIR = DATA_DIR / "0104_Results"

CORE_DIR = SCRI_DIR / "0401_Core"
PROC_DIR = SCRI_DIR / "0402_Processes"
LOGS_DIR = SCRI_DIR / "0403_Logs"

rasters = [
    RESU_DIR / "uk_firerisk_stage3_ras_maximum.tif",
    ACTI_DIR / "uk_fwp95_2001-20_ras_metoffice.tif",
]

for raster in rasters:

    ds = gdal.Open(str(raster), gdal.GA_ReadOnly)

    if ds is None:
        print(f"Could not open: {raster}")
        continue

    band = ds.GetRasterBand(1)

    print(f"\nRaster: {raster.name}")
    print(f"Dimensions: {ds.RasterXSize:,} x {ds.RasterYSize:,}")
    print(f"Data type: {gdal.GetDataTypeName(band.DataType)}")
    print(f"Block size: {band.GetBlockSize()}")
    print(f"Compression: {ds.GetMetadataItem('COMPRESSION', 'IMAGE_STRUCTURE')}")
    print(f"Interleave: {ds.GetMetadataItem('INTERLEAVE', 'IMAGE_STRUCTURE')}")

    block_x, block_y = band.GetBlockSize()

    if block_y == 1:
        print("Storage: STRIPED")
    else:
        print(f"Storage: TILED ({block_x} x {block_y})")

    ds = None
