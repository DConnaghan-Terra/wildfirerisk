
from pathlib import Path
import os
import time

import numpy as np
from osgeo import gdal

import sys
from pathlib import Path

# Add the wildfirerisk directory to Python's import path.
SCRIPT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPT_DIR))

import config

# ---------------------------------------------------------
# 1. SETTINGS
# ---------------------------------------------------------

FIRE_RASTER = (
    config.RESU_DIR / "uk_firerisk_stage1_ras_copied.tif"
)

TREE_RASTER = (
    config.ACTI_DIR / "uk_treecover_density_ras_copernicus.tif"
)

LANDCOVER_RASTER = (
    config.ACTI_DIR / "uk_land_cover_ras_ceh.tif"
)

LANDCOVER_CROPPED = (
    config.WORK_DIR / "uk_land_cover_stage2_aligned.tif"
)

OUTPUT_RASTER = (
    config.RESU_DIR / "uk_firerisk_stage2_ras_combined.tif"
)

TEMP_OUTPUT = OUTPUT_RASTER.with_name(
    OUTPUT_RASTER.stem + "_temp.tif"
)

BLOCK_SIZE = 1024

OUTPUT_NODATA = -9999.0

COMPRESSION = "DEFLATE"

gdal.UseExceptions()

# ---------------------------------------------------------
# 2. VALIDATE INPUTS
# ---------------------------------------------------------

def check_input_files():
    inputs = [
        FIRE_RASTER,
        TREE_RASTER,
        LANDCOVER_RASTER,
    ]

    for path in inputs:
        if not path.exists():
            raise FileNotFoundError(
                f"Input raster not found: {path}"
            )

    if OUTPUT_RASTER.exists():
        raise FileExistsError(
            f"Output already exists: {OUTPUT_RASTER}"
        )

    if TEMP_OUTPUT.exists():
        print(f"Removing previous temporary output: {TEMP_OUTPUT}")
        TEMP_OUTPUT.unlink()

    if not LANDCOVER_CROPPED.parent.exists():
        LANDCOVER_CROPPED.parent.mkdir(
            parents=True,
            exist_ok=True
        )

# ---------------------------------------------------------
# 3. OPEN RASTERS AND VALIDATE ALIGNMENT
# ---------------------------------------------------------

def open_inputs():

    fire_ds = gdal.Open(
        str(FIRE_RASTER),
        gdal.GA_ReadOnly
    )

    tree_ds = gdal.Open(
        str(TREE_RASTER),
        gdal.GA_ReadOnly
    )

    land_ds = gdal.Open(
        str(LANDCOVER_RASTER),
        gdal.GA_ReadOnly
    )

    if any(ds is None for ds in [fire_ds, tree_ds, land_ds]):
        raise RuntimeError("Could not open one or more input rasters.")

    fire_gt = fire_ds.GetGeoTransform()
    tree_gt = tree_ds.GetGeoTransform()
    land_gt = land_ds.GetGeoTransform()

    fire_wkt = fire_ds.GetProjection()
    tree_wkt = tree_ds.GetProjection()
    land_wkt = land_ds.GetProjection()

    if fire_ds.RasterXSize != tree_ds.RasterXSize:
        raise ValueError("Fire and tree raster widths differ.")

    if fire_ds.RasterYSize != tree_ds.RasterYSize:
        raise ValueError("Fire and tree raster heights differ.")

    if fire_gt != tree_gt:
        raise ValueError("Fire and tree raster geotransforms differ.")

    if fire_wkt != tree_wkt:
        raise ValueError("Fire and tree raster CRS differ.")

    if fire_wkt != land_wkt:
        raise ValueError("Fire and land-cover raster CRS differ.")

    # Check that the land-cover grid has the same pixel size
    # and orientation as the fire-risk raster.
    if not np.allclose(
        [fire_gt[1], fire_gt[2], fire_gt[4], fire_gt[5]],
        [land_gt[1], land_gt[2], land_gt[4], land_gt[5]]
    ):
        raise ValueError(
            "Fire and land-cover pixel sizes or orientations differ."
        )

    return fire_ds, tree_ds, land_ds


# ---------------------------------------------------------
# 4. PREPARE CROPPED, TILED LAND-COVER RASTER
# ---------------------------------------------------------

