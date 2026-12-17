
"""
STAGE 3 BENCHMARK: GRASS vs NUMBA vs SCIPY

Tests all three Stage 3 neighbourhood calculations:
    30 m  : 7 x 7  : 90th percentile
    100 m : 21 x 21: 75th percentile
    200 m : 41 x 41: 50th percentile

Uses a 1,000 x 1,000 output test area centred on Oxfordshire.
Compares results against GRASS and records processing times.

Run using:
    python-qgis-ltr.bat stage3_benchmark_grass_numba_scipy.py

Keep this script alongside your existing config.py.
"""

import os
import sys
import csv
import time
import math
import traceback

#from pathlib import Path
import numpy as np
from osgeo import gdal

# Add parent directory (wildfirerisk) to Python path
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PARENT_DIR = os.path.dirname(SCRIPT_DIR)

sys.path.insert(0, PARENT_DIR)

import config

# ============================================================
# SETTINGS
# ============================================================

INPUT_RASTER = os.path.join(
    str(config.RESU_DIR),
    "uk_firerisk_stage2_ras_combined.tif"
)

OUTPUT_DIR = os.path.join(
    str(config.WORK_DIR),
    "stage3_benchmark_all_methods"
)

TEST_SIZE = 1000

# Oxfordshire test centre, British National Grid
TEST_EASTING = 451342
TEST_NORTHING = 206181

# Stage 3 calculations
TESTS = [
    {"name": "30m_90p", "window": 7,  "percentile": 90},
    {"name": "100m_75p", "window": 21, "percentile": 75},
    {"name": "200m_50p", "window": 41, "percentile": 50},
]

NODATA_OUTPUT = -9999.0

os.makedirs(OUTPUT_DIR, exist_ok=True)

# ============================================================
# RASTER HELPERS
# ============================================================

def write_raster(path, array, geotransform, projection, nodata):
    driver = gdal.GetDriverByName("GTiff")

    ds = driver.Create(
        path,
        array.shape[1],
        array.shape[0],
        1,
        gdal.GDT_Float32,
        options=["COMPRESS=LZW", "TILED=YES"]
    )

    ds.SetGeoTransform(geotransform)
    ds.SetProjection(projection)

    band = ds.GetRasterBand(1)
    band.SetNoDataValue(float(nodata))
    band.WriteArray(array.astype(np.float32))
    band.FlushCache()

    ds = None

def read_raster(path):
    ds = gdal.Open(path, gdal.GA_ReadOnly)

    if ds is None:
        raise RuntimeError(f"Could not open raster: {path}")

    array = ds.GetRasterBand(1).ReadAsArray()
    nodata = ds.GetRasterBand(1).GetNoDataValue()

    result = {
        "array": array,
        "nodata": nodata,
        "geotransform": ds.GetGeoTransform(),
        "projection": ds.GetProjection(),
        "width": ds.RasterXSize,
        "height": ds.RasterYSize,
    }

    ds = None
    return result

def make_valid_mask(array, nodata):
    valid = np.isfinite(array)

    if nodata is not None:
        valid &= array != nodata

    return valid


def save_array(path, array, geotransform, projection):
    write_raster(
        path,
        array,
        geotransform,
        projection,
        NODATA_OUTPUT
    )

# ============================================================
# NUMBA IMPLEMENTATION
# ============================================================

try:
    from numba import njit, prange
    NUMBA_AVAILABLE = True
except ImportError:
    NUMBA_AVAILABLE = False


if NUMBA_AVAILABLE:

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
        output_size
    ):

        halo = window // 2

        output = np.empty(
            (output_size, output_size),
            dtype=np.float32
        )

        for row in prange(output_size):

            for col in range(output_size):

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

                # NumPy percentile(method="linear") rank
                rank = (n - 1) * percentile / 100.0

                lower = int(math.floor(rank))
                upper = int(math.ceil(rank))

                lower_value = select_k(values, n, lower)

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
# SCIPY IMPLEMENTATION
# ============================================================

try:
    from scipy.ndimage import generic_filter
    SCIPY_AVAILABLE = True
except ImportError:
    SCIPY_AVAILABLE = False


