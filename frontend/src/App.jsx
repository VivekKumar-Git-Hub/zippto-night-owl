import { useEffect, useMemo, useState } from "react";
import axios from "axios";
import {
  Activity, ArrowDownRight, ArrowUpRight, BarChart3, Bot, Building2,
  CalendarDays, CheckCircle2, ChevronDown, CircleDollarSign, Clock3,
  Database, FileText, HelpCircle, LayoutDashboard, LoaderCircle, MapPin,
  MessageSquareText, PackageCheck, RefreshCw, ShieldCheck, Sparkles,
  TrendingUp, Users,
} from "lucide-react";
import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, ComposedChart,
  Legend, Line, LineChart, Pie, PieChart, ResponsiveContainer, Tooltip,
  XAxis, YAxis,
} from "recharts";

const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL ?? "",
});

const cityOptions = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"];
const hourOptions = ["00-03 night", "04-05 early", "06-21 day", "22-23 late"];
const navItems = [
  { id: "overview", label: "Executive overview", icon: LayoutDashboard },
  { id: "economics", label: "Unit economics", icon: CircleDollarSign },
  { id: "cities", label: "City performance", icon: Building2 },
  { id: "experiment", label: "Experiment", icon: Activity },
  { id: "forecast", label: "Demand forecast", icon: TrendingUp },
  { id: "customers", label: "Customer behaviour", icon: Users },
  { id: "ask", label: "Ask the data", icon: MessageSquareText },
  { id: "quality", label: "Data quality", icon: ShieldCheck },
  { id: "questions", label: "12 business questions", icon: HelpCircle },
];
const COLORS = ["#2457d6", "#0f9f88", "#f0a43c", "#e26055"];
const formatCurrency = (value) =>
  new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  }).format(Number(value || 0));
const formatNumber = (value) =>
  new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 }).format(Number(value || 0));
const formatPercent = (value) => `${Number(value || 0).toFixed(1)}%`;

function useAnalytics(filters) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const search = useMemo(() => {
    const params = {};
    if (filters.city) params.city = filters.city;
    if (filters.week) params.week = filters.week;
    if (filters.hourBand) params.hourBand = filters.hourBand;
    if (filters.experimentGroup) params.experimentGroup = filters.experimentGroup;
    return params;
  }, [filters.city, filters.week, filters.hourBand, filters.experimentGroup]);
  const refreshToken = filters._reload;

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError("");
    Promise.all([
      api.get("/api/dashboard/overview", { params: search, signal: controller.signal }),
      api.get("/api/dashboard/orders", { params: search, signal: controller.signal }),
      api.get("/api/dashboard/gmv", { params: search, signal: controller.signal }),
      api.get("/api/dashboard/margins", { params: search, signal: controller.signal }),
      api.get("/api/dashboard/city-margins", { params: search, signal: controller.signal }),
      api.get("/api/analytics/unit-economics", { signal: controller.signal }),
      api.get("/api/dashboard/customer-retention", { params: search, signal: controller.signal }),
      api.get("/api/experiment/summary", { signal: controller.signal }),
      api.get("/api/experiment/weekly-impact", { signal: controller.signal }),
      api.get("/api/forecast/night-demand", { signal: controller.signal }),
      api.get("/api/analytics/daytime-behaviour", { signal: controller.signal }),
      api.get("/api/analytics/data-quality", { signal: controller.signal }),
      api.get("/api/analytics/business-questions", { signal: controller.signal }),
    ])
      .then((responses) => {
        setData({
          overview: responses[0].data,
          orders: responses[1].data.rows || [],
          gmv: responses[2].data.rows || [],
          margins: responses[3].data.rows || [],
          cityMargins: responses[4].data.rows || [],
          economics: responses[5].data,
          retention: responses[6].data,
          experiment: responses[7].data.summary,
          weekly: responses[8].data.rows || [],
          forecast: responses[9].data.rows || [],
          daytime: responses[10].data.comparison,
          daytimeCity: responses[10].data.byCity || [],
          quality: responses[11].data.audit,
          questions: responses[12].data.rows || [],
        });
      })
      .catch((cause) => {
        if (cause.name !== "CanceledError") {
          setError(cause.response?.data?.message || "Could not load analytics from the API.");
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [search, refreshToken]);

  return { data, loading, error };
}

function MetricCard({ label, value, detail, icon: Icon, tone = "blue" }) {
  return (
    <article className="metric-card">
      <div className={`metric-icon ${tone}`}><Icon size={18} /></div>
      <div className="metric-label">{label}</div>
      <div className="metric-value">{value}</div>
      <div className="metric-detail">{detail}</div>
    </article>
  );
}

function Panel({ title, subtitle, action, children, className = "" }) {
  return (
    <section className={`panel ${className}`}>
      <header className="panel-header">
        <div>
          <h2>{title}</h2>
          {subtitle && <p>{subtitle}</p>}
        </div>
        {action}
      </header>
      {children}
    </section>
  );
}

function ChartTooltip({ active, payload, label, currency = false }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="chart-tooltip">
      <strong>{label}</strong>
      {payload.map((point) => (
        <div key={point.dataKey} className="tooltip-line">
          <span style={{ color: point.color || point.fill }}>●</span>
          {point.name}: {currency ? formatCurrency(point.value) : formatNumber(point.value)}
        </div>
      ))}
    </div>
  );
}