def prepare_landcover(fire_ds, land_ds):

    print("\nPreparing cropped land-cover raster...")

    fire_gt = fire_ds.GetGeoTransform()

    width = fire_ds.RasterXSize
    height = fire_ds.RasterYSize

    # Calculate the fire raster's bounding coordinates.
    xmin = fire_gt[0]
    ymax = fire_gt[3]

    xmax = xmin + width * fire_gt[1]
    ymin = ymax + height * fire_gt[5]

    land_gt = land_ds.GetGeoTransform()

    # Calculate corresponding source pixel offsets.
    x_offset_float = (xmin - land_gt[0]) / land_gt[1]
    y_offset_float = (ymax - land_gt[3]) / land_gt[5]

    x_offset = round(x_offset_float)
    y_offset = round(y_offset_float)

    if not np.isclose(x_offset_float, x_offset):
        raise ValueError("Land-cover X offset is not grid-aligned.")

    if not np.isclose(y_offset_float, y_offset):
        raise ValueError("Land-cover Y offset is not grid-aligned.")

    if (
        x_offset < 0
        or y_offset < 0
        or x_offset + width > land_ds.RasterXSize
        or y_offset + height > land_ds.RasterYSize
    ):
        raise ValueError(
            "Fire-risk extent falls outside land-cover raster."
        )

    # Use band 1 only.
    # Translate directly from the source window into a tiled GeoTIFF.
    translate_options = gdal.TranslateOptions(
        format="GTiff",
        srcWin=[
            x_offset,
            y_offset,
            width,
            height
        ],
        bandList=[1],
        creationOptions=[
            "TILED=YES",
            "BLOCKXSIZE=512",
            "BLOCKYSIZE=512",
            f"COMPRESS={COMPRESSION}",
            "PREDICTOR=2",
            "BIGTIFF=IF_SAFER"
        ]
    )

    cropped_ds = gdal.Translate(
        str(LANDCOVER_CROPPED),
        land_ds,
        options=translate_options
    )

    if cropped_ds is None:
        raise RuntimeError("Land-cover cropping failed.")

    cropped_ds.FlushCache()
    cropped_ds = None

    # Validate cropped raster.
    check_ds = gdal.Open(str(LANDCOVER_CROPPED))

    if (
        check_ds.RasterXSize != width
        or check_ds.RasterYSize != height
    ):
        raise RuntimeError(
            "Cropped land-cover dimensions do not match fire raster."
        )

    if check_ds.GetGeoTransform() != fire_gt:
        raise RuntimeError(
            "Cropped land-cover geotransform does not match fire raster."
        )

    check_ds = None

    print("Land-cover crop complete.")


# ---------------------------------------------------------
# 5. CALCULATE STAGE 2
# ---------------------------------------------------------

