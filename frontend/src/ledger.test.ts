import { expect, it } from "vitest";
import { combine, metrics, money, csv, vendors, type Line } from "./ledger";
const line: Line = {
  invoice: "P1",
  vendor: "North",
  sku: "m",
  po: "PO1",
  ordered: 5,
  received: 4,
  billed: 5,
  price: 1000,
  rate: 1000,
  total: 5000,
  expected: 4000,
  variance: 1000,
  issues: ["Short receipt"],
};
const rows = combine(
  { id: 2, created: "2026-01-01" },
  [line, { ...line, variance: -200 }, { ...line, issues: [], variance: 0 }],
  [
    {
      id: 0,
      vendor: "North",
      invoice: "P1",
      total: 10000,
      lines: [0, 1],
      duplicates: [],
      history: [],
      status: "Approved",
    },
    {
      id: 2,
      vendor: "North",
      invoice: "P2",
      total: 5000,
      lines: [2],
      duplicates: [],
      history: [],
      status: "Pending",
    },
  ],
);
it("counts grouped invoices and preserves original exceptions across decisions", () => {
  expect(metrics(rows)).toMatchObject({
    percent: "50%",
    flagged: 10000,
    potential: 1000,
  });
});
it("counts duplicate alerts without assigning unverified savings", () => {
  expect(
    metrics([{ ...rows[1], issues: ["Possible duplicate"] }]),
  ).toMatchObject({ percent: "0%", potential: 0 });
});
it("groups vendor history and measures flagged share", () => {
  expect(vendors(rows)[0]).toMatchObject({ spend: 15000, risk: 50 });
});
it("uses paise and Indian grouping", () =>
  expect(money(123456789)).toBe("₹12,34,567.89"));
it("protects formula cells and quotes", () =>
  expect(csv([["=A1", 'a"b', -1]])).toBe('"\'=A1","a""b","-1"'));
it("shows no rate on an empty workspace", () =>
  expect(metrics([]).percent).toBe("—"));
