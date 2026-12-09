"""Incremental SHA-256 Sensei Trading knowledge ingestor.

Reads text/transcript files from a source directory in strictly read-only mode,
extracts structured trading concepts, classifies them against BOTXRP, and
appends versioned cards to `data/memory/knowledge_theory_v1.json` without
touching `rag_trade_memory.json`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

KNOWLEDGE_PATH = Path("data/memory/knowledge_theory_v1.json")
MANIFEST_PATH = Path("data/memory/sensei_ingest_manifest.json")
TEXT_EXTS = {".txt", ".md", ".srt", ".vtt"}

CONCEPT_PATTERNS: dict[str, tuple[str, str]] = {
    "bos_choch": (r"\b(bos|choch|break of structure|quiebre|estructura)\b", "EXISTING"),
    "order_block": (r"\b(order\s*block|ob\b|bloque de orden)\b", "EXISTING"),
    "fvg_imbalance": (r"\b(fvg|fair value|imbalance|ineficiencia)\b", "EXISTING"),
    "liquidity_sweep": (r"\b(liquidez|liquidity|barrido|sweep|manipulaci[oó]n|stop\s*hunt)\b", "PARTIAL"),
    "session_hl": (r"\b(nueva york|new york|londres|london|asia|sesi[oó]n|high|low|m[aá]ximo|m[ií]nimo)\b", "PARTIAL"),
    "reactive_m3_m5": (r"\b(m1|m3|m5|m15|m30|h1|h4|3 minutos|5 minutos|15 minutos|reacci[oó]n|confirmaci[oó]n)\b", "EXPERIMENTAL"),
    "risk_exit_mgmt": (r"\b(stop\s*loss|take\s*profit|sl\b|tp\b|breakeven|break\s*even|trailing|parcial)\b", "PARTIAL"),
    "no_trade_wait": (r"\b(no operar|esperar|paciencia|lateral|consolidaci[oó]n|sin direcci[oó]n)\b", "MISSING"),
}


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _read_text(path: Path) -> str:
    for enc in ("utf-8", "utf-8-sig", "cp1252", "latin-1"):
        try:
            return path.read_text(encoding=enc)
        except UnicodeDecodeError:
            continue
    return path.read_text(encoding="utf-8", errors="replace")


def _extract_concepts(text: str) -> tuple[dict[str, dict[str, Any]], list[str]]:
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if len(s.strip()) >= 25]
    summary: dict[str, dict[str, Any]] = {}
    excerpts: list[str] = []
    for key, (pat, gap_cls) in CONCEPT_PATTERNS.items():
        rx = re.compile(pat, re.IGNORECASE)
        hits = [s for s in sentences if rx.search(s)]
        summary[key] = {"mentions": len(hits), "botxrp_status": gap_cls}
        if hits and len(excerpts) < 6:
            excerpts.append(f"[{key}] {hits[0][:220]}")
    return summary, excerpts


def ingest(source_dir: Path) -> dict[str, Any]:
    if not source_dir.exists():
        raise FileNotFoundError(f"Source directory not found: {source_dir}")

    knowledge = json.loads(KNOWLEDGE_PATH.read_text(encoding="utf-8"))
    cards: list[dict[str, Any]] = list(knowledge.get("cards", []))
    existing_ids = {c.get("id") for c in cards}

    manifest: dict[str, Any] = (
        json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        if MANIFEST_PATH.exists()
        else {"version": "v1", "files": {}, "hashes": {}}
    )
    files_map: dict[str, Any] = manifest.setdefault("files", {})
    hashes_map: dict[str, str] = manifest.setdefault("hashes", {})

    stats = {"new": 0, "modified": 0, "duplicate": 0, "already_processed": 0, "pending_media": 0}
    per_file: list[dict[str, Any]] = []
    now_iso = datetime.now(timezone.utc).isoformat()

    for p in sorted(source_dir.rglob("*")):
        if not p.is_file():
            continue
        p_str = str(p)
        if p.suffix.lower() not in TEXT_EXTS:
            stats["pending_media"] += 1
            per_file.append({"file": p.name, "status": "PENDING_MEDIA", "bytes": p.stat().st_size})
            continue

        sha = _sha256_file(p)
        prev = files_map.get(p_str)
        if prev and prev.get("sha256") == sha:
            stats["already_processed"] += 1
            per_file.append({"file": p.name, "status": "ALREADY_PROCESSED", "sha256": sha[:12]})
            continue

        if sha in hashes_map and hashes_map[sha] != p_str:
            stats["duplicate"] += 1
            files_map[p_str] = {"sha256": sha, "status": "DUPLICATE", "duplicate_of": hashes_map[sha], "updated_at_utc": now_iso}
            per_file.append({"file": p.name, "status": "DUPLICATE", "duplicate_of": Path(hashes_map[sha]).name, "sha256": sha[:12]})
            continue

        status = "MODIFIED" if prev else "NEW"
        stats["modified" if prev else "new"] += 1

        text = _read_text(p)
        concepts, excerpts = _extract_concepts(text)
        slug = re.sub(r"[^a-z0-9]+", "_", p.stem.lower()).strip("_")
        card_id = f"sensei_xc_{slug}"

        new_card = {
            "id": card_id,
            "version": "1.0",
            "author": "Sensei Profe",
            "source_file": p_str,
            "source_url": "https://www.youtube.com/@SenseiProfe",
            "sha256": sha,
            "evidence_date": now_iso[:10],
            "timeframes": ["H4", "H1", "M15", "M5", "M3"],
            "regimes": ["TRENDING_BULL", "TRENDING_BEAR", "LIQUIDITY_SWEEP"],
            "buy_conditions": ["Reacción observable alcista tras barrido de liquidez o estructura H1/M15"],
            "sell_conditions": ["Reacción observable bajista tras barrido de liquidez o estructura H1/M15"],
            "confirmations": ["Confirmación en temporalidad baja (M3/M5) sin anticipación ciega"],
            "invalidation": ["Pérdida del Order Block / estructura de reacción"],
            "exit_management": ["TP en liquidez opuesta; gestión conservadora de SL"],
            "no_trade_conditions": ["Mercado lateral sin dirección o sin reacción confirmada"],
            "author_original_rules": excerpts if excerpts else ["Transcripción Sensei Trading"],
            "interpretations": ["Mapeo de conceptos de acción del precio a reglas evaluables"],
            "botxrp_adaptations": ["Candidato experimental para validación causal en Fase 6/7"],
            "botxrp_gap_classification": concepts,
        }

        if card_id in existing_ids:
            cards = [new_card if c.get("id") == card_id else c for c in cards]
        else:
            cards.append(new_card)
            existing_ids.add(card_id)

        files_map[p_str] = {"sha256": sha, "status": status, "card_id": card_id, "updated_at_utc": now_iso}
        hashes_map[sha] = p_str
        per_file.append({"file": p.name, "status": status, "sha256": sha[:12], "bytes": len(text), "concepts": {k: v["mentions"] for k, v in concepts.items()}})

    knowledge["cards"] = cards
    knowledge["updated_at_utc"] = now_iso
    KNOWLEDGE_PATH.write_text(json.dumps(knowledge, indent=2, ensure_ascii=False), encoding="utf-8")
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

    return {"stats": stats, "total_cards": len(cards), "files": per_file}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-dir", type=Path, default=Path(r"C:\Users\leonc\Music\XC"))
    args = parser.parse_args()
    print(json.dumps(ingest(args.source_dir), ensure_ascii=False))
