#!/usr/bin/env python3
"""Download FISC Comm1_MEMBER.xls and emit taiwan.json, swifts.json, banks.json."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import urllib.request
from pathlib import Path

import xlrd

XLS_URL = "https://www.fisc.com.tw/TC/OPENDATA/Comm1_MEMBER.xls"
TAIWAN_BUSINESS = "跨行自動化服務機器業務(金融卡)"
SWIFTS_BUSINESS = "外幣結算平台-美元"

COL_BUSINESS = "業務別"
COL_CODE = "銀行代號/BIC"
COL_NAME = "金融機構名稱"


def repo_root() -> Path:
    here = Path(__file__).resolve().parent
    cur = here
    while cur != cur.parent:
        if (cur / ".git").exists():
            return cur
        cur = cur.parent
    return here.parent


def norm_text(value: object) -> str:
    return " ".join(str(value).strip().split())


def cell_str(sheet: xlrd.sheet.Sheet, row: int, col: int) -> str:
    val = sheet.cell_value(row, col)
    typ = sheet.cell_type(row, col)
    if typ == xlrd.XL_CELL_NUMBER and float(val).is_integer():
        return str(int(val))
    return norm_text(val)


def find_header_row(sheet: xlrd.sheet.Sheet, max_scan: int = 30) -> int:
    limit = min(max_scan, sheet.nrows)
    for r in range(limit):
        if str(sheet.cell_value(r, 0)).strip() == COL_BUSINESS:
            return r
    raise ValueError("找不到「業務別」表頭列，請確認 Excel 格式是否變更")


def parse_rows(path: Path) -> list[tuple[str, str, str]]:
    book = xlrd.open_workbook(str(path))
    sheet = book.sheet_by_index(0)
    hr = find_header_row(sheet)
    headers = [str(sheet.cell_value(hr, c)).strip() for c in range(sheet.ncols)]
    try:
        i_b = headers.index(COL_BUSINESS)
        i_c = headers.index(COL_CODE)
        i_n = headers.index(COL_NAME)
    except ValueError as e:
        raise ValueError(f"缺少必要欄位，目前表頭為: {headers}") from e

    rows: list[tuple[str, str, str]] = []
    for r in range(hr + 1, sheet.nrows):
        biz = norm_text(sheet.cell_value(r, i_b))
        if not biz:
            continue
        code = cell_str(sheet, r, i_c)
        name = cell_str(sheet, r, i_n)
        if not code or not name:
            continue
        rows.append((biz, code, name))
    return rows


def unique_pairs(rows: list[tuple[str, str, str]], business: str) -> list[dict[str, str]]:
    seen: set[tuple[str, str]] = set()
    out: list[dict[str, str]] = []
    for biz, code, name in rows:
        if biz != business:
            continue
        key = (code, name)
        if key in seen:
            continue
        seen.add(key)
        out.append({"bank_code": code, "name": name})
    out.sort(key=lambda x: (x["name"], x["bank_code"]))
    return out


def join_codes(codes: set[str]) -> str:
    """Single string per field; multiple codes (rare) joined with comma."""
    if not codes:
        return ""
    return ",".join(sorted(codes))


def merge_banks(
    taiwan: list[dict[str, str]], swifts: list[dict[str, str]]
) -> list[dict[str, str]]:
    by_name: dict[str, dict[str, set[str]]] = {}
    for row in taiwan:
        name = row["name"]
        bucket = by_name.setdefault(
            name, {"financial_card": set(), "usd_settlement": set()}
        )
        bucket["financial_card"].add(row["bank_code"])
    for row in swifts:
        name = row["name"]
        bucket = by_name.setdefault(
            name, {"financial_card": set(), "usd_settlement": set()}
        )
        bucket["usd_settlement"].add(row["bank_code"])

    merged: list[dict[str, str]] = []
    for name in sorted(by_name):
        b = by_name[name]
        merged.append(
            {
                "name": name,
                "financial_card_code": join_codes(b["financial_card"]),
                "usd_settlement_code": join_codes(b["usd_settlement"]),
            }
        )
    return merged


def format_json(data: object) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def git_head_text(root: Path, relpath: str) -> str | None:
    try:
        return subprocess.check_output(
            ["git", "-C", str(root), "show", f"HEAD:{relpath}"],
            text=True,
            stderr=subprocess.DEVNULL,
        )
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None


def download(url: str, dest: Path) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "tw-fisc-banks-sync/1.0"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        dest.write_bytes(resp.read())


def main() -> int:
    root = repo_root()
    tmp_xls = root / "Comm1_MEMBER.xls"
    try:
        download(XLS_URL, tmp_xls)
        rows = parse_rows(tmp_xls)
    finally:
        tmp_xls.unlink(missing_ok=True)

    taiwan = unique_pairs(rows, TAIWAN_BUSINESS)
    swifts = unique_pairs(rows, SWIFTS_BUSINESS)
    taiwan_body = format_json(taiwan)
    swifts_body = format_json(swifts)

    head_taiwan = git_head_text(root, "taiwan.json")
    head_swifts = git_head_text(root, "swifts.json")

    same_t = head_taiwan is not None and sha256_hex(head_taiwan) == sha256_hex(taiwan_body)
    same_s = head_swifts is not None and sha256_hex(head_swifts) == sha256_hex(swifts_body)
    banks_body = format_json(merge_banks(taiwan, swifts))
    head_banks = git_head_text(root, "banks.json")
    same_b = head_banks is not None and sha256_hex(head_banks) == sha256_hex(banks_body)

    if same_t and same_s and same_b:
        print(
            "taiwan.json、swifts.json、banks.json 相對於 HEAD 無變更，略過寫入與提交。",
            file=sys.stderr,
        )
        return 0

    if same_t and same_s:
        (root / "banks.json").write_text(banks_body, encoding="utf-8")
        print("已更新 banks.json（來源資料未變，僅合併結果或格式不同）。", file=sys.stderr)
        return 0

    (root / "taiwan.json").write_text(taiwan_body, encoding="utf-8")
    (root / "swifts.json").write_text(swifts_body, encoding="utf-8")
    (root / "banks.json").write_text(banks_body, encoding="utf-8")
    print("已更新 taiwan.json、swifts.json、banks.json。", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
