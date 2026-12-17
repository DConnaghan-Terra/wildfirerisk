# 7.	Stage 2: Consider trees in suburban areas
# Calculate the new values incorporating the Tree Cover Density data

import sys
import time
from pathlib import Path

# CONFIGURATION
SCRI_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRI_DIR))
import config

# QGIS PROCESSING
QGIS_PREFIX = str(config.QGIS_PREFIX)
sys.path.append(str(config.QGIS_DIR / "apps" / "qgis-ltr" / "python" / "plugins"))

from qgis.core import QgsApplication, QgsRasterLayer
from processing.core.Processing import Processing
import processing
from qgis.core import QgsApplication, QgsRasterLayer, QgsProject
from osgeo import gdal, osr

# INPUTS AND OUTPUT
FIRE_SRC = config.RESU_DIR / "uk_firerisk_stage1_ras_copied.tif"
TREE_SRC = config.ACTI_DIR / "uk_treecover_density_ras_copernicus.tif"
LCM_SRC  = config.ACTI_DIR / "uk_land_cover_ras_ceh.tif"

FIRE_OUT = config.RESU_DIR / "uk_firerisk_stage2_ras_combined.tif"

# --------------------------------------------------
# VALIDATE OUTPUT
# --------------------------------------------------

def validate_output():

    print("\nSTAGE 2: VALIDATING OUTPUT")
    print("-" * 50)

    ds = gdal.Open(str(FIRE_OUT), gdal.GA_ReadOnly)

    if ds is None:
        raise RuntimeError("Output raster could not be opened.")

    # DIMENSIONS
    expected_size = (
        int(round((config.XMAX - config.XMIN) / config.GRID_SIZE)),
        int(round((config.YMAX - config.YMIN) / config.GRID_SIZE))
    )
    actual_size = (ds.RasterXSize, ds.RasterYSize)

    if actual_size != expected_size:
        raise ValueError(f"Incorrect dimensions: {actual_size}")

    # GEOTRANSFORM
    expected_gt = (
        config.XMIN, config.GRID_SIZE, 0,
        config.YMAX, 0, -config.GRID_SIZE
    )

    actual_gt = ds.GetGeoTransform()

    if any(abs(a - b) > 0.001 for a, b in zip(actual_gt, expected_gt)):
        raise ValueError(f"Incorrect geotransform: {actual_gt}")

    # CRS
    actual_crs = osr.SpatialReference()
    actual_crs.ImportFromWkt(ds.GetProjection())

    expected_crs = osr.SpatialReference()
    expected_crs.ImportFromEPSG(27700)

    if not actual_crs.IsSame(expected_crs):
        raise ValueError("Output CRS is not EPSG:27700.")

    # DATA BAND
    band = ds.GetRasterBand(1)

    if band is None or band.ReadAsArray(0, 0, 100, 100) is None:
        raise ValueError("Output raster data could not be read.")

    print(f"Dimensions:   {actual_size}")
    print(f"CRS:          EPSG:27700")
    print(f"Pixel size:   {actual_gt[1]} m")
    print(f"Data type:    {gdal.GetDataTypeName(band.DataType)}")
    print(f"NoData value: {band.GetNoDataValue()}")
    print("All structural checks passed\n")

    ds = None

# --------------------------------------------------
# MAIN PROCESS
# --------------------------------------------------

def main():
    start_time = time.perf_counter()

    print("\nSTAGE 2: RASTER CALCULATION")
    print("-" * 50)

    for src in (FIRE_SRC, TREE_SRC, LCM_SRC):
        if not src.exists():
            raise FileNotFoundError(f"Input raster not found: {src}")

    if FIRE_OUT.exists():
        if config.OVERWRITE:
            FIRE_OUT.unlink()
        else:
            raise FileExistsError(f"Output already exists: {FIRE_OUT}")

    if config.QGIS_PREFIX.exists():
        QgsApplication.setPrefixPath(str(config.QGIS_PREFIX), True)

        app = QgsApplication([], False)
        app.initQgis()
        Processing.initialize()
    else:
        raise FileNotFoundError(
            f"QGIS prefix not found: {config.QGIS_PREFIX}"
        )

    fire = QgsRasterLayer(str(FIRE_SRC), "uk_firerisk_stage1_ras_combined")
    tree = QgsRasterLayer(str(TREE_SRC), "uk_treecover_density_ras_copernicus")
    lcm  = QgsRasterLayer(str(LCM_SRC),  "uk_land_cover_ras_ceh")

    project = QgsProject.instance()

    for layer in (fire, tree, lcm):
        if not layer.isValid():
            raise RuntimeError(f"Could not load raster: {layer.source()}")
        project.addMapLayer(layer)

    expr = (
        '"uk_firerisk_stage1_ras_combined@1" + '
        '((("uk_land_cover_ras_ceh@1" = 20) OR '
        '("uk_land_cover_ras_ceh@1" = 21)) * '
        '("uk_treecover_density_ras_copernicus@1" * 0.01))'
    )

    processing.run("native:rastercalc", {
        "LAYERS": [fire, tree, lcm],
        "EXPRESSION": expr,
        "EXTENT": (
            f"{config.XMIN},{config.XMAX},"
            f"{config.YMIN},{config.YMAX} "
            f"[{config.OUT_CRS}]"
        ),
        "CELL_SIZE": config.GRID_SIZE,
        "CRS": config.OUT_CRS,
        "OUTPUT": str(FIRE_OUT),
    })
    validate_output()
    elapsed = time.perf_counter() - start_time
    print(f"Created: {FIRE_OUT.name}")
    print(f"Stage 2: Completed successfully | Time: {elapsed:.1f} seconds\n")

    app.exitQgis()


# --------------------------------------------------
# RASTER DIAGNOSTICS
# --------------------------------------------------

def raster_diagnostics():

    print("\nRASTER DIAGNOSTICS")
    print("-" * 65)

    rasters = {
        "Stage 1 Fire": FIRE_SRC,
        "Tree Cover": TREE_SRC,
        "Land Cover": LCM_SRC,
        "Stage 2 Output": FIRE_OUT,
    }

    for name, path in rasters.items():

        if not path.exists():
            print(f"\n{name}: NOT FOUND")
            continue

        ds = gdal.Open(str(path), gdal.GA_ReadOnly)

        if ds is None:
            print(f"\n{name}: CANNOT OPEN")
            continue

        print(f"\n{name}")
        print(f"  File size:   {path.stat().st_size / 1e9:.3f} GB")
        print(f"  Dimensions:  {ds.RasterXSize} x {ds.RasterYSize}")
        print(f"  Bands:       {ds.RasterCount}")
        print(f"  Geotransform:{ds.GetGeoTransform()}")
        print(f"  Projection:  {ds.GetProjection()[:80]}")

        for i in range(1, ds.RasterCount + 1):

            band = ds.GetRasterBand(i)

            print(f"  Band {i}:")
            print(f"    Data type: {gdal.GetDataTypeName(band.DataType)}")
            print(f"    NoData:    {band.GetNoDataValue()}")
            print(f"    Block size:{band.GetBlockSize()}")

        print(f"  Compression: {ds.GetMetadataItem('COMPRESSION', 'IMAGE_STRUCTURE')}")

        ds = None

# --------------------------------------------------
# RUN SCRIPT
# --------------------------------------------------

if __name__ == "__main__":
    raster_diagnostics()
    #main()
