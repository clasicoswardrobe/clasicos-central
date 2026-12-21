import { useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useState } from "react";
import { api } from "../../api/client";
import type { Channel, ExpenseCategory, Page as P, Scope } from "../../api/types";
import { Page } from "../../app/Page";
import { invalidate, useItem } from "../../app/query";
import { ErrorPanel, fieldErrors, saveErrorMessage } from "../../app/states";
import { AlertCard, Button, Checkbox, DataView, Dialog, SegmentedControl, SelectField, SkeletonList, StatusChip, TextField, Toggle, type Column } from "../../design/components";
import { t } from "../../i18n";
import s from "../screens.module.css";

const SCOPES: Scope[] = ["business", "store", "channel"];
const CHANNELS: Channel[] = ["store", "shopify", "meesho", "amazon", "myntra", "online_other"];

export default function ExpenseCategoriesScreen() {
  const list = useItem<P<ExpenseCategory>>("/expense-categories");
  const [editing, setEditing] = useState<ExpenseCategory | "new" | null>(null);
  const columns: Column<ExpenseCategory>[] = [
    { key: "name", header: t("expense_category.name"), cell: (c) => c.name },
    { key: "type", header: t("expense_category.type"), cell: (c) => t(`enums.money_type.${c.type}`) },
    { key: "scope", header: t("expense.scope"), cell: (c) => `${t(`enums.scope.${c.scope}`)}${c.channel ? ` · ${t(`enums.channel.${c.channel}`)}` : ""}` },
    { key: "kind", header: t("expense_category.cost_kind"), cell: (c) => t(`enums.cost_kind.${c.cost_kind}`), from: "lg" },
    { key: "status", header: t("location.status"), cell: (c) => <StatusChip tone={c.active ? "success" : "neutral"}>{c.active ? t("enums.status.active") : t("enums.status.inactive")}</StatusChip> },
    { key: "edit", header: <span className="visually-hidden">{t("common.edit")}</span>, cell: (c) => <Button variant="text" size="sm" onClick={() => setEditing(c)}>{t("common.edit")}</Button> },
  ];
  return (
    <Page title={t("expense_category.title")} back="/more" actions={<Button icon={<Plus size={18} aria-hidden="true" />} onClick={() => setEditing("new")}>{t("expense_category.new")}</Button>}>
      {list.isPending ? <SkeletonList label={t("common.loading")} /> : list.isError ? <ErrorPanel error={list.error} retry={() => void list.refetch()} /> : (
        <DataView label={t("expense_category.title")} rows={list.data.items} rowKey={(c) => c.id} columns={columns}
          card={(c) => ({ title: c.name, meta: `${t(`enums.money_type.${c.type}`)} · ${t(`enums.scope.${c.scope}`)}`,
            side: <Button variant="text" size="sm" onClick={() => setEditing(c)}>{t("common.edit")}</Button> })} />
      )}
      {editing && <CategoryDialog existing={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
    </Page>
  );
}

function CategoryDialog({ existing, onClose }: { existing: ExpenseCategory | null; onClose: () => void }) {
  const qc = useQueryClient();
  const [name, setName] = useState(existing?.name ?? "");
  const [type, setType] = useState<"expense" | "income">(existing?.type ?? "expense");
  const [scope, setScope] = useState<Scope>(existing?.scope ?? "business");
  const [channel, setChannel] = useState<Channel | "">(existing?.channel ?? "");
  const [costKind, setCostKind] = useState<"direct" | "shared">(existing?.cost_kind ?? "direct");
  const [marketing, setMarketing] = useState(existing?.is_marketing ?? false);
  const [active, setActive] = useState(existing?.active ?? true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const fe = fieldErrors(error);
  const save = async () => {
    setBusy(true);
    setError(null);
    const body = { name: name.trim(), scope, channel: scope === "channel" ? channel || null : null, cost_kind: costKind, is_marketing: marketing, ...(existing ? { active } : { type }) };
    try {
      if (existing) await api.patch(`/expense-categories/${existing.id}`, body);
      else await api.post("/expense-categories", body);
      invalidate(qc, "/expense-categories");
      onClose();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={existing ? t("expense_category.edit") : t("expense_category.new")}
      actions={<><Button variant="secondary" onClick={onClose}>{t("common.cancel")}</Button><Button onClick={() => void save()} loading={busy} disabled={!name.trim() || (scope === "channel" && !channel)}>{t("common.save")}</Button></>}>
      <div className={s.stack}>
        {error !== null && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(error)}</p></AlertCard>}
        <TextField label={t("expense_category.name")} required value={name} onChange={(e) => setName(e.target.value)} error={fe.name} />
        {!existing && <SegmentedControl label={t("expense_category.type")} hideLabel={false} value={type} onChange={setType}
          options={[{ value: "expense", label: t("enums.money_type.expense") }, { value: "income", label: t("enums.money_type.income") }]} />}
        <SelectField label={t("expense.scope")} value={scope} onChange={(e) => setScope(e.target.value as Scope)} options={SCOPES.map((x) => ({ value: x, label: t(`enums.scope.${x}`) }))} />
        {scope === "channel" && <SelectField label={t("expense.channel")} required value={channel} onChange={(e) => setChannel(e.target.value as Channel)} placeholder={t("common.choose")} error={fe.channel}
          options={CHANNELS.map((c) => ({ value: c, label: t(`enums.channel.${c}`) }))} />}
        <SegmentedControl label={t("expense_category.cost_kind")} hideLabel={false} value={costKind} onChange={setCostKind}
          options={[{ value: "direct", label: t("enums.cost_kind.direct") }, { value: "shared", label: t("enums.cost_kind.shared") }]} />
        <Checkbox label={t("expense_category.marketing")} checked={marketing} onChange={setMarketing} />
        {existing && <Toggle label={t("expense_category.active")} checked={active} onChange={setActive} />}
      </div>
    </Dialog>
  );
}
