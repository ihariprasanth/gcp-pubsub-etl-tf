"""Pub/Sub -> Validation/Normalization -> GCS curated JSONL ETL worker."""

from __future__ import annotations

import base64
import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, Protocol, Set

REQUIRED_FIELDS = ("event_id", "sensor_id", "metric", "value", "recorded_at")


class ObjectStore(Protocol):
    def write_json(self, bucket: str, path: str, record: Dict[str, Any]) -> None: ...


class DedupStore(Protocol):
    def seen_or_mark(self, event_id: str) -> bool: ...


class DeadLetterPublisher(Protocol):
    def publish(self, payload: Dict[str, Any]) -> None: ...


@dataclass(frozen=True)
class EtlResult:
    status: str  # written | duplicate | dead_letter
    path: str | None = None
    reason: str | None = None


def decode_pubsub_message(message: Dict[str, Any]) -> Dict[str, Any]:
    raw_b64 = message.get("data", "")
    decoded = base64.b64decode(raw_b64.encode("ascii")).decode("utf-8")
    obj = json.loads(decoded)
    if not isinstance(obj, dict):
        raise ValueError("Decoded message must be a JSON object")
    return obj


def normalize_record(payload: Dict[str, Any]) -> Dict[str, Any]:
    missing = [f for f in REQUIRED_FIELDS if f not in payload or payload[f] in (None, "")]
    if missing:
        raise ValueError(f"Missing required field(s): {','.join(missing)}")
    value = float(payload["value"])
    if not (-1e9 <= value <= 1e9):
        raise ValueError("Metric value out of allowed range")
    ts = str(payload["recorded_at"]).replace("Z", "+00:00")
    dt = datetime.fromisoformat(ts)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    dt_utc = dt.astimezone(timezone.utc)
    canonical = {
        "event_id": str(payload["event_id"]).strip(),
        "sensor_id": str(payload["sensor_id"]).strip().lower(),
        "metric": str(payload["metric"]).strip().lower(),
        "value": round(value, 4),
        "recorded_at": dt_utc.isoformat(),
        "partition_date": dt_utc.strftime("%Y-%m-%d"),
    }
    digest = hashlib.sha256(json.dumps(canonical, sort_keys=True).encode("utf-8")).hexdigest()
    canonical["record_sha256"] = digest
    return canonical


def process_pubsub_message(
    message: Dict[str, Any],
    bucket: str,
    storage: ObjectStore,
    dedup: DedupStore,
    dlq: DeadLetterPublisher,
) -> EtlResult:
    try:
        raw = decode_pubsub_message(message)
        norm = normalize_record(raw)
    except Exception as exc:
        dlq.publish({"reason": str(exc), "raw_message": message})
        return EtlResult(status="dead_letter", reason=str(exc))

    if dedup.seen_or_mark(norm["event_id"]):
        return EtlResult(status="duplicate", path=None)

    obj_path = f"dt={norm['partition_date']}/sensor={norm['sensor_id']}/{norm['event_id']}.json"
    storage.write_json(bucket, obj_path, norm)
    return EtlResult(status="written", path=obj_path)


class InMemoryDedup:
    def __init__(self) -> None:
        self._seen: Set[str] = set()

    def seen_or_mark(self, event_id: str) -> bool:
        if event_id in self._seen:
            return True
        self._seen.add(event_id)
        return False
