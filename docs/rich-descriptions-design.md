# Product descriptions with formatting: design note

Approved by the owner, 30 December 2026 (H-1 to H-8, all as suggested).

## 1. What changes

The product description was plain text. It becomes formatted text (HTML), written with an editor on the product
form and shown formatted on the product page.

## 2. Decisions

| # | Decision |
|---|---|
| H-1 | An editor with a toolbar (bold, italic, headings, lists, tables, links), plus an "HTML code" button to see or paste the code, for example a description copied from Shopify. |
| H-2 | Allowed: bold, italic, underline, strikethrough, text colour and alignment; headings, paragraphs, line breaks, dividers; bulleted and numbered lists; tables; links. Everything else is removed when saving. Scripts, forms and embedded pages are never allowed. |
| H-3 | No pictures inside the description; product photos belong to the product. |
| H-4 | The Shopify products import keeps the description's HTML, cleaned by the H-2 rules, instead of removing it. |
| H-5 | Existing descriptions keep their words and line breaks; they are turned into plain paragraphs. Formatting already lost in earlier imports cannot come back, except from a fresh import. |
| H-6 | Where the description goes out in a file, it goes as HTML code, as in Shopify's own export. |
| H-7 | The HTML kept is what Shopify and the marketplaces accept, so it can be sent to them later (Phase 4). |
| H-8 | Two open-source additions: the TipTap editor in the web app, and the nh3 HTML cleaner on the server. |

## 3. How it is kept safe

- The server cleans every description it saves (product form, API, Shopify import), whatever the screen sent. The
  page only ever shows what the server cleaned.
- Links keep only web and email addresses (`http`, `https`, `mailto`), and open with `rel="noopener noreferrer"`.
- Styles keep only text colour, background colour and text alignment.
- Plain text sent without any tags is turned into paragraphs, with line breaks kept.
- Migration 0011 cleans the descriptions already saved, the same way (H-5).
