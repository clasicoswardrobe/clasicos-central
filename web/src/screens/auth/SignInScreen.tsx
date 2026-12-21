import { Eye, EyeOff } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Navigate, useNavigate, useSearchParams } from "react-router";
import { ApiError } from "../../api/client";
import { useAuth } from "../../app/auth";
import { useDocumentTitle } from "../../app/hooks";
import { AlertCard, Button, Card, TextField } from "../../design/components";
import { t } from "../../i18n";
import { formatTime } from "../../lib/dates";
import s from "../screens.module.css";

export default function SignInScreen() {
  useDocumentTitle(t("signin.title"));
  const { user, signIn, expired } = useAuth();
  const nav = useNavigate();
  const [params] = useSearchParams();
  const next = params.get("next");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (user) return <Navigate to={next && next.startsWith("/") && !next.startsWith("//") ? next : "/"} replace />;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await signIn(username.trim(), password);
      nav(next && next.startsWith("/") && !next.startsWith("//") ? next : "/", { replace: true });
    } catch (err) {
      const ae = err instanceof ApiError ? err : null;
      if (ae?.code === "rate_limited") {
        // Locked: say when to try again (15 minutes from now, by the server's lock window).
        setError(t("signin.locked", { time: formatTime(new Date(Date.now() + (ae.retryAfterS ?? 900) * 1000)) }));
      } else if (ae?.code === "unauthenticated") setError(t("signin.wrong"));
      else if (ae?.code === "network") setError(t("errors.network"));
      else setError(ae?.message ?? t("errors.unknown"));
      setPassword("");
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className={s.signIn}>
      <Card className={s.signInCard}>
        <h1>{t("app.name")}</h1>
        <p className={s.muted}>{t("signin.subtitle")}</p>
        {expired && !error && (
          <AlertCard tone="info" role="status">
            <p>{t("signin.expired")}</p>
          </AlertCard>
        )}
        {error && (
          <AlertCard tone="danger" role="alert">
            <p>{error}</p>
          </AlertCard>
        )}
        <form onSubmit={submit} className={s.stack} noValidate>
          <TextField label={t("signin.username")} value={username} onChange={(e) => setUsername(e.target.value)}
            autoComplete="username" autoCapitalize="none" spellCheck={false} required autoFocus />
          <TextField
            label={t("signin.password")}
            type={show ? "text" : "password"}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="current-password"
            required
            suffix={
              <button type="button" onClick={() => setShow((v) => !v)} aria-label={show ? t("signin.hide") : t("signin.show")}
                aria-pressed={show} style={{ border: 0, background: "transparent", minWidth: 44, minHeight: 44, cursor: "pointer" }}>
                {show ? <EyeOff size={20} aria-hidden="true" /> : <Eye size={20} aria-hidden="true" />}
              </button>
            }
          />
          <Button type="submit" size="lg" block loading={busy} loadingLabel={t("signin.signing_in")}
            disabled={!username.trim() || !password}>
            {t("signin.submit")}
          </Button>
        </form>
      </Card>
    </main>
  );
}
