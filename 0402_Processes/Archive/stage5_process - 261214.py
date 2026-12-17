
import sys
import time
from pathlib import Path

import numpy as np
from osgeo import gdal

# Locate config.py
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config

gdal.UseExceptions()

# Epochs
EPOCHS = ["2001-20", "2021-40", "2041-60", "2061-80"]

# Reclassification
CLASSES = [
    (0, 2, 1),
    (2, 4, 2),
    (4, 8, 3),
    (8, 16, 4),
    (16, 9999, 5),
]

NODATA = -9999

# --------------------------------------------------
# MAIN PROCESS
# --------------------------------------------------

def main():

    start_time = time.perf_counter()

    print("\nSTAGE 5 RECLASSIFICATION")
    print("-" * 50)

    for epoch in EPOCHS:

        step_start = time.perf_counter()

        SRC = config.RESU_DIR / f"kent_firerisk_stage4-{epoch}_ras_divide.tif"
        OUT = config.RESU_DIR / f"kent_firerisk_stage5-{epoch}_ras_reclassified.tif"

        if not SRC.exists():
            raise FileNotFoundError(SRC)

        if OUT.exists():
            if not config.OVERWRITE:
                print(f"Skipping existing output: {OUT.name}")
                continue
            OUT.unlink()

        print(f"\nProcessing: {SRC.name}")

        src = gdal.Open(str(SRC))
        band = src.GetRasterBand(1)

        data = band.ReadAsArray().astype(np.float32)
        src_nodata = band.GetNoDataValue()

        # Initialise output as NoData
        result = np.full(data.shape, NODATA, dtype=np.float32)

        valid = np.isfinite(data)

        if src_nodata is not None:
            valid &= data != src_nodata

        # Apply reclassification
        for minimum, maximum, value in CLASSES:

            if maximum == 9999:
                mask = valid & (data >= minimum) & (data <= maximum)
            else:
                mask = valid & (data >= minimum) & (data < maximum)

            result[mask] = value

        # Create output
        driver = gdal.GetDriverByName("GTiff")
        out = driver.Create(
            str(OUT),
            src.RasterXSize,
            src.RasterYSize,
            1,
            gdal.GDT_Byte,
            options=["COMPRESS=LZW", "TILED=YES"]
        )

        out.SetGeoTransform(src.GetGeoTransform())
        out.SetProjection(src.GetProjection())

        out_band = out.GetRasterBand(1)
        out_band.SetNoDataValue(255)
        out_band.WriteArray(
            np.where(result == NODATA, 255, result).astype(np.uint8)
        )
        out_band.FlushCache()

        out = None
        src = None

        elapsed = time.perf_counter() - step_start
        print(f"Created: {OUT.name} | Time: {elapsed:.1f} seconds")

    elapsed = time.perf_counter() - start_time
    print(f"\nStage 5 completed successfully. Time: {elapsed:.1f} seconds")

# --------------------------------------------------
# RUN SCRIPT
# --------------------------------------------------

if __name__ == "__main__":
    main()