def scipy_percentile(source, nodata, window, percentile):

    def calculate(values):

        valid = values[np.isfinite(values)]

        if nodata is not None:
            valid = valid[valid != nodata]

        if valid.size == 0:
            return NODATA_OUTPUT

        return np.percentile(
            valid,
            percentile,
            method="linear"
        )

    return generic_filter(
        source,
        calculate,
        size=window,
        mode="nearest",
        output=np.float32
    )

# ============================================================
# GRASS INITIALISATION
# ============================================================

def initialise_grass():

    print("\nSTEP 2 - INITIALISING QGIS AND GRASS", flush=True)

    GRASS_DIR = config.QGIS_DIR / "apps" / "grass" / "grass84"

    os.environ["GISBASE"] = str(GRASS_DIR)

    os.environ["PATH"] = os.pathsep.join([
        str(config.QGIS_DIR / "apps" / "qgis-ltr" / "bin"),
        str(GRASS_DIR / "lib"),
        str(GRASS_DIR / "bin"),
        os.environ["PATH"]
    ])

    qgis_python = str(
        config.QGIS_DIR
        / "apps"
        / "qgis-ltr"
        / "python"
        / "plugins"
    )

    if qgis_python not in sys.path:
        sys.path.append(qgis_python)

    from qgis.core import QgsApplication

    QgsApplication.setPrefixPath(
        str(config.QGIS_PREFIX), True
    )

    app = QgsApplication([], False)
    app.initQgis()

    from processing.core.Processing import Processing
    import processing

    Processing.initialize()

    registry = QgsApplication.processingRegistry()

    provider = registry.providerById("grass")

    if provider is None:
        raise RuntimeError(
            "GRASS provider is not registered."
        )

    algorithm = registry.algorithmById("grass:r.neighbors")

    if algorithm is None:
        raise RuntimeError(
            "grass:r.neighbors is unavailable. "
            "Check the GRASS provider configuration."
        )

    print("QGIS and GRASS initialised.", flush=True)
    print("Algorithm: grass:r.neighbors", flush=True)

    return app, processing

# ============================================================
# COMPARISON
# ============================================================


def compare_arrays(reference, candidate, reference_nodata,
                   candidate_nodata):

    # Identify valid cells in both rasters.
    valid = np.isfinite(reference) & np.isfinite(candidate)

    if reference_nodata is not None:
        valid &= reference != reference_nodata

    if candidate_nodata is not None:
        valid &= candidate != candidate_nodata

    # Check NoData mask agreement separately.
    reference_invalid = ~np.isfinite(reference)
    candidate_invalid = ~np.isfinite(candidate)

    if reference_nodata is not None:
        reference_invalid |= reference == reference_nodata

    if candidate_nodata is not None:
        candidate_invalid |= candidate == candidate_nodata

    nodata_mismatches = np.count_nonzero(
        reference_invalid != candidate_invalid
    )

    if not np.any(valid):
        raise RuntimeError("No valid cells available for comparison.")

    # Exact comparison.
    ref64 = reference[valid].astype(np.float64)
    cand64 = candidate[valid].astype(np.float64)

    difference = np.abs(cand64 - ref64)

    exact_matches = np.count_nonzero(difference == 0)
    total = difference.size
    mismatches = total - exact_matches

    max_difference = float(np.max(difference))
    mean_difference = float(np.mean(difference))

    print("\nNUMERICAL TOLERANCE DIAGNOSTIC")
    print("-" * 50)

    print(f"Valid cells: {total:,}")
    print(f"Exact matches: {exact_matches:,}")
    print(f"Mismatches: {mismatches:,}")
    print(f"NoData mismatches: {nodata_mismatches:,}")
    print(f"Maximum difference: {max_difference:.12g}")
    print(f"Mean difference: {mean_difference:.12g}")

    for tolerance in (1e-8, 5e-8, 1e-7, 2e-7, 5e-7, 1e-6):

        matches = np.count_nonzero(difference <= tolerance)

        print(
            f"Within {tolerance:.0e}: "
            f"{matches:,} / {total:,} "
            f"({100 * matches / total:.6f}%)"
        )

    # Print ten largest differences.
    largest = np.argsort(difference)[-10:][::-1]

    print("\nTEN LARGEST DIFFERENCES")

    for i in largest:
        print(
            f"Reference={ref64[i]:.12g} | "
            f"Candidate={cand64[i]:.12g} | "
            f"Difference={difference[i]:.12g}"
        )

    return {
        "matching_percentage": 100 * exact_matches / total,
        "exact_match_pct": 100 * exact_matches / total,
        "mismatches": mismatches,
        "nodata_mismatches": nodata_mismatches,
        "max_difference": max_difference,
        "mean_difference": mean_difference
    }