def calculate_stage2(fire_ds, tree_ds):

    print("\nCalculating Stage 2...")

    width = fire_ds.RasterXSize
    height = fire_ds.RasterYSize

    fire_band = fire_ds.GetRasterBand(1)
    tree_band = tree_ds.GetRasterBand(1)

    fire_nodata = fire_band.GetNoDataValue()
    tree_nodata = tree_band.GetNoDataValue()

    land_ds = gdal.Open(
        str(LANDCOVER_CROPPED),
        gdal.GA_ReadOnly
    )

    if land_ds is None:
        raise RuntimeError("Could not open prepared land-cover raster.")

    land_band = land_ds.GetRasterBand(1)

    # Create temporary output.
    driver = gdal.GetDriverByName("GTiff")

    output_ds = driver.Create(
        str(TEMP_OUTPUT),
        width,
        height,
        1,
        gdal.GDT_Float32,
        options=[
            "TILED=YES",
            f"BLOCKXSIZE={BLOCK_SIZE}",
            f"BLOCKYSIZE={BLOCK_SIZE}",
            f"COMPRESS={COMPRESSION}",
            "PREDICTOR=3",
            "BIGTIFF=IF_SAFER"
        ]
    )

    if output_ds is None:
        raise RuntimeError("Could not create Stage 2 output.")

    output_ds.SetGeoTransform(fire_ds.GetGeoTransform())
    output_ds.SetProjection(fire_ds.GetProjection())

    output_band = output_ds.GetRasterBand(1)
    output_band.SetNoDataValue(OUTPUT_NODATA)

    start_time = time.time()

    total_blocks = (
        ((width + BLOCK_SIZE - 1) // BLOCK_SIZE)
        * ((height + BLOCK_SIZE - 1) // BLOCK_SIZE)
    )

    completed_blocks = 0

    for y in range(0, height, BLOCK_SIZE):

        block_height = min(BLOCK_SIZE, height - y)

        for x in range(0, width, BLOCK_SIZE):

            block_width = min(BLOCK_SIZE, width - x)

            window = (
                x,
                y,
                block_width,
                block_height
            )

            # Read aligned raster blocks.
            fire = fire_band.ReadAsArray(*window)
            tree = tree_band.ReadAsArray(*window)
            land = land_band.ReadAsArray(*window)

            # Start with the original fire-risk values.
            result = fire.astype(np.float32)

            # Identify valid fire-risk pixels.
            valid_fire = np.isfinite(fire)

            if fire_nodata is not None:
                if np.isnan(fire_nodata):
                    valid_fire &= ~np.isnan(fire)
                else:
                    valid_fire &= fire != fire_nodata

            # Identify valid tree-cover pixels.
            valid_tree = np.isfinite(tree)

            if tree_nodata is not None:
                if np.isnan(tree_nodata):
                    valid_tree &= ~np.isnan(tree)
                else:
                    valid_tree &= tree != tree_nodata

            # Suburban land-cover classes.
            suburban = (land == 20) | (land == 21)

            # Apply the tree-cover adjustment only where
            # fire, tree cover and suburban classification are valid.
            adjustment_mask = (
                valid_fire
                & valid_tree
                & suburban
            )

            result[adjustment_mask] += (
                tree[adjustment_mask].astype(np.float32) * 0.01
            )

            # Set invalid fire-risk pixels to output NoData.
            result[~valid_fire] = OUTPUT_NODATA

            # Write block.
            output_band.WriteArray(
                result,
                x,
                y
            )

            completed_blocks += 1

        # Progress reporting after each block row.
        elapsed = time.time() - start_time

        print(
            f"Progress: {completed_blocks}/{total_blocks} blocks "
            f"({completed_blocks / total_blocks * 100:.1f}%) "
            f"| Elapsed: {elapsed / 60:.1f} minutes"
        )

    output_band.FlushCache()
    output_ds.FlushCache()

    output_ds = None
    land_ds = None

    elapsed = time.time() - start_time

    print(
        f"\nStage 2 calculation complete in "
        f"{elapsed / 60:.2f} minutes."
    )


# ---------------------------------------------------------
# 6. VALIDATE AND FINALISE OUTPUT
# ---------------------------------------------------------

def finalise_output(fire_ds):

    print("\nValidating Stage 2 output...")

    output_ds = gdal.Open(str(TEMP_OUTPUT))

    if output_ds is None:
        raise RuntimeError("Temporary output could not be reopened.")

    if (
        output_ds.RasterXSize != fire_ds.RasterXSize
        or output_ds.RasterYSize != fire_ds.RasterYSize
    ):
        raise RuntimeError("Output dimensions are incorrect.")

    if output_ds.GetGeoTransform() != fire_ds.GetGeoTransform():
        raise RuntimeError("Output geotransform is incorrect.")

    if output_ds.GetProjection() != fire_ds.GetProjection():
        raise RuntimeError("Output CRS is incorrect.")

    if output_ds.GetRasterBand(1).GetNoDataValue() != OUTPUT_NODATA:
        raise RuntimeError("Output NoData value is incorrect.")

    output_ds = None

    # Close source datasets before renaming.
    os.replace(TEMP_OUTPUT, OUTPUT_RASTER)

    print("\nStage 2 output created successfully:")
    print(OUTPUT_RASTER)

# ---------------------------------------------------------
# 7. MAIN WORKFLOW
# ---------------------------------------------------------

def main():

    start_time = time.time()

    print("=" * 60)
    print("WILDFIRE RISK - STAGE 2")
    print("=" * 60)

    check_input_files()

    fire_ds, tree_ds, land_ds = open_inputs()

    print("\nReference raster:")
    print(f"Dimensions: {fire_ds.RasterXSize} x {fire_ds.RasterYSize}")
    print(f"Geotransform: {fire_ds.GetGeoTransform()}")

    try:
        prepare_landcover(fire_ds, land_ds)

        # Close original land-cover dataset before calculation.
        land_ds = None

        calculate_stage2(fire_ds, tree_ds)

        finalise_output(fire_ds)

    finally:
        fire_ds = None
        tree_ds = None
        land_ds = None

    print(
        f"\nTotal Stage 2 runtime: "
        f"{(time.time() - start_time) / 60:.2f} minutes."
    )

# --------------------------------------------------
# RUN SCRIPT
# --------------------------------------------------

if __name__ == "__main__":
    main()
