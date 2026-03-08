#!/usr/bin/env python3
import argparse
import csv
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZipFile

NS = {
    "a": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
}

COUNT_ROW_RE = re.compile(r"^\s*\d+\s+card(s)?\s*$", re.IGNORECASE)


def slugify(value: str) -> str:
    value = value.lower().strip()
    value = re.sub(r"[^a-z0-9]+", "-", value)
    value = re.sub(r"-{2,}", "-", value)
    return value.strip("-")


def read_shared_strings(zf: ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in zf.namelist():
        return []
    root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
    out: list[str] = []
    for si in root.findall("a:si", NS):
        text = "".join((t.text or "") for t in si.iter("{%s}t" % NS["a"]))
        out.append(text)
    return out


def workbook_sheet_targets(zf: ZipFile) -> list[tuple[str, str]]:
    workbook = ET.fromstring(zf.read("xl/workbook.xml"))
    rels = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
    rel_map = {r.attrib["Id"]: r.attrib["Target"] for r in rels}

    out: list[tuple[str, str]] = []
    sheets = workbook.find("a:sheets", NS)
    if sheets is None:
        return out
    for sheet in sheets:
        name = sheet.attrib.get("name", "Unknown")
        rid = sheet.attrib["{%s}id" % NS["r"]]
        out.append((name, "xl/" + rel_map[rid]))
    return out


def row_to_map(row: ET.Element, sst: list[str]) -> dict[str, str]:
    result: dict[str, str] = {}
    for c in row.findall("a:c", NS):
        ref = c.attrib.get("r", "")
        col = "".join(ch for ch in ref if ch.isalpha())
        if not col:
            continue
        v = c.find("a:v", NS)
        if v is None:
            continue
        text = v.text or ""
        if c.attrib.get("t") == "s":
            try:
                text = sst[int(text)]
            except (ValueError, IndexError):
                pass
        result[col] = text.strip()
    return result


def parse_card_rows(zf: ZipFile, preferred_sheet: str = "Full Checklist") -> list[dict[str, str]]:
    sst = read_shared_strings(zf)
    rows_out: list[dict[str, str]] = []
    sheet_targets = workbook_sheet_targets(zf)
    if any(name == preferred_sheet for name, _ in sheet_targets):
        sheet_targets = [(name, target) for name, target in sheet_targets if name == preferred_sheet]

    for sheet_name, target in sheet_targets:
        sheet = ET.fromstring(zf.read(target))
        section_name = ""
        for row in sheet.findall(".//a:sheetData/a:row", NS):
            cells = row_to_map(row, sst)
            if not cells:
                continue

            a_val = cells.get("A", "").strip()
            if not a_val:
                continue

            if COUNT_ROW_RE.match(a_val):
                continue

            b_val = cells.get("B", "").strip()
            c_val = cells.get("C", "").strip()

            is_card_row = bool(re.match(r"^\d+$|^[A-Z0-9-]+$", a_val)) and bool(b_val)
            if is_card_row:
                player = b_val.rstrip(",").strip()
                team = c_val.strip()
                section_slug = slugify(section_name or sheet_name)
                card_key = f"{section_slug}|{a_val}|{slugify(player)}"
                rows_out.append(
                    {
                        "card_key": card_key,
                        "sheet_name": sheet_name,
                        "set_name": section_name or sheet_name,
                        "card_no": a_val,
                        "player": player,
                        "team": team,
                    }
                )
            else:
                section_name = a_val

    return rows_out


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract Topps checklist cards from .xlsx")
    parser.add_argument("--input", required=True, help="Path to checklist .xlsx")
    parser.add_argument("--output", required=True, help="Output cards CSV")
    parser.add_argument(
        "--preferred-sheet",
        default="Full Checklist",
        help="If present, only parse this sheet (default: Full Checklist)",
    )
    args = parser.parse_args()

    input_path = Path(args.input)
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with ZipFile(input_path) as zf:
        rows = parse_card_rows(zf, preferred_sheet=args.preferred_sheet)

    with output_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f, fieldnames=["card_key", "sheet_name", "set_name", "card_no", "player", "team"]
        )
        writer.writeheader()
        writer.writerows(rows)

    print(f"wrote {len(rows)} cards -> {output_path}")


if __name__ == "__main__":
    main()
