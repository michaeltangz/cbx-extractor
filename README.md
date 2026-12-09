# cbx-extractor

Extract embedded images from Excel workbooks and OCR shipping-carton labels.

## Layout
- `extract_excel_images.py` – pulls images out of .xlsx/.xlsm into `<workbook>_images/`
- `ocr_images.py` – reads labels from images via OpenRouter
- `data/` – source workbooks and outputs (git-ignored, local only)
- `.env` – copy from `.env.example` and fill in

## Usage
    python extract_excel_images.py data
    python ocr_images.py data/my_workbook_images

OCR results are appended to `<folder>/combined_carton_info.csv`, and each run writes an `ocr_run_report.csv` alongside it.

