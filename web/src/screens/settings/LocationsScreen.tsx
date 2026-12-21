import { useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useState } from "react";
import { api, upload } from "../../api/client";
import type { Location, LocationType } from "../../api/types";
import { useLocations } from "../../app/hooks";
import { Page } from "../../app/Page";
import { invalidate } from "../../app/query";
import { ErrorPanel, fieldErrors, saveErrorMessage } from "../../app/states";
import { AlertCard, Button, DataView, Dialog, FileUpload, SelectField, SkeletonList, StatusChip, TextArea, TextField, Toggle, type Column } from "../../design/components";
import { t } from "../../i18n";
import { gstinState, stateName, STATE_OPTIONS } from "../../lib/states";
import s from "../screens.module.css";

const TYPES: LocationType[] = ["store", "godown", "manufacturer", "marketplace", "damaged"];

/** Locations, with the GSTIN and the state it implies (Phase 2, 5.7). Owner only. */
export default function LocationsScreen() {
  const list = useLocations();
  const [editing, setEditing] = useState<Location | "new" | null>(null);
  const columns: Column<Location>[] = [
    { key: "code", header: t("location.code"), cell: (l) => <span className={s.mono}>{l.code}</span> },
    { key: "name", header: t("location.name"), cell: (l) => l.name },
    { key: "type", header: t("location.type"), cell: (l) => t(`enums.location_type.${l.type}`) },
    { key: "state", header: t("location.state"), cell: (l) => stateName(l.state_code), from: "lg" },
    { key: "gstin", header: t("location.gstin"), cell: (l) => <span className={s.mono}>{l.gstin ?? "—"}</span> },
    { key: "status", header: t("location.status"), cell: (l) => <StatusChip tone={l.active ? "success" : "neutral"}>{l.active ? t("enums.status.active") : t("enums.status.inactive")}</StatusChip> },
    { key: "edit", header: <span className="visually-hidden">{t("common.edit")}</span>, cell: (l) => <Button variant="text" size="sm" onClick={() => setEditing(l)}>{t("common.edit")}</Button> },
  ];
  return (
    <Page title={t("location.title")} back="/more" actions={<Button icon={<Plus size={18} aria-hidden="true" />} onClick={() => setEditing("new")}>{t("location.new")}</Button>}>
      {list.isPending ? <SkeletonList label={t("common.loading")} /> : list.isError ? <ErrorPanel error={list.error} retry={() => void list.refetch()} /> : (
        <DataView label={t("location.title")} rows={list.data.items} rowKey={(l) => l.id} columns={columns}
          card={(l) => ({ title: `${l.name} (${l.code})`, meta: [t(`enums.location_type.${l.type}`), l.gstin].filter(Boolean).join(" · "),
            side: <Button variant="text" size="sm" onClick={() => setEditing(l)}>{t("common.edit")}</Button> })} />
      )}
      {editing && <LocationDialog existing={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
    </Page>
  );
}

function LocationDialog({ existing, onClose }: { existing: Location | null; onClose: () => void }) {
  const qc = useQueryClient();
  const [code, setCode] = useState(existing?.code ?? "");
  const [name, setName] = useState(existing?.name ?? "");
  const [type, setType] = useState<LocationType>(existing?.type ?? "store");
  const [state, setState] = useState(existing?.state_code ?? "");
  const [gstin, setGstin] = useState(existing?.gstin ?? "");
  const [address, setAddress] = useState(existing?.address ?? "");
  const [active, setActive] = useState(existing?.active ?? true);
  const [cert, setCert] = useState(existing?.gst_certificate_attachment_id ?? null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const fe = fieldErrors(error);
  const g = gstinState(gstin);
  const canHoldGstin = type === "store" || type === "godown";
  const stateMismatch = !!gstin && g.valid && !!state && g.state !== state;
  const gstinChanged = !!existing && (existing.gstin ?? "") !== gstin;
  const save = async () => {
    setBusy(true);
    setError(null);
    const body = {
      name: name.trim(), type, state_code: state || g.state, gstin: canHoldGstin ? gstin.trim() || null : null, address: address.trim() || null,
      ...(existing ? { active } : { code: code.trim().toUpperCase() }),
    };
    try {
      if (existing) await api.patch(`/locations/${existing.id}`, body);
      else await api.post("/locations", body);
      invalidate(qc, "/locations");
      onClose();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={existing ? t("location.edit", { code: existing.code }) : t("location.new")}
      actions={<><Button variant="secondary" onClick={onClose}>{t("common.cancel")}</Button>
        <Button onClick={() => void save()} loading={busy} disabled={!name.trim() || !(state || g.state) || (!existing && code.trim().length < 2) || (!!gstin && !g.valid) || stateMismatch}>{t("common.save")}</Button></>}>
      <div className={s.stack}>
        {error !== null && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(error)}</p></AlertCard>}
        {!existing && <TextField label={t("location.code")} required value={code} onChange={(e) => setCode(e.target.value.toUpperCase())} hint={t("location.code_hint")} error={fe.code} />}
        <TextField label={t("location.name")} required value={name} onChange={(e) => setName(e.target.value)} error={fe.name} />
        <SelectField label={t("location.type")} value={type} onChange={(e) => setType(e.target.value as LocationType)} disabled={existing?.type === "damaged"}
          options={TYPES.map((x) => ({ value: x, label: t(`enums.location_type.${x}`) }))} />
        {canHoldGstin && (
          <TextField label={t("location.gstin")} value={gstin} maxLength={15} onChange={(e) => setGstin(e.target.value.toUpperCase().trim())}
            error={gstin && !g.valid ? t("location.gstin_invalid") : stateMismatch ? t("location.gstin_state_mismatch") : fe.gstin}
            hint={g.state ? t("location.gstin_state", { state: stateName(g.state) }) : t("location.gstin_hint")} />
        )}
        {gstinChanged && existing?.gstin && <AlertCard tone="warning"><p>{t("location.gstin_change_warning")}</p></AlertCard>}
        <SelectField label={t("location.state")} required value={state || g.state || ""} onChange={(e) => setState(e.target.value)} options={STATE_OPTIONS} placeholder={t("common.choose")} error={fe.state_code} />
        <TextArea label={t("location.address")} value={address} onChange={(e) => setAddress(e.target.value)} />
        {existing && existing.type !== "damaged" && <Toggle label={t("location.active")} checked={active} onChange={setActive} />}
        {existing?.gstin && !gstinChanged && (
          <FileUpload label={t("location.certificate")} hint={t("location.certificate_hint")}
            current={cert ? <a href={`/api/v1/attachments/${cert}`}>{t("location.certificate_download")}</a> : undefined}
            upload={async (file, onProgress) => {
              const form = new FormData();
              form.append("file", file);
              const att = await upload<{ id: string }>(`/locations/${existing.id}/gst-certificate`, form, onProgress);
              setCert(att.id);
              invalidate(qc, "/locations");
            }} />
        )}
      </div>
    </Dialog>
  );
}