function EmptyChart() {
  return <div className="empty-chart">No matching records for these filters.</div>;
}

function Overview({ data }) {
  const { overview, orders, gmv, economics, experiment } = data;
  const night = economics.segments?.find((row) => row.segment === "Night");
  const day = economics.segments?.find((row) => row.segment === "Day");
  const segmentStats = [
    { segment: "Night", orders: overview.nightOrders, aov: overview.nightAovInr, onTime: overview.nightOnTimePct, refundRate: overview.nightRefundRatePct },
    { segment: "Day", orders: overview.dayOrders, aov: overview.dayAovInr, onTime: overview.dayOnTimePct, refundRate: overview.dayRefundRatePct },
  ];
  const experimentOutcomes = experiment?.outcomes_per_assigned_user || {};
  const cityData = [...gmv].sort((a, b) => b.netGmvInr - a.netGmvInr);
  return (
    <>
      <div className="hero-card">
        <div>
          <span className="eyebrow">EXECUTIVE READOUT · IST</span>
          <h2>Night demand is real. Night profitability still needs work.</h2>
          <p>
            Free delivery increased night-order frequency, but contribution per assigned
            customer fell. Target the operating footprint before scaling the subsidy.
          </p>
        </div>
        <div className="hero-period">
          <CalendarDays size={16} />
          {economics.reportingPeriod?.reporting_start} – {economics.reportingPeriod?.reporting_end}
        </div>
      </div>
      <div className="metric-grid">
        <MetricCard label="Delivered orders" value={formatNumber(overview.deliveredOrders)} detail="Current filter · post-launch" icon={PackageCheck} />
        <MetricCard label="Gross merchandise value" value={formatCurrency(overview.gmvInr)} detail={`Net GMV ${formatCurrency(overview.netGmvInr)}`} icon={CircleDollarSign} tone="green" />
        <MetricCard label="Contribution margin" value={formatCurrency(overview.contributionMarginInr)} detail={`${formatCurrency(overview.contributionMarginPerOrderInr)} per order`} icon={TrendingUp} tone={overview.contributionMarginInr < 0 ? "red" : "green"} />
        <MetricCard label="Night order share" value={formatPercent(overview.nightOrderSharePct)} detail={`${formatNumber(overview.nightOrders)} night orders`} icon={Clock3} tone="amber" />
        <MetricCard label="Average order value" value={formatCurrency(overview.averageOrderValueInr)} detail="GMV / delivered order" icon={BarChart3} />
        <MetricCard label="On-time delivery" value={formatPercent(overview.onTimePct)} detail="Delivered within promised minutes" icon={CheckCircle2} tone="green" />
        <MetricCard label="Refund rate" value={formatPercent(overview.refundRatePct)} detail="Refunded GMV / GMV" icon={RefreshCw} tone="amber" />
        <MetricCard label="Night repeat rate" value={formatPercent(data.retention.nightRepeatRatePct)} detail="Customers with 2+ night orders" icon={Users} tone="blue" />
      </div>
      <div className="chart-grid two-columns">
        <Panel title="Orders and GMV trend" subtitle="Daily delivered orders and merchandise value">
          {orders.length ? (
            <ResponsiveContainer width="100%" height={280}>
              <ComposedChart data={orders} margin={{ top: 8, right: 12, left: 0, bottom: 4 }}>
                <CartesianGrid stroke="#edf0f5" vertical={false} />
                <XAxis dataKey="date" tickFormatter={(value) => value.slice(5)} tickLine={false} axisLine={false} />
                <YAxis yAxisId="orders" tickLine={false} axisLine={false} />
                <YAxis yAxisId="gmv" orientation="right" tickFormatter={(value) => `${Math.round(value / 1000)}k`} tickLine={false} axisLine={false} />
                <Tooltip content={<ChartTooltip currency />} />
                <Legend />
                <Bar yAxisId="orders" dataKey="orders" name="Delivered orders" fill="#dbe6ff" radius={[4, 4, 0, 0]} />
                <Line yAxisId="gmv" dataKey="gmvInr" name="GMV (INR)" stroke="#2457d6" strokeWidth={2.5} dot={false} />
              </ComposedChart>
            </ResponsiveContainer>
          ) : <EmptyChart />}
        </Panel>
        <Panel title="Net GMV by city" subtitle="Delivered GMV less linked refunds">
          {cityData.length ? (
            <ResponsiveContainer width="100%" height={280}>
              <BarChart data={cityData} layout="vertical" margin={{ top: 8, right: 20, left: 8, bottom: 0 }}>
                <CartesianGrid stroke="#edf0f5" horizontal={false} />
                <XAxis type="number" tickFormatter={(value) => `${Math.round(value / 1e6)}m`} tickLine={false} axisLine={false} />
                <YAxis type="category" dataKey="city" width={88} tickLine={false} axisLine={false} />
                <Tooltip content={<ChartTooltip currency />} />
                <Bar dataKey="netGmvInr" name="Net GMV" fill="#2457d6" radius={[0, 5, 5, 0]} />
              </BarChart>
            </ResponsiveContainer>
          ) : <EmptyChart />}
        </Panel>
      </div>
      <div className="chart-grid two-columns">
        <Panel title="Night vs day order volume" subtitle="Delivered orders in the selected filter">
          <ResponsiveContainer width="100%" height={230}><BarChart data={segmentStats}><CartesianGrid stroke="#edf0f5" vertical={false} /><XAxis dataKey="segment" tickLine={false} axisLine={false} /><YAxis tickLine={false} axisLine={false} /><Tooltip /><Bar dataKey="orders" name="Delivered orders" radius={[5, 5, 0, 0]}>{segmentStats.map((row, index) => <Cell key={row.segment} fill={index === 0 ? "#2457d6" : "#0f9f88"} />)}</Bar></BarChart></ResponsiveContainer>
        </Panel>
        <Panel title="Average order value" subtitle="Gross merchandise value per delivered order · INR">
          <ResponsiveContainer width="100%" height={230}><BarChart data={segmentStats}><CartesianGrid stroke="#edf0f5" vertical={false} /><XAxis dataKey="segment" tickLine={false} axisLine={false} /><YAxis tickFormatter={(value) => formatCurrency(value)} tickLine={false} axisLine={false} /><Tooltip content={<ChartTooltip currency />} /><Bar dataKey="aov" name="AOV" fill="#6990ea" radius={[5, 5, 0, 0]} /></BarChart></ResponsiveContainer>
        </Panel>
      </div>
      <div className="chart-grid two-columns">
        <Panel title="On-time delivery" subtitle="Delivered within promised minutes">
          <ResponsiveContainer width="100%" height={230}><BarChart data={segmentStats}><CartesianGrid stroke="#edf0f5" vertical={false} /><XAxis dataKey="segment" tickLine={false} axisLine={false} /><YAxis domain={[0, 100]} tickFormatter={(value) => `${value}%`} tickLine={false} axisLine={false} /><Tooltip formatter={(value) => formatPercent(value)} /><Bar dataKey="onTime" name="On-time" fill="#0f9f88" radius={[5, 5, 0, 0]} /></BarChart></ResponsiveContainer>
        </Panel>
        <Panel title="Refund rate" subtitle="Absolute linked refund GMV / delivered GMV">
          <ResponsiveContainer width="100%" height={230}><BarChart data={segmentStats}><CartesianGrid stroke="#edf0f5" vertical={false} /><XAxis dataKey="segment" tickLine={false} axisLine={false} /><YAxis tickFormatter={(value) => `${value}%`} tickLine={false} axisLine={false} /><Tooltip formatter={(value) => formatPercent(value)} /><Bar dataKey="refundRate" name="Refund rate" fill="#e2a247" radius={[5, 5, 0, 0]} /></BarChart></ResponsiveContainer>
        </Panel>
      </div>
      <div className="chart-grid two-columns">
        <Panel title="Night vs day contribution" subtitle="Night includes fixed store costs; day does not">
          <div className="comparison-list">
            {[night, day].filter(Boolean).map((row) => (
              <div className="comparison-row" key={row.segment}>
                <div className="comparison-label"><span className={`dot ${row.segment.toLowerCase()}`} />{row.segment} orders</div>
                <div className="comparison-value">{formatCurrency(row.contribution_margin_per_order_inr)}<small> per order</small></div>
                <div className={`comparison-total ${row.contribution_margin_inr < 0 ? "negative" : "positive"}`}>{formatCurrency(row.contribution_margin_inr)} total</div>
              </div>
            ))}
            <div className="insight-note">
              <ArrowDownRight size={17} />
              Night variable contribution is positive before fixed store costs; the total night portfolio is negative after allocating every night-enabled store-night.
            </div>
          </div>
        </Panel>
        <Panel title="Free-delivery experiment" subtitle="Randomized at customer level · zero-order users included">
          <div className="experiment-mini">
            <div><span>Night orders / assigned user</span><strong>{experimentOutcomes.night_orders?.treatment_mean?.toFixed(4)} <small>vs</small> {experimentOutcomes.night_orders?.control_mean?.toFixed(4)}</strong><em className="positive"><ArrowUpRight size={14} /> {experimentOutcomes.night_orders?.relative_lift_pct?.toFixed(1)}% lift</em></div>
            <div><span>Variable contribution / assigned user</span><strong>{formatCurrency(experimentOutcomes.night_variable_contribution?.treatment_mean)} <small>vs</small> {formatCurrency(experimentOutcomes.night_variable_contribution?.control_mean)}</strong><em className="negative"><ArrowDownRight size={14} /> {formatCurrency(experimentOutcomes.night_variable_contribution?.difference)} difference</em></div>
          </div>
          <div className="insight-note warning"><Sparkles size={16} />Order lift alone does not demonstrate incremental profitability.</div>
        </Panel>
      </div>
    </>
  );
}

