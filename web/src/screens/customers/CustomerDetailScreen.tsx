import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useParams } from "react-router";
import type { Customer, Invoice } from "../../api/types";
import { useAuth } from "../../app/auth";
import { PageSkeleton } from "../../app/Layout";
import { Page } from "../../app/Page";
import { invalidate, useItem, useList } from "../../app/query";
import { ErrorPanel } from "../../app/states";
import { Button, Card, CardList, CardListItem, DefinitionList, EmptyState, useToast } from "../../design/components";
import { t, tEnum } from "../../i18n";
import { formatDate } from "../../lib/dates";
import { formatPaise } from "../../lib/money";
import { formatPhone, stateName } from "../../lib/states";
import { InvoiceStatus } from "../invoices/status";
import { CustomerForm } from "./CustomerForm";
import { VipBadge } from "./VipBadge";
import s from "../screens.module.css";

/** Customer detail: full contact for the owner and the staff member who created them. */
export default function CustomerDetailScreen() {
  const { id = "" } = useParams();
  const { isOwner, user } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const c = useItem<Customer>(`/customers/${id}`);
  const invoices = useList<Invoice>("/invoices", { customer_id: id, scope: isOwner ? "all" : "mine" });
  const [editing, setEditing] = useState(false);
  if (c.isPending) return <PageSkeleton />;
  if (c.isError) return <ErrorPanel error={c.error} retry={() => void c.refetch()} />;
  const cu = c.data;
  const canEdit = isOwner || cu.created_by === user?.id;
  return (
    <Page title={cu.name} back="/customers" meta={cu.tier === "vip" ? <VipBadge /> : undefined} actions={canEdit && !editing && <Button variant="secondary" onClick={() => setEditing(true)}>{t("common.edit")}</Button>}>
      <div className={s.split}>
        <Card title={t("customer.details")}>
          {editing ? (
            <CustomerForm existing={cu} onSaved={() => {
              setEditing(false);
              invalidate(qc, "/customers");
              toast({ message: t("customer.saved_toast", { name: cu.name }) });
            }} />
          ) : (
            <DefinitionList items={[
              [t("customer.phone"), cu.phone ? formatPhone(cu.phone) : (cu.phone_masked ?? "—")],
              ...(cu.contact_masked ? [] : ([[t("customer.email"), cu.email ?? "—"], [t("customer.address"), cu.address ?? "—"]] as [string, string][])),
              [t("customer.state"), stateName(cu.state_code)],
              [t("customer.consent"), `${tEnum("consent", cu.marketing_consent)}${cu.marketing_consent_at ? ` · ${formatDate(cu.marketing_consent_at)}` : ""}`],
              [t("customer.since"), formatDate(cu.created_at)],
            ]} />
          )}
          {cu.contact_masked && <p className={s.muted}>{t("customer.contact_hidden")}</p>}
        </Card>
        <Card title={isOwner ? t("customer.invoices") : t("customer.my_invoices")}>
          {invoices.items.length === 0 && !invoices.isPending ? (
            <EmptyState title={t("customer.no_invoices")} />
          ) : (
            <CardList>
              {invoices.items.map((i) => (
                <CardListItem key={i.id} to={`/invoices/${i.id}`} title={i.invoice_number} meta={formatDate(i.invoice_date)}
                  side={<><strong className="num">{formatPaise(i.total_paise)}</strong><InvoiceStatus inv={i} /></>} />
              ))}
            </CardList>
          )}
          {invoices.hasNextPage && <Button variant="secondary" onClick={() => void invoices.fetchNextPage()}>{t("list.load_more")}</Button>}
        </Card>
      </div>
    </Page>
  );
}
