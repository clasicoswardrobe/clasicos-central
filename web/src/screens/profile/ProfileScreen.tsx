import { KeyRound, LogOut, CalendarCheck } from "lucide-react";
import { useAuth, useUser } from "../../app/auth";
import { Page } from "../../app/Page";
import { Button, ButtonLink, Card, DefinitionList } from "../../design/components";
import { t } from "../../i18n";
import { formatDateTime } from "../../lib/dates";
import s from "../screens.module.css";

export default function ProfileScreen() {
  const me = useUser();
  const { signOut } = useAuth();
  return (
    <Page title={t("profile.title")}>
      <Card>
        <DefinitionList items={[
          [t("user.full_name"), me.full_name],
          [t("user.username"), me.username],
          [t("user.role"), t(`enums.role.${me.role}`)],
          [t("user.last_login"), me.last_login_at ? formatDateTime(me.last_login_at) : t("user.never")],
        ]} />
      </Card>
      <div className={s.actions}>
        <ButtonLink to="/me/today" variant="secondary" icon={<CalendarCheck size={18} aria-hidden="true" />}>{t("profile.my_day")}</ButtonLink>
        <ButtonLink to="/profile/password" variant="secondary" icon={<KeyRound size={18} aria-hidden="true" />}>{t("profile.change_password")}</ButtonLink>
        <Button variant="danger" icon={<LogOut size={18} aria-hidden="true" />} onClick={() => void signOut()}>{t("profile.sign_out")}</Button>
      </div>
      <p className={s.muted}>{t("profile.sign_out_note")}</p>
    </Page>
  );
}
