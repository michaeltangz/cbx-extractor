#!/usr/bin/env python3

import argparse
import base64
import csv
import json
import mimetypes
import os
from pathlib import Path
import re
import time
import urllib.error
import urllib.request


MODEL_FIELDS = [
    "category", "po_number", "barcode", "product_description",
    "pieces_per_carton", "inners_per_carton", "gross_weight", "carton_dimensions",
    "company", "destination", "carton_number", "country_of_origin",
]
CSV_FIELDS = [
    "image_file", "category", "po_number", "barcode", "product_description",
    "pieces_per_carton", "inners_per_carton", "gross_weight_kg", "carton_dimensions",
    "company", "destination", "carton_number", "country_of_origin",
]


def dimensions_to_mm(value: str) -> str:
    parts = re.split(r"\s*[x×]\s*", value, flags=re.IGNORECASE)
    default_unit = re.search(r"(cm|mm|in)\s*$", value, re.IGNORECASE).group(1).lower()
    multipliers = {"mm": 1, "cm": 10, "in": 25.4}
    converted = []

    for part in parts:
        match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(cm|mm|in)?", part, re.IGNORECASE)
        number, unit = match.groups()
        millimetres = float(number) * multipliers[(unit or default_unit).lower()]
        converted.append(f"{millimetres:.2f}".rstrip("0").rstrip("."))

    return " x ".join(converted) + " mm"


def weight_to_kg(value: str) -> str:
    match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(kg|g|lbs?)", value, re.IGNORECASE)
    number, unit = match.groups()
    multipliers = {"kg": 1, "g": 0.001, "lb": 0.45359237, "lbs": 0.45359237}
    kilograms = float(number) * multipliers[unit.lower()]
    return f"{kilograms:.6f}".rstrip("0").rstrip(".")


def validate_fields(fields: dict) -> dict:
    expected = set(MODEL_FIELDS)
    if not isinstance(fields, dict) or set(fields) != expected:
        raise ValueError("Model output does not match the carton schema")
    if any(not isinstance(value, str) for value in fields.values()):
        raise ValueError("All carton fields must be strings")

    fields = {key: " ".join(value.split()) for key, value in fields.items()}
    required = ["po_number", "product_description", "gross_weight", "carton_dimensions"]
    if any(not fields[key] for key in required):
        raise ValueError("Missing a required carton field")

    patterns = {
        "po_number": r"\d{7,10}",
        "barcode": r"\d{12,14}",
        "pieces_per_carton": r"\d+",
        "inners_per_carton": r"\d+",
        "gross_weight": r"\d+(?:\.\d+)?\s*(?:kg|g|lbs?)",
        "carton_dimensions": (
            r"\d+(?:\.\d+)?\s*(?:cm|mm|in)?\s*[x×]\s*"
            r"\d+(?:\.\d+)?\s*(?:cm|mm|in)?\s*[x×]\s*"
            r"\d+(?:\.\d+)?\s*(?:cm|mm|in)"
        ),
        "carton_number": r"_?\d+_?\s+of\s+_?\d+_?",
    }
    for key, pattern in patterns.items():
        if fields[key] and not re.fullmatch(pattern, fields[key], re.IGNORECASE):
            raise ValueError(f"Invalid {key}: {fields[key]}")

    fields["gross_weight_kg"] = weight_to_kg(fields.pop("gross_weight"))
    fields["carton_dimensions"] = dimensions_to_mm(fields["carton_dimensions"])
    return fields


def load_env() -> None:
    env_path = Path(__file__).with_name(".env")
    if not env_path.exists():
        return

    for line in env_path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"\''))


