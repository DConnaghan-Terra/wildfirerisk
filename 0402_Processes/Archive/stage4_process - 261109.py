import sys
import time
from pathlib import Path

# Locate config.py
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config

from osgeo import gdal

gdal.UseExceptions()

# Settings
DIVISOR = 18
DECIMALS = 2

# Input/output pairs
RASTERS = [
    (
        "kent_firerisk_stage3p90-50m_ras_combined.tif",
        "kent_firerisk_stage4p90-50m_ras_combined.tif",
    ),
    (
        "kent_firerisk_stage3p75-100m_ras_combined.tif",
        "kent_firerisk_stage4p75-100m_ras_combined.tif",
    ),
    (
        "kent_firerisk_stage3p50-250m_ras_combined.tif",
        "kent_firerisk_stage4p50-250m_ras_combined.tif",
    ),
]

for src_name, out_name in RASTERS:
    SRC = config.RESU_DIR / src_name
    OUT = config.RESU_DIR / out_name

    if not SRC.exists():
        raise FileNotFoundError(SRC)

    if OUT.exists() and not config.OVERWRITE:
        print(f"Skipping existing output: {out_name}")
        continue

    start_time = time.perf_counter()
    print(f"Processing: {src_name}")

    src = gdal.Open(str(SRC))
    band = src.GetRasterBand(1)

    nodata = band.GetNoDataValue()

    # Read source values
    data = band.ReadAsArray().astype("float32")

    # Divide and round, preserving NoData
    import numpy as np

    valid = data != nodata if nodata is not None else np.ones(data.shape, dtype=bool)
    data[valid] = np.round(data[valid] / DIVISOR, DECIMALS)

    # Create Float32 output
    driver = gdal.GetDriverByName("GTiff")
    out = driver.Create(
        str(OUT),
        src.RasterXSize,
        src.RasterYSize,
        1,
        gdal.GDT_Float32,
        options=["COMPRESS=LZW", "TILED=YES"],
    )

    out.SetGeoTransform(src.GetGeoTransform())
    out.SetProjection(src.GetProjection())

    out_band = out.GetRasterBand(1)
    out_band.WriteArray(data)

    if nodata is not None:
        out_band.SetNoDataValue(nodata)

    out_band.FlushCache()
    out = None
    src = None

    elapsed = time.perf_counter() - start_time
    print(f"Created: {out_name} | Time: {elapsed:.1f} seconds")

print("Stage 4 completed successfully.")
