import { Table, TableCell, TableHeader, TableRow } from "@tiptap/extension-table";
import TextAlign from "@tiptap/extension-text-align";
import { Color, TextStyle } from "@tiptap/extension-text-style";
import { EditorContent, useEditor, useEditorState, type Editor } from "@tiptap/react";
import StarterKit from "@tiptap/starter-kit";
import {
  AlignCenter, AlignLeft, AlignRight, Bold, Code, Heading2, Heading3, Italic, Link as LinkIcon, List,
  ListOrdered, Minus, Palette, Redo2, RemoveFormatting, Strikethrough, Table as TableIcon, Trash2,
  Underline as UnderlineIcon, Undo2,
} from "lucide-react";
import { useId, useState, type ReactNode } from "react";
import { Button, Dialog, TextField } from "../components";
import { t } from "../../i18n";
import fs from "../components/controls.module.css";
import s from "./richtext.module.css";

/** The HTML the editor holds, or "" when it is empty. */
function htmlOf(editor: Editor): string {
  return editor.isEmpty ? "" : editor.getHTML();
}

/**
 * Formatted text for a product description (docs/rich-descriptions-design.md, H-1): a toolbar editor, plus an
 * "HTML code" view to see or paste the code. The server cleans whatever is saved (H-2), so the toolbar only offers
 * what is kept. Loaded only by the screens that need it, to keep the editor out of the main bundle.
 */
