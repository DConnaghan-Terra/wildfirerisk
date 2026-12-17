# 8.	Stage 3: Zones of influence
# Take the following percentile value for stage 2 within each radius
# 30m - 90%; 100m - 75% and 200m - 50%
# Apply the maximum of the three values as fuel_code3.

import os
import sys
import time
from pathlib import Path

import numpy as np
from osgeo import gdal

# Locate config.py
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config

gdal.UseExceptions()

# GRASS environment
GRASS_DIR = config.QGIS_DIR / "apps" / "grass" / "grass84"

os.environ["GISBASE"] = str(GRASS_DIR)
os.environ["PATH"] = os.pathsep.join([
    str(config.QGIS_DIR / "apps" / "qgis-ltr" / "bin"),
    str(GRASS_DIR / "lib"),
    str(GRASS_DIR / "bin"),
    os.environ["PATH"],
])

# --------------------------------------------------
# INITIALISE QGIS AND PROCESSING
# --------------------------------------------------

sys.path.append(
    str(config.QGIS_DIR / "apps" / "qgis-ltr" / "python" / "plugins")
)

from qgis.core import QgsApplication

# Set QGIS installation path before creating the application.
QgsApplication.setPrefixPath(str(config.QGIS_PREFIX), True)

app = QgsApplication([], False)
app.initQgis()

# Import Processing only after QGIS is initialised.
from processing.core.Processing import Processing
import processing

Processing.initialize()

registry = QgsApplication.processingRegistry()
grass_provider = registry.providerById("grass")

print("\nGRASS PROVIDER DIAGNOSTICS:", flush=True)

if grass_provider is None:
    print("GRASS provider not found.", flush=True)
else:
    print(f"Provider ID: {grass_provider.id()}", flush=True)
    print(f"Provider name: {grass_provider.name()}", flush=True)
    print(f"Provider active: {grass_provider.isActive()}", flush=True)
    print(
        f"Algorithm count: {len(grass_provider.algorithms())}",
        flush=True
    )

    print("\nProvider methods:", flush=True)
    print(
        [method for method in dir(grass_provider)
         if not method.startswith("_")],
        flush=True
    )

    print("\nLoaded algorithms:", flush=True)
    for algorithm in grass_provider.algorithms():
        print(
            f"{algorithm.id()} | {algorithm.displayName()}",
            flush=True
        )

import tempfile

print("SYSTEM TEMP DIRECTORY:", tempfile.gettempdir(), flush=True)
print("GRASS GISDBASE:", os.environ.get("GISDBASE"), flush=True)
print("GRASS LOCATION_NAME:", os.environ.get("LOCATION_NAME"), flush=True)
print("GRASS MAPSET:", os.environ.get("MAPSET"), flush=True)
print("\nGRASS ENVIRONMENT:", flush=True)

for variable in [
    "GISBASE",
    "PATH",
    "PYTHONPATH",
    "GRASS_PREFIX",
    "GRASS_ADDON_BASE",
]:
    print(f"{variable} = {os.environ.get(variable)}", flush=True)

print("\nGRASS INSTALLATION:", flush=True)
print(f"GRASS_DIR exists: {GRASS_DIR.exists()}", flush=True)
print(f"GRASS_DIR: {GRASS_DIR}", flush=True)

if grass_provider is None or not grass_provider.algorithms():
    raise RuntimeError(
        "GRASS provider is registered but has no algorithms."
    )

##registry = QgsApplication.processingRegistry()
##grass_provider = registry.providerById("grass")
##
##print("\nGRASS PROVIDER DIAGNOSTICS:", flush=True)
##
##if grass_provider is None:
##    print("GRASS provider not found.", flush=True)
##else:
##    print(f"Provider ID: {grass_provider.id()}", flush=True)
##    print(f"Provider name: {grass_provider.name()}", flush=True)
##    print(f"Provider active: {grass_provider.isActive()}", flush=True)
##    print(f"Provider valid: {grass_provider.isValid()}", flush=True)
##    print(f"Algorithm count: {len(grass_provider.algorithms())}", flush=True)
##
##    for algorithm in grass_provider.algorithms():
##        print(
##            f"{algorithm.id()} | {algorithm.displayName()}",
##            flush=True
##        )
##
##print("\nGRASS ENVIRONMENT:", flush=True)
##for variable in [
##    "GISBASE",
##    "PATH",
##    "PYTHONPATH",
##    "GRASS_PREFIX",
##    "GRASS_ADDON_BASE",
##]:
##    print(f"{variable} = {os.environ.get(variable)}", flush=True)
##
##print("\nGRASS INSTALLATION:", flush=True)
##print(f"GRASS_DIR exists: {GRASS_DIR.exists()}", flush=True)
##print(f"GRASS_DIR: {GRASS_DIR}", flush=True)
##
##if grass_provider is None or not grass_provider.algorithms():
##    raise RuntimeError("GRASS provider is registered but has no algorithms.")

