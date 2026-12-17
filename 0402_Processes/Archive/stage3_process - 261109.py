import os
import sys
import time
from pathlib import Path

# Locate config.py
sys.path.append(str(Path(__file__).resolve().parents[1]))
print("Script location:", Path(__file__).resolve())
print("Config search path:", Path(__file__).resolve().parents[1])
import config

# GRASS environment
GRASS_DIR = config.QGIS_DIR / "apps" / "grass" / "grass84"

os.environ["GISBASE"] = str(GRASS_DIR)
os.environ["PATH"] = os.pathsep.join([
    str(config.QGIS_DIR / "apps" / "qgis-ltr" / "bin"),
    str(GRASS_DIR / "lib"),
    str(GRASS_DIR / "bin"),
    os.environ["PATH"],
])

# Initialise QGIS Processing
sys.path.append(
    str(config.QGIS_DIR / "apps" / "qgis-ltr" / "python" / "plugins")
)

from qgis.core import QgsApplication
from processing.core.Processing import Processing
import processing

QgsApplication.setPrefixPath(str(config.QGIS_PREFIX), True)

app = QgsApplication([], False)
app.initQgis()
Processing.initialize()

# --------------------------------------------------
# MAIN PROCESS
# --------------------------------------------------

def main():

    start_time = time.perf_counter()
    print("\nSTAGE 3 ZONES OF INFLUENCE")
    print("-" * 50)

    # Input and outputs
    FIRE_IN = config.RESU_DIR / "kent_firerisk_stage2_ras_combined.tif"

    OUTPUTS = [
        ("kent_firerisk_stage3p90-50m_ras_combined.tif", 11, 0.90),
        ("kent_firerisk_stage3p75-100m_ras_combined.tif", 21, 0.75),
        ("kent_firerisk_stage3p50-250m_ras_combined.tif", 51, 0.50),
    ]

    if not FIRE_IN.exists():
        raise FileNotFoundError(FIRE_IN)

    for filename, size, quantile in OUTPUTS:

        start_time = time.perf_counter()
        FIRE_OUT = config.RESU_DIR / filename

        if FIRE_OUT.exists() and not config.OVERWRITE:
            print(f"Skipping existing output: {filename}")
            continue

        print(f"\nProcessing: {filename}")
        print(f"Window size: {size}")
        print(f"Quantile: {quantile}")

        processing.run("grass:r.neighbors", {
            "input": str(FIRE_IN),
            "selection": None,
            "method": 15,  # quantile
            "size": size,
            "gauss": None,
            "quantile": quantile,
            "-c": False,
            "-a": False,
            "weight": "",
            "output": str(FIRE_OUT),
            "GRASS_REGION_PARAMETER": (
                f"{config.XMIN},{config.XMAX},"
                f"{config.YMIN},{config.YMAX}"
            ),
            "GRASS_REGION_CELLSIZE_PARAMETER": config.GRID_SIZE,
        })

        if not FIRE_OUT.exists():
            raise RuntimeError(f"Output not created: {FIRE_OUT}")

        elapsed = time.perf_counter() - start_time
        print(f"Created: {FIRE_OUT} | Time: {elapsed:.1f} seconds")

    app.exitQgis()

    validate_output()
    elapsed = time.perf_counter() - start_time
    print("Stage 3 completed successfully.")

# --------------------------------------------------
# RUN SCRIPT
# --------------------------------------------------

if __name__ == "__main__":
    main()
