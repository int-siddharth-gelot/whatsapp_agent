from jinja2 import Environment, BaseLoader

# ─────────────────────────────────────────────────────────────
# Shared CSS — used by both daily and range templates
# ─────────────────────────────────────────────────────────────
_SHARED_CSS = r"""
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&family=JetBrains+Mono:wght@400;600&display=swap');
@page { size: A4; margin: 12mm 10mm; }
*, *::before, *::after { margin:0; padding:0; box-sizing:border-box; }

:root {
    --sun:#f59e0b; --sun-lt:#fef3c7; --sun-dk:#d97706; --sun-glow:rgba(245,158,11,.08);
    --ink:#0f172a; --ink2:#334155; --ink3:#64748b; --ink4:#94a3b8;
    --surface:#ffffff; --s2:#f8fafc; --s3:#f1f5f9; --border:#e2e8f0;
    --green:#059669; --green-bg:#ecfdf5; --green-bd:#a7f3d0;
    --red:#dc2626;   --red-bg:#fef2f2;   --red-bd:#fecaca;
    --orange:#ea580c; --orange-bg:#fff7ed; --orange-bd:#fed7aa;
    --blue:#2563eb;  --blue-bg:#eff6ff;  --blue-bd:#bfdbfe;
    --r:6px; --r-lg:10px;
    --sh:0 1px 4px rgba(0,0,0,.06); --sh-md:0 2px 10px rgba(0,0,0,.07);
    --gap:8px; --pad:16px;
}

html { font-size:11px; }
body {
    font-family:'Inter',system-ui,sans-serif;
    background:#f0f4f8; color:var(--ink); line-height:1.5;
    padding:10px; -webkit-print-color-adjust:exact; print-color-adjust:exact;
}
.wrap { max-width:900px; margin:0 auto; display:flex; flex-direction:column; gap:10px; }

/* ── MASTHEAD ── */
.masthead {
    background:linear-gradient(135deg,#0f172a 0%,#1e293b 100%);
    border-radius:var(--r-lg); padding:0; overflow:hidden;
    page-break-inside:avoid; box-shadow:var(--sh-md);
}
.mh-accent { height:3px; background:linear-gradient(90deg,var(--sun),var(--sun-dk),#f97316); }
.mh-body   { padding:12px var(--pad); display:flex; align-items:center; justify-content:space-between; gap:12px; }
.mh-brand  { display:flex; align-items:center; gap:10px; }
.mh-sun {
    width:34px; height:34px; border-radius:8px; flex-shrink:0;
    background:linear-gradient(135deg,var(--sun),var(--sun-dk));
    display:flex; align-items:center; justify-content:center;
    font-size:16px; box-shadow:0 0 16px rgba(245,158,11,.4);
}
.mh-title  { font-size:13px; font-weight:700; color:#fff; letter-spacing:-.02em; }
.mh-sub    { font-size:9.5px; color:#64748b; margin-top:2px; }
.mh-right  { text-align:right; }
.mh-tenant { font-size:12px; font-weight:700; color:var(--sun); letter-spacing:.01em; }
.mh-date   { font-size:9.5px; color:#64748b; margin-top:3px; font-family:'JetBrains Mono',monospace; }

/* ── KPI STRIP ── */
.kpi-strip { display:grid; grid-template-columns:repeat(5,1fr); gap:var(--gap); page-break-inside:avoid; }
.kpi {
    background:var(--surface); border:1px solid var(--border);
    border-radius:var(--r); padding:11px 13px;
    box-shadow:var(--sh); border-left:3px solid var(--sun);
    display:flex; flex-direction:column; gap:2px;
}
.kpi.kpi-green { border-left-color:var(--green); }
.kpi.kpi-blue  { border-left-color:var(--blue); }
.kpi.kpi-red   { border-left-color:var(--red); }
.kpi-icon  { font-size:13px; margin-bottom:2px; }
.kpi-val   { font-size:19px; font-weight:700; color:var(--ink); font-family:'JetBrains Mono',monospace; line-height:1; letter-spacing:-.03em; }
.kpi-unit  { font-size:8.5px; color:var(--ink4); font-weight:500; text-transform:uppercase; letter-spacing:.06em; }
.kpi-lbl   { font-size:8.5px; color:var(--ink3); text-transform:uppercase; letter-spacing:.07em; font-weight:600; margin-top:3px; }

/* ── SECTION CARD ── */
.sec-card {
    background:var(--surface); border:1px solid var(--border);
    border-radius:var(--r-lg); overflow:hidden; box-shadow:var(--sh-md);
    page-break-inside:avoid;
}
.sec-card-header {
    padding:9px var(--pad);
    background:linear-gradient(90deg,var(--sun-glow),transparent);
    border-bottom:1px solid var(--border);
    display:flex; align-items:center; gap:8px;
}
.sec-card-body { padding:12px var(--pad); }

/* plant card compat */
.plant-card  { background:var(--surface); border:1px solid var(--border); border-radius:var(--r-lg); box-shadow:var(--sh-md); overflow:hidden; page-break-inside:avoid; }
.plant-header{ padding:9px var(--pad); background:linear-gradient(90deg,var(--sun-glow),transparent); border-bottom:1px solid var(--border); display:flex; align-items:center; gap:8px; }
.ph-dot      { width:8px; height:8px; border-radius:50%; background:var(--sun); box-shadow:0 0 6px rgba(245,158,11,.5); flex-shrink:0; }
.ph-name     { font-size:11.5px; font-weight:700; color:var(--ink); }
.ph-tags     { margin-left:auto; display:flex; gap:5px; flex-wrap:wrap; justify-content:flex-end; align-items:center; }
.tag         { font-size:9px; font-weight:600; padding:2px 8px; border-radius:20px; white-space:nowrap; line-height:1.5; }
.tag-loc     { background:var(--s3); color:var(--ink3); border:1px solid var(--border); }
.tag-dc      { background:var(--sun-lt); color:var(--sun-dk); border:1px solid #fde68a; }
.tag-ac      { background:var(--blue-bg); color:var(--blue); border:1px solid var(--blue-bd); }

.plant-body  { padding:14px var(--pad); display:flex; flex-direction:column; gap:14px; }

/* ── SECTION HEAD ── */
.sec-head { display:flex; align-items:center; gap:7px; margin-bottom:10px; padding-bottom:7px; border-bottom:1.5px solid var(--border); }
.sec-icon { width:20px; height:20px; border-radius:5px; background:var(--sun-lt); color:var(--sun-dk); display:flex; align-items:center; justify-content:center; font-size:11px; flex-shrink:0; }
.sec-icon.si-green  { background:var(--green-bg); color:var(--green); }
.sec-icon.si-blue   { background:var(--blue-bg); color:var(--blue); }
.sec-icon.si-red    { background:var(--red-bg); color:var(--red); }
.sec-icon.si-orange { background:var(--orange-bg); color:var(--orange); }
.sec-icon.si-ink    { background:var(--s3); color:var(--ink2); }
.sec-title  { font-size:10px; font-weight:700; text-transform:uppercase; letter-spacing:.09em; color:var(--ink2); }

/* ── METRIC GRIDS ── */
.g2 { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:var(--gap); }
.g3 { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:var(--gap); }
.g4 { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:var(--gap); }
.g6 { display:grid; grid-template-columns:repeat(6,minmax(0,1fr)); gap:var(--gap); }

/* ── METRIC TILE ── */
.mt {
    background:var(--s2); border:1px solid var(--border); border-left:3px solid var(--border);
    border-radius:var(--r); padding:8px 10px;
    display:flex; flex-direction:column; gap:2px;
}
.mt-lbl  { font-size:8.5px; color:var(--ink4); text-transform:uppercase; letter-spacing:.06em; font-weight:600; }
.mt-val  { font-size:15px; font-weight:700; color:var(--ink); font-family:'JetBrains Mono',monospace; letter-spacing:-.02em; line-height:1.2; }
.mt-unit { font-size:8.5px; color:var(--ink4); font-weight:500; }
.mt.good { background:var(--green-bg); border-left-color:var(--green); border-color:var(--green-bd); }
.mt.good .mt-val { color:var(--green); }
.mt.bad  { background:var(--red-bg);   border-left-color:var(--red);   border-color:var(--red-bd); }
.mt.bad  .mt-val { color:var(--red); }
.mt.warn { background:var(--sun-lt);   border-left-color:var(--sun);   border-color:#fde68a; }
.mt.warn .mt-val { color:var(--sun-dk); }

/* ── SECONDARY ROW TILES ── */
.peak-row  { display:flex; gap:var(--gap); margin-top:var(--gap); }
.peak-tile { flex:1; background:var(--s2); border:1px solid var(--border); border-radius:var(--r); padding:8px 10px; }
.peak-lbl  { font-size:8.5px; color:var(--ink4); text-transform:uppercase; letter-spacing:.06em; font-weight:600; }
.peak-val  { font-size:12.5px; font-weight:700; font-family:'JetBrains Mono',monospace; color:var(--ink); margin-top:3px; }
.peak-unit { font-size:8.5px; color:var(--ink4); font-weight:400; }

/* ── DIVIDER ── */
.divider { height:1px; background:var(--border); margin:2px 0; }

/* ── DATA TABLE ── */
.data-table { width:100%; border-collapse:collapse; font-size:10px; table-layout:auto; }
.data-table thead tr { background:var(--s3); border-bottom:2px solid var(--border); }
.data-table th { padding:7px 9px; font-weight:700; color:var(--ink2); text-transform:uppercase; letter-spacing:.05em; font-size:8.5px; white-space:nowrap; text-align:left; }
.data-table th.r { text-align:right; }
.data-table td { padding:6px 9px; border-bottom:1px solid var(--border); vertical-align:middle; font-size:10px; }
.data-table td.r { text-align:right; }
.data-table .td-num { font-family:'JetBrains Mono',monospace; font-weight:600; color:var(--ink); }
.data-table tbody tr:nth-child(even) { background:var(--s2); }
.data-table tfoot tr { background:var(--sun-lt); border-top:2px solid #fde68a; }

/* ── INVERTER TABLE ── */
.inv-table { width:100%; border-collapse:collapse; font-size:10px; table-layout:fixed; }
.inv-table thead tr { background:var(--s3); border-bottom:2px solid var(--border); }
.inv-table th { padding:7px 9px; font-weight:700; color:var(--ink2); text-transform:uppercase; letter-spacing:.05em; font-size:8.5px; white-space:nowrap; text-align:right; }
.inv-table th:first-child { text-align:left; width:32%; }
.inv-table th:nth-child(2) { width:17%; }
.inv-table th:nth-child(3) { width:13%; }
.inv-table th:nth-child(4) { width:13%; }
.inv-table th:nth-child(5) { width:13%; }
.inv-table th:last-child   { text-align:center; width:12%; }
.inv-table td { padding:5px 9px; border-bottom:1px solid var(--border); vertical-align:middle; text-align:right; }
.inv-table td:first-child { text-align:left; padding-left:18px; color:var(--ink2); }
.inv-table td:last-child  { text-align:center; }
.inv-table .td-num { font-family:'JetBrains Mono',monospace; font-weight:600; color:var(--ink); }
.inv-table .td-cap { color:var(--ink3); }
.inv-table .tr-block td { padding:6px 9px; font-weight:700; color:var(--sun-dk); background:var(--sun-lt); text-align:left; border-left:3px solid var(--sun); letter-spacing:.03em; font-size:9px; text-transform:uppercase; }
.inv-table tbody tr:nth-child(even):not(.tr-block) { background:var(--s2); }

/* ── PILLS ── */
.status-pill { font-size:8.5px; font-weight:700; padding:2px 8px; border-radius:99px; display:inline-block; white-space:nowrap; }
.status-online  { background:var(--green-bg); color:var(--green); border:1px solid var(--green-bd); }
.status-offline { background:var(--red-bg);   color:var(--red);   border:1px solid var(--red-bd); }
.sev-pill     { font-size:8.5px; font-weight:700; padding:2px 8px; border-radius:99px; display:inline-block; white-space:nowrap; }
.sev-critical { background:var(--red-bg);    color:var(--red);    border:1px solid var(--red-bd); }
.sev-major    { background:var(--orange-bg); color:var(--orange); border:1px solid var(--orange-bd); }
.sev-minor    { background:var(--sun-lt);    color:var(--sun-dk); border:1px solid #fde68a; }
.sev-info     { background:var(--blue-bg);   color:var(--blue);   border:1px solid var(--blue-bd); }
.sev-default  { background:var(--s3);        color:var(--ink3);   border:1px solid var(--border); }

/* ── NO DATA ── */
.no-data { text-align:center; padding:20px; color:var(--ink4); font-size:10px; background:var(--s2); border-radius:var(--r); border:1px dashed var(--border); }

/* ── RANGE CARD ── */
.range-card        { background:var(--surface); border:1px solid var(--border); border-radius:var(--r-lg); box-shadow:var(--sh-md); overflow:hidden; }
.range-card-header { padding:9px var(--pad); background:linear-gradient(90deg,var(--sun-glow),transparent); border-bottom:1px solid var(--border); display:flex; align-items:center; gap:8px; }

/* ── FOOTER ── */
.report-footer {
    border-top:3px solid var(--sun); background:var(--surface);
    border:1px solid var(--border); border-radius:var(--r);
    page-break-inside:avoid; overflow:hidden;
}
.footer-inner { padding:8px var(--pad); display:flex; align-items:center; justify-content:space-between; }
.footer-brand { font-weight:700; color:var(--sun); font-size:10.5px; }
.footer-meta  { font-size:9px; color:var(--ink4); }

/* ── PRINT ── */
@media print {
    body { background:#fff; padding:0; }
    .wrap { gap:8px; }
    .plant-card,.sec-card { box-shadow:none; page-break-inside:auto; }
    .kpi-strip { page-break-inside:avoid; }
    .report-footer { page-break-inside:avoid; }
    .inv-table tbody tr:nth-child(even):not(.tr-block) { background:var(--s2) !important; }
}
"""

