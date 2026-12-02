export type DataSourceType = "file_upload" | "sql_database" | "rest_api";
export type DataSourceStatus = "active" | "syncing" | "error" | "archived";

export interface DataSource {
  id: string;
  organization_id: string;
  name: string;
  source_type: DataSourceType;
  status: DataSourceStatus;
  description: string | null;
  last_synced_at: string | null;
  sync_interval_minutes: number | null;
  last_sync_error: string | null;
  connector_summary: Record<string, unknown>;
  created_at: string;
  updated_at: string;
  asset_count: number;
}

export interface DataAsset {
  id: string;
  organization_id: string;
  data_source_id: string;
  original_filename: string;
  file_type: string;
  asset_kind: "structured" | "document";
  mime_type: string | null;
  file_size_bytes: number;
  checksum_sha256: string;
  version: number;
  metadata_json: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface IngestionJob {
  id: string;
  organization_id: string;
  data_source_id: string;
  data_asset_id: string;
  celery_task_id: string | null;
  status:
    | "queued"
    | "processing"
    | "validating"
    | "indexing"
    | "completed"
    | "failed"
    | "cancelled";
  error_message: string | null;
  quality_report: {
    row_count?: number;
    column_count?: number;
    duplicate_rows?: number;
    char_count?: number;
    word_count?: number;
    page_count?: number | null;
    warnings?: string[];
  };
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface UploadAssetResponse {
  asset: DataAsset;
  job: IngestionJob;
  deduplicated: boolean;
}

export interface DatasetColumnSchema {
  name: string;
  data_type: string;
  nullable: boolean;
  null_count: number;
  sample_values: unknown[];
}

export interface DatasetSummary {
  id: string;
  organization_id: string;
  data_source_id: string;
  data_asset_id: string;
  name: string;
  table_name: string;
  version: number;
  row_count: number;
  column_count: number;
  quality_report: {
    row_count?: number;
    column_count?: number;
    duplicate_rows?: number;
    null_percentage_by_column?: Record<string, number>;
    warnings?: string[];
  };
  created_at: string;
  updated_at: string;
}

export interface DatasetSchemaDetail extends DatasetSummary {
  columns: DatasetColumnSchema[];
}

export interface DatasetPreview {
  dataset_id: string;
  name: string;
  version: number;
  columns: string[];
  rows: Record<string, unknown>[];
  total_rows: number;
  returned_rows: number;
}
