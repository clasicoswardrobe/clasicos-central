import { useState } from "react";
import { useNavigate } from "react-router";
import { api } from "../../api/client";
import { useAuth, useUser } from "../../app/auth";
import { Page } from "../../app/Page";
import { fieldErrors, saveErrorMessage } from "../../app/states";
import { AlertCard, Button, Card, TextField, useToast } from "../../design/components";
import { t } from "../../i18n";
import { setDraftKey } from "../../lib/drafts";
import s from "../screens.module.css";

/** Change password; forced after an owner reset (must_change_password). */
export default function PasswordScreen() {
  const me = useUser();
  const { refresh } = useAuth();
  const nav = useNavigate();
  const toast = useToast();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const fe = fieldErrors(error);
  const mismatch = again.length > 0 && again !== next;
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.post("/me/password", { current_password: current, new_password: next });
      // The server rotated the draft key: drafts saved under the old one can no longer be read.
      await setDraftKey(null);
      await refresh();
      toast({ message: t("profile.password_changed") });
      nav("/", { replace: true });
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Page title={t("profile.change_password")} back={me.must_change_password ? undefined : "/profile"}>
      {me.must_change_password && <AlertCard tone="warning" role="status"><p>{t("profile.must_change")}</p></AlertCard>}
      <Card>
        <form className={s.stack} onSubmit={(e) => { e.preventDefault(); void save(); }}>
          {error !== null && !fe.current_password && !fe.new_password && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(error)}</p></AlertCard>}
          <input type="text" name="username" autoComplete="username" value={me.username} readOnly hidden />
          <TextField label={t("profile.current_password")} type="password" autoComplete="current-password" required value={current} onChange={(e) => setCurrent(e.target.value)} error={fe.current_password} />
          <TextField label={t("profile.new_password")} type="password" autoComplete="new-password" required value={next} onChange={(e) => setNext(e.target.value)} hint={t("profile.password_rules")} error={fe.new_password} />
          <TextField label={t("profile.new_password_again")} type="password" autoComplete="new-password" required value={again} onChange={(e) => setAgain(e.target.value)} error={mismatch ? t("profile.password_mismatch") : null} />
          <Button type="submit" size="lg" loading={busy} disabled={!current || next.length < 8 || next !== again}>{t("profile.change_password")}</Button>
        </form>
      </Card>
    </Page>
  );
}
