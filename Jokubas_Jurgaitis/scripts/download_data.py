"""Download the raw data collected by GitHub Actions.

The live feed was saved around the clock by a scheduled workflow in a separate
repository (see config.json, "data_repo_zip"). This script downloads that
repository as a zip and copies its raw files into this project:

    data/raw/gps/cloud/gps_YYYY-MM-DD_HHMM.txt.gz
    data/raw/gtfs/gtfs_YYYY-MM-DD.zip

Files that are already here are not downloaded again. Run:
    python scripts/download_data.py
"""

import io
import urllib.request
import zipfile

from common import CONFIG, RAW_GPS, RAW_GTFS


def main():
    url = CONFIG["data_repo_zip"]
    print(f"Downloading {url} ...")
    request = urllib.request.Request(url, headers={"User-Agent": "student-project/1.0"})
    with urllib.request.urlopen(request, timeout=300) as response:
        archive = zipfile.ZipFile(io.BytesIO(response.read()))

    targets = {"data/raw/gps/": RAW_GPS / "cloud", "data/raw/gtfs/": RAW_GTFS}
    new = 0
    for member in archive.namelist():
        # names look like "vilnius-transport-data-main/data/raw/gps/gps_....txt.gz"
        inner = member.split("/", 1)[1] if "/" in member else member
        for prefix, folder in targets.items():
            if inner.startswith(prefix) and not member.endswith("/"):
                target = folder / inner[len(prefix):]
                if not target.exists():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(archive.read(member))
                    new += 1
    print(f"download: {new} new file(s)")


if __name__ == "__main__":
    main()
