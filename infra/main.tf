terraform {
  required_version = ">= 1.5.0"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.0"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.4"
    }
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
}

variable "project_id" {
  type    = string
  default = "local-etl-demo"
}

variable "region" {
  type    = string
  default = "asia-south1"
}

resource "google_pubsub_topic" "dead_letter" {
  name = "etl-events-dlq"
}

resource "google_pubsub_topic" "events" {
  name = "etl-events-in"
}

resource "google_storage_bucket" "curated" {
  name                        = "${var.project_id}-curated-records"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  versioning {
    enabled = true
  }
}

resource "google_storage_bucket" "function_src" {
  name                        = "${var.project_id}-fn-source"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
}

resource "google_service_account" "etl_worker" {
  account_id   = "etl-worker-sa"
  display_name = "Least-privilege ETL worker service account"
}

resource "google_storage_bucket_iam_member" "curated_writer" {
  bucket = google_storage_bucket.curated.name
  role   = "roles/storage.objectCreator"
  member = "serviceAccount:${google_service_account.etl_worker.email}"
}

resource "google_pubsub_topic_iam_member" "dlq_publisher" {
  topic  = google_pubsub_topic.dead_letter.name
  role   = "roles/pubsub.publisher"
  member = "serviceAccount:${google_service_account.etl_worker.email}"
}

data "archive_file" "fn_zip" {
  type        = "zip"
  source_dir  = "${path.module}/../src/etl"
  output_path = "${path.module}/etl_fn.zip"
}

resource "google_storage_bucket_object" "fn_archive" {
  name   = "etl-${data.archive_file.fn_zip.output_md5}.zip"
  bucket = google_storage_bucket.function_src.name
  source = data.archive_file.fn_zip.output_path
}

resource "google_cloudfunctions2_function" "etl_processor" {
  name     = "pubsub-etl-processor"
  location = var.region

  build_config {
    runtime     = "python312"
    entry_point = "handle_pubsub_event"
    source {
      storage_source {
        bucket = google_storage_bucket.function_src.name
        object = google_storage_bucket_object.fn_archive.name
      }
    }
  }

  service_config {
    max_instance_count    = 5
    available_memory      = "256M"
    timeout_seconds       = 30
    service_account_email = google_service_account.etl_worker.email
    environment_variables = {
      CURATED_BUCKET = google_storage_bucket.curated.name
      DLQ_TOPIC      = google_pubsub_topic.dead_letter.name
    }
  }

  event_trigger {
    trigger_region = var.region
    event_type     = "google.cloud.pubsub.topic.v1.messagePublished"
    pubsub_topic   = google_pubsub_topic.events.id
    retry_policy   = "RETRY_POLICY_RETRY"
  }
}

output "curated_bucket" {
  value = google_storage_bucket.curated.name
}

output "events_topic" {
  value = google_pubsub_topic.events.name
}

output "dlq_topic" {
  value = google_pubsub_topic.dead_letter.name
}
