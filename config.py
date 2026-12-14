# call "C:\Program Files\QGIS 3.40.14\bin\python-qgis-ltr.bat" "E:\Complete_Archive\01_Employment\02_Employers\21_TerraIQ\202610_Fire_Risk\04_Scripts\wildfirerisk\run_workflow.py"
from pathlib import Path

# =========================================================
# PROJECT DIRECTORIES
# =========================================================

PROJ_DIR = Path(__file__).resolve().parent.parent.parent
print(PROJ_DIR)
DATA_DIR = PROJ_DIR / "01_Data"
SCRI_DIR = PROJ_DIR / "04_Scripts" / "wildfirerisk"

ORIG_DIR = DATA_DIR / "0101_Original"
WORK_DIR = DATA_DIR / "0102_Working"
ACTI_DIR = DATA_DIR / "0103_Active"
RESU_DIR = DATA_DIR / "0104_Results"

CORE_DIR = SCRI_DIR / "0401_Core"
PROC_DIR = SCRI_DIR / "0402_Processes"
LOGS_DIR = SCRI_DIR / "0403_Logs"

# =========================================================
# QGIS ENVIRONMENT
# =========================================================

QGIS_DIR    = Path(r"C:\Program Files\QGIS 3.40.14")
QGIS_BAT    = QGIS_DIR / "bin" / "python-qgis-ltr.bat"
QGIS_PREFIX = QGIS_DIR / "apps" / "qgis-ltr"

# =========================================================
# SPATIAL SETTINGS
# =========================================================

OUT_CRS = "EPSG:27700"

# extent for England and Wales
##XMIN = 54000
##XMAX = 655130
##YMIN = 7300
##YMAX = 657600

# extent for Scotland
##XMIN = 54000
##XMAX = 655130
##YMIN = 528000
##YMAX = 1057200

# extent for England, Wales and Scotland minus Shetland islands
##XMIN = 54000
##XMAX = 655130
##YMIN = 7300
##YMAX = 1057200

GRID_SIZE = 10

# Reserved for processes where an explicit NoData
# value is appropriate. Not applied automatically.
NODATA = -9999

# =========================================================
# WORKFLOW SETTINGS
# =========================================================

OVERWRITE = True
FAIL_ON_ERROR = True

PROCESS_LIST = [
#                "010101_process.py",]
#                "010102_process.py",]
#                "010103_process.py",]
#                "010105_process.py",]
#                "stage1_process.py",]
#                "stage2_process.py",]
#                "stage3_process.py",]
#                "stage4_process.py",]
                "stage5_process.py",]
