import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { RangePicker } from "./DateRangePicker";

const start = new Date(2026, 11, 1, 8, 0);

function StatefulPicker() {
  const [range, setRange] = useState<{ start: Date; end: Date | null }>({ start, end: null });
  return (
    <RangePicker
      preset="custom"
      start={range.start}
      end={range.end}
      onChange={(p) => setRange((r) => ({ start: p.start ?? r.start, end: p.end === undefined ? r.end : p.end }))}
    />
  );
}

describe("RangePicker", () => {
  it("doesn't throw when the start date is cleared", () => {
    render(<StatefulPicker />);

    expect(() => fireEvent.change(screen.getByLabelText("Start"), { target: { value: "" } })).not.toThrow();
  });

  it("doesn't call onChange when the start date is cleared", () => {
    const onChange = vi.fn();
    render(<RangePicker preset="custom" start={start} end={null} onChange={onChange} />);

    fireEvent.change(screen.getByLabelText("Start"), { target: { value: "" } });

    expect(onChange).not.toHaveBeenCalled();
  });
});
