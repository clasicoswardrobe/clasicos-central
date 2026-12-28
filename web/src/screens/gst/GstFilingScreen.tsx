import { useQueryClient } from "@tanstack/react-query";
import { Pencil } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link, useParams } from "react-router";
import { api, upload } from "../../api/client";
import type { GstDocumentKind, GstFiling, GstFilingDetail, GstFilingDocument } from "../../api/types";
import { useToday } from "../../app/hooks";
import { Page } from "../../app/Page";
import { invalidate, useItem } from "../../app/query";
import { ErrorPanel, fieldErrors, saveErrorMessage } from "../../app/states";
import {
  AlertCard, Button, Card, DateField, DefinitionList, Dialog, FileUpload, FormSection, MoneyField, SelectField,
  SkeletonList, StatusChip, TextArea, TextField, useToast,
} from "../../design/components";
import { t, tEnum } from "../../i18n";
import { formatDate } from "../../lib/dates";
import { newKey, useSubmissionKey } from "../../lib/idempotency";
import { formatPaise } from "../../lib/money";
import { filingTone, fyOf, GST_FILING_PATHS, monthLabel } from "./gstParts";
import s from "../screens.module.css";

const KINDS: GstDocumentKind[] = ["gstr1", "gstr3b", "challan", "other"];

/** One month's GST filing: the entry (record it, or change it with a reason) and its documents. Owner only. */
export default function GstFilingScreen() {
  const { period = "" } = useParams();
  const month = monthLabel(period);
  const detail = useItem<GstFilingDetail>(`/gst-filings/${period}`);
  const [editing, setEditing] = useState(false);
  const back = `/gst-filings?fy=${fyOf(period)}`;
  const title = t("gstf.month_title", { month });
  if (detail.isPending) return <Page title={title} back={back}><SkeletonList label={t("common.loading")} /></Page>;
  if (detail.isError) return <Page title={title} back={back}><ErrorPanel error={detail.error} retry={() => void detail.refetch()} /></Page>;
  const f = detail.data.filing;
  return (
    <Page title={title} back={back}
      meta={<StatusChip tone={filingTone(f?.status ?? "not_recorded")}>{tEnum("gst_filing_status", f?.status ?? "not_recorded")}</StatusChip>}
      actions={f && !editing ? <Button variant="secondary" icon={<Pencil size={18} aria-hidden="true" />} onClick={() => setEditing(true)}>{t("gstf.change")}</Button> : undefined}>
      {!f || editing ? (
        <FilingForm key={f?.updated_at ?? "new"} period={period} existing={f ?? undefined} onDone={() => setEditing(false)} />
      ) : (
        <FilingSummary f={f} />
      )}
      {f ? <Documents f={f} /> : <p className={s.muted}>{t("gstf.documents_after_save")}</p>}
    </Page>
  );
}

function FilingSummary({ f }: { f: GstFiling }) {
  const ret = (on: string | null, arn: string | null) => (on ? `${formatDate(on)}${arn ? ` · ${arn}` : ""}` : "—");
  const split = [["cgst", f.cgst_paise], ["sgst", f.sgst_paise], ["igst", f.igst_paise]] as const;
  const hasSplit = split.some(([, x]) => x !== null);
  return (
    <Card>
      <DefinitionList items={[
        [t("gstf.gstr1"), ret(f.gstr1_filed_on, f.gstr1_arn)],
        [t("gstf.gstr3b"), ret(f.gstr3b_filed_on, f.gstr3b_arn)],
        [t("gstf.tax_paid"), <span className="num" key="tax">{formatPaise(f.tax_paid_paise)}</span>],
        ...(hasSplit ? split.map(([k, x]) => [t(`gstf.${k}`), <span className="num" key={k}>{formatPaise(x ?? 0)}</span>] as [string, ReactNode]) : []),
        [t("gstf.paid_on"), formatDate(f.paid_on)],
        [t("gstf.challan"), f.challan_number ? <span className={s.mono} key="ch">{f.challan_number}</span> : "—"],
        [t("gstf.late_fee"), f.late_fee_paise > 0 ? (
          <span key="fee"><span className="num">{formatPaise(f.late_fee_paise)}</span>
            {f.late_fee_expense_id && <> · <Link to={`/expenses/${f.late_fee_expense_id}`}>{t("gstf.open_expense")}</Link></>}</span>
        ) : "—"],
        [t("gstf.notes"), f.notes ?? "—"],
      ]} />
    </Card>
  );
}

