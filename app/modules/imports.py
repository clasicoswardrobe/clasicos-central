"""One-time Shopify product import (spec 9.6, rule 5.4).

Flow: upload (dry run by default) -> read the error report -> commit. Commit re-reads the
stored file and re-checks against the database, so it is safe if anything changed since
the dry run. SKUs that already exist are skipped, never updated.
"""
import csv
import io
import json
import os
import re
import zipfile
from collections import OrderedDict
from decimal import Decimal, InvalidOperation
from html import unescape
from typing import Any
from urllib.parse import urlparse
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, UploadFile
from pydantic import BaseModel
from sqlalchemy import Connection, func, insert, select, update

from app.auth.deps import CurrentUser, owner_only
from app.core.audit import audit
from app.core.errors import conflict, not_found, validation
from app.core.serialize import jsonable, respond
from app.db import tx
from app.modules import storage
from app.modules.alerts import raise_alert
from app.modules.catalogue import create_variant_row
from app.modules.stock import ledger
from app.tables import categories, import_jobs, locations, price_history, products, variants

router = APIRouter(tags=["imports"])

MAX_CSV = 20 * 1024 * 1024
MAX_ZIP = 200 * 1024 * 1024
MAX_IMAGE = 10 * 1024 * 1024
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp"}
# A product code such as CLS0186 in the title (or the handle), used to build missing SKUs.
SKU_CODE_RE = re.compile(r"\b([A-Za-z]{2,6}\d{3,})\b")
# 'Fabric (product.metafields.shopify.fabric)' -> key 'fabric'
META_RE = re.compile(r"^(?P<label>.+?) \(product\.metafields\.(?P<ns>[\w-]+)\.(?P<key>[\w-]+)\)$")
# Shopify metafield key -> ("field", category field) or ("axis", variant axis)
METAFIELD_TARGETS = {
    "fabric": ("field", "fabric"),
    "neckline": ("field", "neck"),
    "sleeve-length-type": ("axis", "sleeve_length"),
}
SYNONYMS = {"color": "colour", "colors": "colour", "colours": "colour", "sleeve": "sleeve_length",
            "sleeves": "sleeve_length", "sizes": "size"}


def _norm(name: str) -> str:
    n = re.sub(r"[^a-z0-9]+", "_", (name or "").strip().lower()).strip("_")
    return SYNONYMS.get(n, n)


def _sku_part(s: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "-", s.upper()).strip("-")


