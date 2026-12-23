# gcp-pubsub-etl-tf

**Deployment Status:** `not deployed` (Terraform + offline emulator/unit harness only — zero GCP spend).

Event-driven **Google Cloud Pub/Sub → Cloud Functions (2nd gen, Python 3.12) → Cloud Storage (GCS)** ETL pipeline defined in Terraform with uniform bucket-level access, public access prevention, least-privilege service account bindings, deterministic SHA-256 record hashing, idempotent deduplication, and dead-letter topic routing.

## Architecture

```mermaid
flowchart LR
    PubSub["Pub/Sub Topic<br/>etl-events-in"] --> Fn["Cloud Function Gen2 (Python 3.12)<br/>Decode + Validate + Normalize + Dedup"]
    Fn -->|valid + new| GCS["GCS Curated Bucket<br/>dt=YYYY-MM-DD/sensor=ID/event.json"]
    Fn -->|malformed / out-of-range| DLQ["Pub/Sub DLQ Topic<br/>etl-events-dlq"]
    SA["Least-Privilege SA<br/>objectCreator + pubsub.publisher"] -.-> Fn
```

## Verification (Zero Cost)

```bash
python -m unittest discover -s tests -v
python scripts/verify_tf.py

cd infra
terraform init -backend=false
terraform validate
```

## Optional Manual Deployment

1. Authenticate with `gcloud auth application-default login` (never commit credentials).
2. Enable `pubsub`, `cloudfunctions`, `cloudbuild`, `run`, and `storage` APIs on a sandbox GCP project.
3. Run `cd infra && terraform init && terraform plan -var="project_id=<YOUR_PROJECT>"`.
4. Destroy when done: `terraform destroy -var="project_id=<YOUR_PROJECT>"`.

## License

MIT License — see [LICENSE](LICENSE).