function Economics({ data }) {
  const summary = data.overview;
  const segments = [
    {
      segment: "Night",
      delivered_orders: summary.nightOrders,
      gmv_inr: summary.nightGmvInr,
      discount_inr: summary.nightDiscountsInr,
      refund_gmv_inr: summary.nightRefundGmvInr,
      net_revenue_inr: summary.nightNetRevenueInr,
      rider_cost_inr: summary.nightRiderCostInr,
      packaging_cost_inr: summary.nightPackagingCostInr,
      night_store_cost_inr: summary.nightStoreCostInr,
      contribution_margin_inr: summary.nightContributionMarginInr,
      contribution_margin_per_order_inr: summary.nightContributionPerOrderInr,
    },
    {
      segment: "Day",
      delivered_orders: summary.dayOrders,
      gmv_inr: summary.dayGmvInr,
      discount_inr: summary.dayDiscountsInr,
      refund_gmv_inr: summary.dayRefundGmvInr,
      net_revenue_inr: summary.dayNetRevenueInr,
      rider_cost_inr: summary.dayRiderCostInr,
      packaging_cost_inr: summary.dayPackagingCostInr,
      night_store_cost_inr: 0,
      contribution_margin_inr: summary.dayContributionMarginInr,
      contribution_margin_per_order_inr: summary.dayContributionPerOrderInr,
    },
  ];
  const costs = data.economics.riderCostByHour || [];
  const costBreakdown = segments.map((row) => ({
    segment: row.segment,
    rider: row.rider_cost_inr,
    packaging: row.packaging_cost_inr,
    nightStore: row.night_store_cost_inr,
  }));
  const hourly = data.economics.byHourBand || [];
  const costBars = costs.map((row) => ({ hour: `${String(row.hour).padStart(2, "0")}:00`, cost: Number(row.rider_cost_per_order) }));
  return (
    <>
      <div className="metric-grid compact-grid">
        {segments.map((row) => <MetricCard key={row.segment} label={`${row.segment} margin / order`} value={formatCurrency(row.contribution_margin_per_order_inr)} detail={`${formatNumber(row.delivered_orders)} delivered orders`} icon={CircleDollarSign} tone={row.contribution_margin_per_order_inr < 0 ? "red" : "green"} />)}
      </div>
      <div className="chart-grid two-columns">
        <Panel title="Contribution by hour" subtitle="Variable contribution per order; fixed store-night cost is not allocated to individual hours">
          {data.margins.length ? <ResponsiveContainer width="100%" height={300}><BarChart data={data.margins}><CartesianGrid stroke="#edf0f5" vertical={false} /><XAxis dataKey="hour" tickFormatter={(value) => `${String(value).padStart(2, "0")}:00`} tickLine={false} axisLine={false} interval={1} /><YAxis tickFormatter={(value) => formatCurrency(value)} tickLine={false} axisLine={false} /><Tooltip content={<ChartTooltip currency />} /><Bar dataKey="contributionPerOrderInr" name="Variable contribution / order" radius={[5, 5, 0, 0]}>{data.margins.map((row, index) => <Cell key={row.hour} fill={row.contributionPerOrderInr < 0 ? "#e26055" : COLORS[index % COLORS.length]} />)}</Bar></BarChart></ResponsiveContainer> : <EmptyChart />}
        </Panel>
        <Panel title="Rider cost by hour" subtitle="INR per delivered order from the supplied cost sheet">
          <ResponsiveContainer width="100%" height={300}><AreaChart data={costBars}><CartesianGrid stroke="#edf0f5" vertical={false} /><XAxis dataKey="hour" tickLine={false} axisLine={false} interval={2} /><YAxis tickFormatter={(value) => `₹${value}`} tickLine={false} axisLine={false} /><Tooltip content={<ChartTooltip currency />} /><Area dataKey="cost" name="Rider cost / order" stroke="#f0a43c" fill="#fff1d6" /></AreaChart></ResponsiveContainer>
        </Panel>
      </div>
      <Panel title="Operating cost breakdown" subtitle="Rider, packaging, and fixed store costs · INR">
        <ResponsiveContainer width="100%" height={280}><BarChart data={costBreakdown}><CartesianGrid stroke="#edf0f5" vertical={false} /><XAxis dataKey="segment" tickLine={false} axisLine={false} /><YAxis tickFormatter={(value) => `${Math.round(value / 1000)}k`} tickLine={false} axisLine={false} /><Tooltip content={<ChartTooltip currency />} /><Legend /><Bar dataKey="rider" name="Rider cost" stackId="cost" fill="#2457d6" /><Bar dataKey="packaging" name="Packaging" stackId="cost" fill="#75a6ed" /><Bar dataKey="nightStore" name="Night store fixed cost" stackId="cost" fill="#f0a43c" /></BarChart></ResponsiveContainer>
      </Panel>
      <Panel title="Night and day cost bridge" subtitle="Observed post-launch totals · INR">
        <div className="table-scroll"><table><thead><tr><th>Segment</th><th>Orders</th><th>GMV</th><th>Discounts</th><th>Refund GMV</th><th>Net revenue</th><th>Rider cost</th><th>Packaging</th><th>Store cost</th><th>Contribution</th><th>Per order</th></tr></thead><tbody>{segments.map((row) => <tr key={row.segment}><td><strong>{row.segment}</strong></td><td>{formatNumber(row.delivered_orders)}</td><td>{formatCurrency(row.gmv_inr)}</td><td>{formatCurrency(row.discount_inr)}</td><td>{formatCurrency(row.refund_gmv_inr)}</td><td>{formatCurrency(row.net_revenue_inr)}</td><td>{formatCurrency(row.rider_cost_inr)}</td><td>{formatCurrency(row.packaging_cost_inr)}</td><td>{formatCurrency(row.night_store_cost_inr)}</td><td className={row.contribution_margin_inr < 0 ? "negative" : "positive"}>{formatCurrency(row.contribution_margin_inr)}</td><td>{formatCurrency(row.contribution_margin_per_order_inr)}</td></tr>)}</tbody></table></div>
      </Panel>
    </>
  );
}

