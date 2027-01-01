# Product page: new layout

Approved by the owner on 30 December 2026 ("All as suggested", R-1 to R-7), from the owner's picture of the page.

## As drawn

- "Products / Kurtis" path above the title; the status tag beside the title.
- A blue **Edit Product** button at the top, with **Archive**.
- **Variants** as the large card: a count in its title, "Out of stock" tags, "Showing 1–n of n" under the table.
- **Product Specifications** in two columns with small icons: category, HSN, GST rate, then the category's own fields.
- **Product Description** as its own wide card under Variants (docs/rich-descriptions-design.md).

## Decisions

| | Question | Decision |
|---|---|---|
| R-1 | Where the "Care & Disclaimer" and "Shipping & Returns Policy" texts come from | Shipping, returns and the disclaimer are written once in **Settings → Product page texts** and shown on every product. Care is the product's own "Care instructions" field, when its category has one. A card with nothing to show is left out. |
| R-2 | The Preview button | A window showing the product as a customer would see it: name, price range, sizes and colours, description and the policies. For checking only; nothing is published. |
| R-3 | Two "New variant" buttons | One, in the Variants card. |
| R-4 | The ••• menu on a variant | Open, Copy SKU, Archive variant. Price and stock changes stay on the variant's own page. |
| R-5 | Search and copy SKU | A copy button next to every SKU. The search box shows when a product has more than 5 variants. |
| R-6 | What Edit Product opens | The form on its own full-width view of the page; Save or Cancel returns to the page. |
| R-7 | Phone | The cards stack: title, Variants, Specifications, Description, Care, Shipping & Returns. |

## How it is kept

- The texts are stored in a small `shop_settings` table (migration 0012), one row per text. Everyone signed in can
  read them (staff see the product page too); only the owner changes them, and each change is in the audit log.
- They are plain text: line breaks are kept, nothing else is formatted.
