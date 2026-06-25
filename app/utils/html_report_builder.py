from jinja2 import Environment, BaseLoader


# ─────────────────────────────────────────────────────────────
# Shared CSS — used by both daily and range templates
# ─────────────────────────────────────────────────────────────
_SHARED_CSS = r"""
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&family=JetBrains+Mono:wght@400;600&display=swap');

*, *::before, *::after { margin: 0; padding: 0; box-sizing: border-box; }

:root {
    --sun:          #f59e0b;
    --sun-light:    #fef3c7;
    --sun-dark:     #d97706;
    --sun-glow:     rgba(245, 158, 11, 0.10);
    --ink:          #0f172a;
    --ink-2:        #334155;
    --ink-3:        #64748b;
    --ink-4:        #94a3b8;
    --surface:      #ffffff;
    --surface-2:    #f8fafc;
    --surface-3:    #f1f5f9;
    --border:       #e2e8f0;
    --green:        #059669;
    --green-bg:     #ecfdf5;
    --green-border: #a7f3d0;
    --red:          #dc2626;
    --red-bg:       #fef2f2;
    --red-border:   #fecaca;
    --orange:       #ea580c;
    --orange-bg:    #fff7ed;
    --orange-border:#fed7aa;
    --blue:         #2563eb;
    --blue-bg:      #eff6ff;
    --blue-border:  #bfdbfe;
    --page-bg:      #f0f4f8;
    --r:            7px;
    --r-lg:         10px;
    --sh:           0 1px 3px rgba(0,0,0,0.07);
    --sh-md:        0 2px 8px rgba(0,0,0,0.07);
    --gap:          8px;
    --pad:          14px;
}

html { font-size: 11px; }

body {
    font-family: 'Inter', system-ui, sans-serif;
    background: var(--page-bg);
    color: var(--ink);
    line-height: 1.4;
    padding: 12px;
    -webkit-print-color-adjust: exact;
    print-color-adjust: exact;
}

.wrap {
    max-width: 900px;
    margin: 0 auto;
    display: flex;
    flex-direction: column;
    gap: 8px;
}

/* ── MASTHEAD ── */
.masthead {
    background: var(--ink);
    border-radius: var(--r-lg);
    padding: 10px var(--pad);
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    position: relative;
    overflow: hidden;
    page-break-inside: avoid;
}
.masthead::before {
    content: '';
    position: absolute;
    top: -30px; right: -30px;
    width: 120px; height: 120px;
    border-radius: 50%;
    background: radial-gradient(circle, rgba(245,158,11,0.2) 0%, transparent 70%);
    pointer-events: none;
}
.mh-brand  { display: flex; align-items: center; gap: 10px; }
.mh-sun {
    width: 30px; height: 30px;
    border-radius: 7px;
    background: linear-gradient(135deg, var(--sun), var(--sun-dark));
    display: flex; align-items: center; justify-content: center;
    font-size: 15px;
    box-shadow: 0 0 14px rgba(245,158,11,0.35);
    flex-shrink: 0;
}
.mh-title  { font-size: 12px; font-weight: 700; color: #fff; letter-spacing: -0.01em; }
.mh-sub    { font-size: 10px; color: var(--ink-4); margin-top: 1px; }
.mh-right  { text-align: right; }
.mh-tenant { font-size: 12px; font-weight: 600; color: var(--sun); }
.mh-date   { font-size: 10px; color: var(--ink-4); margin-top: 2px; font-family: 'JetBrains Mono', monospace; }

/* ── KPI STRIP ── */
.kpi-strip {
    display: grid;
    grid-template-columns: repeat(5, 1fr);
    gap: var(--gap);
    page-break-inside: avoid;
}
.kpi {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--r);
    padding: 9px 11px;
    box-shadow: var(--sh);
    position: relative;
    overflow: hidden;
}
.kpi::after {
    content: '';
    position: absolute;
    top: 0; left: 0; right: 0;
    height: 2px;
    background: var(--sun);
    border-radius: var(--r) var(--r) 0 0;
}
.kpi.kpi-green::after { background: var(--green); }
.kpi.kpi-blue::after  { background: var(--blue); }
.kpi.kpi-red::after   { background: var(--red); }
.kpi-icon  { font-size: 12px; margin-bottom: 4px; }
.kpi-val   { font-size: 17px; font-weight: 700; color: var(--ink); font-family: 'JetBrains Mono', monospace; line-height: 1; letter-spacing: -0.03em; }
.kpi-unit  { font-size: 9px; color: var(--ink-4); font-weight: 500; margin-top: 2px; text-transform: uppercase; letter-spacing: 0.05em; }
.kpi-lbl   { font-size: 9px; color: var(--ink-3); text-transform: uppercase; letter-spacing: 0.06em; font-weight: 600; margin-top: 4px; }

/* ── PLANT CARD ── */
.plant-card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--r-lg);
    box-shadow: var(--sh-md);
    overflow: hidden;
    page-break-inside: avoid;
}
.plant-header {
    padding: 8px var(--pad);
    background: linear-gradient(90deg, var(--sun-glow), transparent);
    border-bottom: 1px solid var(--border);
    display: flex;
    align-items: center;
    gap: 8px;
}
.ph-dot {
    width: 7px; height: 7px;
    border-radius: 50%;
    background: var(--sun);
    box-shadow: 0 0 5px rgba(245,158,11,0.45);
    flex-shrink: 0;
}
.ph-name  { font-size: 11px; font-weight: 700; color: var(--ink); }
.ph-tags  { margin-left: auto; display: flex; gap: 5px; flex-wrap: wrap; justify-content: flex-end; align-items: center; }
.tag {
    font-size: 9px; font-weight: 600;
    padding: 2px 7px; border-radius: 20px;
    white-space: nowrap; line-height: 1.4;
}
.tag-loc  { background: var(--surface-3); color: var(--ink-3); border: 1px solid var(--border); }
.tag-dc   { background: var(--sun-light); color: var(--sun-dark); border: 1px solid #fde68a; }
.tag-ac   { background: var(--blue-bg);   color: var(--blue);     border: 1px solid var(--blue-border); }

/* ── PLANT BODY ── */
.plant-body { padding: 10px var(--pad); display: flex; flex-direction: column; gap: 10px; }

/* ── SECTION HEADER ── */
.sec-head {
    display: flex; align-items: center; gap: 6px;
    margin-bottom: 7px; padding-bottom: 6px;
    border-bottom: 1px solid var(--border);
}
.sec-icon {
    width: 18px; height: 18px; border-radius: 4px;
    background: var(--sun-light); color: var(--sun-dark);
    display: flex; align-items: center; justify-content: center;
    font-size: 10px; flex-shrink: 0;
}
.sec-icon.si-green  { background: var(--green-bg);  color: var(--green); }
.sec-icon.si-blue   { background: var(--blue-bg);   color: var(--blue); }
.sec-icon.si-red    { background: var(--red-bg);    color: var(--red); }
.sec-icon.si-orange { background: var(--orange-bg); color: var(--orange); }
.sec-icon.si-ink    { background: var(--surface-3); color: var(--ink-2); }
.sec-title { font-size: 9.5px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.08em; color: var(--ink-2); }

/* ── METRIC GRIDS ── */
.g2 { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--gap); }
.g3 { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--gap); }
.g4 { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: var(--gap); }
.g6 { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: var(--gap); }

/* ── METRIC TILE ── */
.mt {
    background: var(--surface-2); border: 1px solid var(--border);
    border-radius: var(--r); padding: 7px 9px;
    display: flex; flex-direction: column; gap: 1px;
}
.mt-lbl  { font-size: 9px;  color: var(--ink-4); text-transform: uppercase; letter-spacing: 0.05em; font-weight: 600; }
.mt-val  { font-size: 14px; font-weight: 700; color: var(--ink); font-family: 'JetBrains Mono', monospace; letter-spacing: -0.02em; line-height: 1.15; }
.mt-unit { font-size: 9px;  color: var(--ink-4); font-weight: 500; }
.mt.good { background: var(--green-bg); border-color: var(--green-border); }
.mt.good .mt-val { color: var(--green); }
.mt.bad  { background: var(--red-bg);   border-color: var(--red-border); }
.mt.bad  .mt-val { color: var(--red); }
.mt.warn { background: var(--sun-light); border-color: #fde68a; }
.mt.warn .mt-val { color: var(--sun-dark); }

/* ── PEAK / SECONDARY TILE ROW ── */
.peak-row { display: flex; gap: var(--gap); margin-top: var(--gap); }
.peak-tile { flex: 1; background: var(--surface-2); border: 1px solid var(--border); border-radius: var(--r); padding: 7px 9px; }
.peak-lbl  { font-size: 9px;  color: var(--ink-4); text-transform: uppercase; letter-spacing: 0.05em; font-weight: 600; }
.peak-val  { font-size: 12px; font-weight: 700; font-family: 'JetBrains Mono', monospace; color: var(--ink); margin-top: 3px; }
.peak-unit { font-size: 9px;  color: var(--ink-4); font-weight: 400; }

/* ── TWO / THREE-COL ── */
.two-col   { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
.three-col { display: grid; grid-template-columns: 1.4fr 1fr 1fr; gap: 10px; }

/* ── ALARM BADGES ── */
.alarm-wrap { display: flex; gap: var(--gap); }
.alarm-badge { flex: 1; border-radius: var(--r); padding: 8px 10px; display: flex; align-items: center; gap: 8px; border: 1px solid; }
.alarm-badge.no-alarm  { background: var(--green-bg); border-color: var(--green-border); }
.alarm-badge.has-alarm { background: var(--red-bg);   border-color: var(--red-border); }
.alarm-count { font-size: 20px; font-weight: 700; font-family: 'JetBrains Mono', monospace; line-height: 1; }
.no-alarm  .alarm-count { color: var(--green); }
.has-alarm .alarm-count { color: var(--red); }
.alarm-meta { display: flex; flex-direction: column; gap: 1px; }
.alarm-type { font-size: 10px; font-weight: 700; color: var(--ink-2); }
.alarm-hint { font-size: 9px;  color: var(--ink-4); }

/* ── GENERIC DATA TABLE ── */
.data-table {
    width: 100%; border-collapse: collapse;
    font-size: 10px; table-layout: auto;
}
.data-table thead tr { background: var(--surface-3); border-bottom: 1.5px solid var(--border); }
.data-table th {
    padding: 6px 8px; font-weight: 700; color: var(--ink-2);
    text-transform: uppercase; letter-spacing: 0.05em;
    font-size: 9px; white-space: nowrap; text-align: left;
}
.data-table th.r { text-align: right; }
.data-table td {
    padding: 5px 8px; border-bottom: 1px solid var(--border);
    vertical-align: middle;
}
.data-table td.r  { text-align: right; }
.data-table .td-num { font-family: 'JetBrains Mono', monospace; font-weight: 600; color: var(--ink); }
.data-table tbody tr:hover { background: var(--surface-2); }

/* ── INVERTER TABLE ── */
.inv-table { width: 100%; border-collapse: collapse; font-size: 10px; table-layout: fixed; }
.inv-table thead tr { background: var(--surface-3); border-bottom: 1.5px solid var(--border); }
.inv-table th {
    padding: 6px 8px; font-weight: 700; color: var(--ink-2);
    text-transform: uppercase; letter-spacing: 0.05em;
    font-size: 9px; white-space: nowrap; text-align: right;
}
.inv-table th:first-child  { text-align: left; width: 30%; }
.inv-table th:nth-child(2) { width: 18%; }
.inv-table th:nth-child(3) { width: 13%; }
.inv-table th:nth-child(4) { width: 13%; }
.inv-table th:nth-child(5) { width: 13%; }
.inv-table th:last-child   { text-align: center; width: 13%; }
.inv-table td { padding: 5px 8px; border-bottom: 1px solid var(--border); vertical-align: middle; text-align: right; }
.inv-table td:first-child { text-align: left; padding-left: 16px; color: var(--ink-2); }
.inv-table td:last-child  { text-align: center; }
.inv-table .td-num { font-family: 'JetBrains Mono', monospace; font-weight: 600; color: var(--ink); }
.inv-table .td-cap { color: var(--ink-3); }
.inv-table .tr-block td { padding: 5px 8px; font-weight: 700; color: var(--sun-dark); background: var(--sun-light); text-align: left; }

/* ── ALARM TABLE SEVERITY PILLS ── */
.sev-pill {
    font-size: 9px; font-weight: 700;
    padding: 2px 7px; border-radius: 99px;
    display: inline-block; white-space: nowrap;
}
.sev-critical { background: var(--red-bg);    color: var(--red);    border: 1px solid var(--red-border); }
.sev-major    { background: var(--orange-bg); color: var(--orange); border: 1px solid var(--orange-border); }
.sev-minor    { background: var(--sun-light); color: var(--sun-dark); border: 1px solid #fde68a; }
.sev-info     { background: var(--blue-bg);   color: var(--blue);   border: 1px solid var(--blue-border); }
.sev-default  { background: var(--surface-3); color: var(--ink-3);  border: 1px solid var(--border); }

/* ── STATUS PILL ── */
.status-pill { font-size: 9px; font-weight: 700; padding: 2px 7px; border-radius: 99px; display: inline-block; white-space: nowrap; }
.status-online  { background: var(--green-bg); color: var(--green); border: 1px solid var(--green-border); }
.status-offline { background: var(--red-bg);   color: var(--red);   border: 1px solid var(--red-border); }

/* ── NO-DATA PLACEHOLDER ── */
.no-data {
    text-align: center; padding: 18px;
    color: var(--ink-4); font-size: 10px;
    background: var(--surface-2); border-radius: var(--r);
    border: 1px dashed var(--border);
}

/* ── RANGE: SUMMARY STAT TILES ── */
.range-kpi-strip { display: grid; grid-template-columns: repeat(3, 1fr); gap: var(--gap); }
.range-card { background: var(--surface); border: 1px solid var(--border); border-radius: var(--r-lg); box-shadow: var(--sh-md); overflow: hidden; }
.range-card-header { padding: 8px var(--pad); background: linear-gradient(90deg, var(--sun-glow), transparent); border-bottom: 1px solid var(--border); display: flex; align-items: center; gap: 8px; }

/* ── ALARM SUMMARY STRIP (range report) ── */
.alarm-summary-strip {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: var(--gap);
    margin-bottom: 10px;
}
.alarm-sum-tile {
    border-radius: var(--r);
    padding: 8px 10px;
    display: flex;
    align-items: center;
    gap: 8px;
    border: 1px solid;
}
.alarm-sum-tile.sev-crit  { background: var(--red-bg);    border-color: var(--red-border); }
.alarm-sum-tile.sev-maj   { background: var(--orange-bg); border-color: var(--orange-border); }
.alarm-sum-tile.sev-min   { background: var(--sun-light); border-color: #fde68a; }
.alarm-sum-tile.sev-inf   { background: var(--blue-bg);   border-color: var(--blue-border); }
.alarm-sum-tile.sev-all   { background: var(--surface-3); border-color: var(--border); }
.asm-count { font-size: 22px; font-weight: 700; font-family: 'JetBrains Mono', monospace; line-height: 1; }
.sev-crit .asm-count { color: var(--red); }
.sev-maj  .asm-count { color: var(--orange); }
.sev-min  .asm-count { color: var(--sun-dark); }
.sev-inf  .asm-count { color: var(--blue); }
.sev-all  .asm-count { color: var(--ink-2); }
.asm-label { font-size: 9.5px; font-weight: 700; color: var(--ink-2); }
.asm-hint  { font-size: 9px; color: var(--ink-4); margin-top: 1px; }

/* ── FOOTER ── */
.report-footer {
    display: flex; align-items: center; justify-content: space-between;
    padding: 7px 12px; background: var(--surface);
    border: 1px solid var(--border); border-radius: var(--r);
    font-size: 9px; color: var(--ink-4); page-break-inside: avoid;
}
.footer-brand { font-weight: 700; color: var(--sun); font-size: 10px; }

/* ── PRINT ── */
@media print {
    body { background: #fff; padding: 0; margin: 0; }
    .wrap { gap: 6px; }
    .plant-card    { box-shadow: none; page-break-inside: auto; }
    .kpi-strip     { page-break-inside: avoid; }
    .three-col     { page-break-inside: auto; }
    .report-footer { page-break-inside: avoid; }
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
            alarms          =payload.get("alarms", []),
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

{% for p in plants %}
{% set s            = p.get('summary', {}) %}
{% set info         = p.get('plant_info', {}) %}
{% set hier         = p.get('hierarchy', []) %}
{% set show_hier    = p.get('show_hierarchy', False) %}
{% set alarms       = p.get('alarms', []) %}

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
{% set ac_cuf        = s.get('ac_cuf',                     0) | float %}
{% set dc_cuf        = s.get('dc_cuf',                     0) | float %}
{% set act_alert     = s.get('active_alert_count',         0) | int   %}
{% set inactive_comp = s.get('inactive_component_count',   0) | int   %}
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
    <div class="kpi {% if act_alert > 0 %}kpi-red{% else %}kpi-green{% endif %}">
        <div class="kpi-icon">{% if act_alert > 0 %}&#128680;{% else %}&#9989;{% endif %}</div>
        <div class="kpi-val">{{ act_alert }}</div>
        <div class="kpi-unit">total</div>
        <div class="kpi-lbl">Active Alerts</div>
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
            <div class="g3">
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
            </div>
        </div>

        <div class="divider"></div>

        <!-- ── HEALTH + ALARMS (2-col) ── -->
        <div class="two-col">

            <div>
                <div class="sec-head">
                    <div class="sec-icon si-ink">&#128268;</div>
                    <span class="sec-title">Plant Health</span>
                </div>
                <div class="g2">
                    <div class="mt {% if inactive_comp == 0 %}good{% elif inactive_comp > 0 %}warn{% endif %}">
                        <div class="mt-lbl">Inactive Components</div>
                        <div class="mt-val">{{ inactive_comp }}</div>
                        <div class="mt-unit">components</div>
                    </div>
                    <div class="mt {% if act_alert == 0 %}good{% else %}bad{% endif %}">
                        <div class="mt-lbl">Active Alerts</div>
                        <div class="mt-val">{{ act_alert }}</div>
                        <div class="mt-unit">alerts</div>
                    </div>
                </div>
            </div>

            <div>
                <div class="sec-head">
                    <div class="sec-icon si-red">&#9888;</div>
                    <span class="sec-title">Alarms</span>
                </div>
                <div class="alarm-wrap">
                    <div class="alarm-badge {% if act_alert > 0 %}has-alarm{% else %}no-alarm{% endif %}">
                        <div class="alarm-count">{{ act_alert }}</div>
                        <div class="alarm-meta">
                            <div class="alarm-type">Active</div>
                            <div class="alarm-hint">{% if act_alert > 0 %}Attention{% else %}Clear{% endif %}</div>
                        </div>
                    </div>
                    <div class="alarm-badge {% if alarms | length > 0 %}has-alarm{% else %}no-alarm{% endif %}">
                        <div class="alarm-count">{{ alarms | length }}</div>
                        <div class="alarm-meta">
                            <div class="alarm-type">Logged Today</div>
                            <div class="alarm-hint">{% if alarms | length > 0 %}Review below{% else %}Clear{% endif %}</div>
                        </div>
                    </div>
                </div>
            </div>
        </div>

        <!-- ══ ALARM DETAILS TABLE ══ -->
        {% if alarms %}
        <div class="divider"></div>
        <div style="page-break-inside:avoid">
            <div class="sec-head">
                <div class="sec-icon si-red">&#128680;</div>
                <span class="sec-title">Alarm Details ({{ alarms | length }})</span>
            </div>
            <table class="data-table">
                <thead>
                    <tr>
                        <th>Alarm Name</th>
                        <th>Device / Component</th>
                        <th>Severity</th>
                        <th>Status</th>
                        <th>Raised At</th>
                        <th>Cleared At</th>
                    </tr>
                </thead>
                <tbody>
                {% for alarm in alarms %}
                {% set sev = (alarm.get('severity') or alarm.get('alarm_severity') or 'info') | lower %}
                <tr>
                    <td>{{ alarm.get('alarm_name') or alarm.get('name') or '—' }}</td>
                    <td>{{ alarm.get('component_name') or alarm.get('device_name') or '—' }}</td>
                    <td>
                        <span class="sev-pill
                            {% if sev == 'critical' %}sev-critical
                            {% elif sev == 'major'   %}sev-major
                            {% elif sev == 'minor'   %}sev-minor
                            {% elif sev == 'info'    %}sev-info
                            {% else                  %}sev-default{% endif %}">
                            {{ sev | upper }}
                        </span>
                    </td>
                    <td>{{ alarm.get('status') or alarm.get('alarm_status') or '—' }}</td>
                    <td class="td-num">{{ (alarm.get('raised_at') or alarm.get('created_at') or '—') | string | truncate(16, true, '') }}</td>
                    <td class="td-num">{{ (alarm.get('cleared_at') or '—') | string | truncate(16, true, '') }}</td>
                </tr>
                {% endfor %}
                </tbody>
            </table>
        </div>
        {% endif %}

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
    <span>Generated on <strong>{{ report_date }}</strong> &nbsp;&middot;&nbsp; IntelliSolar Monitoring System</span>
    <span class="footer-brand">&#9728; IntelliSolar</span>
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
        <div class="range-kpi-strip">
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
                    <th class="r">AC CUF (%)</th>
                    <th class="r">Alarms</th>
                </tr>
            </thead>
            <tbody>
            {% set ns = namespace(total_gen=0, row_num=1) %}
            {% for row in daily_summaries %}
            {% set ns.total_gen = ns.total_gen + row.get('generation', 0) | float %}
            {% set day_alarm_count = row.get('alarm_count', 0) | int %}
            <tr>
                <td style="color:var(--ink-4);font-size:9px;">{{ ns.row_num }}</td>
                <td><strong>{{ row.get('date', '—') }}</strong></td>
                <td class="r td-num">{{ "%.2f" | format(row.get('generation', 0) | float) }}</td>
                <td class="r td-num">{{ "%.2f" | format(row.get('power_kw', 0) | float) }}</td>
                <td class="r td-num">{{ "%.2f" | format(row.get('pr', 0) | float) }}</td>
                <td class="r td-num">{{ "%.2f" | format(row.get('ac_cuf', 0) | float) }}</td>
                <td class="r">
                    {% if day_alarm_count > 0 %}
                    <span class="sev-pill sev-major">{{ day_alarm_count }}</span>
                    {% else %}
                    <span style="color:var(--green);font-weight:700;font-size:10px;">&#10003;</span>
                    {% endif %}
                </td>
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
                    <td class="r td-num">{{ "%.2f" | format(avg_cuf) }}</td>
                    <td class="r td-num">{{ alarms | length }}</td>
                </tr>
            </tfoot>
        </table>
        {% else %}
        <div class="no-data">No generation data available for this period.</div>
        {% endif %}
    </div>
</div>

<!-- ══ ALARMS TABLE ══ -->
{% if alarms %}
{% set crit_count   = alarms | selectattr('severity', 'equalto', 'critical') | list | length %}
{% set major_count  = alarms | selectattr('severity', 'equalto', 'major')    | list | length %}
{% set minor_count  = alarms | selectattr('severity', 'equalto', 'minor')    | list | length %}
{% set info_count   = alarms | selectattr('severity', 'equalto', 'info')     | list | length %}
<div class="plant-card">
    <div class="plant-header">
        <div class="ph-dot" style="background:var(--red);box-shadow:0 0 5px rgba(220,38,38,0.45)"></div>
        <div class="ph-name">Alarms During Period</div>
        <div class="ph-tags">
            <span class="tag" style="background:var(--red-bg);color:var(--red);border:1px solid var(--red-border)">
                {{ alarms | length }} total
            </span>
            {% if crit_count > 0 %}
            <span class="tag" style="background:var(--red-bg);color:var(--red);border:1px solid var(--red-border)">
                {{ crit_count }} Critical
            </span>
            {% endif %}
            {% if major_count > 0 %}
            <span class="tag" style="background:var(--orange-bg);color:var(--orange);border:1px solid var(--orange-border)">
                {{ major_count }} Major
            </span>
            {% endif %}
            {% if minor_count > 0 %}
            <span class="tag" style="background:var(--sun-light);color:var(--sun-dark);border:1px solid #fde68a">
                {{ minor_count }} Minor
            </span>
            {% endif %}
        </div>
    </div>
    <div class="plant-body">

        <!-- Alarm summary tiles -->
        <div class="alarm-summary-strip">
            <div class="alarm-sum-tile sev-all">
                <div class="asm-count">{{ alarms | length }}</div>
                <div>
                    <div class="asm-label">Total Alarms</div>
                    <div class="asm-hint">{{ start_date }} &#8594; {{ end_date }}</div>
                </div>
            </div>
            <div class="alarm-sum-tile sev-crit">
                <div class="asm-count">{{ crit_count }}</div>
                <div>
                    <div class="asm-label">Critical</div>
                    <div class="asm-hint">Immediate action</div>
                </div>
            </div>
            <div class="alarm-sum-tile sev-maj">
                <div class="asm-count">{{ major_count }}</div>
                <div>
                    <div class="asm-label">Major</div>
                    <div class="asm-hint">Needs attention</div>
                </div>
            </div>
            <div class="alarm-sum-tile sev-min">
                <div class="asm-count">{{ minor_count }}</div>
                <div>
                    <div class="asm-label">Minor / Info</div>
                    <div class="asm-hint">Low priority</div>
                </div>
            </div>
        </div>

        <div class="sec-head">
            <div class="sec-icon si-red">&#128680;</div>
            <span class="sec-title">Alarm Log — {{ start_date }} &#8594; {{ end_date }}</span>
        </div>
        <table class="data-table">
            <thead>
                <tr>
                    <th>#</th>
                    <th>Date</th>
                    <th>Alarm Name</th>
                    <th>Device / Component</th>
                    <th>Severity</th>
                    <th>Status</th>
                    <th>Raised At</th>
                    <th>Cleared At</th>
                </tr>
            </thead>
            <tbody>
            {% for alarm in alarms %}
            {% set sev = (alarm.get('severity') or alarm.get('alarm_severity') or 'info') | lower %}
            <tr>
                <td style="color:var(--ink-4);font-size:9px;">{{ loop.index }}</td>
                <td><strong>{{ alarm.get('date', '—') }}</strong></td>
                <td>{{ alarm.get('alarm_name') or alarm.get('name') or '—' }}</td>
                <td>{{ alarm.get('component_name') or alarm.get('device_name') or '—' }}</td>
                <td>
                    <span class="sev-pill
                        {% if sev == 'critical' %}sev-critical
                        {% elif sev == 'major'   %}sev-major
                        {% elif sev == 'minor'   %}sev-minor
                        {% elif sev == 'info'    %}sev-info
                        {% else                  %}sev-default{% endif %}">
                        {{ sev | upper }}
                    </span>
                </td>
                <td>{{ alarm.get('status') or alarm.get('alarm_status') or '—' }}</td>
                <td class="td-num">{{ (alarm.get('raised_at') or alarm.get('created_at') or '—') | string | truncate(16, true, '') }}</td>
                <td class="td-num">{{ (alarm.get('cleared_at') or '—') | string | truncate(16, true, '') }}</td>
            </tr>
            {% endfor %}
            </tbody>
        </table>
    </div>
</div>
{% endif %}

<!-- ══ FOOTER ══ -->
<div class="report-footer">
    <span>Period: <strong>{{ start_date }}</strong> &#8594; <strong>{{ end_date }}</strong> &nbsp;&middot;&nbsp; IntelliSolar Monitoring System</span>
    <span class="footer-brand">&#9728; IntelliSolar</span>
</div>

</div>
</body>
</html>
"""