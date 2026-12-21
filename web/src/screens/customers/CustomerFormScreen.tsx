import { useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import { Page } from "../../app/Page";
import { invalidate } from "../../app/query";
import { Card, useToast } from "../../design/components";
import { t } from "../../i18n";
import { CustomerForm } from "./CustomerForm";

export default function CustomerFormScreen() {
  const nav = useNavigate();
  const qc = useQueryClient();
  const toast = useToast();
  return (
    <Page title={t("customer.new")} back="/customers">
      <Card>
        <CustomerForm
          onSaved={(c) => {
            invalidate(qc, "/customers");
            toast({ message: t("customer.saved_toast", { name: c.name }) });
            nav(`/customers/${c.id}`, { replace: true });
          }}
          onUseExisting={(c) => nav(`/customers/${c.id}`, { replace: true })}
        />
      </Card>
    </Page>
  );
}