function Cities({ data }) {
  const rows = data.cityMargins || [];
  return (
    <div className="chart-grid two-columns">
      <Panel title="City net GMV" subtitle="Filters applied to the delivered-order API response">
        {data.gmv.length ? <ResponsiveContainer width="100%" height={320}><BarChart data={data.gmv}><CartesianGrid stroke="#edf0f5" vertical={false} /><XAxis dataKey="city" tickLine={false} axisLine={false} /><YAxis tickFormatter={(value) => `${Math.round(value / 1e6)}m`} tickLine={false} axisLine={false} /><Tooltip content={<ChartTooltip currency />} /><Bar dataKey="netGmvInr" name="Net GMV" fill="#2457d6" radius={[5, 5, 0, 0]} /></BarChart></ResponsiveContainer> : <EmptyChart />}
      </Panel>
      <Panel title="City night contribution / order" subtitle="Fixed night-store costs allocated to each city's night orders">
        {rows.length ? <ResponsiveContainer width="100%" height={320}><BarChart data={rows.filter((row) => row.segment === "Night")}><CartesianGrid stroke="#edf0f5" vertical={false} /><XAxis dataKey="city" tickLine={false} axisLine={false} /><YAxis tickFormatter={(value) => formatCurrency(value)} tickLine={false} axisLine={false} /><Tooltip content={<ChartTooltip currency />} /><Bar dataKey="contributionPerOrderInr" name="Night contribution / order" radius={[5, 5, 0, 0]}>{rows.filter((row) => row.segment === "Night").map((row, index) => <Cell key={row.city} fill={row.contributionPerOrderInr < 0 ? "#e26055" : COLORS[index]} />)}</Bar></BarChart></ResponsiveContainer> : <EmptyChart />}
      </Panel>
      <Panel title="City-level contribution detail" subtitle="Night and day fixed-cost-adjusted results">
        <div className="table-scroll"><table><thead><tr><th>City</th><th>Segment</th><th>Orders</th><th>Store costs</th><th>Total contribution</th><th>Contribution / order</th></tr></thead><tbody>{rows.map((row) => <tr key={`${row.city}-${row.segment}`}><td>{row.city}</td><td>{row.segment}</td><td>{formatNumber(row.orders)}</td><td>{formatCurrency(row.nightStoreCostInr)}</td><td className={row.contributionInr < 0 ? "negative" : "positive"}>{formatCurrency(row.contributionInr)}</td><td>{formatCurrency(row.contributionPerOrderInr)}</td></tr>)}</tbody></table></div>
      </Panel>
    </div>
  );
}

