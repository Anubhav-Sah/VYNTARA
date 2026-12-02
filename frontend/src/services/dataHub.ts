import { apiFetch } from "@/lib/api";
import type {
  DataSource,
  DataSourceType,
  DatasetPreview,
  DatasetSchemaDetail,
  DatasetSummary,
  IngestionJob,
  UploadAssetResponse,
} from "@/types/dataHub";

export async function listDataSources(
  organizationId: string
): Promise<DataSource[]> {
  return apiFetch<DataSource[]>(
    `/organizations/${organizationId}/data-sources`,
    { auth: true }
  );
}

export async function createDataSource(
  organizationId: string,
  input: {
    name: string;
    source_type?: DataSourceType;
    description?: string;
    config_json?: Record<string, unknown>;
    sync_interval_minutes?: number | null;
  }
): Promise<DataSource> {
  return apiFetch<DataSource>(
    `/organizations/${organizationId}/data-sources`,
    {
      method: "POST",
      auth: true,
      body: JSON.stringify({
        name: input.name,
        source_type: input.source_type ?? "file_upload",
        description: input.description,
        config_json: input.config_json ?? {},
        sync_interval_minutes: input.sync_interval_minutes ?? null,
      }),
    }
  );
}

export async function syncDataSource(
  dataSourceId: string
): Promise<UploadAssetResponse> {
  return apiFetch<UploadAssetResponse>(`/data-sources/${dataSourceId}/sync`, {
    method: "POST",
    auth: true,
  });
}

export async function deleteDataSource(dataSourceId: string): Promise<void> {
  return apiFetch<void>(`/data-sources/${dataSourceId}`, {
    method: "DELETE",
    auth: true,
  });
}

export async function uploadFileToSource(
  dataSourceId: string,
  file: File
): Promise<UploadAssetResponse> {
  const formData = new FormData();
  formData.append("file", file);
  return apiFetch<UploadAssetResponse>(`/data-sources/${dataSourceId}/upload`, {
    method: "POST",
    auth: true,
    body: formData,
  });
}

export async function listIngestionJobs(
  organizationId: string
): Promise<IngestionJob[]> {
  return apiFetch<IngestionJob[]>(
    `/organizations/${organizationId}/ingestion-jobs`,
    { auth: true }
  );
}

export async function listDatasets(
  organizationId: string
): Promise<DatasetSummary[]> {
  return apiFetch<DatasetSummary[]>(
    `/datasets?organization_id=${encodeURIComponent(organizationId)}`,
    { auth: true }
  );
}

export async function fetchDatasetSchema(
  datasetId: string
): Promise<DatasetSchemaDetail> {
  return apiFetch<DatasetSchemaDetail>(`/datasets/${datasetId}/schema`, {
    auth: true,
  });
}

export async function fetchDatasetPreview(
  datasetId: string,
  limit = 15
): Promise<DatasetPreview> {
  return apiFetch<DatasetPreview>(
    `/datasets/${datasetId}/preview?limit=${limit}`,
    { auth: true }
  );
}
