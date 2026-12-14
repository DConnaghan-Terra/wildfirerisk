# call from cmd prompt
# call "C:\Program Files\QGIS 3.40.14\bin\python-qgis-ltr.bat"
# "E:\Complete_Archive\01_Employment\02_Employers\21_TerraIQ\
# 202610_Fire_Risk\04_Scripts\wildfirerisk\run_workflow.py"
# call "C:\Program Files\QGIS 3.40.14\bin\python-qgis-ltr.bat" "E:\Complete_Archive\01_Employment\02_Employers\21_TerraIQ\202610_Fire_Risk\04_Scripts\wildfirerisk\run_workflow.py"
from datetime import datetime
from pathlib import Path
import subprocess
import sys

import config

# =========================================================
# LOGGING
# =========================================================

def write_log(log_file, message):

    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    line = f"[{timestamp}] {message}"

    print(line)

    with open(log_file, "a", encoding="utf-8") as log:
        log.write(line + "\n")


# =========================================================
# RUN PROCESS
# =========================================================

def run_process(proc_file, log_file):

    proc_path = config.PROC_DIR / proc_file

    if not proc_path.is_file():
        write_log(log_file, f"ERROR: Process not found: {proc_path}")
        return False

    write_log(log_file, f"Starting process: {proc_file}")

    command = [
        "cmd.exe",
        "/d",
        "/c",
        "call",
        str(config.QGIS_BAT),
        str(proc_path)
    ]

    try:
        with subprocess.Popen(
            command,
            shell=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1
        ) as process:

            with open(log_file, "a", encoding="utf-8") as log:
                for line in process.stdout:
                    print(line, end="", flush=True)
                    log.write(line)
                    log.flush()

                return_code = process.wait()

        if return_code == 0:
            write_log(log_file, f"SUCCESS: {proc_file}")
            return True

        write_log(
            log_file,
            f"FAILED: {proc_file} (exit code {return_code})"
        )

        return False

    except Exception as error:

        write_log(log_file, f"ERROR running {proc_file}: {error}")
        return False

# =========================================================
# MAIN WORKFLOW
# =========================================================

def main():

    # -----------------------------------------------------
    # Create required directories
    # -----------------------------------------------------

    for folder in [
        config.WORK_DIR,
        config.ACTI_DIR,
        config.RESU_DIR,
        config.LOGS_DIR
    ]:
        folder.mkdir(parents=True, exist_ok=True)

    # -----------------------------------------------------
    # Create log file
    # -----------------------------------------------------

    run_time = datetime.now().strftime("%Y%m%d_%H%M%S")

    log_file = config.LOGS_DIR / f"workflow_{run_time}.log"

    write_log(log_file, "WORKFLOW STARTED")
    write_log(log_file, f"Project: {config.PROJ_DIR}")

    # -----------------------------------------------------
    # Validate QGIS environment
    # -----------------------------------------------------

    if not config.QGIS_BAT.is_file():

        write_log(
            log_file,
            f"ERROR: QGIS launcher not found: {config.QGIS_BAT}"
        )

        raise FileNotFoundError(config.QGIS_BAT)

    # -----------------------------------------------------
    # Validate process list
    # -----------------------------------------------------

    if not config.PROCESS_LIST:

        write_log(log_file, "No processes defined.")
        write_log(log_file, "WORKFLOW COMPLETED")
        return

    # -----------------------------------------------------
    # Run processes
    # -----------------------------------------------------

    success_count = 0
    failed_count = 0

    for proc_file in config.PROCESS_LIST:

        success = run_process(proc_file, log_file)

        if success:
            success_count += 1

        else:
            failed_count += 1

            if config.FAIL_ON_ERROR:
                write_log(
                    log_file,
                    "Workflow stopped because a process failed."
                )
                break

    # -----------------------------------------------------
    # Final workflow status
    # -----------------------------------------------------

    write_log(log_file, f"Failed processes: {failed_count}")

    if failed_count == 0:
        write_log(log_file, "WORKFLOW COMPLETED SUCCESSFULLY")

    else:
        write_log(log_file, "WORKFLOW COMPLETED WITH ERRORS")

# =========================================================
# ENTRY POINT
# =========================================================

if __name__ == "__main__":
    main()
