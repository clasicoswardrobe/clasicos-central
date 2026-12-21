import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { MemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";
import { Button } from "./Button";
import { DataView } from "./DataView";
import { AlertCard, EmptyState, StatusChip } from "./display";
import { MoneyField, QuantityStepper, SegmentedControl, TextField } from "./fields";
import { ConfirmDialog } from "./overlay";

function setWidth(px: number) {
  window.matchMedia = vi.fn().mockImplementation((q: string) => {
    const min = Number(/min-width:\s*(\d+)px/.exec(q)?.[1] ?? 0);
    return { matches: px >= min, media: q, addEventListener: vi.fn(), removeEventListener: vi.fn() } as unknown as MediaQueryList;
  });
}

describe("Button", () => {
  it("is disabled and announces busy while loading", () => {
    render(<Button loading>Save</Button>);
    const b = screen.getByRole("button");
    expect(b).toBeDisabled();
    expect(b).toHaveAttribute("aria-busy", "true");
    expect(b).toHaveTextContent("Saving…");
  });
  it("defaults to type=button so it never submits a form by accident", () => {
    render(<Button>Go</Button>);
    expect(screen.getByRole("button")).toHaveAttribute("type", "button");
  });
});

describe("TextField", () => {
  it("links label, hint and error to the input", () => {
    render(<TextField label="Name" hint="Full name" error="Needed" />);
    const input = screen.getByLabelText("Name");
    expect(input).toHaveAttribute("aria-invalid", "true");
    expect(input).toHaveAccessibleDescription(/Full name/);
    expect(input).toHaveAccessibleDescription(/Needed/);
  });
});

describe("MoneyField", () => {
  function Harness({ onPaise }: { onPaise: (p: number | null) => void }) {
    const [v, setV] = useState<number | null>(null);
    return <MoneyField label="Price" value={v} onChange={(p) => { setV(p); onPaise(p); }} />;
  }
  it("turns typed rupees into whole paise", async () => {
    const seen = vi.fn();
    render(<Harness onPaise={seen} />);
    await userEvent.type(screen.getByLabelText("Price"), "1,050.29");
    expect(seen).toHaveBeenLastCalledWith(105029);
  });
  it("ignores characters that can't be money", async () => {
    const seen = vi.fn();
    render(<Harness onPaise={seen} />);
    await userEvent.type(screen.getByLabelText("Price"), "12a");
    expect(seen).toHaveBeenLastCalledWith(1200);
    expect(screen.getByLabelText("Price")).toHaveValue("12");
  });
});

describe("QuantityStepper", () => {
  function Harness({ unit }: { unit?: "piece" | "metre" }) {
    const [v, setV] = useState("1");
    return <QuantityStepper label="Qty" value={v} onChange={setV} unit={unit} max={3} />;
  }
  it("steps within its limits", async () => {
    render(<Harness />);
    const inc = screen.getByRole("button", { name: "Increase" });
    const dec = screen.getByRole("button", { name: "Decrease" });
    expect(dec).toBeDisabled();
    await userEvent.click(inc);
    await userEvent.click(inc);
    expect(screen.getByLabelText("Qty")).toHaveValue("3");
    expect(inc).toBeDisabled();
  });
  it("refuses decimals for pieces", async () => {
    render(<Harness />);
    const input = screen.getByLabelText("Qty");
    await userEvent.clear(input);
    await userEvent.type(input, "2.5");
    expect(input).toHaveValue("25");
  });
  it("takes metres to 3 places", async () => {
    render(<Harness unit="metre" />);
    const input = screen.getByLabelText("Qty");
    await userEvent.clear(input);
    await userEvent.type(input, "2.1255");
    expect(input).toHaveValue("2.125");
  });
});

describe("SegmentedControl", () => {
  it("moves with the arrow keys like a radio group", async () => {
    function H() {
      const [v, setV] = useState<"a" | "b" | "c">("a");
      return <SegmentedControl label="Pick" value={v} onChange={setV} options={[{ value: "a", label: "A" }, { value: "b", label: "B" }, { value: "c", label: "C" }]} />;
    }
    render(<H />);
    const a = screen.getByRole("radio", { name: "A" });
    a.focus();
    await userEvent.keyboard("{ArrowRight}");
    expect(screen.getByRole("radio", { name: "B" })).toHaveAttribute("aria-checked", "true");
    expect(screen.getByRole("radio", { name: "B" })).toHaveFocus();
    await userEvent.keyboard("{ArrowLeft}{ArrowLeft}");
    expect(screen.getByRole("radio", { name: "C" })).toHaveAttribute("aria-checked", "true");
  });
});

describe("ConfirmDialog", () => {
  it("runs the action and can be cancelled with Escape", async () => {
    const onConfirm = vi.fn();
    const onOpenChange = vi.fn();
    render(<ConfirmDialog open onOpenChange={onOpenChange} title="Cancel invoice?" confirmLabel="Yes, cancel" onConfirm={onConfirm} />);
    expect(screen.getByRole("dialog", { name: "Cancel invoice?" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Yes, cancel" }));
    expect(onConfirm).toHaveBeenCalledOnce();
    await userEvent.keyboard("{Escape}");
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });
});

describe("DataView", () => {
  const rows = [{ id: "1", sku: "KUR-1", qty: 3 }, { id: "2", sku: "KUR-2", qty: 0 }];
  const view = () => (
    <MemoryRouter>
      <DataView label="Stock" rows={rows} rowKey={(r) => r.id} href={(r) => `/v/${r.id}`}
        columns={[{ key: "sku", header: "SKU", cell: (r) => r.sku }, { key: "qty", header: "Qty", align: "right", cell: (r) => r.qty }]}
        card={(r) => ({ title: r.sku, side: r.qty })} />
    </MemoryRouter>
  );
  it("is a table on a desktop", () => {
    setWidth(1280);
    render(view());
    expect(screen.getByRole("table", { name: "Stock" })).toBeInTheDocument();
    expect(screen.getAllByRole("row")).toHaveLength(3);
  });
  it("is a card list on a phone, so nothing scrolls sideways", () => {
    setWidth(360);
    render(view());
    expect(screen.queryByRole("table")).toBeNull();
    expect(screen.getByRole("link", { name: /KUR-1/ })).toHaveAttribute("href", "/v/1");
  });
});

describe("display states", () => {
  it("renders empty, chip and alert states", () => {
    render(<><EmptyState title="Nothing here" /><StatusChip tone="danger">Out</StatusChip><AlertCard tone="warning" role="alert" title="Check">Body</AlertCard></>);
    expect(screen.getByText("Nothing here")).toBeInTheDocument();
    expect(screen.getByText("Out")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("CheckBody");
  });
});

describe("smoothPath", () => {
  it("passes through every point and stays within each segment's range", async () => {
    const { smoothPath } = await import("./AreaChart");
    const xs = [0, 10, 20, 30];
    const ys = [100, 100, 20, 100];
    const d = smoothPath(xs, ys);
    expect(d.startsWith("M0.0,100.0")).toBe(true);
    expect(d.endsWith("30.0,100.0")).toBe(true);
    // A flat stretch stays flat: no control point above or below it (no dip under zero on quiet hours)
    const firstCurve = d.split("C")[1]!.split(" ").map((p) => Number(p.split(",")[1]));
    expect(firstCurve.every((y) => y === 100)).toBe(true);
    expect(smoothPath([], [])).toBe("");
  });
});
