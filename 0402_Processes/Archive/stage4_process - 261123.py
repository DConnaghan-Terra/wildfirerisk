# 9.	Stage 4: Recalculate using 18 as the divider
# Divide by 18 then take the maximum value from all the fwp data

import sys
import time
from pathlib import Path

import numpy as np
from osgeo import gdal

# Locate config.py
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config

gdal.UseExceptions()

# Settings
DIVISOR = 18
DECIMALS = 2

# Input
FIRE_SRC = config.RESU_DIR / "kent_firerisk_stage3_ras_maximum.tif"

# Epochs
EPOCHS = [
    ("2001-20", "2001-2020"),
    ("2021-40", "2021-2040"),
    ("2041-60", "2041-2060"),
    ("2061-80", "2061-2080"),
]
def main():

    start_time = time.perf_counter()

    if not FIRE_SRC.exists():
        raise FileNotFoundError(FIRE_SRC)

    fire = gdal.Open(str(FIRE_SRC))
    fire_band = fire.GetRasterBand(1)
    fire_data = fire_band.ReadAsArray().astype(np.float32)
    fire_nodata = fire_band.GetNoDataValue()

    for epoch, fwp_epoch in EPOCHS:

        step_start = time.perf_counter()

        FWP_SRC = config.ACTI_DIR / f"kent_{fwp_epoch}_FW_p95_Median.tif"
        FIRE_OUT = config.RESU_DIR / f"kent_firerisk_stage4_ras_{epoch}_divide.tif"
        if not FWP_SRC.exists():
            raise FileNotFoundError(FWP_SRC)

        if FIRE_OUT.exists():
            if not config.OVERWRITE:
                print(f"Skipping existing output: {FIRE_OUT.name}")
                continue
            FIRE_OUT.unlink()

        print(f"\nProcessing epoch: {epoch}")

        fwp = gdal.Open(str(FWP_SRC))
        fwp_band = fwp.GetRasterBand(1)

        # Check grid alignment
        if (
            fwp.RasterXSize != fire.RasterXSize
            or fwp.RasterYSize != fire.RasterYSize
            or fwp.GetGeoTransform() != fire.GetGeoTransform()
            or fwp.GetProjection() != fire.GetProjection()
        ):
            raise RuntimeError(f"Grid mismatch for epoch {epoch}")

        fwp_data = fwp_band.ReadAsArray().astype(np.float32)
        fwp_nodata = fwp_band.GetNoDataValue()

        # Calculate Stage 4, preserving NoData
        valid = np.isfinite(fire_data) & np.isfinite(fwp_data)

        if fire_nodata is not None:
            valid &= fire_data != fire_nodata

        if fwp_nodata is not None:
            valid &= fwp_data != fwp_nodata

        result = np.full(fire_data.shape, -9999, dtype=np.float32)
        result[valid] = np.round(
            fire_data[valid] * (fwp_data[valid] / DIVISOR),
            DECIMALS
        )

        # Create output
        driver = gdal.GetDriverByName("GTiff")
        out = driver.Create(
            str(FIRE_OUT),
            fire.RasterXSize,
            fire.RasterYSize,
            1,
            gdal.GDT_Float32,
            options=["COMPRESS=LZW", "TILED=YES"]
        )

        out.SetGeoTransform(fire.GetGeoTransform())
        out.SetProjection(fire.GetProjection())

        out_band = out.GetRasterBand(1)
        out_band.SetNoDataValue(-9999)
        out_band.WriteArray(result)
        out_band.FlushCache()

        out = None
        fwp = None

        elapsed = time.perf_counter() - step_start
        print(f"Created: {FIRE_OUT.name} | Time: {elapsed:.1f} seconds")

    fire = None

    elapsed = time.perf_counter() - start_time
    print(f"\nStage 4 completed successfully. Time: {elapsed:.1f} seconds")


if __name__ == "__main__":
    main()