def run_grass(
    processing,
    input_path,
    output_path,
    window,
    percentile,
    nprocs=8,
    memory=4096
):
    print(f"\nRunning GRASS: {window}x{window}, "
          f"{percentile}th percentile", flush=True)

    start = time.perf_counter()

    ds = gdal.Open(str(input_path))
    if ds is None:
        raise RuntimeError(f"Cannot open input: {input_path}")

    gt = ds.GetGeoTransform()

    x_min = gt[0]
    x_max = gt[0] + ds.RasterXSize * gt[1]
    y_max = gt[3]
    y_min = gt[3] + ds.RasterYSize * gt[5]

    cellsize = abs(gt[1])
    ds = None

    processing.run(
        "grass:r.neighbors",
        {
            "input": str(input_path),
            "selection": None,
            "method": 15,
            "size": window,
            "gauss": None,
            "quantile": percentile / 100.0,
            "-c": False,
            "-a": False,
            "nprocs": nprocs,
            "memory": memory,
            "weight": "",
            "output": str(output_path),
            "GRASS_REGION_PARAMETER": (
                f"{x_min},{x_max},{y_min},{y_max}"
            ),
            "GRASS_REGION_CELLSIZE_PARAMETER": cellsize
        }
    )

    elapsed = time.perf_counter() - start

    if not os.path.exists(output_path):
        raise RuntimeError(
            f"GRASS output was not created: {output_path}"
        )

    print(f"GRASS completed in {elapsed:.2f} seconds",
          flush=True)

    return elapsed

# ============================================================
# MAIN BENCHMARK
# ============================================================

