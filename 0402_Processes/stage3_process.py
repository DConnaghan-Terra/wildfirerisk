
"""
STAGE 3: NUMBA-ONLY MOVING-WINDOW PERCENTILES

Calculates:
    30 m  : 7 x 7  : 90th percentile
    100 m : 21 x 21: 75th percentile
    200 m : 41 x 41: 50th percentile

The three outputs are combined cell-by-cell using their maximum.

Processing is performed in blocks, with a neighbourhood halo around
each block. This avoids loading the full UK raster into memory and
prevents artificial edges at internal block boundaries.

No QGIS, GRASS or SciPy required.
"""

import sys
import time
import math
import traceback
from pathlib import Path

import numpy as np
from osgeo import gdal
from numba import njit, prange


# ============================================================
# CONFIGURATION
# ============================================================

# Add parent directory (wildfirerisk) to Python path.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import config

gdal.UseExceptions()

INPUT_RASTER = (config.RESU_DIR
    / "uk_firerisk_stage2_ras_combined.tif")

OUTPUTS = [
    ("uk_firerisk_stage3p90-30m_ras_combined.tif", 7, 90.0),
    ("uk_firerisk_stage3p75-100m_ras_combined.tif", 21, 75.0),
    ("uk_firerisk_stage3p50-200m_ras_combined.tif", 41, 50.0),
]

FINAL_OUTPUT = (
    config.RESU_DIR
    / "uk_firerisk_stage3_ras_maximum.tif"
)

OUTPUT_NODATA = np.float32(-9999.0)

# Output block dimensions.
# The neighbourhood halo is added around each block automatically.
BLOCK_SIZE = 512

# GeoTIFF creation options.
GTIFF_OPTIONS = [
    "COMPRESS=LZW",
    "PREDICTOR=3",
    "TILED=YES",
    "BLOCKXSIZE=512",
    "BLOCKYSIZE=512",
    "BIGTIFF=IF_SAFER",
]


# ============================================================
# NUMBA IMPLEMENTATION
# ============================================================