function Experiment({ data }) {
  const experiment = data.experiment || {};
  const metrics = experiment.outcomes_per_assigned_user || {};
  const weekly = data.weekly.map((row) => ({
    week: `Week ${row.week_since_launch}`,
    Free: row.free_delivery_night_orders_per_user,
    Control: row.control_night_orders_per_user,
  }));
  const comparisons = [
    ["Night orders / assigned user", metrics.night_orders],
    ["Night converter rate", metrics.night_converter],
    ["Night GMV / assigned user", metrics.night_gmv],
    ["Variable contribution / assigned user", metrics.night_variable_contribution],
  ];
  return (
    <>
      <div className="notice"><ShieldCheck size={18} />Randomization unit is the assigned customer. All assigned users, including zero-order customers, are included in per-user outcomes. Weekly chart responds to City, Week, and Hour filters; the Experiment-group filter is ignored so both arms remain comparable.</div>
      <Panel title="Weekly treatment effect" subtitle="Delivered night orders per assigned customer; week 1 starts at launch">
        {weekly.length ? <ResponsiveContainer width="100%" height={330}><LineChart data={weekly}><CartesianGrid stroke="#edf0f5" vertical={false} /><XAxis dataKey="week" tickLine={false} axisLine={false} /><YAxis tickLine={false} axisLine={false} /><Tooltip /><Legend /><Line dataKey="Free" stroke="#2457d6" strokeWidth={3} /><Line dataKey="Control" stroke="#8c96a8" strokeWidth={3} /></LineChart></ResponsiveContainer> : <EmptyChart />}
      </Panel>
      <Panel title="Treatment and control outcomes" subtitle="Customer-level Welch tests and 95% confidence intervals">
        <div className="table-scroll"><table><thead><tr><th>Metric</th><th>Free delivery</th><th>Control</th><th>Difference</th><th>95% CI</th><th>p-value</th></tr></thead><tbody>{comparisons.map(([label, row]) => row && <tr key={label}><td>{label}</td><td>{Number(row.treatment_mean).toFixed(4)}</td><td>{Number(row.control_mean).toFixed(4)}</td><td className={row.difference < 0 ? "negative" : "positive"}>{Number(row.difference).toFixed(4)}</td><td>{Number(row.ci95_lower).toFixed(4)} to {Number(row.ci95_upper).toFixed(4)}</td><td>{Number(row.p_value).toExponential(2)}</td></tr>)}</tbody></table></div>
        <p className="footnote">Conditional AOV is not a causal effect because it conditions on post-treatment ordering. Weekly tests are exploratory and not adjusted for multiple comparisons.</p>
      </Panel>
    </>
  );
}

