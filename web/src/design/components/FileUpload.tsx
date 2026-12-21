import { Paperclip } from "lucide-react";
import { useId, useRef, useState, type ReactNode } from "react";
import { t } from "../../i18n";
import { Button } from "./Button";
import s from "./controls.module.css";

interface Props {
  label: ReactNode;
  accept?: string;
  /** Upload the file; report progress 0..100. Rejects to show the retry button. */
  upload: (file: File, onProgress: (pct: number) => void) => Promise<void>;
  hint?: ReactNode;
  maxBytes?: number;
  current?: ReactNode;
  /** What to say once the file is taken, if not "{name} uploaded" (e.g. when it is sent later). */
  doneText?: (name: string) => string;
  /** The button's words, if not "Choose a photo or PDF". */
  chooseText?: string;
}

/** A bill photo or PDF: the phone opens the camera or file picker; progress shown; retry on failure. */
export function FileUpload({ label, accept = "image/*,application/pdf", upload, hint, maxBytes = 10 * 1024 * 1024, current, doneText, chooseText }: Props) {
  const id = useId();
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [pct, setPct] = useState<number | null>(null);
  const [state, setState] = useState<"idle" | "uploading" | "done" | "failed">("idle");
  const [error, setError] = useState<string | null>(null);

  const start = async (f: File) => {
    setFile(f);
    setError(null);
    if (f.size > maxBytes) {
      setState("failed");
      setError(t("upload.too_big", { mb: Math.round(maxBytes / 1024 / 1024) }));
      return;
    }
    setState("uploading");
    setPct(0);
    try {
      await upload(f, setPct);
      setState("done");
      setPct(100);
    } catch (e) {
      setState("failed");
      setError((e as Error).message || t("upload.failed"));
    }
  };

  return (
    <div className={s.upload}>
      <label htmlFor={id} className={s.label}>
        {label}
      </label>
      {current && state !== "uploading" && <span className={s.hint}>{current}</span>}
      <input ref={input} id={id} type="file" accept={accept} className="visually-hidden"
        onChange={(e) => e.target.files?.[0] && start(e.target.files[0])} />
      <div>
        <Button variant="secondary" icon={<Paperclip size={18} aria-hidden="true" />} onClick={() => input.current?.click()}
          loading={state === "uploading"} loadingLabel={t("upload.uploading", { pct: pct ?? 0 })}>
          {file ? t("upload.choose_another") : chooseText ?? t("upload.choose")}
        </Button>
      </div>
      {state === "uploading" && (
        <div className={s.progress} role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct ?? 0}
          aria-label={t("upload.progress")}>
          <span style={{ width: `${pct ?? 0}%` }} />
        </div>
      )}
      {state === "done" && file && <span className={s.hint}>{doneText ? doneText(file.name) : t("upload.done", { name: file.name })}</span>}
      {state === "failed" && (
        <span className={s.error} role="alert">
          {error}{" "}
          {file && file.size <= maxBytes && (
            <Button variant="text" size="sm" onClick={() => start(file)}>
              {t("common.retry")}
            </Button>
          )}
        </span>
      )}
      {hint && <span className={s.hint}>{hint}</span>}
    </div>
  );
}
