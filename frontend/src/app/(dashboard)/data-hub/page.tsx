"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import { AppShell } from "@/components/dashboard/AppShell";
import { useSessionWorkspace } from "@/hooks/useSessionWorkspace";
import {
  createDataSource,
  deleteDataSource,
  fetchDatasetPreview,
  fetchDatasetSchema,
  listDataSources,
  listDatasets,
  listIngestionJobs,
  syncDataSource,
  uploadFileToSource,
} from "@/services/dataHub";
import type {
  DataSource,
  DataSourceStatus,
  DataSourceType,
  DatasetPreview,
  DatasetSchemaDetail,
  DatasetSummary,
  IngestionJob,
} from "@/types/dataHub";

const SOURCE_STATUS_CLASSES: Record<DataSourceStatus, string> = {
  active: "bg-emerald-50 text-emerald-700",
  syncing: "bg-blue-50 text-blue-700",
  error: "bg-rose-50 text-rose-700",
  archived: "bg-slate-100 text-slate-600",
};

function formatConnectorSummary(src: DataSource): string {
  const summary = src.connector_summary ?? {};
  if (src.source_type === "rest_api") {
    const endpoint = String(summary.endpoint_preview ?? "");
    const path = summary.records_path ? ` · path: ${String(summary.records_path)}` : "";
    return `${endpoint || "REST endpoint"}${path}`;
  }
  if (src.source_type === "sql_database") {
    const dialect = String(summary.dialect ?? "sql");
    const dbName = String(summary.database ?? "");
    const table = summary.table_name
      ? `table: ${String(summary.table_name)}`
      : summary.has_custom_query
        ? "custom SELECT"
        : "";
    return [dialect, dbName, table].filter(Boolean).join(" · ");
  }
  return "Manual uploads";
}

const JOB_STATUS_CLASSES: Record<IngestionJob["status"], string> = {
  queued: "bg-slate-100 text-slate-700",
  processing: "bg-blue-50 text-blue-700",
  validating: "bg-indigo-50 text-indigo-700",
  indexing: "bg-violet-50 text-violet-700",
  completed: "bg-emerald-50 text-emerald-700",
  failed: "bg-rose-50 text-rose-700",
  cancelled: "bg-amber-50 text-amber-700",
};