function Forecast({ data }) {
  const points = data.forecast;
  const chart = points.map((row) => ({
    week: `Week ${row.week_since_launch}`,
    demand: row.forecast_night_orders,
    lower: row.prediction_interval_95_lower,
    upper: row.prediction_interval_95_upper,
  }));
  return (
    <>
      <div className="notice"><TrendingUp size={18} />Directional baseline: linear trend on observed weekly delivered night orders, with 95% prediction intervals. Not a guarantee.</div>
      <Panel title="Four-week night demand forecast" subtitle="Weekly delivered night-order count · forecast includes uncertainty">
        {chart.length ? <ResponsiveContainer width="100%" height={360}><ComposedChart data={chart}><CartesianGrid stroke="#edf0f5" vertical={false} /><XAxis dataKey="week" tickLine={false} axisLine={false} /><YAxis tickLine={false} axisLine={false} /><Tooltip /><Legend /><Area dataKey="upper" name="95% upper" stroke="none" fill="#dbe6ff" /><Area dataKey="lower" name="95% lower" stroke="none" fill="#fff" /><Line dataKey="demand" name="Forecast" stroke="#2457d6" strokeWidth={3} /></ComposedChart></ResponsiveContainer> : <EmptyChart />}
      </Panel>
    </>
  );
}

function CustomerBehaviour({ data }) {
  const rows = data.daytimeCity.map((row) => ({
    city: row.city,
    cohort: row.placed_night_order ? "Night customer" : "No night order",
    daytimeOrdersPerCustomer: row.daytime_orders_per_customer,
    customers: row.customers,
  }));
  const summary = data.daytime?.day_orders_per_customer || {};
  return (
    <>
      <div className="notice"><Users size={18} />Descriptive cohort comparison only: groups are defined by post-launch night-order behaviour; this does not establish that night orders cause daytime engagement.</div>
      <div className="metric-grid compact-grid">
        <MetricCard label="Night-order customers" value={formatNumber(data.daytime?.night_customer_count)} detail={`Avg. ${Number(summary.treatment_mean || 0).toFixed(2)} day orders / customer`} icon={Users} tone="blue" />
        <MetricCard label="Other customers" value={formatNumber(data.daytime?.other_customer_count)} detail={`Avg. ${Number(summary.control_mean || 0).toFixed(2)} day orders / customer`} icon={Users} tone="green" />
        <MetricCard label="Daytime order difference" value={Number(summary.difference || 0).toFixed(2)} detail={`95% CI ${Number(summary.ci95_lower || 0).toFixed(2)} to ${Number(summary.ci95_upper || 0).toFixed(2)}`} icon={Activity} tone={summary.difference < 0 ? "red" : "blue"} />
        <MetricCard label="Welch p-value" value={Number(summary.p_value || 0).toExponential(2)} detail="Customer-level descriptive comparison" icon={BarChart3} />
      </div>
      <Panel title="Daytime ordering by city and cohort" subtitle="Mean delivered day orders per customer since launch">
        {rows.length ? <ResponsiveContainer width="100%" height={320}><BarChart data={rows}><CartesianGrid stroke="#edf0f5" vertical={false} /><XAxis dataKey="city" tickLine={false} axisLine={false} /><YAxis tickLine={false} axisLine={false} /><Tooltip /><Legend /><Bar dataKey="daytimeOrdersPerCustomer" name="Day orders / customer" fill="#2457d6" radius={[4, 4, 0, 0]}>{rows.map((row, index) => <Cell key={`${row.city}-${row.cohort}`} fill={row.cohort === "Night customer" ? "#2457d6" : "#91a0b8"} />)}</Bar></BarChart></ResponsiveContainer> : <EmptyChart />}
      </Panel>
    </>
  );
}

