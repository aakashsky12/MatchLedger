import { useState } from "react";
import { Link } from "react-router-dom";
import {
  ResponsiveContainer,
  AreaChart,
  Area,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
  PieChart,
  Pie,
  Cell,
  BarChart,
  Bar,
} from "recharts";
import {
  ArrowUpRight,
  Files,
  ShieldCheck,
  TriangleAlert,
  IndianRupee,
  Plus,
  CalendarDays,
} from "lucide-react";
import {
  date,
  metrics,
  money,
  vendors,
  type Invoice,
  type User,
} from "./ledger";
import { Table, Empty } from "./workspace";
const tip = {
  background: "var(--panel)",
  border: "1px solid var(--line)",
  borderRadius: 10,
  color: "var(--ink)",
};
export default function Dashboard({
  rows,
  user,
}: {
  rows: Invoice[];
  user: User;
}) {
  const [batch, set] = useState(0);
  const list = batch ? rows.filter((r) => r.batch === batch) : rows;
  const { flags, percent, flagged, potential } = metrics(list);
  const recent = flags.filter((r) => r.status === "Pending");
  const vendorData = vendors(list).slice(0, 5);
  const bands = [
    { name: "Matched", value: list.length - flags.length, color: "#14b895" },
    {
      name: "Discrepancy",
      value: flags.filter((r) => !r.duplicates.length).length,
      color: "#f5ab44",
    },
    {
      name: "Duplicate risk",
      value: flags.filter((r) => r.duplicates.length).length,
      color: "#8475ef",
    },
  ];
  const trend = [...new Set(list.map((r) => r.batch))]
    .slice(0, 12)
    .reverse()
    .map((id) => ({
      name: "#" + id,
      Exceptions: flags.filter((r) => r.batch === id).length,
      Invoices: list.filter((r) => r.batch === id).length,
    }));
  const cards = [
    ["Total invoices", list.length, Files, "All imported records"],
    [
      "Match rate",
      percent,
      ShieldCheck,
      list.length - flags.length + " clear invoices",
    ],
    [
      "Flagged amount",
      money(flagged),
      TriangleAlert,
      flags.length + " flagged invoices",
    ],
    [
      "Potential savings",
      money(potential),
      IndianRupee,
      "Positive flagged variances",
    ],
  ] as const;
  return (
    <>
      <div className="row">
        <div>
          <h1>Reconciliation overview</h1>
          <p>
            {rows.length
              ? "Latest import · " + date(rows[0].date)
              : "Your accounts payable workspace"}
          </p>
        </div>
        <div className="flex gap-3 flex-wrap">
          {!!rows.length && (
            <label className="batch">
              <CalendarDays />
              <select
                aria-label="Reporting batch"
                value={batch}
                onChange={(e) => set(+e.target.value)}
              >
                <option value={0}>All batches</option>
                {[...new Set(rows.map((r) => r.batch))].map((id) => (
                  <option key={id} value={id}>
                    Batch {id}
                  </option>
                ))}
              </select>
            </label>
          )}
          <Link className="btn primary" to="/upload">
            <Plus />
            {user.role === "admin" ? "New import" : "Extract PDF"}
          </Link>
        </div>
      </div>
      {!list.length ? (
        <div className="panel onboarding">
          <Files />
          <h2>Start with a three-way match</h2>
          <p>
            {user.role === "admin"
              ? "Try the sample CSV or upload your own purchase orders, goods receipts and invoices."
              : "Your administrator can import the first batch."}
          </p>
          <Link className="btn" to="/upload">
            Open upload →
          </Link>
        </div>
      ) : (
        <>
          <div className="grid stats gap-4 sm:grid-cols-2 xl:grid-cols-4">
            {cards.map(([title, value, Icon, sub], i) => (
              <section key={title} className={"panel stat n" + i}>
                <div className="row">
                  {title}
                  <span>
                    <Icon />
                  </span>
                </div>
                <b>{value}</b>
                <small>{sub}</small>
              </section>
            ))}
          </div>
          <div className="charts">
            <section className="panel">
              <div className="row">
                <h2>Match activity</h2>
                <small>
                  {trend.length === 1
                    ? "One batch"
                    : "Last " + trend.length + " batches"}
                </small>
              </div>
              {trend.length === 1 ? (
                <div className="single">
                  <p>
                    Batch {list[0].batch} · {date(list[0].date)}
                  </p>
                  {[
                    ["Invoices", list.length],
                    ["Matched", list.length - flags.length],
                    ["Exceptions", flags.length],
                  ].map(([label, count], i) => (
                    <div key={label}>
                      <div className="row">
                        {label}
                        <strong>{count}</strong>
                      </div>
                      <div className="track">
                        <div
                          style={{
                            background: ["#7865ed", "#14b895", "#f5ab44"][i],
                            width: (Number(count) * 100) / list.length + "%",
                          }}
                        />
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <>
                  <div className="legend">
                    <span>Invoices</span>
                    <span>Exceptions</span>
                  </div>
                  <div className="graph">
                    <ResponsiveContainer>
                      <AreaChart
                        data={trend}
                        margin={{ right: 18, top: 12, left: -24 }}
                      >
                        <defs>
                          <linearGradient id="wash" x1="0" x2="0" y1="0" y2="1">
                            <stop stopColor="#6858eb" stopOpacity=".24" />
                            <stop
                              offset="100%"
                              stopColor="#6858eb"
                              stopOpacity="0"
                            />
                          </linearGradient>
                        </defs>
                        <CartesianGrid
                          vertical={false}
                          stroke="var(--line)"
                          strokeDasharray="4 4"
                        />
                        <XAxis
                          dataKey="name"
                          tickLine={false}
                          axisLine={false}
                        />
                        <YAxis
                          allowDecimals={false}
                          tickLine={false}
                          axisLine={false}
                        />
                        <Tooltip contentStyle={tip} />
                        <Area
                          isAnimationActive={false}
                          dataKey="Invoices"
                          stroke="#7865ed"
                          strokeWidth={2.5}
                          fill="url(#wash)"
                          dot={{ r: 4 }}
                        />
                        <Area
                          isAnimationActive={false}
                          dataKey="Exceptions"
                          stroke="#ed9b29"
                          strokeWidth={2.5}
                          fill="none"
                          dot={{ r: 4 }}
                        />
                      </AreaChart>
                    </ResponsiveContainer>
                  </div>
                </>
              )}
              <p className="sr-only">
                {trend
                  .map(
                    (t) =>
                      t.name +
                      " " +
                      t.Invoices +
                      " invoices " +
                      t.Exceptions +
                      " exceptions",
                  )
                  .join(", ")}
              </p>
            </section>
            <section className="panel">
              <h2>Match breakdown</h2>
              <div className="donut">
                <ResponsiveContainer>
                  <PieChart>
                    <Pie
                      isAnimationActive={false}
                      data={bands}
                      dataKey="value"
                      innerRadius="72%"
                      outerRadius="94%"
                      startAngle={90}
                      endAngle={-270}
                      paddingAngle={2}
                      stroke="none"
                    >
                      {bands.map((b) => (
                        <Cell key={b.name} fill={b.color} />
                      ))}
                    </Pie>
                    <Tooltip contentStyle={tip} />
                  </PieChart>
                </ResponsiveContainer>
                <b>{percent}</b>
              </div>
              {bands.map((b) => (
                <div className="slice" key={b.name}>
                  <i style={{ background: b.color }} />
                  {b.name}
                  <strong>{b.value}</strong>
                </div>
              ))}
            </section>
          </div>
          <section className="panel flush">
            <div className="row pad">
              <h2>Recent exceptions</h2>
              <Link
                className="link"
                to={
                  "/invoices?filter=Flagged" + (batch ? "&batch=" + batch : "")
                }
              >
                View flagged <ArrowUpRight />
              </Link>
            </div>
            {recent.length ? (
              <Table rows={recent.slice(0, 5)} />
            ) : (
              <Empty text="All exceptions reviewed" />
            )}
          </section>
          <section className="panel">
            <div className="row">
              <h2>Spend by vendor</h2>
              <Link className="link" to="/vendors">
                All vendors →
              </Link>
            </div>
            <p>Top suppliers by amount billed</p>
            <div className="graph">
              <ResponsiveContainer>
                <BarChart data={vendorData} layout="vertical">
                  <XAxis type="number" hide />
                  <YAxis
                    width={115}
                    type="category"
                    dataKey="name"
                    tickFormatter={(s) => String(s).slice(0, 15)}
                    tickLine={false}
                    axisLine={false}
                  />
                  <Tooltip
                    contentStyle={tip}
                    formatter={(v) => money(Number(v))}
                  />
                  <Bar
                    isAnimationActive={false}
                    name="Billed"
                    dataKey="spend"
                    barSize={16}
                    radius={[0, 5, 5, 0]}
                    fill="#7967ed"
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
            <p className="sr-only">
              {vendorData.map((v) => v.name + " " + money(v.spend)).join(", ")}
            </p>
          </section>
          <small>
            Figures include repeat imports. Potential savings exclude negative
            variances and are estimates before tax, not recovered funds.
          </small>
        </>
      )}
    </>
  );
}
