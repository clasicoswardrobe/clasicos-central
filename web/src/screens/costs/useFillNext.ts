import { useCallback } from "react";
import { api } from "../../api/client";
import type { FillPreview } from "../../api/types";
import { useToast } from "../../design/components";
import type { CostScope } from "./labels";

/**
 * After a method is saved, the sales that would get a cost are shown straight away (P-5). The
 * "saved" message goes inside that step, as a toast would cover its buttons on a phone. With no such sales, it is a
 * toast. If the check fails, the method is still saved and the product's page shows the same sales with a Fill button.
 */
export interface Filling {
  scope: CostScope;
  saved?: string;
}

export function useFillNext(open: (fill: Filling) => void) {
  const toast = useToast();
  return useCallback(async (scope: CostScope, saved: string) => {
    const p = await api.post<FillPreview>("/sku-costs/fill/preview", scope, { retries: 1 }).catch(() => null);
    if (p?.sales) open({ scope, saved });
    else toast({ message: saved });
  }, [open, toast]);
}