export function RichTextEditor({ label, value, onChange, hint, error }: {
  label: ReactNode; value: string; onChange: (html: string) => void; hint?: ReactNode; error?: string | null;
}) {
  const id = useId();
  const [codeView, setCodeView] = useState(false);
  const [code, setCode] = useState("");
  const [linking, setLinking] = useState(false);
  const editor = useEditor({
    extensions: [
      StarterKit.configure({ code: false, codeBlock: false, link: { openOnClick: false, autolink: true, protocols: ["mailto"] } }),
      TextStyle, Color,
      TextAlign.configure({ types: ["heading", "paragraph"] }),
      Table.configure({ resizable: false }), TableRow, TableHeader, TableCell,
    ],
    content: value,
    editorProps: {
      attributes: {
        role: "textbox", "aria-multiline": "true", "aria-labelledby": `${id}-label`,
        ...(hint || error ? { "aria-describedby": [error && `${id}-error`, hint && `${id}-hint`].filter(Boolean).join(" ") } : {}),
        class: s.content ?? "",
      },
    },
    onUpdate: ({ editor: e }) => onChange(htmlOf(e)),
  });
  const st = useEditorState({
    editor,
    selector: ({ editor: e }) => (e ? {
      bold: e.isActive("bold"), italic: e.isActive("italic"), underline: e.isActive("underline"), strike: e.isActive("strike"),
      h2: e.isActive("heading", { level: 2 }), h3: e.isActive("heading", { level: 3 }),
      bullets: e.isActive("bulletList"), numbers: e.isActive("orderedList"), link: e.isActive("link"),
      table: e.isActive("table"),
      left: e.isActive({ textAlign: "left" }), center: e.isActive({ textAlign: "center" }), right: e.isActive({ textAlign: "right" }),
      colour: (e.getAttributes("textStyle").color as string | undefined) ?? "#0f172a",
      undo: e.can().undo(), redo: e.can().redo(),
    } : null),
  });
  if (!editor || !st) return null;

  const run = (f: (c: ReturnType<Editor["chain"]>) => ReturnType<Editor["chain"]>) => () => void f(editor.chain().focus()).run();
  const i = (Icon: typeof Bold) => <Icon size={18} aria-hidden="true" />;
  const short = (key: Parameters<typeof t>[0]) => <span>{t(key)}</span>;
  type Tool = { key: string; label: string; icon: ReactNode; onClick: () => void; pressed?: boolean; disabled?: boolean };
  const groups: Tool[][] = [
    [
      { key: "bold", label: t("rte.bold"), icon: i(Bold), onClick: run((c) => c.toggleBold()), pressed: st.bold },
      { key: "italic", label: t("rte.italic"), icon: i(Italic), onClick: run((c) => c.toggleItalic()), pressed: st.italic },
      { key: "underline", label: t("rte.underline"), icon: i(UnderlineIcon), onClick: run((c) => c.toggleUnderline()), pressed: st.underline },
      { key: "strike", label: t("rte.strike"), icon: i(Strikethrough), onClick: run((c) => c.toggleStrike()), pressed: st.strike },
      { key: "clear", label: t("rte.clear"), icon: i(RemoveFormatting), onClick: run((c) => c.unsetAllMarks().clearNodes()) },
    ],
    [
      { key: "h2", label: t("rte.heading2"), icon: i(Heading2), onClick: run((c) => c.toggleHeading({ level: 2 })), pressed: st.h2 },
      { key: "h3", label: t("rte.heading3"), icon: i(Heading3), onClick: run((c) => c.toggleHeading({ level: 3 })), pressed: st.h3 },
      { key: "ul", label: t("rte.bullets"), icon: i(List), onClick: run((c) => c.toggleBulletList()), pressed: st.bullets },
      { key: "ol", label: t("rte.numbers"), icon: i(ListOrdered), onClick: run((c) => c.toggleOrderedList()), pressed: st.numbers },
      { key: "hr", label: t("rte.divider"), icon: i(Minus), onClick: run((c) => c.setHorizontalRule()) },
    ],
    [
      { key: "left", label: t("rte.left"), icon: i(AlignLeft), onClick: run((c) => c.setTextAlign("left")), pressed: st.left },
      { key: "center", label: t("rte.center"), icon: i(AlignCenter), onClick: run((c) => c.setTextAlign("center")), pressed: st.center },
      { key: "right", label: t("rte.right"), icon: i(AlignRight), onClick: run((c) => c.setTextAlign("right")), pressed: st.right },
    ],
    [
      { key: "link", label: t("rte.link"), icon: i(LinkIcon), onClick: () => setLinking(true), pressed: st.link },
      { key: "table", label: t("rte.table"), icon: i(TableIcon), onClick: run((c) => c.insertTable({ rows: 3, cols: 3, withHeaderRow: true })), pressed: st.table },
      ...(st.table ? [
        { key: "row+", label: t("rte.add_row"), icon: short("rte.add_row_short"), onClick: run((c) => c.addRowAfter()) },
        { key: "col+", label: t("rte.add_column"), icon: short("rte.add_column_short"), onClick: run((c) => c.addColumnAfter()) },
        { key: "row-", label: t("rte.delete_row"), icon: short("rte.delete_row_short"), onClick: run((c) => c.deleteRow()) },
        { key: "col-", label: t("rte.delete_column"), icon: short("rte.delete_column_short"), onClick: run((c) => c.deleteColumn()) },
        { key: "tbl-", label: t("rte.delete_table"), icon: i(Trash2), onClick: run((c) => c.deleteTable()) },
      ] : []),
    ],
    [
      { key: "undo", label: t("rte.undo"), icon: i(Undo2), onClick: run((c) => c.undo()), disabled: !st.undo },
      { key: "redo", label: t("rte.redo"), icon: i(Redo2), onClick: run((c) => c.redo()), disabled: !st.redo },
    ],
  ];

  const toggleCode = () => {
    if (codeView) {
      editor.commands.setContent(code, { emitUpdate: true });
      setCodeView(false);
    } else {
      setCode(htmlOf(editor));
      setCodeView(true);
    }
  };

  return (
    <div className={fs.field}>
      <span id={`${id}-label`} className={fs.label}>{label}</span>
      <div className={s.editor} data-invalid={!!error}>
        <div role="toolbar" aria-label={t("rte.toolbar")} className={s.toolbar}>
          {groups.map((g, gi) => (
            <span key={gi} className={s.group}>
              {gi > 0 && <span className={s.sep} aria-hidden="true" />}
              {g.map((x) => (
                <button key={x.key} type="button" className={s.tool} title={x.label} aria-label={x.label} aria-pressed={x.pressed}
                  disabled={x.disabled || codeView} onMouseDown={(e) => e.preventDefault()} onClick={x.onClick}>{x.icon}</button>
              ))}
              {gi === 0 && (
                <span className={`${s.tool} ${s.colour}`} title={t("rte.colour")}>
                  <Palette size={18} aria-hidden="true" style={{ color: st.colour }} />
                  <input type="color" aria-label={t("rte.colour")} value={/^#[0-9a-f]{6}$/i.test(st.colour) ? st.colour : "#0f172a"} disabled={codeView}
                    onChange={(e) => editor.chain().focus().setColor(e.target.value).run()} />
                </span>
              )}
            </span>
          ))}
          <span className={s.group}>
            <span className={s.sep} aria-hidden="true" />
            <button type="button" className={s.tool} aria-pressed={codeView} onClick={toggleCode}>
              <Code size={18} aria-hidden="true" />{t("rte.code")}
            </button>
          </span>
        </div>
        {codeView ? (
          <textarea className={s.code} aria-labelledby={`${id}-label`} value={code} spellCheck={false}
            onChange={(e) => { setCode(e.target.value); onChange(e.target.value.trim()); }} />
        ) : (
          <div className={s.area}><EditorContent editor={editor} /></div>
        )}
      </div>
      {hint && <span id={`${id}-hint`} className={fs.hint}>{hint}</span>}
      {error && <span id={`${id}-error`} className={fs.error} role="alert">{error}</span>}
      {linking && <LinkDialog editor={editor} onClose={() => setLinking(false)} />}
    </div>
  );
}

function LinkDialog({ editor, onClose }: { editor: Editor; onClose: () => void }) {
  const [url, setUrl] = useState((editor.getAttributes("link").href as string | undefined) ?? "https://");
  const ok = /^(https?:\/\/[^\s]+\.[^\s]+|mailto:[^\s]+@[^\s]+)$/i.test(url.trim());
  const save = () => {
    editor.chain().focus().extendMarkRange("link").setLink({ href: url.trim() }).run();
    onClose();
  };
  const remove = () => {
    editor.chain().focus().extendMarkRange("link").unsetLink().run();
    onClose();
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={t("rte.link_title")} description={t("rte.link_body")}
      actions={<>
        {editor.isActive("link") && <Button variant="secondary" onClick={remove}>{t("rte.link_remove")}</Button>}
        <Button onClick={save} disabled={!ok}>{t("rte.link_save")}</Button>
      </>}>
      <TextField label={t("rte.link_url")} value={url} onChange={(e) => setUrl(e.target.value)} inputMode="url" autoFocus />
    </Dialog>
  );
}