def _strip_html(s: str) -> str:
    s = re.sub(r"<br\s*/?>|</p>|</li>", "\n", s or "", flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    return re.sub(r"\n{3,}", "\n\n", unescape(s)).strip()


def _price(s: str) -> int:
    d = Decimal((s or "").replace(",", "").strip())
    if d < 0:
        raise InvalidOperation
    return int((d * 100).quantize(Decimal(1)))


def analyse(conn: Connection, data: bytes, options: dict) -> dict:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise validation("The CSV must be UTF-8.", "file")
    reader = csv.DictReader(io.StringIO(text))
    headers = set(reader.fieldnames or [])
    for need in ("Handle", "Variant SKU", "Variant Price"):
        if need not in headers:
            raise validation(f"The CSV has no '{need}' column; is it a Shopify product export?", "file")
    warnings = []
    if "Variant Inventory Qty" not in headers:
        warnings.append("No 'Variant Inventory Qty' column: opening stock will be 0 for every variant.")

    cats = {r.code: dict(r._mapping) for r in conn.execute(select(categories))}
    type_map = {k.strip().lower(): v for k, v in (options.get("type_map") or {}).items()}
    default_cat = options.get("default_category")
    for code in list(type_map.values()) + ([default_cat] if default_cat else []):
        if code not in cats:
            raise validation(f"Category '{code}' does not exist.", "type_map")
    existing = set(conn.execute(select(variants.c.sku)).scalars())
    existing_products = dict(conn.execute(select(products.c.shopify_product_id, products.c.id)
                                          .where(products.c.shopify_product_id.is_not(None))).all())
    generate = bool(options.get("generate_skus"))
    # SKU codes already given to imported products, so a later import keeps them stable.
    assigned: dict[str, str] = {
        h: c for h, c in conn.execute(
            select(products.c.shopify_product_id, products.c.attributes["shopify"]["sku_code"].astext)
            .where(products.c.shopify_product_id.is_not(None))).all() if c}
    taken = set(assigned.values())
    meta_cols = {h: m.group("key") for h in headers if (m := META_RE.match(h))}

    def sku_code(g: dict) -> str:
        if g["handle"] in assigned:
            return assigned[g["handle"]]
        found = SKU_CODE_RE.findall(g["title"]) or SKU_CODE_RE.findall(g["handle"])
        base = found[-1].upper() if found else _sku_part(g["handle"])
        code, n = base, 0
        while code in taken:
            n += 1
            code = f"{base}-{chr(ord('A') + n)}"
        if code != base:
            warnings.append(f"{g['handle']}: product code {base} is already used by another product; "
                            f"its SKUs use {code}.")
        taken.add(code)
        assigned[g["handle"]] = code
        return code

    groups: "OrderedDict[str, dict]" = OrderedDict()
    errors, skipped, generated = [], [], []
    rows_total = 0
    seen_skus: dict[str, int] = {}
    for line_no, row in enumerate(reader, start=2):
        handle = (row.get("Handle") or "").strip()
        if not handle:
            continue
        g = groups.get(handle)
        if g is None:
            g = groups[handle] = {
                "handle": handle, "title": (row.get("Title") or "").strip(),
                "description": _strip_html(row.get("Body (HTML)") or ""), "type": (row.get("Type") or "").strip(),
                "option_names": [(row.get(f"Option{i} Name") or "").strip() for i in (1, 2, 3)],
                "extra": {k: (row.get(c) or "").strip() for k, c in
                          (("vendor", "Vendor"), ("tags", "Tags"), ("published", "Published"),
                           ("status", "Status"), ("product_category", "Product Category"))},
                "metafields": {key: (row.get(h) or "").strip() for h, key in meta_cols.items()
                               if (row.get(h) or "").strip()},
                "images": [], "variants": [], "existing_product_id": existing_products.get(handle),
                "sku_code": None,
            }
        img = (row.get("Image Src") or "").strip()
        if img and img not in g["images"]:
            g["images"].append(img)
        sku = (row.get("Variant SKU") or "").strip()
        has_variant = sku or (row.get("Variant Price") or "").strip() or (row.get("Option1 Value") or "").strip()
        if not has_variant:
            continue  # image-only row
        rows_total += 1
        attrs, values = {}, []
        for i, name in enumerate(g["option_names"], 1):
            val = (row.get(f"Option{i} Value") or "").strip()
            if not name or not val or (name.lower() == "title" and val.lower() == "default title"):
                continue
            attrs[_norm(name)] = val
            values.append(val)
        sku_generated = False
        if not sku and generate:
            g["sku_code"] = g["sku_code"] or sku_code(g)
            sku = "-".join([g["sku_code"], *(_sku_part(x) for x in values)])
            sku_generated = True
        ref = {"row": line_no, "handle": handle, "sku": sku or None}
        if not sku:
            errors.append({**ref, "reason": "Variant SKU is missing (upload with generate_skus=true to create "
                                            "SKUs from the product code)."})
            continue
        if sku in seen_skus:
            errors.append({**ref, "reason": f"SKU repeats row {seen_skus[sku]} in this file."})
            continue
        seen_skus[sku] = line_no
        if sku in existing:
            skipped.append({**ref, "reason": "SKU already exists; not changed."})
            continue
        try:
            price = _price(row.get("Variant Price") or "")
        except (InvalidOperation, ValueError):
            errors.append({**ref, "reason": f"Variant Price '{row.get('Variant Price')}' is not a number."})
            continue
        qty_raw = (row.get("Variant Inventory Qty") or "").strip()
        try:
            qty = int(Decimal(qty_raw)) if qty_raw else 0
        except (InvalidOperation, ValueError):
            errors.append({**ref, "reason": f"Variant Inventory Qty '{qty_raw}' is not a number."})
            continue
        if qty < 0:
            warnings.append(f"Row {line_no} ({sku}): negative inventory {qty} imported as 0.")
            qty = 0
        cost_raw = (row.get("Cost per item") or "").strip()
        cost = None
        if cost_raw:
            try:
                cost = _price(cost_raw)
            except (InvalidOperation, ValueError):
                warnings.append(f"Row {line_no} ({sku}): Cost per item '{cost_raw}' is not a number; cost left at 0.")
        if sku_generated:
            generated.append(ref)
        g["variants"].append({**ref, "price_paise": price, "qty": qty, "cost_paise": cost, "attributes": attrs,
                              "sku_generated": sku_generated,
                              "extra": {"grams": (row.get("Variant Grams") or "").strip(),
                                        "compare_at_price": (row.get("Variant Compare At Price") or "").strip()}})

    # Resolve categories per product; a product with no category fails all its rows.
    plan = []
    for g in groups.values():
        code = type_map.get(g["type"].lower()) or default_cat
        if not code:
            for vr in g["variants"]:
                errors.append({"row": vr["row"], "handle": g["handle"], "sku": vr["sku"],
                               "reason": f"Type '{g['type'] or '(blank)'}' is not mapped to a category."})
            continue
        cat = cats[code]
        if not g["title"] and not g["existing_product_id"]:
            for vr in g["variants"]:
                errors.append({"row": vr["row"], "handle": g["handle"], "sku": vr["sku"],
                               "reason": "The product has no Title."})
            continue
        # Shopify product fields (metafields) fill category fields, and variant axes that are not options.
        text_fields = {d["key"] for d in cat["field_definitions"] if d["type"] == "text"}
        fields = {}
        for key, val in g["metafields"].items():
            kind, target = METAFIELD_TARGETS.get(key, (None, None))
            if kind == "field" and target in text_fields:
                fields[target] = val
            elif kind == "axis" and target in cat["variant_axes"] and ";" not in val:
                for vr in g["variants"]:
                    vr["attributes"].setdefault(target, val)
        unmapped = {k for vr in g["variants"] for k in vr["attributes"] if k not in cat["variant_axes"]}
        if unmapped:
            warnings.append(f"{g['handle']}: options {sorted(unmapped)} are not axes of category '{code}'; kept as text.")
        if g["variants"]:
            plan.append({**g, "category_code": code, "fields": fields})
    errors.sort(key=lambda e: e["row"])
    rows_ok = sum(len(p["variants"]) for p in plan)
    return {"plan": plan, "errors": errors, "skipped": skipped, "warnings": warnings, "generated_skus": generated,
            "rows_total": rows_total,
            "rows_ok": rows_ok, "rows_failed": len(errors), "rows_skipped": len(skipped)}


def _zip_images(blob: bytes | None) -> dict[str, bytes]:
    if not blob:
        return {}
    out = {}
    try:
        zf = zipfile.ZipFile(io.BytesIO(blob))
    except zipfile.BadZipFile:
        raise validation("The images file is not a valid zip.", "images")
    total = 0
    for info in zf.infolist():
        name = os.path.basename(info.filename)
        if info.is_dir() or not name or os.path.splitext(name)[1].lower() not in IMAGE_EXT:
            continue
        if info.file_size > MAX_IMAGE:
            continue
        total += info.file_size
        if total > MAX_ZIP * 2:
            raise validation("The images zip expands to too much data.", "images")
        out[name.lower()] = zf.read(info)
    return out


def commit_plan(conn: Connection, user, job_id, result: dict, images: dict[str, bytes]) -> dict:
    godown = conn.execute(select(locations).where(locations.c.code == "GODOWN")).first()
    if godown is None:
        raise conflict("The GODOWN location is not set up.")
    cats = {r.code: dict(r._mapping) for r in conn.execute(select(categories))}
    created_products = created_variants = 0
    zero_cost = []
    opening_lines = 0
    for p in result["plan"]:
        cat = cats[p["category_code"]]
        if p["existing_product_id"]:
            pid = UUID(str(p["existing_product_id"]))
        else:
            pid = conn.execute(insert(products).values(
                category_id=cat["id"], name=p["title"], description=p["description"] or None,
                hsn_code=cat["hsn_default"], gst_rate=cat["gst_rate_default"],
                attributes={**p.get("fields", {}), "shopify": {
                    **p["extra"], "type": p["type"], "metafields": p.get("metafields", {}),
                    **({"sku_code": p["sku_code"]} if p.get("sku_code") else {})}},
                shopify_product_id=p["handle"],
                created_by=user.id,
            ).returning(products.c.id)).scalar_one()
            created_products += 1
        product = {"id": pid}
        # Photos: match by the file name in Image Src, or a file named after the handle or a SKU.
        imgs = []
        wanted = [os.path.basename(urlparse(src).path).lower() for src in p["images"]]
        for name, data in images.items():
            stem = os.path.splitext(name)[0]
            if name in wanted or stem == p["handle"].lower() or stem in {v["sku"].lower() for v in p["variants"]}:
                att = storage.save(conn, user.id, data, name, "image/jpeg", "product_image",
                                   allowed={"image/jpeg", "image/png", "image/webp"})
                imgs.append({"attachment_id": str(att["id"]), "file_name": name})
        if imgs:
            conn.execute(update(products).where(products.c.id == pid).values(images=imgs))
        for vr in p["variants"]:
            attrs = {**vr["attributes"], "_shopify": {**vr["extra"], "sku_generated": vr.get("sku_generated", False)}}
            vid = create_variant_row(conn, user.id, product, cat, vr["sku"], attrs, vr["price_paise"], lenient=True)
            created_variants += 1
            if vr["qty"] > 0:
                cost = vr.get("cost_paise") or 0   # Shopify 'Cost per item' when filled in (rule 5.4)
                ledger.receive(conn, user.id, vid, godown.id, Decimal(vr["qty"]), cost, "opening", "opening",
                               "import", job_id, "Shopify import opening stock")
                opening_lines += 1
                if cost == 0:
                    zero_cost.append({"variant_id": str(vid), "sku": vr["sku"], "qty": vr["qty"]})
    if zero_cost:
        raise_alert(conn, "system_check", "zero_cost:import",
                    f"{len(zero_cost)} imported variant(s) have opening stock with cost 0. Enter their cost.",
                    {"items": zero_cost[:500], "count": len(zero_cost)})
    return {"products_created": created_products, "variants_created": created_variants,
            "opening_stock_lines": opening_lines, "opening_lines_without_cost": len(zero_cost)}


def _job_out(r) -> dict:
    d = dict(r._mapping)
    return d


def _run_commit(user, job_id, accept_failed: bool) -> dict:
    with tx() as conn:
        job = conn.execute(select(import_jobs).where(import_jobs.c.id == job_id).with_for_update()).first()
        if job is None:
            raise not_found("Import job")
        if job.status != "dry_run":
            raise conflict(f"This import job is {job.status}; only a dry run can be committed.")
        _, csv_bytes = storage.load(conn, job.file_attachment_id)
        zip_bytes = storage.load(conn, job.images_attachment_id)[1] if job.images_attachment_id else None
        result = analyse(conn, csv_bytes, job.options)
        if result["rows_failed"] and not accept_failed:
            raise conflict("The import has failed rows. Fix the file, or commit with accept_failed_rows=true "
                           "to skip them.", {"rows_failed": result["rows_failed"]})
        summary = commit_plan(conn, user, job_id, result, _zip_images(zip_bytes))
        r = conn.execute(update(import_jobs).where(import_jobs.c.id == job_id).values(
            status="completed", rows_total=result["rows_total"], rows_ok=result["rows_ok"],
            rows_failed=result["rows_failed"], rows_skipped=result["rows_skipped"],
            error_report=jsonable(result["errors"]),
            result=jsonable({**summary, "skipped": result["skipped"], "warnings": result["warnings"],
                             "generated_skus": result["generated_skus"]}),
            updated_at=func.now()).returning(import_jobs)).first()
        audit(conn, user.id, "import.committed", "import_job", job_id, summary)
    return _job_out(r)


@router.post("/imports/shopify-products", status_code=201)
def upload_shopify(file: UploadFile = File(...), images: UploadFile | None = File(None),
                   dry_run: bool = Form(True), type_map: str = Form("{}"), default_category: str | None = Form(None),
                   generate_skus: bool = Form(False),
                   user: CurrentUser = Depends(owner_only)):
    try:
        tmap = json.loads(type_map or "{}")
        if not isinstance(tmap, dict):
            raise ValueError
    except ValueError:
        raise validation("type_map must be a JSON object of Shopify Type to category code.", "type_map")
    csv_bytes = file.file.read(MAX_CSV + 1)
    if len(csv_bytes) > MAX_CSV:
        raise validation("The CSV is larger than 20 MB.", "file")
    zip_bytes = images.file.read(MAX_ZIP + 1) if images is not None else None
    if zip_bytes is not None and len(zip_bytes) > MAX_ZIP:
        raise validation("The images zip is larger than 200 MB.", "images")
    options = {"type_map": tmap, "default_category": default_category or None, "generate_skus": generate_skus}
    with tx() as conn:
        result = analyse(conn, csv_bytes, options)
        if zip_bytes:
            _zip_images(zip_bytes)  # validate early
        f_att = storage.save(conn, user.id, csv_bytes, file.filename or "products.csv", "text/csv", "import",
                             max_bytes=MAX_CSV)
        z_att = storage.save(conn, user.id, zip_bytes, images.filename or "images.zip", "application/zip", "import",
                             allowed={"application/zip"}, max_bytes=MAX_ZIP) if zip_bytes else None
        job = conn.execute(insert(import_jobs).values(
            type="shopify_products", status="dry_run", file_attachment_id=f_att["id"],
            images_attachment_id=z_att["id"] if z_att else None, options=options,
            rows_total=result["rows_total"], rows_ok=result["rows_ok"], rows_failed=result["rows_failed"],
            rows_skipped=result["rows_skipped"], error_report=jsonable(result["errors"]),
            result=jsonable({"skipped": result["skipped"], "warnings": result["warnings"],
                             "generated_skus": result["generated_skus"], "products": len(result["plan"])}),
            created_by=user.id).returning(import_jobs)).first()
    if not dry_run:
        return respond(_run_commit(user, job.id, accept_failed=False), user, 201)
    return respond(_job_out(job), user, 201)


@router.get("/imports/{job_id}")
def get_import(job_id: UUID, user: CurrentUser = Depends(owner_only)):
    with tx() as conn:
        r = conn.execute(select(import_jobs).where(import_jobs.c.id == job_id)).first()
        if r is None:
            raise not_found("Import job")
    return respond(_job_out(r), user)


class CommitIn(BaseModel):
    accept_failed_rows: bool = False


@router.post("/imports/{job_id}/commit")
def commit_import(job_id: UUID, body: CommitIn | None = None, user: CurrentUser = Depends(owner_only)):
    return respond(_run_commit(user, job_id, accept_failed=bool(body and body.accept_failed_rows)), user)
