import { useState } from "react";
import { useAuth } from "../../app/auth";
import { useDeviceLocation } from "../../app/hooks";
import { Page } from "../../app/Page";
import { AlertCard, Button, Card, RadioGroup, useToast } from "../../design/components";
import { t } from "../../i18n";
import { deviceLocation, setDeviceLocation } from "../../lib/device";
import s from "../screens.module.css";

/** Settings → This device (Phase 2, 14.3): the owner sets the location this phone or tablet sells from. */
export default function DeviceScreen() {
  const { isOwner } = useAuth();
  const toast = useToast();
  const [current, selling] = useDeviceLocation();
  const [choice, setChoice] = useState<string | null>(deviceLocation() ?? current);
  const saved = deviceLocation();
  return (
    <Page title={t("device.title")} back="/more">
      <Card>
        <p>{t("device.body")}</p>
        {!isOwner && <AlertCard tone="info"><p>{t("device.owner_only")}</p></AlertCard>}
        {selling.length === 0 ? (
          <p className={s.muted}>{t("device.no_locations")}</p>
        ) : (
          <RadioGroup label={t("device.location")} name="device-location" value={choice} onChange={(v) => isOwner && setChoice(v)}
            options={selling.map((l) => ({ value: l.id, label: `${l.name} (${l.code})`, disabled: !isOwner }))} />
        )}
        {isOwner && (
          <div className={s.actions}>
            <Button disabled={!choice || choice === saved} onClick={() => { setDeviceLocation(choice); toast({ message: t("device.saved_toast") }); }}>{t("common.save")}</Button>
            {saved && <Button variant="secondary" onClick={() => { setDeviceLocation(null); setChoice(null); }}>{t("device.clear")}</Button>}
          </div>
        )}
      </Card>
    </Page>
  );
}