import time
from qgis.core import QgsProcessingFeedback

# --------------------------------------------------
# PROCESSING FEEDBACK
# --------------------------------------------------

class Stage3Feedback(QgsProcessingFeedback):

    def __init__(self):
        super().__init__()
        self.start_time = time.time()

    def pushInfo(self, info):
        print(f"[GRASS] {info}", flush=True)

    def pushCommandInfo(self, info):
        print(f"[GRASS COMMAND] {info}", flush=True)

    def pushDebugInfo(self, info):
        print(f"[GRASS DEBUG] {info}", flush=True)

    def reportError(self, error, fatalError=False):
        print(f"[GRASS ERROR] {error}", flush=True)

    def setProgress(self, progress):
        elapsed = time.time() - self.start_time
        print(
            f"[GRASS PROGRESS] {progress:.1f}% "
            f"| Elapsed: {elapsed / 60:.1f} minutes",
            flush=True
        )

# --------------------------------------------------
# REGISTER GRASS PROCESSING PROVIDER
# --------------------------------------------------

print("Registering GRASS Processing provider...", flush=True)

##try:
##    from grassprovider.grass_provider import GrassProvider
##
##    grass_provider = GrassProvider()
##
##    registered = QgsApplication.processingRegistry().addProvider(
##        grass_provider
##    )
##
##    print(f"GRASS provider registered: {registered}", flush=True)
##
##except Exception as error:
##    print(f"GRASS provider registration failed: {error}", flush=True)
##    raise

# --------------------------------------------------
# DIAGNOSE GRASS PROVIDER
# --------------------------------------------------

registry = QgsApplication.processingRegistry()

print("\nREGISTERED PROCESSING PROVIDERS:", flush=True)

for provider in registry.providers():
    print(
        f"Provider: {provider.id()} | "
        f"Active: {provider.isActive()}",
        flush=True
    )

print("\nGRASS-RELATED ALGORITHMS:", flush=True)

grass_algorithms = []

for algorithm in registry.algorithms():
    if "grass" in algorithm.id().lower() or "neighbor" in algorithm.id().lower():
        grass_algorithms.append(algorithm.id())
        print(algorithm.id(), flush=True)

if not grass_algorithms:
    print("No GRASS algorithms found.", flush=True)

print("QGIS initialised successfully.", flush=True)
print(
    f"Processing algorithms available: "
    f"{len(QgsApplication.processingRegistry().algorithms())}",
    flush=True
)

if QgsApplication.processingRegistry().algorithmById("grass:r.neighbors") is None:
    raise RuntimeError("GRASS r.neighbors algorithm is unavailable.")

# --------------------------------------------------
# MAXIMUM RASTER
# --------------------------------------------------

def calculate_maximum(rasters, output):

    datasets = [gdal.Open(str(path)) for path in rasters]

    if any(ds is None for ds in datasets):
        raise RuntimeError("Could not open one or more temporary rasters.")

    ref = datasets[0]
    width = ref.RasterXSize
    height = ref.RasterYSize
    transform = ref.GetGeoTransform()
    projection = ref.GetProjection()

    # Check that all rasters share the same grid
    for ds in datasets[1:]:
        if (
            ds.RasterXSize != width
            or ds.RasterYSize != height
            or ds.GetGeoTransform() != transform
            or ds.GetProjection() != projection
        ):
            raise RuntimeError("Temporary rasters do not share the same grid.")

    nodata = -9999

    driver = gdal.GetDriverByName("GTiff")
    out_ds = driver.Create(
        str(output),
        width,
        height,
        1,
        gdal.GDT_Float32,
        options=["COMPRESS=LZW", "TILED=YES"]
    )

    out_ds.SetGeoTransform(transform)
    out_ds.SetProjection(projection)

    out_band = out_ds.GetRasterBand(1)
    out_band.SetNoDataValue(nodata)

    # Process in blocks to limit memory use
    block_size = 512

    for yoff in range(0, height, block_size):
        rows = min(block_size, height - yoff)

        arrays = []
        valid = []

        for ds in datasets:
            band = ds.GetRasterBand(1)
            arr = band.ReadAsArray(0, yoff, width, rows).astype(np.float32)

            src_nodata = band.GetNoDataValue()
            mask = np.isfinite(arr)

            if src_nodata is not None:
                mask &= arr != src_nodata

            arrays.append(np.where(mask, arr, -np.inf))
            valid.append(mask)

        maximum = np.maximum.reduce(arrays)
        any_valid = np.logical_or.reduce(valid)

        maximum[~any_valid] = nodata

        out_band.WriteArray(maximum, 0, yoff)
        print(
            f"Maximum calculation: {yoff + rows:,} / {height:,} rows",
            flush=True
        )

    out_band.FlushCache()
    out_ds.FlushCache()

    out_ds = None
    datasets = None

