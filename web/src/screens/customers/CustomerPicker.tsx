import { UserPlus, X } from "lucide-react";
import { useCallback, useState } from "react";
import { api } from "../../api/client";
import type { Customer, SearchResult } from "../../api/types";
import { Button, ComboBox, Dialog, type ComboOption } from "../../design/components";
import { t } from "../../i18n";
import { stateName } from "../../lib/states";
import { CustomerForm } from "./CustomerForm";
import s from "../screens.module.css";

/** Optional customer on an invoice: search by name or phone, or add one without leaving the screen. */
export function CustomerPicker({ value, onChange }: { value: Customer | null; onChange: (c: Customer | null) => void }) {
  const [adding, setAdding] = useState(false);
  const search = useCallback(async (q: string): Promise<ComboOption<Customer>[]> => {
    const r = await api.get<SearchResult>("/search", { q, types: "customers", limit: 8 });
    return (r.customers ?? []).map((c) => ({ key: c.id, label: c.name, meta: [c.phone_masked, c.state_code && stateName(c.state_code)].filter(Boolean).join(" · "), value: c }));
  }, []);
  return (
    <div className={s.stack}>
      {value ? (
        <div className={s.spread}>
          <div>
            <strong>{value.name}</strong>
            <div className={s.muted}>{[value.phone_masked, value.state_code && stateName(value.state_code)].filter(Boolean).join(" · ")}</div>
          </div>
          <Button variant="text" onClick={() => onChange(null)} aria-label={t("invoice.remove_customer")} icon={<X size={18} aria-hidden="true" />}>
            {t("common.remove")}
          </Button>
        </div>
      ) : (
        <>
          <ComboBox<Customer> label={t("invoice.customer_optional")} placeholder={t("invoice.customer_search")} search={search} onSelect={onChange} />
          <div>
            <Button variant="text" icon={<UserPlus size={18} aria-hidden="true" />} onClick={() => setAdding(true)}>
              {t("customer.new")}
            </Button>
          </div>
        </>
      )}
      <Dialog open={adding} onOpenChange={setAdding} title={t("customer.new")}>
        <CustomerForm compact submitLabel={t("customer.create_and_use")}
          onSaved={(c) => { onChange(c); setAdding(false); }}
          onUseExisting={(c) => { onChange(c); setAdding(false); }} />
      </Dialog>
    </div>
  );
}
