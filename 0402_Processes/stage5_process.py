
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
OUTPUT_NODATA = 255

# Processing window size
CHUNK_SIZE = 2048

# --------------------------------------------------
# RECLASSIFICATION FUNCTION
# --------------------------------------------------

def reclassify(data, src_nodata):

    # Initialise output as NoData
    result = np.full(data.shape, OUTPUT_NODATA, dtype=np.uint8)

    # Identify valid pixels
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

    return result

# --------------------------------------------------
# MAIN PROCESS
# --------------------------------------------------

def main():

    start_time = time.perf_counter()

    print("\nSTAGE 5 RECLASSIFICATION")
    print("-" * 50)

    for epoch in EPOCHS:

        step_start = time.perf_counter()

        SRC = config.RESU_DIR / f"uk_firerisk_stage4-{epoch}_ras_divide.tif"
        OUT = config.RESU_DIR / f"uk_firerisk_stage5-{epoch}_ras_reclassified.tif"

        if not SRC.exists():
            raise FileNotFoundError(SRC)

        if OUT.exists():
            if not config.OVERWRITE:
                print(f"Skipping existing output: {OUT.name}")
                continue
            OUT.unlink()

        print(f"\nProcessing: {SRC.name}")

        # Open source raster
        src = gdal.Open(str(SRC), gdal.GA_ReadOnly)

        if src is None:
            raise RuntimeError(f"Could not open raster: {SRC}")

        band = src.GetRasterBand(1)

        cols = src.RasterXSize
        rows = src.RasterYSize

        src_nodata = band.GetNoDataValue()

        # Create output raster
        driver = gdal.GetDriverByName("GTiff")

        out = driver.Create(
            str(OUT),
            cols,
            rows,
            1,
            gdal.GDT_Byte,
            options=[
                "COMPRESS=LZW",
                "TILED=YES",
                "BIGTIFF=IF_SAFER"
            ]
        )

        if out is None:
            raise RuntimeError(f"Could not create output: {OUT}")

        out.SetGeoTransform(src.GetGeoTransform())
        out.SetProjection(src.GetProjection())

        out_band = out.GetRasterBand(1)
        out_band.SetNoDataValue(OUTPUT_NODATA)

        # Calculate total number of windows
        total_windows = (
            ((cols + CHUNK_SIZE - 1) // CHUNK_SIZE)
            *
            ((rows + CHUNK_SIZE - 1) // CHUNK_SIZE)
        )

        window_count = 0

        print(f"Raster dimensions: {cols:,} x {rows:,}")
        print(f"Processing in {CHUNK_SIZE} x {CHUNK_SIZE} windows")
        print(f"Total windows: {total_windows:,}")

        # Process raster in windows
        for y in range(0, rows, CHUNK_SIZE):

            for x in range(0, cols, CHUNK_SIZE):

                width = min(CHUNK_SIZE, cols - x)
                height = min(CHUNK_SIZE, rows - y)

                # Read source window
                data = band.ReadAsArray(
                    x,
                    y,
                    width,
                    height
                )

                # Reclassify window
                result = reclassify(data, src_nodata)

                # Write directly to output
                out_band.WriteArray(
                    result,
                    x, y
                )

                window_count += 1

                # Progress reporting
                if window_count % 100 == 0 or window_count == total_windows:
                    progress = (window_count / total_windows) * 100

                    print(
                        f"Progress: {window_count:,}/{total_windows:,} "
                        f"({progress:.1f}%)",
                        end="\r"
                    )

                # Release arrays
                del data
                del result

        print()

        # Finalise output
        out_band.FlushCache()
        out.FlushCache()

        out = None
        band = None
        src = None

        elapsed = time.perf_counter() - step_start

        print(
            f"Created: {OUT.name} | "
            f"Time: {elapsed:.1f} seconds"
        )

    elapsed = time.perf_counter() - start_time

    print(
        f"\nStage 5 completed successfully. "
        f"Time: {elapsed:.1f} seconds"
    )

# --------------------------------------------------
# RUN SCRIPT
# --------------------------------------------------

if __name__ == "__main__":
    main()
