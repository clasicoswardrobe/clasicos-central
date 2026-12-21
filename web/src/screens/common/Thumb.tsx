import { initials } from "../../app/Layout";
import { t } from "../../i18n";
import st from "./list.module.css";

/** A product's first photo, or its initials when it has none. */
export function Thumb({ name, attachmentId }: { name: string; attachmentId: string | null | undefined }) {
  return attachmentId
    ? <img className={st.thumb} src={`/api/v1/images/${attachmentId}`} alt={t("stock.photo_of", { name })} loading="lazy" width={40} height={40} />
    : <span className={`${st.thumb} ${st.thumbText}`} aria-hidden="true">{initials(name)}</span>;
}
