#!/usr/bin/env python3

import argparse
import zipfile
from pathlib import Path


def extract_images(folder: Path) -> None:
    extracted_workbooks = 0
    extracted_images = 0
    invalid_files = 0

    for workbook in sorted(folder.iterdir(), key=lambda path: path.name.lower()):
        if workbook.is_file() and workbook.suffix.lower() in {".xlsx", ".xlsm", ".xml"} and not workbook.name.startswith("~$"):
            try:
                with zipfile.ZipFile(workbook, "r") as archive:
                    image_entries = [
                        entry for entry in archive.infolist()
                        if entry.filename.startswith("xl/media/") and not entry.is_dir()
                    ]

                    if not image_entries:
                        print(f"{workbook.name}: no images found")
                        continue

                    output_folder = workbook.with_name(f"{workbook.stem}_images")
                    output_folder.mkdir(parents=True, exist_ok=True)

                    for entry in image_entries:
                        image_name = Path(entry.filename).name
                        with archive.open(entry, "r") as source:
                            (output_folder / image_name).write_bytes(source.read())

                    print(f"{workbook.name}: extracted {len(image_entries)} image(s)")
                    extracted_workbooks += 1
                    extracted_images += len(image_entries)
            except (zipfile.BadZipFile, zipfile.LargeZipFile):
                print(f"Warning: {workbook.name} is not a valid zip file; skipped")
                invalid_files += 1

    print(f"Finished: {extracted_images} image(s) extracted from {extracted_workbooks} workbook(s); {invalid_files} invalid file(s) skipped")


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract embedded images from .xlsx and .xlsm workbooks.")
    parser.add_argument("folder", nargs="?", default=".", help="Folder containing Excel workbooks")
    args = parser.parse_args()

    folder = Path(args.folder)
    if not folder.is_dir():
        parser.error(f"not a folder: {folder}")

    extract_images(folder)


if __name__ == "__main__":
    main()
