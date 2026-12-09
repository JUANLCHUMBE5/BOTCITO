"""ETI Probe & Download: FXCM Retail Orders Sample + HuggingFace Yllvar/fx-historical-data metadata."""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

RAW_DIR = Path("data/external/raw")
MANIFEST_PATH = Path("data/external/eti_ingest_manifest.json")


def probe_fxcm() -> dict[str, Any]:
    url = "https://sampledata.fxcorporate.com/orders/sample.csv.gz"
    req = urllib.request.Request(url, headers={"User-Agent": "BOTXRP-Research/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        gz_bytes = resp.read()
    out = RAW_DIR / "fxcm_orders_sample.csv.gz"
    out.write_bytes(gz_bytes)
    sha = hashlib.sha256(gz_bytes).hexdigest()

    with gzip.GzipFile(fileobj=io.BytesIO(gz_bytes)) as gf:
        text = gf.read().decode("utf-8", errors="replace")
    lines = text.splitlines()
    reader = csv.reader(lines)
    header = next(reader, [])
    sym_counts: Counter[str] = Counter()
    total_rows = 0
    for row in reader:
        if not row:
            continue
        total_rows += 1
        sym_counts[row[1] if len(row) > 1 else "?"] += 1

    return {
        "source": "fxcm_orders_sample",
        "status": "OK",
        "url": url,
        "file": str(out),
        "bytes_gz": len(gz_bytes),
        "sha256": sha,
        "columns": header,
        "total_rows": total_rows,
        "top_symbols": dict(sym_counts.most_common(12)),
    }


def probe_hf_yllvar() -> dict[str, Any]:
    url = "https://huggingface.co/api/datasets/Yllvar/fx-historical-data"
    req = urllib.request.Request(url, headers={"User-Agent": "BOTXRP-Research/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        meta = json.loads(resp.read().decode("utf-8"))
    return {
        "source": "huggingface_yllvar_fx",
        "status": "OK",
        "classification": "MARKET_DATA_NOT_TRADER_FILLS",
        "card_data": meta.get("cardData", {}),
        "siblings_count": len(meta.get("siblings", [])),
    }


def main() -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    results = []
    for fn, name in [(probe_fxcm, "fxcm_orders_sample"), (probe_hf_yllvar, "huggingface_yllvar_fx")]:
        try:
            results.append(fn())
        except Exception as exc:
            results.append({"source": name, "status": "BLOCKED", "error": str(exc)})

    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8")) if MANIFEST_PATH.exists() else {"connectors": []}
    manifest["fxcm_and_hf_probe"] = results
    manifest["updated_at_utc"] = datetime.now(timezone.utc).isoformat()
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(results, ensure_ascii=False))


if __name__ == "__main__":
    main()
