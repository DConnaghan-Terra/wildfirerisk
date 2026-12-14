
import sys
import time
from pathlib import Path

import numpy as np
from osgeo import gdal

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config

gdal.UseExceptions()

FIRE_IN = config.RESU_DIR / "uk_firerisk_stage3_ras_maximum.tif"

EPOCHS = ["2001-20", "2021-40", "2041-60", "2061-80"]

NODATA = config.NODATA
BLOCK_SIZE = 1024


def process_epoch(epoch):
    fwp_in = config.ACTI_DIR / f"eng-sco-wal_fwp95_{epoch}_ras_metoffice.tif"
    fire_out = config.RESU_DIR / f"uk_firerisk_stage4-{epoch}_ras_divide.tif"

    if not fwp_in.is_file():
        raise FileNotFoundError(f"FWP95 input not found: {fwp_in}")

    if fire_out.exists():
        if config.OVERWRITE:
            fire_out.unlink()
        else:
            print(f"Skipping existing output: {fire_out.name}")
            return

    fire_ds = gdal.Open(str(FIRE_IN))
    fwp_ds = gdal.Open(str(fwp_in))

    if fire_ds is None or fwp_ds is None:
        raise RuntimeError(f"Could not open input raster for {epoch}")

    fire_gt = fire_ds.GetGeoTransform()
    fwp_gt = fwp_ds.GetGeoTransform()

    if (
        fire_ds.RasterXSize != fwp_ds.RasterXSize
        or fire_ds.RasterYSize != fwp_ds.RasterYSize
        or fire_gt != fwp_gt
        or fire_ds.GetProjection() != fwp_ds.GetProjection()
    ):
        raise ValueError(f"Input grids do not match for {epoch}")

    width = fire_ds.RasterXSize
    height = fire_ds.RasterYSize

    fire_band = fire_ds.GetRasterBand(1)
    fwp_band = fwp_ds.GetRasterBand(1)

    fire_nodata = fire_band.GetNoDataValue()
    fwp_nodata = fwp_band.GetNoDataValue()

    driver = gdal.GetDriverByName("GTiff")
    out_ds = driver.Create(
        str(fire_out),
        width,
        height,
        1,
        gdal.GDT_Float32,
        options=["TILED=YES", "COMPRESS=LZW", "BIGTIFF=IF_SAFER"]
    )

    out_ds.SetGeoTransform(fire_gt)
    out_ds.SetProjection(fire_ds.GetProjection())

    out_band = out_ds.GetRasterBand(1)
    out_band.SetNoDataValue(NODATA)

    for y in range(0, height, BLOCK_SIZE):
        rows = min(BLOCK_SIZE, height - y)

        fire = fire_band.ReadAsArray(0, y, width, rows).astype(np.float32)
        fwp = fwp_band.ReadAsArray(0, y, width, rows).astype(np.float32)

        valid = np.isfinite(fire) & np.isfinite(fwp)

        if fire_nodata is not None:
            valid &= fire != fire_nodata

        if fwp_nodata is not None:
            valid &= fwp != fwp_nodata

        result = np.full(fire.shape, NODATA, dtype=np.float32)
        result[valid] = (fire[valid] * fwp[valid]) / 18.0

        out_band.WriteArray(result, 0, y)

        print(
            f"{epoch}: processed rows {y + 1}-{y + rows} of {height}",
            flush=True
        )

    out_band.FlushCache()
    out_ds.FlushCache()

    out_ds = None
    fire_ds = None
    fwp_ds = None

    print(f"Created: {fire_out}", flush=True)


def main():
    start_time = time.perf_counter()

    if not FIRE_IN.is_file():
        raise FileNotFoundError(f"Stage 3 input not found: {FIRE_IN}")

    config.WORK_DIR.mkdir(parents=True, exist_ok=True)

    print("Starting Stage 4...", flush=True)

    for epoch in EPOCHS:
        print(f"\nProcessing epoch: {epoch}", flush=True)
        process_epoch(epoch)

    elapsed = time.perf_counter() - start_time
    print(f"\nStage 4: Completed successfully | Time: {elapsed:.1f} seconds")

if __name__ == "__main__":
    main()