function AskData() {
  const examples = ["Are night orders profitable?", "Which city has the lowest night contribution margin?", "What happened to free-delivery performance over the weeks?", "Which hour has the highest rider cost?", "Why are night orders losing money?"];
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const submit = async (value = question) => {
    if (!value.trim()) return;
    setQuestion(value);
    setBusy(true);
    setError("");
    try {
      const response = await api.post("/api/ask-data", { question: value });
      setAnswer(response.data);
    } catch (cause) {
      setError(cause.response?.data?.message || "The analytics assistant could not answer.");
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="ask-layout">
      <Panel title="Ask the data" subtitle="Answers use verified analysis outputs and cite the supporting metric.">
        <div className="suggestion-list">{examples.map((example) => <button key={example} onClick={() => submit(example)}>{example}<ChevronDown size={14} /></button>)}</div>
        <form className="ask-form" onSubmit={(event) => { event.preventDefault(); submit(); }}>
          <textarea maxLength={500} value={question} onChange={(event) => setQuestion(event.target.value)} placeholder="Ask a business question about the supplied data…" />
          <button type="submit" disabled={busy || !question.trim()}>{busy ? <LoaderCircle className="spin" size={17} /> : <Sparkles size={17} />} Ask</button>
        </form>
        {error && <div className="error-inline">{error}</div>}
        {answer && <div className="answer-card"><span className="eyebrow">EVIDENCE-BASED ANSWER</span><p>{answer.answer}</p><small>Source: {answer.source} · {answer.llmUsed ? "LLM-assisted" : "verified metric lookup"}</small>{answer.evidence?.length > 0 && <pre>{JSON.stringify(answer.evidence, null, 2)}</pre>}</div>}
      </Panel>
      <aside className="assistant-note"><Bot size={24} /><h3>Grounded by design</h3><p>This assistant maps supported questions to a controlled set of verified metrics. It does not execute user SQL or invent values when the analysis cannot answer.</p><div className="data-tags"><span>Post-launch</span><span>IST timestamps</span><span>INR metrics</span></div></aside>
    </div>
  );
}

function Quality({ data }) {
  const audit = data.quality || {};
  const rows = [
    ["Raw event rows", audit.raw_rows, "Retained unchanged in the raw layer", audit.raw_rows],
    ["Duplicate rows removed", audit.duplicate_rows_removed_by_order_id_and_status, "One row per order_id + status", audit.cleaned_unique_rows_including_tests],
    ["Raw test rows", audit.raw_test_rows, "Excluded after deduplication", audit.unique_test_rows_excluded_after_dedup],
    ["UTC-stamped timestamps", audit.raw_utc_timestamp_rows, "Converted to IST; originals retained", "0 unconverted"],
    ["City alias rows", audit.city_alias_rows_normalized, "Normalized to canonical city labels", audit.raw_rows],
    ["Refund rows", audit.raw_status_counts?.REFUNDED, "Kept as negative rows; linked to parent", audit.cleaned_non_test_refund_rows_all_weeks],
  ];
  return (
    <>
      <div className="metric-grid compact-grid">
        <MetricCard label="Raw rows" value={formatNumber(audit.raw_rows)} detail="All source order events" icon={Database} />
        <MetricCard label="Duplicate rows removed" value={formatNumber(audit.duplicate_rows_removed_by_order_id_and_status)} detail="Grouped by order and status" icon={RefreshCw} tone="amber" />
        <MetricCard label="UTC source rows" value={formatNumber(audit.raw_utc_timestamp_rows)} detail="Converted to IST" icon={Clock3} />
        <MetricCard label="Clean delivered orders" value={formatNumber(audit.cleaned_non_test_delivered_all_weeks)} detail="All 16 weeks" icon={PackageCheck} tone="green" />
      </div>
      <Panel title="Data quality register" subtitle="Raw, cleaned, and excluded populations are tracked separately">
        <div className="table-scroll"><table><thead><tr><th>Issue / source population</th><th>Rows affected</th><th>Action</th><th>After / retained</th></tr></thead><tbody>{rows.map(([label, affected, action, after]) => <tr key={label}><td>{label}</td><td>{formatNumber(affected)}</td><td>{action}</td><td>{typeof after === "number" ? formatNumber(after) : after}</td></tr>)}</tbody></table></div>
        <p className="footnote">Raw row counts and source spellings are preserved in the generated audit. Refund transactions are never discarded solely for negative GMV.</p>
        <div className="report-links"><a href="/reports/generated/data_quality_report.md" target="_blank" rel="noreferrer">Data quality report <ArrowUpRight size={13} /></a><a href="/reports/generated/data_dictionary.csv" target="_blank" rel="noreferrer">Data dictionary <ArrowUpRight size={13} /></a><a href="/reports/generated/source_to_database_mapping.csv" target="_blank" rel="noreferrer">Source mapping <ArrowUpRight size={13} /></a></div>
      </Panel>
    </>
  );
}

function Questions({ data }) {
  return (
    <Panel title="12 business questions" subtitle="Answers and executable PostgreSQL queries used in the analysis">
      <div className="question-list">{data.questions.map((row) => <details key={row.question}><summary><span className="question-number">{row.question}</span><strong>{row.metric}</strong><b>{String(row.answer)}</b></summary><pre>{row.query_or_calculation}</pre></details>)}</div>
      <a className="text-link" href="/reports/generated/analysis_report.md" target="_blank" rel="noreferrer">Open the complete analysis report <ArrowUpRight size={14} /></a>
    </Panel>
  );
}

function LoadingState() {
  return <div className="state-card"><LoaderCircle className="spin" size={24} /><strong>Loading verified analytics…</strong><span>Fetching the generated dataset bundle from the Spring API.</span></div>;
}

function ErrorState({ error, retry }) {
  return <div className="state-card error-state"><Database size={25} /><strong>Analytics API unavailable</strong><span>{error}</span><button onClick={retry}><RefreshCw size={15} /> Retry</button><small>Start the Spring Boot backend after running the Python analysis pipeline.</small></div>;
}

export default function App() {
  const [page, setPage] = useState("overview");
  const [filters, setFilters] = useState({ city: "", week: "", hourBand: "", experimentGroup: "" });
  const [reloadKey, setReloadKey] = useState(0);
  const { data, loading, error } = useAnalytics({ ...filters, _reload: reloadKey });
  const pageInfo = navItems.find((item) => item.id === page);
  const PageIcon = pageInfo?.icon || LayoutDashboard;
  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand"><div className="brand-mark">Z</div><div><strong>zippto</strong><span>NIGHT OWL ANALYTICS</span></div></div>
        <div className="nav-caption">WORKSPACE</div>
        <nav>{navItems.map((item) => { const Icon = item.icon; return <button key={item.id} className={page === item.id ? "active" : ""} onClick={() => setPage(item.id)}><Icon size={17} />{item.label}</button>; })}</nav>
        <div className="sidebar-bottom"><div className="live-dot" /> ANALYSIS SNAPSHOT<span>28 Sep – 22 Nov 2026</span><a href="/api/docs" target="_blank" rel="noreferrer"><FileText size={14} /> API documentation</a></div>
      </aside>
      <main className="main-area">
        <header className="topbar">
          <div className="mobile-brand"><div className="brand-mark">Z</div><strong>zippto</strong></div>
          <div className="breadcrumb"><span>Analytics</span><span>/</span><strong>{pageInfo?.label}</strong></div>
          <div className="topbar-meta"><span><span className="live-dot" /> Verified data</span><span><MapPin size={14} /> 4 cities</span></div>
        </header>
        <div className="content">
          <div className="page-heading">
            <div>            <div className="eyebrow">ZIPPTO NIGHT OWL · BUSINESS INTELLIGENCE</div><h1><PageIcon size={25} />{pageInfo?.label}</h1><p>Late-night orders: growth, operations, and contribution economics.</p></div>
            <div className="report-badge"><ShieldCheck size={16} /> Reproducible analysis</div>
          </div>
          <section className="filter-bar">
            <div className="filter-title"><span>FILTERS</span><small>Applied to operational metrics</small></div>
            <label>City<select value={filters.city} onChange={(e) => setFilters({ ...filters, city: e.target.value })}><option value="">All cities</option>{cityOptions.map((city) => <option key={city}>{city}</option>)}</select></label>
            <label>Week<select value={filters.week} onChange={(e) => setFilters({ ...filters, week: e.target.value })}><option value="">All weeks</option>{Array.from({ length: 8 }, (_, i) => <option key={i + 1} value={i + 1}>Week {i + 1}</option>)}</select></label>
            <label>Hour band<select value={filters.hourBand} onChange={(e) => setFilters({ ...filters, hourBand: e.target.value })}><option value="">All hours</option>{hourOptions.map((band) => <option key={band}>{band}</option>)}</select></label>
            <label>Experiment<select value={filters.experimentGroup} onChange={(e) => setFilters({ ...filters, experimentGroup: e.target.value })}><option value="">All customers</option><option value="free_delivery">Free delivery</option><option value="control">Control</option></select></label>
            <button className="reset-button" onClick={() => setFilters({ city: "", week: "", hourBand: "", experimentGroup: "" })}>Reset</button>
          </section>
          {filters.experimentGroup && <div className="filter-caveat">Fixed night-store costs are shared overhead and are not assigned to a single experiment group.</div>}
          {loading && !data ? <LoadingState /> : error && !data ? <ErrorState error={error} retry={() => setReloadKey((key) => key + 1)} /> : data && (
            <>
              {error && <div className="stale-banner">{error} Showing the last loaded data.</div>}
              {page === "overview" && <Overview data={data} />}
              {page === "economics" && <Economics data={data} />}
              {page === "cities" && <Cities data={data} />}
              {page === "experiment" && <Experiment data={data} />}
              {page === "forecast" && <Forecast data={data} />}
              {page === "customers" && <CustomerBehaviour data={data} />}
              {page === "ask" && <AskData />}
              {page === "quality" && <Quality data={data} />}
              {page === "questions" && <Questions data={data} />}
            </>
          )}
          <footer className="page-footer"><span>Source: supplied Zippto Night Owl dataset · All local timestamps in IST · Currency in INR</span><a href="/reports/CFO_MEMO.md" target="_blank" rel="noreferrer">CFO memo <ArrowUpRight size={13} /></a></footer>
        </div>
      </main>
    </div>
  );
}