def main():

    print("\nSTAGE 3: GRASS vs NUMBA vs SCIPY")
    print("=" * 65)

    if not os.path.exists(INPUT_RASTER):
        raise FileNotFoundError(INPUT_RASTER)

    if not NUMBA_AVAILABLE:
        print("WARNING: Numba is not installed.")
        print("Install it in the QGIS Python environment to test it.")

    if not SCIPY_AVAILABLE:
        print("WARNING: SciPy is not installed.")

    raster = read_raster(INPUT_RASTER)

    gt = raster["geotransform"]
    projection = raster["projection"]
    nodata = raster["nodata"]

    # Convert the BNG test centre to pixel coordinates.
    pixel_x = int((TEST_EASTING - gt[0]) / gt[1])
    pixel_y = int((TEST_NORTHING - gt[3]) / gt[5])

    output_xoff = pixel_x - TEST_SIZE // 2
    output_yoff = pixel_y - TEST_SIZE // 2

    max_halo = max(t["window"] // 2 for t in TESTS)

    clip_xoff = output_xoff - max_halo
    clip_yoff = output_yoff - max_halo

    clip_size = TEST_SIZE + 2 * max_halo

    if (
        clip_xoff < 0
        or clip_yoff < 0
        or clip_xoff + clip_size > raster["width"]
        or clip_yoff + clip_size > raster["height"]
    ):
        raise ValueError("Benchmark area is outside the raster.")

    print(f"Raster dimensions: {raster['width']:,} x {raster['height']:,}")
    print(f"Output test area: {TEST_SIZE} x {TEST_SIZE}")
    print(f"Maximum halo: {max_halo}")
    print(f"Clip dimensions: {clip_size} x {clip_size}")
    print(f"Pixel offset: X={clip_xoff}, Y={clip_yoff}")

    # Read the largest clip once. Smaller windows use a smaller
    # subsection of this same clip.
    ds = gdal.Open(INPUT_RASTER, gdal.GA_ReadOnly)

    source = ds.GetRasterBand(1).ReadAsArray(
        clip_xoff,
        clip_yoff,
        clip_size,
        clip_size
    )

    clip_gt = list(gt)
    clip_gt[0] = gt[0] + clip_xoff * gt[1]
    clip_gt[3] = gt[3] + clip_yoff * gt[5]
    clip_gt = tuple(clip_gt)

    ds = None

    valid_count = np.count_nonzero(make_valid_mask(source, nodata))
    print(f"Clip valid cells: {valid_count:,}")
    print(f"Clip NoData cells: {source.size - valid_count:,}")

    clip_path = os.path.join(OUTPUT_DIR, "benchmark_input_clip.tif")

    write_raster(
        clip_path,
        source,
        clip_gt,
        projection,
        nodata if nodata is not None else NODATA_OUTPUT
    )

    # Initialise QGIS / GRASS.
    print("\nInitialising GRASS...")
    qgs, processing = initialise_grass()
    print("GRASS initialised.")

    # Numba compilation warm-up. This is deliberately excluded
    # from the benchmark execution time.
    if NUMBA_AVAILABLE:

        print("\nCompiling Numba function (warm-up)...")

        warmup = np.ones((45, 45), dtype=np.float32)

        numba_percentile(
            warmup,
            -9999.0,
            7,
            90.0,
            5
        )

        print("Numba compilation completed.")

    results = []

    # ========================================================
    # RUN EACH OF THE THREE CALCULATIONS
    # ========================================================

    for test in TESTS:

        name = test["name"]
        window = test["window"]
        percentile = test["percentile"]
        halo = window // 2

        print("\n" + "=" * 65)
        print(f"TEST: {name}")
        print(f"Window: {window} x {window}")
        print(f"Percentile: {percentile}")
        print("=" * 65)

        # Crop the largest clip to the correct halo for this test.
        start = max_halo - halo
        end = start + TEST_SIZE + 2 * halo

        test_source = source[start:end, start:end]

        test_gt = list(clip_gt)
        test_gt[0] += start * gt[1]
        test_gt[3] += start * gt[5]
        test_gt = tuple(test_gt)

        input_path = os.path.join(
            OUTPUT_DIR,
            f"{name}_input.tif"
        )

        write_raster(
            input_path,
            test_source,
            test_gt,
            projection,
            nodata if nodata is not None else NODATA_OUTPUT
        )

        crop = (
            slice(halo, halo + TEST_SIZE),
            slice(halo, halo + TEST_SIZE)
        )

        # ----------------------------------------------------
        # GRASS
        # ----------------------------------------------------

        grass_path = os.path.join(
            OUTPUT_DIR,
            f"{name}_grass.tif"
        )

        print("\nRunning GRASS...")

        start_time = time.perf_counter()

        run_grass(
            processing,
            input_path,
            grass_path,
            window,
            percentile
        )

        grass_seconds = time.perf_counter() - start_time

        grass_data = read_raster(grass_path)
        grass_output = grass_data["array"][crop].copy()

        print(f"GRASS time: {grass_seconds:.2f} seconds")

        # ----------------------------------------------------
        # NUMBA
        # ----------------------------------------------------

        numba_seconds = None
        numba_comparison = None

        if NUMBA_AVAILABLE:

            print("\nRunning Numba...")

            start_time = time.perf_counter()

            numba_output = numba_percentile(
                test_source,
                nodata if nodata is not None else NODATA_OUTPUT,
                window,
                float(percentile),
                TEST_SIZE
            )

            numba_seconds = time.perf_counter() - start_time

            numba_path = os.path.join(
                OUTPUT_DIR,
                f"{name}_numba.tif"
            )

            output_gt = list(test_gt)
            output_gt[0] += halo * gt[1]
            output_gt[3] += halo * gt[5]

            save_array(
                numba_path,
                numba_output,
                tuple(output_gt),
                projection
            )

            numba_comparison = compare_arrays(
                grass_output,
                numba_output,
                grass_data["nodata"],
                NODATA_OUTPUT
            )

            print(f"Numba time: {numba_seconds:.2f} seconds")
            print(
                "Numba exact match: "
                f"{numba_comparison['matching_percentage']:.8f}%"
            )
            print(
                "Numba NoData mismatches: "
                f"{numba_comparison['nodata_mismatches']}"
            )

        # ----------------------------------------------------
        # SCIPY
        # ----------------------------------------------------

        scipy_seconds = None
        scipy_comparison = None

        if SCIPY_AVAILABLE:

            print("\nRunning SciPy...")
            print("This calculation may take some time.")

            start_time = time.perf_counter()

            scipy_full = scipy_percentile(
                test_source,
                nodata if nodata is not None else NODATA_OUTPUT,
                window,
                percentile
            )

            scipy_output = scipy_full[crop].copy()

            scipy_seconds = time.perf_counter() - start_time

            scipy_path = os.path.join(
                OUTPUT_DIR,
                f"{name}_scipy.tif"
            )

            save_array(
                scipy_path,
                scipy_output,
                tuple(output_gt),
                projection
            )

            scipy_comparison = compare_arrays(
                grass_output,
                scipy_output,
                grass_data["nodata"],
                NODATA_OUTPUT
            )

            print(f"SciPy time: {scipy_seconds:.2f} seconds")
            print(
                "SciPy exact match: "
                f"{scipy_comparison['matching_percentage']:.8f}%"
            )
            print(
                "SciPy NoData mismatches: "
                f"{scipy_comparison['nodata_mismatches']}"
            )

        results.append({
            "test": name,
            "window": window,
            "percentile": percentile,
            "grass_seconds": grass_seconds,
            "numba_seconds": numba_seconds,
            "scipy_seconds": scipy_seconds,
            "numba_comparison": numba_comparison,
            "scipy_comparison": scipy_comparison,
        })

    # ========================================================
    # FINAL SUMMARY
    # ========================================================

    print("\n\nSTAGE 3 BENCHMARK SUMMARY")
    print("=" * 100)

    header = (
        f"{'Test':<14}"
        f"{'GRASS (s)':>12}"
        f"{'NUMBA (s)':>12}"
        f"{'SCIPY (s)':>12}"
        f"{'Numba match':>16}"
        f"{'SciPy match':>16}"
    )

    print(header)
    print("-" * 100)

    for result in results:

        nc = result["numba_comparison"]
        sc = result["scipy_comparison"]

        numba_match = (
            f"{nc['matching_percentage']:.5f}%"
            if nc else "N/A"
        )

        scipy_match = (
            f"{sc['matching_percentage']:.5f}%"
            if sc else "N/A"
        )

        print(
            f"{result['test']:<14}"
            f"{result['grass_seconds']:>12.2f}"
            f"{result['numba_seconds'] if result['numba_seconds'] is not None else 0:>12.2f}"
            f"{result['scipy_seconds'] if result['scipy_seconds'] is not None else 0:>12.2f}"
            f"{numba_match:>16}"
            f"{scipy_match:>16}"
        )

    print("-" * 100)

    grass_total = sum(r["grass_seconds"] for r in results)

    numba_total = sum(
        r["numba_seconds"] or 0
        for r in results
    )

    scipy_total = sum(
        r["scipy_seconds"] or 0
        for r in results
    )

    print(f"{'TOTAL':<14}{grass_total:>12.2f}{numba_total:>12.2f}{scipy_total:>12.2f}")

    # --------------------------------------------------------
    # SAVE CSV REPORT
    # --------------------------------------------------------

    report_path = os.path.join(
        OUTPUT_DIR,
        "stage3_benchmark_summary.csv"
    )

    with open(report_path, "w", newline="", encoding="utf-8") as f:

        writer = csv.writer(f)

        writer.writerow([
            "Test",
            "Window",
            "Percentile",
            "GRASS seconds",
            "Numba seconds",
            "SciPy seconds",
            "Numba exact match %",
            "Numba mismatches",
            "Numba NoData mismatches",
            "Numba max difference",
            "SciPy exact match %",
            "SciPy mismatches",
            "SciPy NoData mismatches",
            "SciPy max difference",
        ])

        for r in results:

            nc = r["numba_comparison"] or {}
            sc = r["scipy_comparison"] or {}

            writer.writerow([
                r["test"],
                r["window"],
                r["percentile"],
                r["grass_seconds"],
                r["numba_seconds"],
                r["scipy_seconds"],
                nc.get("matching_percentage"),
                nc.get("mismatches"),
                nc.get("nodata_mismatches"),
                nc.get("max_difference"),
                sc.get("matching_percentage"),
                sc.get("mismatches"),
                sc.get("nodata_mismatches"),
                sc.get("max_difference"),
            ])

    print(f"\nCSV report saved: {report_path}")
    print(f"All benchmark outputs saved in: {OUTPUT_DIR}")
    print("\nBENCHMARK COMPLETED.")

    qgs.exitQgis()


if __name__ == "__main__":

    try:
        main()

    except Exception:

        print("\nBENCHMARK FAILED")
        traceback.print_exc()

        raise
