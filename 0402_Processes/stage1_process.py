# 6.	Stage 1: Identify fuels
# Copy the re-processed land cover data, also the original but named correctly

import sys
import time
import shutil
from pathlib import Path

# CONFIGURATION
SCRI_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRI_DIR))
import config

# SOURCE AND OUTPUT
LCM_DIR = config.ORIG_DIR / "010102 Land cover"
LCM_SRC = LCM_DIR / "gblcm2024_10m.tif"
LCM_OUT = config.ACTI_DIR / "uk_land_cover_ras_ceh.tif"
RECLASS_SRC =config.ACTI_DIR / "uk_fuel_reclass0-2_ras_ceh.tif"
RECLASS_OUT = config.RESU_DIR / "uk_firerisk_stage1_ras_copied.tif"
# --------------------------------------------------
# MAIN PROCESS
# --------------------------------------------------

def main():

    start_time = time.perf_counter()
    print("\nSTAGE 1: RASTER COPY")
    print("-" * 50)

    if not LCM_SRC.exists():
        raise FileNotFoundError(f"Source raster not found: {LCM_SRC}")

    config.RESU_DIR.mkdir(parents=True, exist_ok=True)

    if LCM_OUT.exists():
        if config.OVERWRITE:
            LCM_OUT.unlink()
        else:
            raise FileExistsError(f"Output already exists: {LCM_OUT}")

    shutil.copy2(LCM_SRC, LCM_OUT)
    print("\nSTAGE 1: Original Land Cover copied")

    if RECLASS_OUT.exists():
        if config.OVERWRITE:
            RECLASS_OUT.unlink()
        else:
            raise FileExistsError(f"Output already exists: {RECLASS_OUT}")

    shutil.copy2(RECLASS_SRC, RECLASS_OUT)
    print("\nSTAGE 1: Reclassed Land Cover copied")

    elapsed = time.perf_counter() - start_time
    print(f"Created: {LCM_OUT.name}")
    print("Stage 1: Completed successfully | Time: {elapsed:.1f} seconds\n")

# --------------------------------------------------
# RUN SCRIPT
# --------------------------------------------------

if __name__ == "__main__":
    main()
