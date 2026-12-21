import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, upload } from "../../api/client";
import type { Category, ImportJob, Page as P } from "../../api/types";
import { Page } from "../../app/Page";
import { invalidate, useItem } from "../../app/query";
import { saveErrorMessage } from "../../app/states";
import {
  AlertCard, Button, ButtonLink, Card, Checkbox, DataView, FileUpload, FormSection, SelectField, StatusChip, type Column,
} from "../../design/components";
import { t, tn } from "../../i18n";
import s from "../screens.module.css";
import pc from "./catalogue.module.css";

type Problem = NonNullable<ImportJob["error_report"]>[number];

/**
 * Import products from a Shopify export (owner). Step 1 uploads the file for a dry run, which saves nothing;
 * step 2 shows what will happen; step 3 commits it. Opening stock goes to the GODOWN location.
 */
export default function ImportScreen() {
  const qc = useQueryClient();
  const cats = useItem<P<Category>>("/categories", { limit: 200 });
  const [file, setFile] = useState<File | null>(null);
  const [images, setImages] = useState<File | null>(null);
  const [category, setCategory] = useState("");
  const [generate, setGenerate] = useState(true);
  const [pct, setPct] = useState<number | null>(null);
  const [job, setJob] = useState<ImportJob | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [formKey, setFormKey] = useState(0);

  const check = async () => {
    if (!file) return;
    setError(null);
    setPct(0);
    const form = new FormData();
    form.append("file", file);
    if (images) form.append("images", images);
    form.append("dry_run", "true");
    form.append("generate_skus", String(generate));
    if (category) form.append("default_category", category);
    try {
      setJob(await upload<ImportJob>("/imports/shopify-products", form, setPct));
    } catch (e) {
      setError(e);
    } finally {
      setPct(null);
    }
  };

  const commit = async () => {
    if (!job) return;
    setBusy(true);
    setError(null);
    try {
      setJob(await api.post<ImportJob>(`/imports/${job.id}/commit`, { accept_failed_rows: job.rows_failed > 0 }));
      invalidate(qc, "/products", "/variants", "/stock", "/home");
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  const reset = () => {
    setJob(null);
    setFile(null);
    setImages(null);
    setError(null);
    setFormKey((k) => k + 1);
  };

  const problemCols: Column<Problem>[] = [
    { key: "row", header: t("import.row"), align: "right", cell: (p) => <span className="num">{p.row}</span> },
    { key: "sku", header: t("variant.sku"), cell: (p) => <span className={s.mono}>{p.sku ?? p.handle ?? "—"}</span> },
    { key: "reason", header: t("import.reason"), cell: (p) => p.reason },
  ];
  const warnings = job?.result?.warnings ?? [];
  const problems = job?.error_report ?? [];
  const products = job?.result?.products ?? 0;

  return (
    <Page title={t("import.title")} back="/catalogue">
      {error !== null && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(error)}</p></AlertCard>}
      {job?.status === "completed" ? (
        <Card>
          <AlertCard tone="success" title={t("import.done_title")}>
            <p>{t("import.done_body", {
              products: tn("import.done_products", job.result?.products_created ?? 0),
              variants: tn("import.done_variants", job.result?.variants_created ?? 0),
            })}</p>
          </AlertCard>
          <div className={s.actions}>
            <ButtonLink to="/catalogue">{t("import.see_products")}</ButtonLink>
            <Button variant="secondary" onClick={reset}>{t("import.start_over")}</Button>
          </div>
        </Card>
      ) : job ? (
        <Card title={t("import.report")}>
          <ul className={pc.report}>
            <li><strong>{tn("import.products_n", products)}</strong></li>
            <li><StatusChip tone="success">{tn("import.rows_ok", job.rows_ok)}</StatusChip></li>
            {job.rows_failed > 0 && <li><StatusChip tone="danger">{tn("import.rows_failed", job.rows_failed)}</StatusChip></li>}
            {job.rows_skipped > 0 && <li><StatusChip>{tn("import.rows_skipped", job.rows_skipped)}</StatusChip></li>}
          </ul>
          {warnings.length > 0 && (
            <AlertCard tone="warning" title={t("import.warnings")}>
              <ul>{warnings.slice(0, 20).map((w) => <li key={w}>{w}</li>)}</ul>
            </AlertCard>
          )}
          {problems.length > 0 && (
            <FormSection title={t("import.problems")}>
              <DataView label={t("import.problems")} rows={problems} rowKey={(p) => `${p.row}:${p.sku ?? ""}:${p.reason}`} columns={problemCols}
                card={(p) => ({ title: `${t("import.row")} ${p.row} · ${p.sku ?? p.handle ?? ""}`, meta: p.reason })} />
            </FormSection>
          )}
          {products === 0 ? <AlertCard tone="info"><p>{t("import.nothing")}</p></AlertCard> : null}
          <div className={s.actions}>
            {products > 0 && (
              <Button onClick={() => void commit()} loading={busy}>
                {job.rows_failed > 0 ? t("import.commit_skip") : tn("import.commit", products)}
              </Button>
            )}
            <Button variant="secondary" onClick={reset}>{t("import.start_over")}</Button>
          </div>
        </Card>
      ) : (
        <Card>
          <p>{t("import.intro")}</p>
          <div className={s.stack} key={formKey}>
            <FileUpload label={t("import.file")} accept=".csv,text/csv" hint={t("import.file_hint")} maxBytes={20 * 1024 * 1024}
              chooseText={t("import.choose_csv")} upload={async (f) => setFile(f)} doneText={(name) => t("import.file_chosen", { name })} />
            <FileUpload label={t("import.images")} accept=".zip,application/zip" hint={t("import.images_hint")} maxBytes={200 * 1024 * 1024}
              chooseText={t("import.choose_zip")} upload={async (f) => setImages(f)} doneText={(name) => t("import.file_chosen", { name })} />
            <SelectField label={t("import.default_category")} hint={t("import.default_category_hint")} value={category}
              onChange={(e) => setCategory(e.target.value)} placeholder={t("common.choose")}
              options={(cats.data?.items ?? []).map((c) => ({ value: c.code, label: c.name }))} />
            <Checkbox label={t("import.generate_skus")} checked={generate} onChange={setGenerate} />
          </div>
          <div className={s.actions}>
            <Button onClick={() => void check()} disabled={!file} loading={pct !== null}>
              {pct !== null ? t("import.checking") : t("import.check")}
            </Button>
          </div>
        </Card>
      )}
    </Page>
  );
}