def extract_text(image_path: Path, api_key: str, model: str) -> str:
    mime_type = mimetypes.guess_type(image_path.name)[0]
    if mime_type not in {"image/jpeg", "image/png", "image/webp", "image/gif"}:
        raise ValueError(f"Unsupported image type: {image_path}")

    image_data = base64.b64encode(image_path.read_bytes()).decode("ascii")
    payload = {
        "model": model,
        "temperature": 0,
        "usage": {"include": True},
        "messages": [
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": (
                            "Only process this image if it shows a shipping-carton identification label "
                            "with logistics details such as PO number, product description, barcode, "
                            "pieces per carton, gross weight, carton dimensions, destination, or carton number. "
                            "If it is a product photo, product packaging, marketing information, features, "
                            "assembly information, or anything other than a shipping-carton label, return exactly SKIP. "
                            "If any important carton-label field is unclear or unreadable, also return exactly SKIP. "
                            "Only transcribe labels whose important fields are fully readable; do not guess. "
                            "Return only a JSON object with these keys: category, po_number, barcode, "
                            "product_description, pieces_per_carton, inners_per_carton, gross_weight, "
                            "carton_dimensions, company, destination, carton_number, country_of_origin. "
                            "Use strings, preserve units, and use an empty string for fields not printed. "
                            "For carton_number, keep the full value such as '22 of 221'. "
                            "Do not describe the image, add commentary, or output unreadable placeholders."
                        ),
                    },
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:{mime_type};base64,{image_data}",
                            "detail": "high",
                        },
                    },
                ],
            }
        ],
    }
    request = urllib.request.Request(
        "https://openrouter.ai/api/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            result = json.load(response)
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"OpenRouter error {error.code}: {detail}") from error

    return result["choices"][0]["message"]["content"].strip(), result.get("usage", {}).get("cost")


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract shipping-carton labels using OpenRouter.")
    parser.add_argument("folder", type=Path, help="Folder containing images")
    args = parser.parse_args()

    if not args.folder.is_dir():
        parser.error(f"not a folder: {args.folder}")

    load_env()
    api_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        parser.error("Add your OpenRouter API key to OPENROUTER_API_KEY in .env")
    model = os.environ.get("OPENROUTER_MODEL", "deepseek/deepseek-v4-flash-vision-exp")

    image_paths = sorted(
        path for path in args.folder.iterdir()
        if path.is_file() and path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp", ".gif"}
    )
    extracted = 0
    skipped = 0
    already_saved = 0
    total_cost = 0.0
    report_rows = []
    run_started = time.perf_counter()
    csv_path = args.folder / "combined_carton_info.csv"
    existing_images = set()

    if csv_path.exists():
        with csv_path.open(newline="", encoding="utf-8-sig") as csv_file:
            existing_images = {row["image_file"] for row in csv.DictReader(csv_file)}

    needs_header = not csv_path.exists() or csv_path.stat().st_size == 0
    encoding = "utf-8-sig" if needs_header else "utf-8"

    with csv_path.open("a", newline="", encoding=encoding) as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=CSV_FIELDS)
        if needs_header:
            writer.writeheader()

        for image_path in image_paths:
            if image_path.name in existing_images:
                already_saved += 1
                report_rows.append({
                    "image_file": image_path.name, "status": "already_in_csv",
                    "model": model, "processing_seconds": "0.000", "cost_usd": "0",
                })
                print(f"{image_path.name}: already in CSV; skipped")
                continue

            started = time.perf_counter()
            cost = None
            try:
                text, cost = extract_text(image_path, api_key, model)
                elapsed = time.perf_counter() - started
                if cost is not None:
                    total_cost += float(cost)

                if text.upper() == "SKIP" or "[unreadable]" in text.lower():
                    skipped += 1
                    status = "skipped"
                    print(f"{image_path.name}: skipped (not a readable shipping-carton label)")
                else:
                    if text.startswith("```"):
                        text = text.split("\n", 1)[1].rsplit("```", 1)[0].strip()
                    try:
                        fields = json.loads(text)
                    except json.JSONDecodeError as error:
                        raise RuntimeError(f"Model returned invalid JSON: {error}") from error

                    fields = validate_fields(fields)
                    row = {"image_file": image_path.name, **fields}
                    writer.writerow(row)
                    csv_file.flush()
                    existing_images.add(image_path.name)
                    extracted += 1
                    status = "added"
                    print(f"\n--- {image_path.name} ---\n{text}")
                    print(f"Added to CSV: {image_path.name}")
            except (OSError, ValueError, RuntimeError, urllib.error.URLError) as error:
                elapsed = time.perf_counter() - started
                status = "error"
                print(f"Warning: {image_path}: {error}")

            report_rows.append({
                "image_file": image_path.name, "status": status, "model": model,
                "processing_seconds": f"{elapsed:.3f}",
                "cost_usd": "" if cost is None else f"{float(cost):.8f}",
            })
            print(f"Time: {elapsed:.2f}s; cost: ${float(cost or 0):.6f}")

    report_path = args.folder / "ocr_run_report.csv"
    with report_path.open("w", newline="", encoding="utf-8-sig") as report_file:
        report_writer = csv.DictWriter(
            report_file,
            fieldnames=["image_file", "status", "model", "processing_seconds", "cost_usd"],
        )
        report_writer.writeheader()
        report_writer.writerows(report_rows)

    total_elapsed = time.perf_counter() - run_started
    print(
        f"Finished: {extracted} carton label(s) added; {skipped} image(s) skipped; "
        f"{already_saved} already in CSV"
    )
    print(f"Total processing time: {total_elapsed:.2f}s")
    print(f"Total model cost: ${total_cost:.6f}")
    print(f"Run report: {report_path}")


if __name__ == "__main__":
    main()
