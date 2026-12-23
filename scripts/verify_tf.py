"""Static GCP Terraform hardening verifier."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import List


def verify_gcp_tf(tf_path: Path) -> List[str]:
    text = tf_path.read_text(encoding="utf-8")
    errors: List[str] = []
    if 'uniform_bucket_level_access = true' not in text:
        errors.append("GCS bucket missing uniform_bucket_level_access = true")
    if 'public_access_prevention    = "enforced"' not in text and 'public_access_prevention = "enforced"' not in text:
        errors.append("GCS bucket missing public_access_prevention = enforced")
    if "roles/owner" in text or "roles/editor" in text:
        errors.append("Overly permissive basic role (owner/editor) detected")
    if "allUsers" in text or "allAuthenticatedUsers" in text:
        errors.append("Public IAM binding detected")
    return errors


if __name__ == "__main__":
    issues = verify_gcp_tf(Path(__file__).resolve().parents[1] / "infra" / "main.tf")
    if issues:
        for i in issues:
            print(f"FAIL: {i}", file=sys.stderr)
        sys.exit(1)
    print("PASS: GCP Terraform hardening checks passed.")
