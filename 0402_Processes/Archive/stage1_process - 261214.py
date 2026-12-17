# 6.	Stage 1: Identify fuels
# This is provided as tiles of varying coverage and size but within the UK,
# there is not one that covers all of Kent so firstly, merge relevant tiles

import sys
import time
import shutil
from pathlib import Path

# CONFIGURATION
SCRI_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRI_DIR))
import config

# SOURCE AND OUTPUT
#LCM_DIR = config.ORIG_DIR / "010102 Land cover" / "20261104"
LCM_SRC = config.ACTI_DIR / "kent_fuel_reclass0-2_ras_ceh.tif"

FIRE_OUT = config.RESU_DIR / "kent_firerisk_stage1_ras_copied.tif"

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

    if FIRE_OUT.exists():
        if config.OVERWRITE:
            FIRE_OUT.unlink()
        else:
            raise FileExistsError(f"Output already exists: {FIRE_OUT}")

    shutil.copy2(LCM_SRC, FIRE_OUT)

    elapsed = time.perf_counter() - start_time
    print(f"Created: {FIRE_OUT.name}")
    print("Stage 1: Completed successfully | Time: {elapsed:.1f} seconds\n")

# --------------------------------------------------
# RUN SCRIPT
# --------------------------------------------------

if __name__ == "__main__":
    main()