export default function DataHubPage() {
  const {
    user,
    organizations,
    activeOrganization,
    loading,
    selectOrganization,
    logout,
  } = useSessionWorkspace();

  const [sources, setSources] = useState<DataSource[]>([]);
  const [jobs, setJobs] = useState<IngestionJob[]>([]);
  const [datasets, setDatasets] = useState<DatasetSummary[]>([]);
  const [loadingHub, setLoadingHub] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [sourceName, setSourceName] = useState("");
  const [sourceType, setSourceType] = useState<DataSourceType>("file_upload");
  const [restEndpointUrl, setRestEndpointUrl] = useState("");
  const [restRecordsPath, setRestRecordsPath] = useState("");
  const [restAuthToken, setRestAuthToken] = useState("");
  const [sqlConnectionUrl, setSqlConnectionUrl] = useState("");
  const [sqlTableName, setSqlTableName] = useState("");
  const [sqlQuery, setSqlQuery] = useState("");
  const [syncIntervalMinutes, setSyncIntervalMinutes] = useState("");
  const [syncingSourceId, setSyncingSourceId] = useState<string | null>(null);

  const [selectedSourceId, setSelectedSourceId] = useState<string>("");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);

  const [inspectedSchema, setInspectedSchema] =
    useState<DatasetSchemaDetail | null>(null);
  const [inspectedPreview, setInspectedPreview] =
    useState<DatasetPreview | null>(null);

  const canUpload =
    activeOrganization?.permissions.includes("data:upload") ?? false;
  const canConnect =
    activeOrganization?.permissions.includes("sources:connect") ?? false;

  const refreshDataHub = useCallback(async () => {
    if (!activeOrganization) return;
    setLoadingHub(true);
    setError(null);
    try {
      const [srcList, jobList, dsList] = await Promise.all([
        listDataSources(activeOrganization.id),
        listIngestionJobs(activeOrganization.id),
        listDatasets(activeOrganization.id),
      ]);
      setSources(srcList);
      setJobs(jobList);
      setDatasets(dsList);
      const uploadSources = srcList.filter((s) => s.source_type === "file_upload");
      if (uploadSources.length > 0 && !selectedSourceId) {
        setSelectedSourceId(uploadSources[0].id);
      }
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load Data Hub data"
      );
    } finally {
      setLoadingHub(false);
    }
  }, [activeOrganization, selectedSourceId]);

  useEffect(() => {
    setInspectedSchema(null);
    setInspectedPreview(null);
    setSelectedSourceId("");
    void refreshDataHub();
  }, [activeOrganization?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  async function handleCreateSource(event: FormEvent) {
    event.preventDefault();
    if (!activeOrganization || !sourceName.trim()) return;
    setError(null);
    setNotice(null);
    try {
      const configJson: Record<string, unknown> = {};
      if (sourceType === "rest_api") {
        configJson.endpoint_url = restEndpointUrl.trim();
        if (restRecordsPath.trim()) {
          configJson.records_path = restRecordsPath.trim();
        }
        if (restAuthToken.trim()) {
          configJson.auth_token = restAuthToken.trim();
        }
      } else if (sourceType === "sql_database") {
        configJson.connection_url = sqlConnectionUrl.trim();
        if (sqlTableName.trim()) {
          configJson.table_name = sqlTableName.trim();
        }
        if (sqlQuery.trim()) {
          configJson.query = sqlQuery.trim();
        }
      }

      const parsedInterval = syncIntervalMinutes.trim()
        ? Number.parseInt(syncIntervalMinutes.trim(), 10)
        : null;

      const created = await createDataSource(activeOrganization.id, {
        name: sourceName.trim(),
        source_type: sourceType,
        config_json: configJson,
        sync_interval_minutes:
          sourceType !== "file_upload" && parsedInterval && !Number.isNaN(parsedInterval)
            ? parsedInterval
            : null,
      });
      setSources((prev) => [created, ...prev]);
      if (created.source_type === "file_upload") {
        setSelectedSourceId(created.id);
      }
      setSourceName("");
      setRestEndpointUrl("");
      setRestRecordsPath("");
      setRestAuthToken("");
      setSqlConnectionUrl("");
      setSqlTableName("");
      setSqlQuery("");
      setSyncIntervalMinutes("");
      setNotice(`Created ${created.source_type} source "${created.name}".`);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to create data source"
      );
    }
  }

  async function handleSyncSource(src: DataSource) {
    setSyncingSourceId(src.id);
    setError(null);
    setNotice(null);
    try {
      const res = await syncDataSource(src.id);
      setNotice(
        `Synced "${src.name}" into v${res.asset.version} (${res.job.quality_report.row_count ?? 0} rows).`
      );
      await refreshDataHub();
    } catch (err) {
      setError(err instanceof Error ? err.message : "External sync failed");
      await refreshDataHub();
    } finally {
      setSyncingSourceId(null);
    }
  }

  async function handleUpload(event: FormEvent) {
    event.preventDefault();
    if (!selectedSourceId || !selectedFile) return;
    setUploading(true);
    setError(null);
    setNotice(null);
    try {
      const res = await uploadFileToSource(selectedSourceId, selectedFile);
      setNotice(
        res.deduplicated
          ? `File "${res.asset.original_filename}" already ingested (deduplicated).`
          : `Uploaded "${res.asset.original_filename}" (job status: ${res.job.status}).`
      );
      setSelectedFile(null);
      await refreshDataHub();
    } catch (err) {
      setError(err instanceof Error ? err.message : "File upload failed");
    } finally {
      setUploading(false);
    }
  }

  async function handleDeleteSource(sourceId: string) {
    setError(null);
    try {
      await deleteDataSource(sourceId);
      setSources((prev) => prev.filter((s) => s.id !== sourceId));
      await refreshDataHub();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to delete data source"
      );
    }
  }

  async function handleInspectDataset(datasetId: string) {
    setError(null);
    try {
      const [schema, preview] = await Promise.all([
        fetchDatasetSchema(datasetId),
        fetchDatasetPreview(datasetId, 15),
      ]);
      setInspectedSchema(schema);
      setInspectedPreview(preview);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to inspect dataset"
      );
    }
  }

  if (loading || !user) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-slate-50 text-sm text-slate-600">
        Loading Data Hub...
      </main>
    );
  }

  return (
    <AppShell
      user={user}
      organizations={organizations}
      activeOrganization={activeOrganization}
      onSelectOrganization={selectOrganization}
      onLogout={logout}
    >
      <div className="mx-auto max-w-5xl space-y-6">
        <header className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl font-semibold text-slate-900">
              Centralized Data Hub
            </h1>
            <p className="mt-1 text-sm text-slate-600">
              Upload structured datasets (CSV, Excel) and business documents
              (PDF, DOCX, TXT) into organization-scoped private storage.
            </p>
          </div>
          {activeOrganization && (
            <button
              type="button"
              onClick={() => void refreshDataHub()}
              disabled={loadingHub}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              {loadingHub ? "Refreshing..." : "Refresh Hub"}
            </button>
          )}
        </header>

        {error && (
          <div className="rounded-lg border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">
            {error}
          </div>
        )}
        {notice && (
          <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-800">
            {notice}
          </div>
        )}

        {!activeOrganization ? (
          <section className="rounded-xl border border-slate-200 bg-white p-6 text-sm text-slate-600">
            Create or select an organization in Overview to manage data
            sources.
          </section>
        ) : (
          <>
            {canUpload && (
              <div className="grid gap-6 md:grid-cols-2">
                <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
                  <h2 className="text-base font-semibold text-slate-900">
                    1. Create Data Source
                  </h2>
                  <form
                    onSubmit={(e) => void handleCreateSource(e)}
                    className="mt-4 space-y-3"
                  >
                    <div className="flex gap-3">
                      <input
                        type="text"
                        required
                        minLength={2}
                        value={sourceName}
                        onChange={(e) => setSourceName(e.target.value)}
                        placeholder="Q4 Sales & Operations Reports"
                        className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-slate-500 focus:outline-none"
                      />
                      {canConnect && (
                        <select
                          value={sourceType}
                          onChange={(e) =>
                            setSourceType(e.target.value as DataSourceType)
                          }
                          aria-label="Data source type"
                          className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                        >
                          <option value="file_upload">File Upload</option>
                          <option value="rest_api">REST API</option>
                          <option value="sql_database">SQL Database</option>
                        </select>
                      )}
                    </div>

                    {canConnect && sourceType === "rest_api" && (
                      <div className="space-y-2 rounded-lg border border-slate-200 bg-slate-50 p-3">
                        <input
                          type="url"
                          required
                          value={restEndpointUrl}
                          onChange={(e) => setRestEndpointUrl(e.target.value)}
                          placeholder="https://api.example.com/v1/orders"
                          className="w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs focus:border-slate-500 focus:outline-none"
                        />
                        <div className="grid gap-2 sm:grid-cols-2">
                          <input
                            type="text"
                            value={restRecordsPath}
                            onChange={(e) => setRestRecordsPath(e.target.value)}
                            placeholder="Records path (e.g. data.items)"
                            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs focus:border-slate-500 focus:outline-none"
                          />
                          <input
                            type="password"
                            value={restAuthToken}
                            onChange={(e) => setRestAuthToken(e.target.value)}
                            placeholder="Bearer token (optional)"
                            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs focus:border-slate-500 focus:outline-none"
                          />
                        </div>
                      </div>
                    )}

                    {canConnect && sourceType === "sql_database" && (
                      <div className="space-y-2 rounded-lg border border-slate-200 bg-slate-50 p-3">
                        <input
                          type="text"
                          required
                          value={sqlConnectionUrl}
                          onChange={(e) => setSqlConnectionUrl(e.target.value)}
                          placeholder="postgresql+psycopg://readonly:pass@host:5432/analytics"
                          className="w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs focus:border-slate-500 focus:outline-none"
                        />
                        <div className="grid gap-2 sm:grid-cols-2">
                          <input
                            type="text"
                            value={sqlTableName}
                            onChange={(e) => setSqlTableName(e.target.value)}
                            placeholder="Table name (e.g. orders)"
                            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs focus:border-slate-500 focus:outline-none"
                          />
                          <input
                            type="text"
                            value={sqlQuery}
                            onChange={(e) => setSqlQuery(e.target.value)}
                            placeholder="Or SELECT query (read-only)"
                            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs focus:border-slate-500 focus:outline-none"
                          />
                        </div>
                      </div>
                    )}

                    <div className="flex items-center justify-between gap-3">
                      {canConnect && sourceType !== "file_upload" ? (
                        <input
                          type="number"
                          min={5}
                          max={10080}
                          value={syncIntervalMinutes}
                          onChange={(e) => setSyncIntervalMinutes(e.target.value)}
                          placeholder="Sync interval (mins, optional)"
                          className="w-56 rounded-lg border border-slate-300 px-3 py-2 text-xs focus:border-slate-500 focus:outline-none"
                        />
                      ) : (
                        <span className="text-xs text-slate-500">
                          Private org-scoped storage
                        </span>
                      )}
                      <button
                        type="submit"
                        className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800"
                      >
                        Create
                      </button>
                    </div>
                  </form>
                </section>

                <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
                  <h2 className="text-base font-semibold text-slate-900">
                    2. Upload Company Data
                  </h2>
                  <form
                    onSubmit={(e) => void handleUpload(e)}
                    className="mt-4 space-y-3"
                  >
                    <select
                      value={selectedSourceId}
                      onChange={(e) => setSelectedSourceId(e.target.value)}
                      required
                      className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                    >
                      <option value="">Select upload data source...</option>
                      {sources
                        .filter((src) => src.source_type === "file_upload")
                        .map((src) => (
                          <option key={src.id} value={src.id}>
                            {src.name}
                          </option>
                        ))}
                    </select>
                    <div className="flex flex-wrap items-center gap-3">
                      <input
                        type="file"
                        accept=".csv,.xlsx,.xls,.pdf,.docx,.txt"
                        onChange={(e) =>
                          setSelectedFile(e.target.files?.[0] ?? null)
                        }
                        className="flex-1 text-xs text-slate-600"
                      />
                      <button
                        type="submit"
                        disabled={!selectedSourceId || !selectedFile || uploading}
                        className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
                      >
                        {uploading ? "Uploading..." : "Upload & Ingest"}
                      </button>
                    </div>
                  </form>
                </section>
              </div>
            )}

            <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
              <h2 className="text-base font-semibold text-slate-900">
                Data Sources & Freshness
              </h2>
              {sources.length === 0 ? (
                <p className="mt-3 text-sm text-slate-500">
                  No data sources created yet.
                </p>
              ) : (
                <div className="mt-4 overflow-x-auto">
                  <table className="w-full text-left text-sm">
                    <thead className="border-b border-slate-200 text-xs uppercase text-slate-500">
                      <tr>
                        <th className="py-2 pr-4">Name</th>
                        <th className="py-2 pr-4">Type & Target</th>
                        <th className="py-2 pr-4">Status</th>
                        <th className="py-2 pr-4">Assets</th>
                        <th className="py-2 pr-4">Freshness & Schedule</th>
                        {(canUpload || canConnect) && <th className="py-2">Actions</th>}
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {sources.map((src) => (
                        <tr key={src.id}>
                          <td className="py-3 pr-4">
                            <div className="font-medium text-slate-900">
                              {src.name}
                            </div>
                            {src.last_sync_error && (
                              <div className="mt-0.5 max-w-xs truncate text-xs text-rose-600">
                                {src.last_sync_error}
                              </div>
                            )}
                          </td>
                          <td className="py-3 pr-4 text-xs text-slate-600">
                            <div className="font-mono">{src.source_type}</div>
                            <div className="max-w-xs truncate text-slate-500">
                              {formatConnectorSummary(src)}
                            </div>
                          </td>
                          <td className="py-3 pr-4">
                            <span
                              className={`inline-flex rounded-full px-2 py-0.5 text-xs font-medium ${SOURCE_STATUS_CLASSES[src.status]}`}
                            >
                              {src.status}
                            </span>
                          </td>
                          <td className="py-3 pr-4 text-slate-700">
                            {src.asset_count}
                          </td>
                          <td className="py-3 pr-4 text-xs text-slate-500">
                            <div>
                              {src.last_synced_at
                                ? new Date(src.last_synced_at).toLocaleString()
                                : "Never synced"}
                            </div>
                            {src.sync_interval_minutes && (
                              <div className="text-[11px] text-slate-400">
                                Every {src.sync_interval_minutes} min
                              </div>
                            )}
                          </td>
                          {(canUpload || canConnect) && (
                            <td className="py-3">
                              <div className="flex items-center gap-3">
                                {canConnect && src.source_type !== "file_upload" && (
                                  <button
                                    type="button"
                                    disabled={syncingSourceId === src.id}
                                    onClick={() => void handleSyncSource(src)}
                                    className="text-xs font-medium text-slate-900 hover:underline disabled:opacity-50"
                                  >
                                    {syncingSourceId === src.id
                                      ? "Syncing..."
                                      : "Sync Now"}
                                  </button>
                                )}
                                {canUpload && (
                                  <button
                                    type="button"
                                    onClick={() => void handleDeleteSource(src.id)}
                                    className="text-xs font-medium text-rose-600 hover:underline"
                                  >
                                    Delete
                                  </button>
                                )}
                              </div>
                            </td>
                          )}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>

            <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
              <h2 className="text-base font-semibold text-slate-900">
                Structured Datasets (Parquet)
              </h2>
              {datasets.length === 0 ? (
                <p className="mt-3 text-sm text-slate-500">
                  Upload a CSV or Excel file to generate a versioned Parquet
                  dataset.
                </p>
              ) : (
                <div className="mt-4 overflow-x-auto">
                  <table className="w-full text-left text-sm">
                    <thead className="border-b border-slate-200 text-xs uppercase text-slate-500">
                      <tr>
                        <th className="py-2 pr-4">Dataset</th>
                        <th className="py-2 pr-4">Table</th>
                        <th className="py-2 pr-4">Version</th>
                        <th className="py-2 pr-4">Rows × Cols</th>
                        <th className="py-2 pr-4">Warnings</th>
                        <th className="py-2">Inspect</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {datasets.map((ds) => (
                        <tr key={ds.id}>
                          <td className="py-3 pr-4 font-medium text-slate-900">
                            {ds.name}
                          </td>
                          <td className="py-3 pr-4 font-mono text-xs text-slate-600">
                            {ds.table_name}
                          </td>
                          <td className="py-3 pr-4 text-xs text-slate-600">
                            v{ds.version}
                          </td>
                          <td className="py-3 pr-4 text-slate-700">
                            {ds.row_count} × {ds.column_count}
                          </td>
                          <td className="py-3 pr-4 text-xs text-amber-700">
                            {ds.quality_report.warnings?.length ?? 0}
                          </td>
                          <td className="py-3">
                            <button
                              type="button"
                              onClick={() => void handleInspectDataset(ds.id)}
                              className="text-xs font-medium text-slate-900 underline"
                            >
                              Schema &amp; Preview
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>

            {inspectedSchema && inspectedPreview && (
              <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm space-y-4">
                <div className="flex items-center justify-between">
                  <h3 className="text-base font-semibold text-slate-900">
                    Dataset Inspection: {inspectedSchema.name} (v
                    {inspectedSchema.version})
                  </h3>
                  <button
                    type="button"
                    onClick={() => {
                      setInspectedSchema(null);
                      setInspectedPreview(null);
                    }}
                    className="text-xs text-slate-500 hover:underline"
                  >
                    Close
                  </button>
                </div>

                {(inspectedSchema.quality_report.warnings?.length ?? 0) > 0 && (
                  <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800">
                    <p className="font-semibold">Data Quality Warnings</p>
                    <ul className="mt-1 list-disc pl-4">
                      {inspectedSchema.quality_report.warnings?.map((w, i) => (
                        <li key={i}>{w}</li>
                      ))}
                    </ul>
                  </div>
                )}

                <div className="grid gap-2 sm:grid-cols-3">
                  {inspectedSchema.columns.map((col) => (
                    <div
                      key={col.name}
                      className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs"
                    >
                      <p className="font-semibold text-slate-900">{col.name}</p>
                      <p className="mt-0.5 font-mono text-slate-600">
                        {col.data_type} · nulls: {col.null_count}
                      </p>
                    </div>
                  ))}
                </div>

                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-slate-200 bg-slate-50 text-slate-600">
                      <tr>
                        {inspectedPreview.columns.map((col) => (
                          <th key={col} className="px-3 py-2 font-medium">
                            {col}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {inspectedPreview.rows.map((row, idx) => (
                        <tr key={idx}>
                          {inspectedPreview.columns.map((col) => (
                            <td
                              key={col}
                              className="px-3 py-2 text-slate-700 whitespace-nowrap"
                            >
                              {row[col] === null || row[col] === undefined
                                ? "—"
                                : String(row[col])}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            )}

            <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
              <h2 className="text-base font-semibold text-slate-900">
                Recent Ingestion Jobs
              </h2>
              {jobs.length === 0 ? (
                <p className="mt-3 text-sm text-slate-500">
                  No ingestion jobs recorded yet.
                </p>
              ) : (
                <div className="mt-4 overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-slate-200 uppercase text-slate-500">
                      <tr>
                        <th className="py-2 pr-4">Job ID</th>
                        <th className="py-2 pr-4">Status</th>
                        <th className="py-2 pr-4">Summary</th>
                        <th className="py-2">Updated</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {jobs.map((job) => (
                        <tr key={job.id}>
                          <td className="py-2.5 pr-4 font-mono text-slate-600">
                            {job.id.slice(0, 8)}
                          </td>
                          <td className="py-2.5 pr-4">
                            <span
                              className={`inline-block rounded-full px-2.5 py-0.5 font-medium ${JOB_STATUS_CLASSES[job.status]}`}
                            >
                              {job.status}
                            </span>
                          </td>
                          <td className="py-2.5 pr-4 text-slate-600">
                            {job.error_message ? (
                              <span className="text-rose-600">
                                {job.error_message}
                              </span>
                            ) : job.quality_report.row_count !== undefined ? (
                              `${job.quality_report.row_count} rows, ${job.quality_report.column_count} cols`
                            ) : job.quality_report.word_count !== undefined ? (
                              `${job.quality_report.word_count} words extracted`
                            ) : (
                              "Pending"
                            )}
                          </td>
                          <td className="py-2.5 text-slate-500">
                            {new Date(job.updated_at).toLocaleString()}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          </>
        )}
      </div>
    </AppShell>
  );
}
