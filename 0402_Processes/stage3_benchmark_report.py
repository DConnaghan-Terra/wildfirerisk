
import csv
import sys
from pathlib import Path
from datetime import datetime

import numpy as np
from osgeo import gdal

gdal.UseExceptions()

# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR.parent))

import config

OUT_DIR = (
    config.WORK_DIR
    / "stage3_benchmark_all_methods"
)

TESTS = [
    ("30m_90p", 7, 90),
    ("100m_75p", 21, 75),
    ("200m_50p", 41, 50),
]

# --------------------------------------------------
# RASTER READING
# --------------------------------------------------

def read_raster(path):

    ds = gdal.Open(str(path))

    if ds is None:
        raise RuntimeError(f"Cannot open: {path}")

    band = ds.GetRasterBand(1)

    array = band.ReadAsArray().astype(np.float32)

    nodata = band.GetNoDataValue()

    ds = None

    invalid = ~np.isfinite(array)

    if nodata is not None:
        invalid |= array == nodata

    return array, invalid


# --------------------------------------------------
# COMPARISON
# --------------------------------------------------

def compare_arrays(reference, candidate,
                   reference_invalid, candidate_invalid):

    # GRASS may retain the 3-cell processing halo.
    # Crop both the reference raster AND its NoData mask.

    # Crop the GRASS processing halo to the central 1000 x 1000 cells.

    if candidate.shape == (1000, 1000):

        if reference.shape == (1006, 1006):
            halo = 3

        elif reference.shape == (1020, 1020):
            halo = 10

        elif reference.shape == (1040, 1040):
            halo = 20

        elif reference.shape == candidate.shape:
            halo = 0

        else:
            raise RuntimeError(
                f"Unexpected raster dimensions: "
                f"{reference.shape} vs {candidate.shape}"
            )

        if halo > 0:
            reference = reference[halo:-halo, halo:-halo]
            reference_invalid = reference_invalid[halo:-halo, halo:-halo]

    elif reference.shape != candidate.shape:
        raise RuntimeError(
            f"Unexpected raster dimensions: "
            f"{reference.shape} vs {candidate.shape}"
        )

# Check that the arrays and masks now have matching dimensions.
    if not (
        reference.shape == candidate.shape
        == reference_invalid.shape
        == candidate_invalid.shape
    ):
        raise RuntimeError(
            "Raster and NoData mask dimensions do not match: "
            f"reference={reference.shape}, "
            f"candidate={candidate.shape}, "
            f"reference_invalid={reference_invalid.shape}, "
            f"candidate_invalid={candidate_invalid.shape}"
        )

    # Count cells where NoData status differs.
    nodata_mismatches = np.count_nonzero(
        reference_invalid != candidate_invalid
    )

    # Compare cells that are valid in both rasters.
    valid = ~(reference_invalid | candidate_invalid)

    if not np.any(valid):
        raise RuntimeError("No valid comparison cells.")

    # Identify and report cells with numerical differences.
    difference_2d = np.abs(
        candidate.astype(np.float64)
        - reference.astype(np.float64)
    )

    mismatch_mask = (difference_2d != 0) & valid
    mismatch_positions = np.argwhere(mismatch_mask)

    if mismatch_positions.size > 0:
        print(
            f"\nDetailed mismatch locations: "
            f"{len(mismatch_positions)}"
        )

        for row, col in mismatch_positions:
            print(
                f"  Row {row}, Column {col}: "
                f"GRASS={reference[row, col]:.10g}, "
                f"Candidate={candidate[row, col]:.10g}, "
                f"Difference={difference_2d[row, col]:.10g}"
            )

    ref = reference[valid].astype(np.float64)
    cand = candidate[valid].astype(np.float64)

    difference = np.abs(cand - ref)

    exact = np.count_nonzero(difference == 0)
    total = difference.size

    result = {
        "matching_percentage": 100 * exact / total,
        "mismatches": total - exact,
        "nodata_mismatches": int(nodata_mismatches),
        "max_difference": float(np.max(difference)),
        "mean_difference": float(np.mean(difference)),
        "valid_cells": int(total),
    }

    # Numerical tolerance diagnostics.
    for tolerance in (
        1e-8, 5e-8, 1e-7,
        2e-7, 5e-7, 1e-6
    ):

        count = np.count_nonzero(
            difference <= tolerance
        )

        result[
            f"within_{tolerance:.0e}_pct"
        ] = 100 * count / total

    return result

# --------------------------------------------------
# MAIN
# --------------------------------------------------

def main():

    print("\nREBUILDING STAGE 3 BENCHMARK REPORT")
    print("=" * 65)

    rows = []

    for test_name, window, percentile in TESTS:

        print(f"\nProcessing report: {test_name}")

        grass_path = OUT_DIR / f"{test_name}_grass.tif"
        numba_path = OUT_DIR / f"{test_name}_numba.tif"
        scipy_path = OUT_DIR / f"{test_name}_scipy.tif"

        for path in (grass_path, numba_path, scipy_path):
            if not path.exists():
                raise FileNotFoundError(path)

        grass, grass_invalid = read_raster(grass_path)

        numba, numba_invalid = read_raster(numba_path)

        scipy, scipy_invalid = read_raster(scipy_path)

        numba_result = compare_arrays(
            grass, numba,
            grass_invalid, numba_invalid
        )

        scipy_result = compare_arrays(
            grass, scipy,
            grass_invalid, scipy_invalid
        )

        row = {
            "test": test_name,
            "window": window,
            "percentile": percentile,
        }

        row.update({
            f"numba_{key}": value
            for key, value in numba_result.items()
        })

        row.update({
            f"scipy_{key}": value
            for key, value in scipy_result.items()
        })

        rows.append(row)

        print(
            f"Numba exact match: "
            f"{numba_result['matching_percentage']:.8f}%"
        )

        print(
            f"Numba mismatches: "
            f"{numba_result['mismatches']:,}"
        )

        print(
            f"Numba NoData mismatches: "
            f"{numba_result['nodata_mismatches']:,}"
        )

        print(
            f"Numba maximum difference: "
            f"{numba_result['max_difference']:.12g}"
        )

        print(
            f"SciPy exact match: "
            f"{scipy_result['matching_percentage']:.8f}%"
        )

        print(
            f"SciPy mismatches: "
            f"{scipy_result['mismatches']:,}"
        )

        print(
            f"SciPy NoData mismatches: "
            f"{scipy_result['nodata_mismatches']:,}"
        )

        print(
            f"SciPy maximum difference: "
            f"{scipy_result['max_difference']:.12g}"
        )

    # --------------------------------------------------
    # SAVE CSV
    # --------------------------------------------------

    timestamp = datetime.now().strftime(
        "%Y%m%d_%H%M%S"
    )

    report_path = OUT_DIR / (
        f"stage3_benchmark_rebuilt_{timestamp}.csv"
    )

    fieldnames = list(rows[0].keys())

    with open(
        report_path,
        "w",
        newline="",
        encoding="utf-8"
    ) as f:

        writer = csv.DictWriter(
            f,
            fieldnames=fieldnames
        )

        writer.writeheader()
        writer.writerows(rows)

    print("\n" + "=" * 65)
    print("REPORT REBUILT SUCCESSFULLY")
    print(f"Saved to: {report_path}")
    print("=" * 65)


if __name__ == "__main__":
    main()
