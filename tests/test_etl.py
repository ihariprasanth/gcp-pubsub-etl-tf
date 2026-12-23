"""Deterministic tests for GCP Pub/Sub ETL pipeline and Terraform hardening."""

from __future__ import annotations

import base64
import json
import sys
import unittest
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from etl.main import InMemoryDedup, process_pubsub_message
from verify_tf import verify_gcp_tf


class FakeStorage:
    def __init__(self) -> None:
        self.written: Dict[tuple[str, str], Dict[str, Any]] = {}

    def write_json(self, bucket: str, path: str, record: Dict[str, Any]) -> None:
        self.written[(bucket, path)] = record


class FakeDlq:
    def __init__(self) -> None:
        self.messages: List[Dict[str, Any]] = []

    def publish(self, payload: Dict[str, Any]) -> None:
        self.messages.append(payload)


def _msg(obj: Dict[str, Any]) -> Dict[str, str]:
    encoded = base64.b64encode(json.dumps(obj).encode("utf-8")).decode("ascii")
    return {"data": encoded}


class TestPubSubEtl(unittest.TestCase):
    def test_valid_partitioned_write_and_dedup(self) -> None:
        storage = FakeStorage()
        dedup = InMemoryDedup()
        dlq = FakeDlq()
        payload = {
            "event_id": "evt-001",
            "sensor_id": "TEMP-A1",
            "metric": "Celsius",
            "value": 24.56789,
            "recorded_at": "2026-12-23T05:30:00Z",
        }
        r1 = process_pubsub_message(_msg(payload), "curated", storage, dedup, dlq)
        r2 = process_pubsub_message(_msg(payload), "curated", storage, dedup, dlq)
        self.assertEqual(r1.status, "written")
        self.assertEqual(r1.path, "dt=2026-12-23/sensor=temp-a1/evt-001.json")
        self.assertEqual(r2.status, "duplicate")
        self.assertEqual(len(storage.written), 1)
        self.assertEqual(len(dlq.messages), 0)

    def test_invalid_message_goes_to_dlq(self) -> None:
        storage = FakeStorage()
        dedup = InMemoryDedup()
        dlq = FakeDlq()
        r = process_pubsub_message(_msg({"event_id": "bad"}), "curated", storage, dedup, dlq)
        self.assertEqual(r.status, "dead_letter")
        self.assertEqual(len(dlq.messages), 1)
        self.assertEqual(len(storage.written), 0)

    def test_gcp_tf_hardening(self) -> None:
        self.assertEqual(verify_gcp_tf(ROOT / "infra" / "main.tf"), [])


if __name__ == "__main__":
    unittest.main()