@njit
def select_k(values, n, k):
    """In-place quickselect: return the value at sorted rank k."""

    left = 0
    right = n - 1

    while left < right:

        pivot = values[(left + right) // 2]

        i = left
        j = right

        while i <= j:

            while values[i] < pivot:
                i += 1

            while values[j] > pivot:
                j -= 1

            if i <= j:
                temp = values[i]
                values[i] = values[j]
                values[j] = temp

                i += 1
                j -= 1

        if k <= j:
            right = j

        elif k >= i:
            left = i

        else:
            return values[k]

    return values[k]


@njit(parallel=True)
def numba_percentile(
    source,
    nodata,
    window,
    percentile,
    output_height,
    output_width
):
    """
    Calculate a moving-window percentile.

    source must include a halo of window // 2 cells around
    the requested output area.

    The returned array contains only the requested output area.
    """

    halo = window // 2

    output = np.empty(
        (output_height, output_width),
        dtype=np.float32
    )

    for row in prange(output_height):

        for col in range(output_width):

            values = np.empty(
                window * window,
                dtype=np.float32
            )

            n = 0

            for dy in range(-halo, halo + 1):

                for dx in range(-halo, halo + 1):

                    value = source[
                        row + halo + dy,
                        col + halo + dx
                    ]

                    if np.isfinite(value) and value != nodata:

                        values[n] = value
                        n += 1

            if n == 0:

                output[row, col] = nodata
                continue

            # NumPy percentile(method="linear") rank.
            rank = (n - 1) * percentile / 100.0

            lower = int(math.floor(rank))
            upper = int(math.ceil(rank))

            lower_value = select_k(
                values,
                n,
                lower
            )

            if upper == lower:

                result = lower_value

            else:

                # After selecting lower, all values after it
                # are >= lower_value. Their minimum is upper.
                upper_value = values[lower + 1]

                for k in range(lower + 2, n):

                    if values[k] < upper_value:
                        upper_value = values[k]

                fraction = rank - lower

                result = (
                    lower_value
                    + (upper_value - lower_value) * fraction
                )

            output[row, col] = result

    return output


# ============================================================
# RASTER OUTPUT CREATION
# ============================================================

def create_output_raster(
    path,
    width,
    height,
    geotransform,
    projection,
    nodata
):
    """Create an empty, tiled Float32 GeoTIFF."""

    driver = gdal.GetDriverByName("GTiff")

    ds = driver.Create(
        str(path),
        width,
        height,
        1,
        gdal.GDT_Float32,
        options=GTIFF_OPTIONS
    )

    if ds is None:
        raise RuntimeError(
            f"Could not create output raster: {path}"
        )

    ds.SetGeoTransform(geotransform)
    ds.SetProjection(projection)

    band = ds.GetRasterBand(1)
    band.SetNoDataValue(float(nodata))

    return ds


# ============================================================
# BLOCK-BASED PERCENTILE PROCESSING
# ============================================================

def calculate_percentile_raster(
    input_ds,
    output_path,
    window,
    percentile,
    input_nodata
):
    """
    Calculate one complete percentile raster in blocks.

    Each block is read with a halo appropriate to its window size.
    Only the central block is calculated and written.

    At the outer raster boundary, cells beyond the raster extent
    are treated as NoData.
    """

    input_band = input_ds.GetRasterBand(1)

    width = input_ds.RasterXSize
    height = input_ds.RasterYSize

    geotransform = input_ds.GetGeoTransform()
    projection = input_ds.GetProjection()

    halo = window // 2

    output_ds = create_output_raster(
        output_path,
        width,
        height,
        geotransform,
        projection,
        OUTPUT_NODATA
    )

    output_band = output_ds.GetRasterBand(1)

    total_blocks_x = math.ceil(width / BLOCK_SIZE)
    total_blocks_y = math.ceil(height / BLOCK_SIZE)
    total_blocks = total_blocks_x * total_blocks_y

    block_number = 0

    start_time = time.perf_counter()

    print(
        f"\nCalculating {window} x {window}, "
        f"{percentile:g}th percentile",
        flush=True
    )

    print(
        f"Output: {output_path}",
        flush=True
    )

    print(
        f"Raster dimensions: {width:,} x {height:,}",
        flush=True
    )

    print(
        f"Block size: {BLOCK_SIZE} x {BLOCK_SIZE}",
        flush=True
    )

    for yoff in range(0, height, BLOCK_SIZE):

        block_height = min(
            BLOCK_SIZE,
            height - yoff
        )

        for xoff in range(0, width, BLOCK_SIZE):

            block_width = min(
                BLOCK_SIZE,
                width - xoff
            )

            block_number += 1

            # ------------------------------------------------
            # Determine the source read area.
            # ------------------------------------------------

            requested_xoff = xoff - halo
            requested_yoff = yoff - halo

            requested_width = block_width + 2 * halo
            requested_height = block_height + 2 * halo

            # Clip the read area to the raster extent.
            read_xoff = max(0, requested_xoff)
            read_yoff = max(0, requested_yoff)

            read_xend = min(
                width,
                requested_xoff + requested_width
            )

            read_yend = min(
                height,
                requested_yoff + requested_height
            )

            read_width = read_xend - read_xoff
            read_height = read_yend - read_yoff

            # ------------------------------------------------
            # Create a padded source block.
            #
            # Padding outside the raster is NoData.
            # This preserves full neighbourhoods at internal
            # block boundaries.
            # ------------------------------------------------

            source_block = np.full(
                (requested_height, requested_width),
                input_nodata,
                dtype=np.float32
            )

            read_array = input_band.ReadAsArray(
                read_xoff,
                read_yoff,
                read_width,
                read_height
            )

            if read_array is None:
                raise RuntimeError(
                    f"Failed reading source block at "
                    f"X={read_xoff}, Y={read_yoff}"
                )

            destination_xoff = read_xoff - requested_xoff
            destination_yoff = read_yoff - requested_yoff

            source_block[
                destination_yoff:destination_yoff + read_height,
                destination_xoff:destination_xoff + read_width
            ] = read_array

            # ------------------------------------------------
            # Calculate the percentile for this block.
            # ------------------------------------------------

            result = numba_percentile(
                source_block,
                input_nodata,
                window,
                percentile,
                block_height,
                block_width
            )

            # ------------------------------------------------
            # Write the output block.
            # ------------------------------------------------

            output_band.WriteArray(
                result,
                xoff,
                yoff
            )

            # Release block arrays before the next iteration.
            del source_block
            del read_array
            del result

            # Progress report.
            if (
                block_number == 1
                or block_number % 25 == 0
                or block_number == total_blocks
            ):

                elapsed = time.perf_counter() - start_time

                percentage = (
                    100.0 * block_number / total_blocks
                )

                print(
                    f"  Blocks: {block_number:,}/{total_blocks:,} "
                    f"({percentage:.1f}%) "
                    f"| Elapsed: {elapsed / 60:.1f} min",
                    flush=True
                )

    output_band.FlushCache()
    output_ds.FlushCache()

    output_ds = None

    elapsed = time.perf_counter() - start_time

    print(
        f"Completed {window} x {window} in "
        f"{elapsed / 60:.2f} minutes",
        flush=True
    )

    return elapsed


# ============================================================
# FINAL MAXIMUM RASTER
# ============================================================

def calculate_maximum(raster_paths, output_path):
    """
    Calculate the cell-wise maximum of the three percentile
    rasters, using blocks to limit memory use.
    """

    datasets = []
    bands = []

    try:

        for path in raster_paths:

            ds = gdal.Open(
                str(path),
                gdal.GA_ReadOnly
            )

            if ds is None:
                raise RuntimeError(
                    f"Could not open percentile raster: {path}"
                )

            datasets.append(ds)
            bands.append(ds.GetRasterBand(1))

        reference = datasets[0]

        width = reference.RasterXSize
        height = reference.RasterYSize

        geotransform = reference.GetGeoTransform()
        projection = reference.GetProjection()

        # Verify that all input rasters share the same grid.
        for i, ds in enumerate(datasets[1:], start=2):

            if (
                ds.RasterXSize != width
                or ds.RasterYSize != height
            ):
                raise RuntimeError(
                    f"Percentile raster {i} has different dimensions."
                )

            if ds.GetGeoTransform() != geotransform:
                raise RuntimeError(
                    f"Percentile raster {i} has a different geotransform."
                )

            if ds.GetProjection() != projection:
                raise RuntimeError(
                    f"Percentile raster {i} has a different projection."
                )

        output_ds = create_output_raster(
            output_path,
            width,
            height,
            geotransform,
            projection,
            OUTPUT_NODATA
        )

        output_band = output_ds.GetRasterBand(1)

        total_blocks_x = math.ceil(width / BLOCK_SIZE)
        total_blocks_y = math.ceil(height / BLOCK_SIZE)
        total_blocks = total_blocks_x * total_blocks_y

        block_number = 0

        start_time = time.perf_counter()

        print(
            "\nCalculating maximum of the three percentile rasters.",
            flush=True
        )

        for yoff in range(0, height, BLOCK_SIZE):

            block_height = min(
                BLOCK_SIZE,
                height - yoff
            )

            for xoff in range(0, width, BLOCK_SIZE):

                block_width = min(
                    BLOCK_SIZE,
                    width - xoff
                )

                block_number += 1

                output_array = np.full(
                    (block_height, block_width),
                    -np.inf,
                    dtype=np.float32
                )

                any_valid = np.zeros(
                    (block_height, block_width),
                    dtype=np.bool_
                )

                # Read and combine the three corresponding blocks.
                for band in bands:

                    array = band.ReadAsArray(
                        xoff,
                        yoff,
                        block_width,
                        block_height
                    )

                    if array is None:
                        raise RuntimeError(
                            f"Failed reading maximum input block "
                            f"at X={xoff}, Y={yoff}"
                        )

                    valid = (
                        np.isfinite(array)
                        & (array != OUTPUT_NODATA)
                    )

                    np.maximum(
                        output_array,
                        array,
                        out=output_array,
                        where=valid
                    )

                    any_valid |= valid

                    del array
                    del valid

                # Cells invalid in all three inputs become NoData.
                output_array[~any_valid] = OUTPUT_NODATA

                output_band.WriteArray(
                    output_array,
                    xoff,
                    yoff
                )

                del output_array
                del any_valid

                if (
                    block_number == 1
                    or block_number % 25 == 0
                    or block_number == total_blocks
                ):

                    elapsed = time.perf_counter() - start_time

                    percentage = (
                        100.0 * block_number / total_blocks
                    )

                    print(
                        f"  Blocks: {block_number:,}/{total_blocks:,} "
                        f"({percentage:.1f}%) "
                        f"| Elapsed: {elapsed / 60:.1f} min",
                        flush=True
                    )

        output_band.FlushCache()
        output_ds.FlushCache()

        output_ds = None

        elapsed = time.perf_counter() - start_time

        print(
            f"Maximum raster completed in {elapsed / 60:.2f} minutes.",
            flush=True
        )

        return elapsed

    finally:

        bands.clear()
        datasets.clear()


# ============================================================
# MAIN
# ============================================================

def main():

    print("\nSTAGE 3: NUMBA-ONLY PROCESSING")
    print("=" * 65)

    start_total = time.perf_counter()

    # --------------------------------------------------------
    # Check input.
    # --------------------------------------------------------

    if not INPUT_RASTER.exists():
        raise FileNotFoundError(
            f"Input raster does not exist: {INPUT_RASTER}"
        )

##    config.ACTI_DIR.mkdir(
##        parents=True,
##        exist_ok=True
##    )

    config.RESU_DIR.mkdir(parents=True,
                          exist_ok=True)

    # --------------------------------------------------------
    # Prepare output paths.
    # --------------------------------------------------------

    temporary_rasters = [
        config.RESU_DIR / filename
        for filename, _, _ in OUTPUTS
    ]

    all_outputs = temporary_rasters + [FINAL_OUTPUT]

    # Check overwrite conditions before starting.
    for path in all_outputs:

        if path.exists():

            if not config.OVERWRITE:
                raise FileExistsError(
                    f"Output already exists and OVERWRITE is False: {path}"
                )

    # Remove existing outputs when overwrite is enabled.
    if config.OVERWRITE:

        for path in all_outputs:

            if path.exists():

                print(
                    f"Removing existing output: {path}",
                    flush=True
                )

                path.unlink()

    # --------------------------------------------------------
    # Open source raster.
    # --------------------------------------------------------

    print(f"\nOpening input raster: {INPUT_RASTER}",
          flush=True)

    input_ds = gdal.Open(
        str(INPUT_RASTER),
        gdal.GA_ReadOnly
    )

    if input_ds is None:
        raise RuntimeError(
            f"Could not open input raster: {INPUT_RASTER}"
        )

    input_band = input_ds.GetRasterBand(1)

    width = input_ds.RasterXSize
    height = input_ds.RasterYSize

    input_nodata = input_band.GetNoDataValue()

    if input_nodata is None:
        # No explicit NoData value: NaN is used as the comparison
        # sentinel. Non-finite source values are excluded regardless.
        input_nodata = np.float32(np.nan)
    else:
        input_nodata = np.float32(input_nodata)

    print(f"Raster dimensions: {width:,} x {height:,}")
    print(f"Input data type: {gdal.GetDataTypeName(input_band.DataType)}")
    print(f"Input NoData: {input_nodata}")
    print(f"Block size: {BLOCK_SIZE} x {BLOCK_SIZE}")
    print(f"Numba output type: Float32")

    # --------------------------------------------------------
    # Numba compilation warm-up.
    #
    # This ensures the first production block does not include
    # the initial JIT compilation cost.
    # --------------------------------------------------------

    print(
        "\nCompiling Numba functions (warm-up)...",
        flush=True
    )

    warmup = np.ones(
        (45, 45),
        dtype=np.float32
    )

    numba_percentile(
        warmup,
        np.float32(-9999.0),
        7,
        90.0,
        5,
        5
    )

    del warmup

    print(
        "Numba compilation completed.",
        flush=True
    )

    # --------------------------------------------------------
    # Calculate the three percentile rasters.
    # --------------------------------------------------------

    percentile_times = []

    for (
        (filename, window, percentile),
        output_path
    ) in zip(OUTPUTS, temporary_rasters):

        elapsed = calculate_percentile_raster(
            input_ds,
            output_path,
            window,
            percentile,
            input_nodata
        )

        percentile_times.append(elapsed)

    # Close the source before calculating the maximum.
    input_ds = None

    # --------------------------------------------------------
    # Calculate the final maximum raster.
    # --------------------------------------------------------

    maximum_time = calculate_maximum(
        temporary_rasters,
        FINAL_OUTPUT
    )

    # --------------------------------------------------------
    # Summary.
    # --------------------------------------------------------

    total_elapsed = time.perf_counter() - start_total

    print("\n" + "=" * 65)
    print("STAGE 3 COMPLETED")
    print("=" * 65)

    for (filename, window, percentile), elapsed in zip(
        OUTPUTS,
        percentile_times
    ):

        print(
            f"{window} x {window}, "
            f"{percentile:g}th percentile: "
            f"{elapsed / 60:.2f} minutes"
        )

    print(
        f"Final maximum raster: {maximum_time / 60:.2f} minutes"
    )

    print(
        f"\nTotal elapsed time: {total_elapsed / 60:.2f} minutes"
    )

    print("\nPercentile outputs:")

    for path in temporary_rasters:
        print(f"  {path}")

    print("\nFinal output:")
    print(f"  {FINAL_OUTPUT}")
    print("\nSTAGE 3 FINISHED SUCCESSFULLY.")

# ============================================================
# ENTRY POINT
# ============================================================

if __name__ == "__main__":

    try:
        main()
    except Exception:
        print("\nSTAGE 3 FAILED",
              flush=True)
        traceback.print_exc()
        raise