# --------------------------------------------------
# MAIN PROCESS
# --------------------------------------------------

def main():
    start_time = time.perf_counter()

    print("\nSTAGE 3 ZONES OF INFLUENCE")
    print("-" * 50)

    FIRE_IN = config.RESU_DIR / "uk_firerisk_stage2_ras_combined.tif"

    OUTPUTS = [
        ("uk_firerisk_stage3p90-30m_ras_combined.tif", 7, 0.90),
#        ("uk_firerisk_stage3p75-100m_ras_combined.tif", 21, 0.75),
#        ("uk_firerisk_stage3p50-200m_ras_combined.tif", 41, 0.50),
    ]

    FIRE_OUT = config.RESU_DIR / "uk_firerisk_stage3_ras_maximum.tif"

    if not FIRE_IN.exists():
        raise FileNotFoundError(FIRE_IN)

    config.WORK_DIR.mkdir(parents=True, exist_ok=True)

    TEMP_RASTERS = [
        config.ACTI_DIR / filename for filename, _, _ in OUTPUTS
    ]

    try:

        # Run the three neighbourhood calculations
        for (filename, size, quantile), temp_path in zip(OUTPUTS, TEMP_RASTERS):

            step_start = time.perf_counter()

            if temp_path.exists():
                if not config.OVERWRITE:
                    raise FileExistsError(temp_path)
                temp_path.unlink()

            print(f"Processing:     {filename}", flush=True)
            print(f"Window size:    {size}", flush=True)
            print(f"Quantile:       {quantile}", flush=True)
            print("Running GRASS r.neighbors ...", flush=True)

            feedback = Stage3Feedback()
            result = processing.run("grass:r.neighbors", {
                    "input": str(FIRE_IN),
                    "selection": None,
                    "method": 15,
                    "size": size,
                    "gauss": None,
                    "quantile": quantile,
                    "-c": False,
                    "-a": False,
                    "nprocs": 8,
                    "memory": 4096,
                    "weight": "",
                    "output": str(temp_path),
                    "GRASS_REGION_PARAMETER": (
                        f"{config.XMIN},{config.XMAX},"
                        f"{config.YMIN},{config.YMAX}"
                    ),
                    "GRASS_REGION_CELLSIZE_PARAMETER": config.GRID_SIZE,
                })
            feedback=feedback
            print(f"GRASS returned: {filename}", flush=True)

            if not temp_path.exists():
                raise RuntimeError(f"Output not created: {temp_path}")

            elapsed = time.perf_counter() - step_start
            print(f"Created temporary raster | Time: {elapsed:.1f} seconds")

        # Calculate maximum across the three temporary rasters
        print("\nCalculating cell-by-cell maximum...", flush=True)

        if FIRE_OUT.exists():
            if not config.OVERWRITE:
                raise FileExistsError(FIRE_OUT)
            FIRE_OUT.unlink()

        calculate_maximum(TEMP_RASTERS, FIRE_OUT)

        if not FIRE_OUT.exists():
            raise RuntimeError(f"Final output not created: {FIRE_OUT}")

        print(f"Created final raster: {FIRE_OUT}")

        elapsed = time.perf_counter() - start_time
        print(f"\nStage 3: completed successfully | Time: {elapsed:.1f} seconds")

    finally:
        app.exitQgis()

# --------------------------------------------------
# RUN SCRIPT
# --------------------------------------------------

if __name__ == "__main__":
    main()
