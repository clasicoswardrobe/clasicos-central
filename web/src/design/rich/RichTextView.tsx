import s from "./richtext.module.css";

/**
 * A formatted description, as the server cleaned it when it was saved (docs/rich-descriptions-design.md, H-2):
 * only text styles, headings, lists, tables and safe links are ever stored, so it is shown as it is.
 */
export function RichTextView({ html }: { html: string }) {
  return <div className={s.content} dangerouslySetInnerHTML={{ __html: html }} />;
}