class HTMLReportGenerator:

    def __init__(self):
        self.env = Environment(
            loader=BaseLoader(),
            autoescape=True,
        )

    # ──────────────────────────────────────────────────────────
    # DAILY REPORT
    # ──────────────────────────────────────────────────────────
    def generate_html(self, payload: dict) -> str:
        template = self.env.from_string(self._daily_template())
        return template.render(
            tenant=payload.get("tenant", {}),
            report_date=payload.get("report_date", ""),
            plants=payload.get("plants", []),
        )

    # ──────────────────────────────────────────────────────────
    # RANGE REPORT
    # ──────────────────────────────────────────────────────────
    def generate_range_html(self, payload: dict) -> str:
        template = self.env.from_string(self._range_template())
        return template.render(
            tenant          =payload.get("tenant", {}),
            plant           =payload.get("plant", {}),
            user            =payload.get("user", {}),
            start_date      =payload.get("start_date", ""),
            end_date        =payload.get("end_date", ""),
            summary         =payload.get("summary", {}),
            daily_summaries =payload.get("daily_summaries", []),
        )

    # ──────────────────────────────────────────────────────────
    # DAILY TEMPLATE
    # ──────────────────────────────────────────────────────────
    def _daily_template(self) -> str:
        return r"""
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Solar Plant Daily Report — IntelliSolar</title>
<style>
""" + _SHARED_CSS + r"""
</style>
</head>
<body>
<div class="wrap">

<!-- ══ MASTHEAD ══ -->
<div class="masthead">
    <div class="mh-accent"></div>
    <div class="mh-body">
        <div class="mh-brand">
            <div class="mh-sun">&#9728;</div>
            <div>
                <div class="mh-title">Solar Plant Daily Report</div>
                <div class="mh-sub">IntelliSolar Monitoring System</div>
            </div>
        </div>
        <div class="mh-right">
            <div class="mh-tenant">{{ tenant.get('name', 'IntelliSolar') }}</div>
            <div class="mh-date">{{ report_date }}</div>
        </div>
    </div>
</div>

{% for p in plants %}
{% set s            = p.get('summary', {}) %}
{% set info         = p.get('plant_info', {}) %}
{% set hier         = p.get('hierarchy', []) %}
{% set show_hier    = p.get('show_hierarchy', False) %}

{% set loc_parts = [] %}
{% if info.get('city')    %}{% set _ = loc_parts.append(info.get('city'))    %}{% endif %}
{% if info.get('district')%}{% set _ = loc_parts.append(info.get('district'))%}{% endif %}
{% if info.get('state')   %}{% set _ = loc_parts.append(info.get('state'))   %}{% endif %}
{% if info.get('country') %}{% set _ = loc_parts.append(info.get('country')) %}{% endif %}

<!-- ── plant_stats fields (new schema) ── -->
{% set today_gen     = s.get('today_generation_kwh',      0) | float %}
{% set total_gen     = s.get('total_generation_kwh',      0) | float %}
{% set power_kw      = s.get('power_kw',                  0) | float %}
{% set import_power  = s.get('import_power_kw',           0) | float %}
{% set today_export  = s.get('today_export_kwh',          0) | float %}
{% set total_export  = s.get('total_export_kwh',          0) | float %}
{% set today_import  = s.get('today_import_kwh',           0) | float %}
{% set total_import  = s.get('total_import_kwh',           0) | float %}
{% set pr            = s.get('pr',                         0) | float %}
{% set ac_pr         = s.get('ac_pr',                      0) | float %}
{% set dc_pr         = s.get('dc_pr',                      0) | float %}
{% set ac_cuf        = s.get('ac_cuf',                     0) | float %}
{% set dc_cuf        = s.get('dc_cuf',                     0) | float %}
{% set energy_yield  = s.get('energy_yield',               0) | float %}
{% set inactive_comp    = s.get('inactive_component_count',  0) | int   %}
{% set active_comp      = s.get('active_component_count',     0) | int   %}
{% set active_alerts    = s.get('active_alert_count',          0) | int   %}
{% set active_alarms    = s.get('active_alarm_count',          0) | int   %}
{% set resolved_alarms  = s.get('resolved_alarm_count',        0) | int   %}
{% set dc_cap        = info.get('dc_capacity_kw',          0) | float %}
{% set ac_cap        = info.get('ac_capacity_kw',          0) | float %}
{% set last_data_at  = s.get('last_data_at', '&#8212;') %}

<!-- ══ KPI STRIP ══ -->
<div class="kpi-strip">
    <div class="kpi">
        <div class="kpi-icon">&#9889;</div>
        <div class="kpi-val">{{ "%.1f" | format(today_gen) }}</div>
        <div class="kpi-unit">kWh</div>
        <div class="kpi-lbl">Today's Generation</div>
    </div>
    <div class="kpi kpi-green">
        <div class="kpi-icon">&#128200;</div>
        <div class="kpi-val">{{ "%.2f" | format(ac_cuf) }}</div>
        <div class="kpi-unit">%</div>
        <div class="kpi-lbl">AC CUF</div>
    </div>
    <div class="kpi kpi-blue">
        <div class="kpi-icon">&#128202;</div>
        <div class="kpi-val">{{ "%.2f" | format(pr) }}</div>
        <div class="kpi-unit">%</div>
        <div class="kpi-lbl">Performance Ratio</div>
    </div>
    <div class="kpi">
        <div class="kpi-icon">&#9889;</div>
        <div class="kpi-val">{{ "%.1f" | format(power_kw) }}</div>
        <div class="kpi-unit">kW</div>
        <div class="kpi-lbl">Current Power</div>
    </div>
    <div class="kpi kpi-green">
        <div class="kpi-icon">&#127793;</div>
        <div class="kpi-val">{{ "%.2f" | format(energy_yield) }}</div>
        <div class="kpi-unit">kWh/kW</div>
        <div class="kpi-lbl">Energy Yield</div>
    </div>
</div>

<!-- ══ PLANT CARD ══ -->
<div class="plant-card">

    <div class="plant-header">
        <div class="ph-dot"></div>
        <div class="ph-name">{{ info.get('plant_name', 'Unknown Plant') }}</div>
        <div class="ph-tags">
            {% if loc_parts %}
            <span class="tag tag-loc">&#128205; {{ loc_parts | join(', ') }}</span>
            {% endif %}
            {% if dc_cap > 0 %}
            <span class="tag tag-dc">DC {{ "%.1f" | format(dc_cap) }} kW</span>
            {% endif %}
            {% if ac_cap > 0 %}
            <span class="tag tag-ac">AC {{ "%.1f" | format(ac_cap) }} kW</span>
            {% endif %}
        </div>
    </div>

    <div class="plant-body">

        <!-- ── GENERATION ── -->
        <div style="page-break-inside:avoid">
            <div class="sec-head">
                <div class="sec-icon">&#9889;</div>
                <span class="sec-title">Generation</span>
            </div>
            <div class="g6">
                <div class="mt">
                    <div class="mt-lbl">Today</div>
                    <div class="mt-val">{{ "%.1f" | format(today_gen) }}</div>
                    <div class="mt-unit">kWh</div>
                </div>
                <div class="mt">
                    <div class="mt-lbl">Lifetime Total</div>
                    <div class="mt-val">{{ "{:,.0f}".format(total_gen) }}</div>
                    <div class="mt-unit">kWh</div>
                </div>
                <div class="mt">
                    <div class="mt-lbl">Current Power</div>
                    <div class="mt-val">{{ "%.1f" | format(power_kw) }}</div>
                    <div class="mt-unit">kW</div>
                </div>
                <div class="mt">
                    <div class="mt-lbl">Export Today</div>
                    <div class="mt-val">{{ "%.1f" | format(today_export) }}</div>
                    <div class="mt-unit">kWh</div>
                </div>
                <div class="mt">
                    <div class="mt-lbl">Import Today</div>
                    <div class="mt-val">{{ "%.1f" | format(today_import) }}</div>
                    <div class="mt-unit">kWh</div>
                </div>
                <div class="mt">
                    <div class="mt-lbl">Import Power</div>
                    <div class="mt-val">{{ "%.1f" | format(import_power) }}</div>
                    <div class="mt-unit">kW</div>
                </div>
            </div>
            <div class="peak-row">
                <div class="peak-tile">
                    <div class="peak-lbl">Lifetime Export</div>
                    <div class="peak-val">{{ "{:,.0f}".format(total_export) }} <span class="peak-unit">kWh</span></div>
                </div>
                <div class="peak-tile">
                    <div class="peak-lbl">Lifetime Import</div>
                    <div class="peak-val">{{ "{:,.0f}".format(total_import) }} <span class="peak-unit">kWh</span></div>
                </div>
                <div class="peak-tile">
                    <div class="peak-lbl">Last Data At</div>
                    <div class="peak-val">{{ last_data_at | string | truncate(19, true, '') }}</div>
                </div>
            </div>
        </div>

        <div class="divider"></div>

        <!-- ── PERFORMANCE ── -->
        <div style="page-break-inside:avoid">
            <div class="sec-head">
                <div class="sec-icon si-blue">&#128202;</div>
                <span class="sec-title">Performance</span>
            </div>
            <div class="g6">
                <div class="mt {% if ac_cuf >= 20 %}good{% elif ac_cuf >= 10 %}warn{% else %}bad{% endif %}">
                    <div class="mt-lbl">AC CUF</div>
                    <div class="mt-val">{{ "%.2f" | format(ac_cuf) }}</div>
                    <div class="mt-unit">%</div>
                </div>
                <div class="mt {% if dc_cuf >= 20 %}good{% elif dc_cuf >= 10 %}warn{% else %}bad{% endif %}">
                    <div class="mt-lbl">DC CUF</div>
                    <div class="mt-val">{{ "%.2f" | format(dc_cuf) }}</div>
                    <div class="mt-unit">%</div>
                </div>
                <div class="mt {% if pr >= 70 %}good{% elif pr >= 50 %}warn{% elif pr == 0 %}{% else %}bad{% endif %}">
                    <div class="mt-lbl">Performance Ratio</div>
                    <div class="mt-val">{{ "%.2f" | format(pr) }}</div>
                    <div class="mt-unit">%</div>
                </div>
                <div class="mt">
                    <div class="mt-lbl">AC PR</div>
                    <div class="mt-val">{{ "%.2f" | format(ac_pr) }}</div>
                    <div class="mt-unit">%</div>
                </div>
                <div class="mt">
                    <div class="mt-lbl">DC PR</div>
                    <div class="mt-val">{{ "%.2f" | format(dc_pr) }}</div>
                    <div class="mt-unit">%</div>
                </div>
                <div class="mt">
                    <div class="mt-lbl">Energy Yield</div>
                    <div class="mt-val">{{ "%.2f" | format(energy_yield) }}</div>
                    <div class="mt-unit">kWh/kW</div>
                </div>
            </div>
        </div>

        <div class="divider"></div>

        <!-- ── HEALTH ── -->
        <div>
            <div class="sec-head">
                <div class="sec-icon si-ink">&#128268;</div>
                <span class="sec-title">Plant Health</span>
            </div>
            <div class="g3">
                <div class="mt {% if active_alerts == 0 %}good{% else %}bad{% endif %}">
                    <div class="mt-lbl">Active Alerts</div>
                    <div class="mt-val">{{ active_alerts }}</div>
                    <div class="mt-unit">{% if active_alerts == 1 %}alert{% else %}alerts{% endif %}</div>
                </div>
                <div class="mt {% if active_alarms == 0 %}good{% else %}bad{% endif %}">
                    <div class="mt-lbl">Active Alarms</div>
                    <div class="mt-val">{{ active_alarms }}</div>
                    <div class="mt-unit">{% if active_alarms == 1 %}alarm{% else %}alarms{% endif %}</div>
                </div>
                <div class="mt {% if resolved_alarms > 0 %}good{% endif %}">
                    <div class="mt-lbl">Resolved Alarms</div>
                    <div class="mt-val">{{ resolved_alarms }}</div>
                    <div class="mt-unit">{% if resolved_alarms == 1 %}alarm{% else %}alarms{% endif %}</div>
                </div>
                <div class="mt {% if active_comp > 0 %}good{% elif active_comp == 0 %}warn{% endif %}">
                    <div class="mt-lbl">Active Components</div>
                    <div class="mt-val">{{ active_comp }}</div>
                    <div class="mt-unit">components</div>
                </div>
                <div class="mt {% if inactive_comp == 0 %}good{% elif inactive_comp > 0 %}warn{% endif %}">
                    <div class="mt-lbl">Inactive Components</div>
                    <div class="mt-val">{{ inactive_comp }}</div>
                    <div class="mt-unit">components</div>
                </div>
                <div class="mt {% if last_data_at %}good{% endif %}">
                    <div class="mt-lbl">Last Data At</div>
                    <div class="mt-val">{{ last_data_at | string | truncate(19, true, '') }}</div>
                    <div class="mt-unit">timestamp</div>
                </div>
            </div>
        </div>

        <!-- ══ INVERTER HIERARCHY TABLE ══ -->
        {% if hier and hier | length > 0 %}
        <div class="divider"></div>
        <div>
            <div class="sec-head">
                <div class="sec-icon si-blue">&#128295;</div>
                <span class="sec-title">Inverter Details</span>
            </div>
            <table class="inv-table">
                <thead>
                    <tr>
                        <th style="text-align:left">Block / Inverter</th>
                        <th>Generation (kWh)</th>
                        <th>Power (kW)</th>
                        <th>DC Cap (kW)</th>
                        <th>AC Cap (kW)</th>
                        <th style="text-align:center">Status</th>
                    </tr>
                </thead>
                <tbody>
                {% for block in hier %}
                    <tr class="tr-block">
                        <td colspan="6">&#127959; {{ block.get('name', 'Block') }}</td>
                    </tr>
                    {% for inv in block.get('inverters', []) %}
                    <tr>
                        <td>&#8627; {{ inv.get('name', '&#8212;') }}</td>
                        <td class="td-num">{{ "%.2f" | format(inv.get('generation_kwh', 0) | float) }}</td>
                        <td class="td-num">{{ "%.2f" | format(inv.get('power_kw', 0) | float) }}</td>
                        <td class="td-cap">{{ "%.1f" | format(inv.get('dc_capacity_kw', 0) | float) }}</td>
                        <td class="td-cap">{{ "%.1f" | format(inv.get('ac_capacity_kw', 0) | float) }}</td>
                        <td>
                            {% if inv.get('is_active') %}
                            <span class="status-pill status-online">ONLINE</span>
                            {% else %}
                            <span class="status-pill status-offline">OFFLINE</span>
                            {% endif %}
                        </td>
                    </tr>
                    {% endfor %}
                {% endfor %}
                </tbody>
            </table>
        </div>
        {% endif %}

    </div>
</div>
{% endfor %}

<!-- ══ FOOTER ══ -->
<div class="report-footer">
    <div class="footer-inner">
        <span class="footer-meta">Generated on <strong>{{ report_date }}</strong> &nbsp;&middot;&nbsp; IntelliSolar Monitoring System</span>
        <span class="footer-brand">&#9728; IntelliSolar</span>
    </div>
</div>

</div>
</body>
</html>
"""

    # ──────────────────────────────────────────────────────────
    # RANGE TEMPLATE
    # ──────────────────────────────────────────────────────────
    def _range_template(self) -> str:
        return r"""
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Solar Range Report — IntelliSolar</title>
<style>
""" + _SHARED_CSS + r"""
</style>
</head>
<body>
<div class="wrap">

<!-- ══ MASTHEAD ══ -->
<div class="masthead">
    <div class="mh-brand">
        <div class="mh-sun">&#9728;</div>
        <div>
            <div class="mh-title">Solar Performance Range Report</div>
            <div class="mh-sub">IntelliSolar Monitoring System</div>
        </div>
    </div>
    <div class="mh-right">
        <div class="mh-tenant">{{ tenant.get('name', 'IntelliSolar') }}</div>
        <div class="mh-date">{{ start_date }} &#8594; {{ end_date }}</div>
    </div>
</div>

{% set tot_gen  = summary.get('total_generation', 0) | float %}
{% set avg_pr   = summary.get('avg_pr',           0) | float %}
{% set avg_cuf  = summary.get('avg_cuf',          0) | float %}
{% set avg_ac_pr = summary.get('avg_ac_pr',       0) | float %}
{% set avg_dc_pr = summary.get('avg_dc_pr',       0) | float %}
{% set avg_yield = summary.get('avg_energy_yield', 0) | float %}
{% set days     = summary.get('days',             0) | int   %}

<!-- ══ PLANT INFO + RANGE KPIs ══ -->
<div class="range-card">
    <div class="range-card-header">
        <div class="ph-dot"></div>
        <div class="ph-name">{{ plant.get('plant_name', 'Unknown Plant') }}</div>
        <div class="ph-tags">
            {% set loc = [plant.get('city'), plant.get('state'), plant.get('country')] | select | list %}
            {% if loc %}
            <span class="tag tag-loc">&#128205; {{ loc | join(', ') }}</span>
            {% endif %}
            {% if plant.get('dc_capacity_kw') %}
            <span class="tag tag-dc">DC {{ "%.1f" | format(plant.get('dc_capacity_kw') | float) }} kW</span>
            {% endif %}
            {% if plant.get('ac_capacity_kw') %}
            <span class="tag tag-ac">AC {{ "%.1f" | format(plant.get('ac_capacity_kw') | float) }} kW</span>
            {% endif %}
            <span class="tag tag-loc">{{ days }} days</span>
        </div>
    </div>
    <div style="padding: 10px 14px;">
        <div class="kpi-strip">
            <div class="kpi">
                <div class="kpi-icon">&#9889;</div>
                <div class="kpi-val">{{ "{:,.0f}".format(tot_gen) }}</div>
                <div class="kpi-unit">kWh</div>
                <div class="kpi-lbl">Total Generation</div>
            </div>
            <div class="kpi kpi-blue">
                <div class="kpi-icon">&#128202;</div>
                <div class="kpi-val">{{ "%.2f" | format(avg_pr) }}</div>
                <div class="kpi-unit">%</div>
                <div class="kpi-lbl">Average PR</div>
            </div>
            <div class="kpi kpi-green">
                <div class="kpi-icon">&#128200;</div>
                <div class="kpi-val">{{ "%.2f" | format(avg_cuf) }}</div>
                <div class="kpi-unit">%</div>
                <div class="kpi-lbl">Average AC CUF</div>
            </div>
            <div class="kpi kpi-blue">
                <div class="kpi-icon">&#128202;</div>
                <div class="kpi-val">{{ "%.2f" | format(avg_ac_pr) }}</div>
                <div class="kpi-unit">%</div>
                <div class="kpi-lbl">Average AC PR</div>
            </div>
            <div class="kpi kpi-blue">
                <div class="kpi-icon">&#128202;</div>
                <div class="kpi-val">{{ "%.2f" | format(avg_dc_pr) }}</div>
                <div class="kpi-unit">%</div>
                <div class="kpi-lbl">Average DC PR</div>
            </div>
            <div class="kpi kpi-green">
                <div class="kpi-icon">&#127793;</div>
                <div class="kpi-val">{{ "%.2f" | format(avg_yield) }}</div>
                <div class="kpi-unit">kWh/kW</div>
                <div class="kpi-lbl">Average Yield</div>
            </div>
        </div>
    </div>
</div>

<!-- ══ DAILY GENERATION TABLE ══ -->
<div class="plant-card">
    <div class="plant-header">
        <div class="ph-dot"></div>
        <div class="ph-name">Daily Generation Breakdown</div>
        <div class="ph-tags">
            <span class="tag tag-loc">{{ days }} days</span>
        </div>
    </div>
    <div class="plant-body">
        <div class="sec-head">
            <div class="sec-icon">&#9889;</div>
            <span class="sec-title">Generation per Day</span>
        </div>
        {% if daily_summaries %}
        <table class="data-table">
            <thead>
                <tr>
                    <th>#</th>
                    <th>Date</th>
                    <th class="r">Generation (kWh)</th>
                    <th class="r">Power (kW)</th>
                    <th class="r">PR (%)</th>
                    <th class="r">AC PR (%)</th>
                    <th class="r">DC PR (%)</th>
                    <th class="r">AC CUF (%)</th>
                    <th class="r">Yield</th>
                </tr>
            </thead>
            <tbody>
            {% set ns = namespace(total_gen=0, row_num=1) %}
            {% for row in daily_summaries %}
            {% set ns.total_gen = ns.total_gen + row.get('generation', 0) | float %}
            <tr>
                <td style="color:var(--ink-4);font-size:9px;">{{ ns.row_num }}</td>
                <td><strong>{{ row.get('date', '—') }}</strong></td>
                <td class="r td-num">{{ "%.2f" | format(row.get('generation', 0) | float) }}</td>
                <td class="r td-num">{{ "%.2f" | format(row.get('power_kw', 0) | float) }}</td>
                <td class="r td-num">{{ "%.2f" | format(row.get('pr', 0) | float) }}</td>
                <td class="r td-num">{{ "%.2f" | format(row.get('ac_pr', 0) | float) }}</td>
                <td class="r td-num">{{ "%.2f" | format(row.get('dc_pr', 0) | float) }}</td>
                <td class="r td-num">{{ "%.2f" | format(row.get('ac_cuf', 0) | float) }}</td>
                <td class="r td-num">{{ "%.2f" | format(row.get('energy_yield', 0) | float) }}</td>
            </tr>
            {% set ns.row_num = ns.row_num + 1 %}
            {% endfor %}
            </tbody>
            <tfoot>
                <tr style="background:var(--sun-light);font-weight:700;">
                    <td colspan="2"><strong>Total / Avg</strong></td>
                    <td class="r td-num">{{ "{:,.2f}".format(tot_gen) }}</td>
                    <td class="r" style="color:var(--ink-3)">—</td>
                    <td class="r td-num">{{ "%.2f" | format(avg_pr) }}</td>
                    <td class="r td-num">{{ "%.2f" | format(avg_ac_pr) }}</td>
                    <td class="r td-num">{{ "%.2f" | format(avg_dc_pr) }}</td>
                    <td class="r td-num">{{ "%.2f" | format(avg_cuf) }}</td>
                    <td class="r td-num">{{ "%.2f" | format(avg_yield) }}</td>
                </tr>
            </tfoot>
        </table>
        {% else %}
        <div class="no-data">No generation data available for this period.</div>
        {% endif %}
    </div>
</div>

<!-- ══ FOOTER ══ -->
<div class="report-footer">
    <span>Period: <strong>{{ start_date }}</strong> &#8594; <strong>{{ end_date }}</strong> &nbsp;&middot;&nbsp; IntelliSolar Monitoring System</span>
    <span class="footer-brand">&#9728; IntelliSolar</span>
</div>

</div>
</body>
</html>
"""
