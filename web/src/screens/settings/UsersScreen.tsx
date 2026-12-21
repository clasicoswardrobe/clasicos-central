import { useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useState } from "react";
import { api } from "../../api/client";
import type { Page as P, User } from "../../api/types";
import { useUser } from "../../app/auth";
import { Page } from "../../app/Page";
import { invalidate, useItem } from "../../app/query";
import { ErrorPanel, fieldErrors, saveErrorMessage } from "../../app/states";
import { AlertCard, Button, ConfirmDialog, DataView, Dialog, SkeletonList, StatusChip, TextField, Toggle, useToast, type Column } from "../../design/components";
import { t } from "../../i18n";
import { formatDateTime } from "../../lib/dates";
import s from "../screens.module.css";

/** Users (Phase 2, 5.7). Owner only; Phase 1a keeps exactly one owner, so new users are staff. */
export default function UsersScreen() {
  const me = useUser();
  const list = useItem<P<User>>("/users");
  const [editing, setEditing] = useState<User | "new" | null>(null);
  const columns: Column<User>[] = [
    { key: "name", header: t("user.full_name"), cell: (u) => u.full_name },
    { key: "username", header: t("user.username"), cell: (u) => <span className={s.mono}>{u.username}</span> },
    { key: "role", header: t("user.role"), cell: (u) => t(`enums.role.${u.role}`) },
    { key: "last", header: t("user.last_login"), cell: (u) => (u.last_login_at ? formatDateTime(u.last_login_at) : t("user.never")), from: "lg" },
    { key: "status", header: t("user.status"), cell: (u) => <StatusChip tone={u.active ? "success" : "neutral"}>{u.active ? t("enums.status.active") : t("enums.status.inactive")}</StatusChip> },
    { key: "edit", header: <span className="visually-hidden">{t("common.edit")}</span>, cell: (u) => u.id !== me.id && <Button variant="text" size="sm" onClick={() => setEditing(u)}>{t("common.edit")}</Button> },
  ];
  return (
    <Page title={t("user.title")} back="/more" actions={<Button icon={<Plus size={18} aria-hidden="true" />} onClick={() => setEditing("new")}>{t("user.new")}</Button>}>
      {list.isPending ? <SkeletonList label={t("common.loading")} /> : list.isError ? <ErrorPanel error={list.error} retry={() => void list.refetch()} /> : (
        <DataView label={t("user.title")} rows={list.data.items} rowKey={(u) => u.id} columns={columns}
          card={(u) => ({ title: u.full_name, meta: `${u.username} · ${t(`enums.role.${u.role}`)}${u.active ? "" : ` · ${t("enums.status.inactive")}`}`,
            side: u.id !== me.id ? <Button variant="text" size="sm" onClick={() => setEditing(u)}>{t("common.edit")}</Button> : undefined })} />
      )}
      {editing === "new" && <NewUserDialog onClose={() => setEditing(null)} />}
      {editing && editing !== "new" && <EditUserDialog user={editing} onClose={() => setEditing(null)} />}
    </Page>
  );
}

function NewUserDialog({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const [username, setUsername] = useState("");
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const fe = fieldErrors(error);
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.post("/users", { username: username.trim(), full_name: fullName.trim(), role: "staff", password });
      invalidate(qc, "/users");
      onClose();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={t("user.new")} description={t("user.new_body")}
      actions={<><Button variant="secondary" onClick={onClose}>{t("common.cancel")}</Button><Button onClick={() => void save()} loading={busy} disabled={username.trim().length < 3 || !fullName.trim() || password.length < 8}>{t("common.save")}</Button></>}>
      <div className={s.stack}>
        {error !== null && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(error)}</p></AlertCard>}
        <TextField label={t("user.full_name")} required value={fullName} onChange={(e) => setFullName(e.target.value)} error={fe.full_name} />
        <TextField label={t("user.username")} required autoCapitalize="none" autoComplete="off" value={username} onChange={(e) => setUsername(e.target.value)} hint={t("user.username_hint")} error={fe.username} />
        <TextField label={t("user.temp_password")} required type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} hint={t("user.temp_password_hint")} error={fe.password} />
      </div>
    </Dialog>
  );
}

function EditUserDialog({ user, onClose }: { user: User; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [fullName, setFullName] = useState(user.full_name);
  const [active, setActive] = useState(user.active);
  const [password, setPassword] = useState("");
  const [confirmRevoke, setConfirmRevoke] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const run = async (fn: () => Promise<unknown>, msg: string) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
      invalidate(qc, "/users");
      toast({ message: msg });
      return true;
    } catch (e) {
      setError(e);
      return false;
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={t("user.edit", { name: user.full_name })}
      actions={<><Button variant="secondary" onClick={onClose}>{t("common.close")}</Button>
        <Button loading={busy} disabled={!fullName.trim()} onClick={() => void run(() => api.patch(`/users/${user.id}`, { full_name: fullName.trim(), active }), t("user.saved_toast")).then((ok) => ok && onClose())}>{t("common.save")}</Button></>}>
      <div className={s.stack}>
        {error !== null && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(error)}</p></AlertCard>}
        <TextField label={t("user.full_name")} required value={fullName} onChange={(e) => setFullName(e.target.value)} />
        <Toggle label={t("user.active")} checked={active} onChange={setActive} />
        <div className={s.stack}>
          <TextField label={t("user.reset_password")} type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} hint={t("user.reset_password_hint")} />
          <div className={s.actions}>
            <Button variant="secondary" disabled={password.length < 8 || busy}
              onClick={() => void run(() => api.post(`/users/${user.id}/password`, { password }), t("user.password_reset_toast")).then((ok) => ok && setPassword(""))}>{t("user.reset_password")}</Button>
            <Button variant="secondary" disabled={busy} onClick={() => setConfirmRevoke(true)}>{t("user.sign_out_everywhere")}</Button>
          </div>
        </div>
      </div>
      <ConfirmDialog open={confirmRevoke} onOpenChange={setConfirmRevoke} title={t("user.sign_out_everywhere")} description={t("user.sign_out_body", { name: user.full_name })}
        confirmLabel={t("user.sign_out_everywhere")} tone="danger" busy={busy}
        onConfirm={async () => { if (await run(() => api.post(`/users/${user.id}/revoke-sessions`), t("user.signed_out_toast"))) setConfirmRevoke(false); }} />
    </Dialog>
  );
}
