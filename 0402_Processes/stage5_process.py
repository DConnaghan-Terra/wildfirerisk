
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
# CONFIGURATION
# --------------------------------------------------

EPOCHS = [
    "2001-20",
    "2021-40",
    "2041-60",
    "2061-80"
]

# Reclassification thresholds
CLASSES = [
    (0, 2, 1),
    (2, 4, 2),
    (4, 8, 3),
    (8, 16, 4),
    (16, 9999, 5),
]

# NoData
NODATA = 255

# Tile processing
TILE_SIZE = 1024

# Output settings
OUTPUT_OPTIONS = [
    "TILED=YES",
    "BLOCKXSIZE=512",
    "BLOCKYSIZE=512",
    "COMPRESS=LZW",
    "BIGTIFF=IF_SAFER",
]

# --------------------------------------------------
# PROCESS ONE EPOCH
# --------------------------------------------------

def process_epoch(epoch):

    step_start = time.perf_counter()

    SRC = config.RESU_DIR / (
        f"UK_firerisk_stage4-{epoch}_ras_divide.tif"
    )

    OUT = config.RESU_DIR / (
        f"UK_firerisk_stage5-{epoch}_ras_reclassified.tif"
    )

    if not SRC.exists():
        raise FileNotFoundError(SRC)

    if OUT.exists():

        if not config.OVERWRITE:
            print(f"Skipping existing output: {OUT.name}")
            return

        OUT.unlink()

    print(f"\nProcessing: {SRC.name}", flush=True)

    # Open input raster
    src = gdal.Open(str(SRC), gdal.GA_ReadOnly)

    if src is None:
        raise RuntimeError(f"Could not open: {SRC}")

    try:

        width = src.RasterXSize
        height = src.RasterYSize

        band = src.GetRasterBand(1)
        src_nodata = band.GetNoDataValue()

        # Create output raster
        driver = gdal.GetDriverByName("GTiff")

        out = driver.Create(
            str(OUT),
            width,
            height,
            1,
            gdal.GDT_Byte,
            options=OUTPUT_OPTIONS
        )

        if out is None:
            raise RuntimeError(f"Could not create: {OUT}")

        try:

            out.SetGeoTransform(src.GetGeoTransform())
            out.SetProjection(src.GetProjection())

            out_band = out.GetRasterBand(1)
            out_band.SetNoDataValue(NODATA)

            # Calculate number of tiles
            tiles_x = (width + TILE_SIZE - 1) // TILE_SIZE
            tiles_y = (height + TILE_SIZE - 1) // TILE_SIZE

            total_tiles = tiles_x * tiles_y
            processed_tiles = 0

            report_every = max(1, total_tiles // 20)

            print(
                f"Raster dimensions: {width:,} x {height:,}",
                flush=True
            )

            print(
                f"Processing tiles: {total_tiles:,} "
                f"({TILE_SIZE} x {TILE_SIZE})",
                flush=True
            )

            # ------------------------------------------
            # TILE PROCESSING
            # ------------------------------------------

            for y in range(0, height, TILE_SIZE):

                rows = min(TILE_SIZE, height - y)

                for x in range(0, width, TILE_SIZE):

                    cols = min(TILE_SIZE, width - x)

                    # Read input tile
                    data = band.ReadAsArray(
                        x,
                        y,
                        cols,
                        rows
                    )

                    # Initialise output tile
                    result = np.full(
                        (rows, cols),
                        NODATA,
                        dtype=np.uint8
                    )

                    # Identify valid cells
                    valid = np.isfinite(data)

                    if src_nodata is not None:
                        valid &= data != src_nodata

                    # Apply reclassification
                    for minimum, maximum, value in CLASSES:

                        if maximum == 9999:

                            mask = (
                                valid
                                & (data >= minimum)
                                & (data <= maximum)
                            )

                        else:

                            mask = (
                                valid
                                & (data >= minimum)
                                & (data < maximum)
                            )

                        result[mask] = value

                    # Write output tile
                    out_band.WriteArray(
                        result,
                        x,
                        y
                    )

                    processed_tiles += 1

                    # Progress reporting
                    if (
                        processed_tiles % report_every == 0
                        or processed_tiles == total_tiles
                    ):

                        progress = (
                            processed_tiles / total_tiles
                        ) * 100

                        print(
                            f"{epoch}: {progress:.1f}% "
                            f"({processed_tiles:,}/{total_tiles:,} tiles)",
                            flush=True
                        )

            # Flush output
            out_band.FlushCache()
            out.FlushCache()

        finally:
            out = None

    finally:
        src = None

    elapsed = time.perf_counter() - step_start

    print(
        f"Created: {OUT.name} | Time: {elapsed:.1f} seconds",
        flush=True
    )


# --------------------------------------------------
# MAIN PROCESS
# --------------------------------------------------

def main():

    start_time = time.perf_counter()

    print("\nSTAGE 5 RECLASSIFICATION")
    print("-" * 50)

    for epoch in EPOCHS:

        process_epoch(epoch)

    elapsed = time.perf_counter() - start_time

    print(
        f"\nStage 5 completed successfully. "
        f"Time: {elapsed:.1f} seconds",
        flush=True
    )


# --------------------------------------------------
# RUN SCRIPT
# --------------------------------------------------

if __name__ == "__main__":
    main()