function FilingForm({ period, existing, onDone }: { period: string; existing?: GstFiling; onDone: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const today = useToday();
  const key = useSubmissionKey();
  const first = `${period}-01`;
  const [g1On, setG1On] = useState(existing?.gstr1_filed_on ?? "");
  const [g1Arn, setG1Arn] = useState(existing?.gstr1_arn ?? "");
  const [g3On, setG3On] = useState(existing?.gstr3b_filed_on ?? "");
  const [g3Arn, setG3Arn] = useState(existing?.gstr3b_arn ?? "");
  const [tax, setTax] = useState<number | null>(existing?.tax_paid_paise ?? 0);
  const [cgst, setCgst] = useState<number | null>(existing?.cgst_paise ?? null);
  const [sgst, setSgst] = useState<number | null>(existing?.sgst_paise ?? null);
  const [igst, setIgst] = useState<number | null>(existing?.igst_paise ?? null);
  const [paidOn, setPaidOn] = useState(existing?.paid_on ?? "");
  const [challan, setChallan] = useState(existing?.challan_number ?? "");
  const [fee, setFee] = useState<number | null>(existing?.late_fee_paise ?? 0);
  const [notes, setNotes] = useState(existing?.notes ?? "");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const fe = fieldErrors(error);
  const month = monthLabel(period);
  const needsPaidOn = (tax ?? 0) > 0 || (fee ?? 0) > 0;
  const valid = (!needsPaidOn || paidOn) && (!existing || reason.trim());

  const save = async () => {
    const body = {
      gstr1_filed_on: g1On || null, gstr1_arn: g1Arn.trim() || null, gstr3b_filed_on: g3On || null, gstr3b_arn: g3Arn.trim() || null,
      tax_paid_paise: tax ?? 0, cgst_paise: cgst, sgst_paise: sgst, igst_paise: igst, paid_on: paidOn || null,
      challan_number: challan.trim() || null, late_fee_paise: fee ?? 0, notes: notes.trim() || null,
    };
    setBusy(true);
    setError(null);
    try {
      if (existing) await api.patch<GstFiling>(`/gst-filings/${period}`, { ...body, reason: reason.trim() });
      else {
        const full = { period, ...body };
        await api.post<GstFiling>("/gst-filings", full, { idempotencyKey: key.for(full) });
      }
      invalidate(qc, ...GST_FILING_PATHS);
      toast({ message: t(existing ? "gstf.updated_toast" : "gstf.saved_toast", { month }) });
      onDone();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      {error !== null && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(error)}</p></AlertCard>}
      {!existing && <p className={s.muted}>{t("gstf.record_hint", { month })}</p>}
      <Card>
        <FormSection title={t("gstf.gstr1")} grid>
          <DateField label={t("gstf.filed_on")} value={g1On} min={first} max={today} onChange={(e) => setG1On(e.target.value)} error={fe.gstr1_filed_on} />
          <TextField label={t("gstf.arn")} value={g1Arn} onChange={(e) => setG1Arn(e.target.value)} hint={t("gstf.arn_hint")} error={fe.gstr1_arn} maxLength={40} />
        </FormSection>
        <FormSection title={t("gstf.gstr3b")} grid>
          <DateField label={t("gstf.filed_on")} value={g3On} min={first} max={today} onChange={(e) => setG3On(e.target.value)} error={fe.gstr3b_filed_on} />
          <TextField label={t("gstf.arn")} value={g3Arn} onChange={(e) => setG3Arn(e.target.value)} hint={t("gstf.arn_hint")} error={fe.gstr3b_arn} maxLength={40} />
        </FormSection>
        <FormSection title={t("gstf.payment")} grid>
          <MoneyField label={t("gstf.tax_paid")} value={tax} onChange={setTax} hint={t("gstf.tax_paid_hint")} error={fe.tax_paid_paise} />
          <DateField label={t("gstf.paid_on")} required={needsPaidOn} value={paidOn} min={first} max={today} onChange={(e) => setPaidOn(e.target.value)} error={fe.paid_on} />
          <TextField label={t("gstf.challan")} value={challan} onChange={(e) => setChallan(e.target.value)} hint={t("gstf.challan_hint")} error={fe.challan_number} maxLength={40} />
          <MoneyField label={t("gstf.late_fee")} value={fee} onChange={setFee} hint={t("gstf.late_fee_hint")} error={fe.late_fee_paise} />
        </FormSection>
        <FormSection title={t("gstf.split")} description={t("gstf.split_hint")} grid>
          <MoneyField label={t("gstf.cgst")} value={cgst} onChange={setCgst} error={fe.cgst_paise} />
          <MoneyField label={t("gstf.sgst")} value={sgst} onChange={setSgst} error={fe.sgst_paise} />
          <MoneyField label={t("gstf.igst")} value={igst} onChange={setIgst} error={fe.igst_paise} />
        </FormSection>
        <div className={s.formGrid}>
          <TextArea className={s.full} label={t("gstf.notes")} value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={2000} />
          {existing && (
            <TextArea className={s.full} label={t("gstf.reason")} required value={reason} onChange={(e) => setReason(e.target.value)} hint={t("gstf.reason_hint")} maxLength={500} />
          )}
        </div>
      </Card>
      <div className={s.actions}>
        {existing && <Button variant="secondary" onClick={onDone} disabled={busy}>{t("common.cancel")}</Button>}
        <Button size="lg" onClick={() => void save()} loading={busy} disabled={!valid}>{existing ? t("common.save_changes") : t("gstf.save")}</Button>
      </div>
    </>
  );
}

function Documents({ f }: { f: GstFiling }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [kind, setKind] = useState<GstDocumentKind | "">("");
  const [replacing, setReplacing] = useState<GstFilingDocument | null>(null);
  const current = f.documents.filter((d) => !d.replaced_by_id).sort((a, b) => KINDS.indexOf(a.kind) - KINDS.indexOf(b.kind));
  const earlier = f.documents.filter((d) => d.replaced_by_id);
  const download = (d: GstFilingDocument) => <a href={`/api/v1/attachments/${d.attachment_id}`}>{t("gstf.download")}</a>;
  return (
    <Card title={t("gstf.documents")}>
      {current.length === 0 ? <p className={s.muted}>{t("gstf.no_documents")}</p> : (
        <ul className={s.stack}>
          {current.map((d) => (
            <li key={d.id}>
              <strong>{tEnum("gst_document_kind", d.kind)}</strong> · {d.file_name} · {download(d)} ·{" "}
              <Button size="sm" variant="text" onClick={() => setReplacing(d)}>{t("gstf.replace")}</Button>
            </li>
          ))}
        </ul>
      )}
      <FormSection title={t("gstf.add_document")}>
        <div className={s.formGrid}>
          <SelectField label={t("gstf.kind")} value={kind} onChange={(e) => setKind(e.target.value as GstDocumentKind)} placeholder={t("common.choose")}
            options={KINDS.map((k) => ({ value: k, label: tEnum("gst_document_kind", k) }))} />
        </div>
        {kind && (
          <FileUpload key={kind} label={t("gstf.choose_file")} hint={t("gstf.upload_hint")} doneText={(name) => t("gstf.added", { name })}
            upload={async (file, onProgress) => {
              const form = new FormData();
              form.append("kind", kind);
              form.append("file", file);
              await upload(`/gst-filings/${f.period}/documents`, form, onProgress, newKey());
              invalidate(qc, ...GST_FILING_PATHS);
              toast({ message: t("gstf.added", { name: file.name }) });
              setKind("");
            }} />
        )}
      </FormSection>
      {earlier.length > 0 && (
        <FormSection title={t("gstf.earlier")}>
          <ul className={s.stack}>
            {earlier.map((d) => (
              <li key={d.id} className={s.muted}>
                {tEnum("gst_document_kind", d.kind)} · {d.file_name} · {download(d)}
                <br />{t("gstf.replaced_on", { date: formatDate(d.replaced_at), reason: d.replaced_reason ?? "" })}
              </li>
            ))}
          </ul>
        </FormSection>
      )}
      {replacing && <ReplaceDialog period={f.period} doc={replacing} onClose={() => setReplacing(null)} />}
    </Card>
  );
}

function ReplaceDialog({ period, doc, onClose }: { period: string; doc: GstFilingDocument; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [reason, setReason] = useState("");
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={t("gstf.replace_title", { name: doc.file_name })} description={t("gstf.replace_body")}>
      <div className={s.stack}>
        <TextArea label={t("gstf.replace_reason")} required value={reason} onChange={(e) => setReason(e.target.value)} maxLength={500} />
        {reason.trim() && (
          <FileUpload label={t("gstf.replace_file")} hint={t("gstf.upload_hint")}
            upload={async (file, onProgress) => {
              const form = new FormData();
              form.append("reason", reason.trim());
              form.append("file", file);
              await upload(`/gst-filings/${period}/documents/${doc.id}/replace`, form, onProgress, newKey());
              invalidate(qc, ...GST_FILING_PATHS);
              toast({ message: t("gstf.added", { name: file.name }) });
              onClose();
            }} />
        )}
      </div>
    </Dialog>
  );
}
