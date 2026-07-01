from datetime import date, timedelta
from uuid import UUID
import json
import os
from typing import List
from app.utils.pdf_generator import PDFGenerator
from app.repository.report_queries import ReportQueries
from app.utils.html_report_builder import HTMLReportGenerator
from app.utils.solar_metrics import SolarMetrics
from app.core.logger import logger


class ReportBuilder:

    def __init__(self):
        self.repo           = ReportQueries()
        self.html_generator = HTMLReportGenerator()

    # ==========================================================
    # DAILY REPORT
    # ==========================================================

    async def build_daily_report(
        self,
        plant_id: UUID,
        report_date: date,
        generate_html: bool = False,
        generate_pdf: bool = False,
        show_hierarchy: bool = True,
    ) -> dict:
        logger.info(f"Building report plant={plant_id}, date={report_date}, show_hierarchy={show_hierarchy}")

        plant      = await self.repo.get_plant(plant_id)            or {}
        stats      = await self.repo.get_plant_stats(plant_id, report_date) or {}
        tenant     = await self.repo.get_tenant_by_plant_id(plant_id) or {}
        user       = await self.repo.get_user_by_plant_id(plant_id)   or {}
        components = await self.repo.get_plant_components(plant_id)   or []

        history_data = await self.repo.get_history_device_data(plant_id, report_date) or []
        today_data   = await self.repo.get_today_device_data(plant_id, report_date)   or []

        history_map = {
            str(r["component_id"]): r
            for r in history_data
            if r.get("component_id")
        }
        today_map = {
            str(r["device_id"]): r
            for r in today_data
            if r.get("device_id")
        }

        hierarchy = (
            self._build_hierarchy(
                components=components,
                history_map=history_map,
                today_map=today_map,
            )
            if show_hierarchy
            else []
        )

        summary = self._build_summary(
            stats=stats,
            report_date=report_date,
            plant=plant,
            tenant=tenant,
            user=user,
        )
        whatsapp_message = self._build_whatsapp_message(
            summary=summary,
            report_date=report_date,
        )

        response = {
            "tenant"   : tenant,
            "plant"    : plant,
            "summary"  : summary,
            "hierarchy": hierarchy,
            "message"  : whatsapp_message,
            "pdf_url"  : None,
        }

        if generate_html or generate_pdf:
            html_content = self.html_generator.generate_html(
                payload={
                    "tenant"     : tenant,
                    "report_date": str(report_date),
                    "plants": [
                        {
                            "plant_info"    : plant,
                            "summary"       : summary,
                            "hierarchy"     : hierarchy,
                            "show_hierarchy": show_hierarchy,
                        }
                    ],
                }
            )

            if generate_html:
                response["html_content"] = html_content

            if generate_pdf:
                base_url    = os.getenv("BASE_URL", "").rstrip("/")
                reports_dir = "reports"
                os.makedirs(reports_dir, exist_ok=True)
                
                plant_name = plant.get("plant_name","plant").replace(" ","_")
            
                pdf_gen     = PDFGenerator()
                filename    = PDFGenerator.generate_filename(
                    prefix=f"solar_{str(plant_name)[:8]}_{report_date}"
                )
                output_path = os.path.join(reports_dir, filename)
                pdf_gen.html_to_pdf(html_content, output_path)
                response["pdf_url"] = f"{base_url}/reports/{filename}"

        return response

    # ==========================================================
    # RANGE REPORT
    # ==========================================================

    async def build_range_report(
        self,
        plant_id: UUID,
        start_date: date,
        end_date: date,
        generate_pdf: bool = True,
    ) -> dict:
        """
        Aggregate multiple daily reports into a single summary.
        Generates a PDF by default (generate_pdf=True).
        """

        plant  = await self.repo.get_plant(plant_id)              or {}
        tenant = await self.repo.get_tenant_by_plant_id(plant_id) or {}
        user   = await self.repo.get_user_by_plant_id(plant_id)   or {}

        total_generation = 0.0
        total_pr         = 0.0
        total_cuf        = 0.0
        total_ac_pr      = 0.0
        total_dc_pr      = 0.0
        total_energy_yield = 0.0
        days             = 0
        daily_rows       = []
        daily_summaries  = []

        current_date = start_date
        while current_date <= end_date:
            daily   = await self.build_daily_report(
                plant_id=plant_id,
                report_date=current_date,
                show_hierarchy=False,
            )
            summary      = daily["summary"]

            generation   = float(summary.get("today_generation_kwh") or 0)
            pr_day       = float(summary.get("pr")                   or 0)
            cuf_day      = float(summary.get("ac_cuf")               or 0)  
            ac_pr_day    = float(summary.get("ac_pr")                or 0)
            dc_pr_day    = float(summary.get("dc_pr")                or 0)
            yield_day    = float(summary.get("energy_yield")         or 0)

            total_generation += generation
            total_pr         += pr_day
            total_cuf        += cuf_day
            total_ac_pr      += ac_pr_day
            total_dc_pr      += dc_pr_day
            total_energy_yield += yield_day

            daily_rows.append(f"{current_date.strftime('%d %b')} → {generation:,.1f} kWh")

            daily_summaries.append({
                "date"       : current_date.strftime("%d %b %Y"),
                "generation" : round(generation, 2),
                "pr"         : round(pr_day, 2),
                "ac_cuf"     : round(cuf_day, 2),
                "power_kw"   : float(summary.get("power_kw") or 0),
                "energy_yield": round(yield_day, 2),
                "ac_pr"      : round(ac_pr_day, 2),
                "dc_pr"      : round(dc_pr_day, 2),
            })

            days         += 1
            current_date += timedelta(days=1)

        avg_pr  = round(total_pr  / days, 2) if days else 0.0
        avg_cuf = round(total_cuf / days, 2) if days else 0.0
        avg_ac_pr = round(total_ac_pr / days, 2) if days else 0.0
        avg_dc_pr = round(total_dc_pr / days, 2) if days else 0.0
        avg_energy_yield = round(total_energy_yield / days, 2) if days else 0.0

        message = (
            f"📊 *Solar Performance Report*\n\n"
            f"👤 {user.get('full_name')   or '-'}\n"
            f"🏢 {tenant.get('name')      or '-'}\n"
            f"🏭 {plant.get('plant_name') or '-'}\n\n"
            f"📅 Period:\n"
            f"{start_date} → {end_date}\n\n"
            f"⚡ Total Generation\n"
            f"{total_generation:,.1f} kWh\n\n"
            f"📈 Average PR\n"
            f"{avg_pr:.2f}%\n\n"
            f"📈 Average AC/DC PR\n"
            f"{avg_ac_pr:.2f}% / {avg_dc_pr:.2f}%\n\n"
            f"🔋 Average CUF\n"
            f"{avg_cuf:.2f}%\n\n"
            f"🌱 Average Yield\n"
            f"{avg_energy_yield:.2f} kWh/kW\n\n"
            f"📆 Daily Generation\n"
            + "\n".join(daily_rows[:30])
        )

        range_summary = {
            "total_generation": total_generation,
            "avg_pr"          : avg_pr,
            "avg_cuf"         : avg_cuf,
            "avg_ac_pr"       : avg_ac_pr,
            "avg_dc_pr"       : avg_dc_pr,
            "avg_energy_yield": avg_energy_yield,
            "days"            : days,
        }

        response = {
            "message"        : message,
            "summary"        : range_summary,
            "daily_summaries": daily_summaries,
            "pdf_url"        : None,
        }

        if generate_pdf:
            try:
                html_content = self.html_generator.generate_range_html(
                    payload={
                        "tenant"         : tenant,
                        "plant"          : plant,
                        "user"           : user,
                        "start_date"     : str(start_date),
                        "end_date"       : str(end_date),
                        "summary"        : range_summary,
                        "daily_summaries": daily_summaries,
                    }
                )

                base_url    = os.getenv("BASE_URL", "").rstrip("/")
                reports_dir = "reports"
                os.makedirs(reports_dir, exist_ok=True)
                
                plant_name = plant.get("plant_name","plant").replace(" ","_")

                pdf_gen     = PDFGenerator()
                filename    = PDFGenerator.generate_filename(
                    prefix=f"solar_{str(plant_name)[:8]}_{start_date}_to_{end_date}"
                )
                output_path = os.path.join(reports_dir, filename)
                pdf_gen.html_to_pdf(html_content, output_path)
                response["pdf_url"] = f"{base_url}/reports/{filename}"

                logger.info(f"Range PDF generated: {response['pdf_url']}")

            except Exception as e:
                logger.exception(f"Range PDF generation failed, falling back to text: {e}")

        return response

    # ==========================================================
    # HIERARCHY BUILDER
    # ==========================================================

    @staticmethod
    def _parse_json_field(value) -> dict:
        if isinstance(value, dict):
            return value
        if isinstance(value, str):
            try:
                return json.loads(value)
            except (ValueError, TypeError):
                pass
        return {}

    @staticmethod
    def _extract_last_valid(data: dict, keys: list) -> float:
        for key in keys:
            val = data.get(key)
            if val is None:
                continue

            if not isinstance(val, list):
                try:
                    f = float(val)
                    if f > 0:
                        return round(f, 2)
                except (TypeError, ValueError):
                    continue
                continue

            flat = []
            for item in val:
                if isinstance(item, list):
                    flat.extend(item)
                elif item is not None:
                    flat.append(item)

            for v in reversed(flat):
                if v is None:
                    continue
                try:
                    f = float(v)
                    if f > 0:
                        return round(f, 2)
                except (TypeError, ValueError):
                    continue

        return 0.0

    def _build_hierarchy(
        self,
        components: list,
        history_map: dict,
        today_map: dict,
    ) -> list:

        def get_metrics(component: dict) -> dict:
            component_id = str(component.get("id")        or "")
            device_id    = str(component.get("device_id") or "")
            comp_type    = component.get("component_type", "")

            history_row = history_map.get(component_id) or {}
            today_row   = today_map.get(device_id)      or {}

            processed = self._parse_json_field(today_row.get("processed_data"))
            data_json = self._parse_json_field(history_row.get("data_json"))
            history_row = {**history_row, "data_json": data_json}

            logger.info(
                f"get_metrics: name={component.get('component_name')} "
                f"type={comp_type} "
                f"component_id={component_id} "
                f"device_id={device_id} "
                f"history_found={bool(data_json)} "
                f"today_found={bool(processed)} "
                f"processed_keys={list(processed.keys())[:5]} "
                f"data_json_keys={list(data_json.keys())[:5]}"
            )

            source = processed or data_json

            if comp_type == "DC":
                return {
                    "generation_kwh": 0.0,
                    "energy_kwh"    : self._extract_last_valid(source, ["energy", "Energy", "CDT"]),
                    "power_kw"      : self._extract_last_valid(source, ["power", "Power"]),
                }

            if comp_type == "INV":
                return {
                    "generation_kwh": self._extract_last_valid(
                        source, ["generationToday", "CDT", "energy", "Energy", "generation"]
                    ),
                    "energy_kwh": 0.0,
                    "power_kw"  : self._extract_last_valid(source, ["power", "Power", "powerKW"]),
                }

            return {
                "generation_kwh": SolarMetrics.extract_metric(
                    comp_type, "generation",
                    history_row=history_row,
                    processed_data=processed,
                ),
                "power_kw"      : SolarMetrics.extract_metric(
                    comp_type, "power",
                    history_row=history_row,
                    processed_data=processed,
                ),
                "energy_kwh"    : SolarMetrics.extract_metric(
                    comp_type, "energy",
                    history_row=history_row,
                    processed_data=processed,
                ),
            }

        children_map: dict[str, list] = {}
        for c in components:
            pid = str(c.get("parent_id") or "root")
            children_map.setdefault(pid, []).append(c)

        blocks    = [c for c in components if c["component_type"] == "B"]
        hierarchy = []

        for block in blocks:
            block_id = str(block["id"])

            inverters = [
                c for c in children_map.get(block_id, [])
                if c["component_type"] == "INV"
            ]
            for ac in children_map.get(block_id, []):
                if ac["component_type"] == "AC":
                    inverters += [
                        c for c in children_map.get(str(ac["id"]), [])
                        if c["component_type"] == "INV"
                    ]

            block_inverters = []
            for inv in sorted(inverters, key=lambda x: x.get("component_name", "")):
                inv_id      = str(inv["id"])
                inv_metrics = get_metrics(inv)

                dc_channels = []
                for dc in sorted(
                    [c for c in children_map.get(inv_id, []) if c["component_type"] == "DC"],
                    key=lambda x: x.get("component_name", ""),
                ):
                    dc_metrics = get_metrics(dc)
                    dc_channels.append({
                        "id"        : str(dc["id"]),
                        "name"      : dc.get("component_name"),
                        "code"      : dc.get("component_code"),
                        "is_active" : dc.get("is_active"),
                        "energy_kwh": dc_metrics["energy_kwh"],
                        "power_kw"  : dc_metrics["power_kw"],
                    })

                block_inverters.append({
                    "id"            : inv_id,
                    "name"          : inv.get("component_name"),
                    "code"          : inv.get("component_code"),
                    "is_active"     : inv.get("is_active"),
                    "dc_capacity_kw": float(inv.get("dc_capacity_kw") or 0),
                    "ac_capacity_kw": float(inv.get("ac_capacity_kw") or 0),
                    "generation_kwh": inv_metrics["generation_kwh"],
                    "power_kw"      : inv_metrics["power_kw"],
                    "dc_channels"   : dc_channels,
                })

            hierarchy.append({
                "id"       : block_id,
                "name"     : block.get("component_name"),
                "code"     : block.get("component_code"),
                "inverters": block_inverters,
            })

        return hierarchy

    # ==========================================================
    # SUMMARY BUILDER
    # ==========================================================
    

    import json

    def _build_summary(
        self,
        stats: dict,
        report_date: date,
        plant: dict = {},
        tenant: dict = {},
        user: dict = {},
    ) -> dict:
        
        metrics = stats.get("stats") or {}

        if isinstance(metrics,str):
            try:
                metrics = json.loads(metrics)
            except (TypeError,ValueError):
                metrics = {}
        logger.info(f"stats type: {type(stats)}")
        logger.info(f"metrics type: {type(metrics)}")
        logger.info(f"metrics value: {metrics}")
        return {
            # ── Identity ──────────────────────────────────────
            "user_full_name": user.get("full_name"),
            "tenant_name"   : tenant.get("name"),
            "plant_name"    : plant.get("plant_name") or stats.get("plant_name"),
            "plant_location": ", ".join(filter(None, [
                plant.get("city"),
                plant.get("state"),
                plant.get("country"),
            ])),
            "dc_capacity_kw": float(stats.get("dc_capacity_kw") or plant.get("dc_capacity_kw") or 0),
            "ac_capacity_kw": float(stats.get("ac_capacity_kw") or plant.get("ac_capacity_kw") or 0),

            # ── Date ──────────────────────────────────────────
            "date": str(stats.get("date") or report_date),

            # ── Generation ────────────────────────────────────
            "today_generation_kwh": float(metrics.get("today_generation_kwh") or 0),
            "total_generation_kwh": float(metrics.get("total_generation_kwh") or 0),
            "today_export_kwh"    : float(metrics.get("today_export_kwh")     or 0),
            "total_export_kwh"    : float(metrics.get("total_export_kwh")     or 0),
            "today_import_kwh"    : float(metrics.get("today_import_kwh")     or 0),
            "total_import_kwh"    : float(metrics.get("total_import_kwh")     or 0),
            "power_kw"            : float(metrics.get("power_kw")             or 0),
            "import_power_kw"     : float(metrics.get("import_power_kw")      or 0),

            # ── Performance ───────────────────────────────────
            "pr"    : float(metrics.get("pr")     or 0),
            "ac_cuf": float(metrics.get("ac_cuf") or 0),
            "dc_cuf": float(metrics.get("dc_cuf") or 0),
            "dc_pr" : float(metrics.get("dc_pr") or 0),
            "ac_pr" : float(metrics.get("ac_pr") or 0),
            "energy_yield" : float(metrics.get("energy_yield") or 0),

            # ── Health ────────────────────────────────────────
            "active_alert_count": int(metrics.get("active_alert_count") or 0),
            "active_alarm_count": int(metrics.get("active_alarm_count") or 0),
            "resolved_alarm_count": int(metrics.get("resolved_alarm_count") or 0),
            "active_component_count": int(metrics.get("active_component_count") or 0),
            "inactive_component_count": int(metrics.get("inactive_component_count") or 0),

            "last_data_at": stats.get("last_data_at"),
        }

    # ==========================================================
    # WHATSAPP MESSAGE
    # ==========================================================
    @staticmethod
    def _extract_latest_status(value) -> tuple:
        data = value
        if isinstance(value,str):
            try:
                data = json.loads(value)
            except (ValueError,TypeError):
                return "unknown",""
        
        if isinstance(data,dict) and data:
            latest_ts = max(data.keys())
            return str(data[latest_ts]),str(latest_ts)
        
        if isinstance(data,list) and data:
            if all(isinstance(r,dict) for r in data):
                def _ts(record):
                    return record.get("at") or record.get("timestamp") or record.get("time") or ""
                latest = max(data,key=_ts)
            else:
                latest = data[-1]

            
            if isinstance(latest,dict):
                status = latest.get("status") or latest.get("value") or latest.get("state") or "unknown"
                ts = latest.get("at") or latest.get("timestamp") or latest.get("time") or ""
                return str(status),str(ts)
            
            return str(latest),""
        
        return "unknown",""

    @staticmethod
    def _pct_bar(pct: float, width: int = 6) -> str:
        filled = round((min(pct, 100) / 100) * width)
        return "🟩" * filled + "⬜" * (width - filled)

    def _build_whatsapp_message(
        self,
        summary: dict,
        report_date: date,
    ) -> str:

        def g(key, default=0):
            return summary.get(key) or default

        name     = summary.get("user_full_name") or "N/A"
        tenant   = summary.get("tenant_name")    or "N/A"
        plant    = summary.get("plant_name")     or "N/A"
        location = summary.get("plant_location") or "N/A"

        inactive_comp    = g("inactive_component_count")
        active_comp      = g("active_component_count")
        active_alerts    = g("active_alert_count")
        active_alarms    = g("active_alarm_count")
        resolved_alarms  = g("resolved_alarm_count")

        lines = [
            f"☀️ *SOLAR REPORT* | {report_date.strftime('%d-%m-%Y')}",
            "",
            f"👤 {name}",
            f"🏢 {tenant}  |  🏭 {plant}",
            f"📍 {location}",
            "",
            "━" * 26,
            "⚡ *GENERATION*",
            f"  Today       : {g('today_generation_kwh'):>10,.1f} kWh",
            f"  Lifetime    : {g('total_generation_kwh'):>10,.1f} kWh",
            f"  Power       : {g('power_kw'):>10,.1f} kW",
            f"  Import Pwr  : {g('import_power_kw'):>10,.1f} kW",
            f"  Export Today: {g('today_export_kwh'):>10,.1f} kWh",
            f"  Export Life : {g('total_export_kwh'):>10,.1f} kWh",
            f"  Import Today: {g('today_import_kwh'):>10,.1f} kWh",
            f"  Import Life : {g('total_import_kwh'):>10,.1f} kWh",
            "",
            "━" * 26,
            "📊 *PERFORMANCE*",
            f"  PR     : {g('pr'):>7.2f} %",
            f"  AC PR  : {g('ac_pr'):>7.2f} %",
            f"  DC PR  : {g('dc_pr'):>7.2f} %",
            f"  AC CUF : {g('ac_cuf'):>7.2f} %",
            f"  DC CUF : {g('dc_cuf'):>7.2f} %",
            f"  Yield  : {g('energy_yield'):>7.2f} kWh/kW",
            "",
            "━" * 26,
            "✅ *HEALTH*",
            f"  Active Alerts       : {int(active_alerts)}",
            f"  Active Alarms       : {int(active_alarms)}",
            f"  Resolved Alarms     : {int(resolved_alarms)}",
            f"  Active Components   : {int(active_comp)}",
            f"  Inactive Components : {int(inactive_comp)}",
            "",
            "━" * 26,
            "🌱 _Powered by IntelliSolar_",
        ]

        msg = "\n".join(lines)

        if len(msg) > 1580:
            msg = msg[:1577] + "..."

        return msg.strip()
    

    async def build_plant_status_message(self,plant_id: UUID) -> dict:

        row = await self.repo.get_latest_plant_status(plant_id)
        if not row:
            return {"message":"No status data found for this plant yet"}
        
        status, status_at = self._extract_latest_status(row.get("status_history"))
        icon = "🟢" if status.lower() == "online" else "🔴" if status.lower() == "offline" else "⚪"


        lines = [
            f"{icon} * {row.get('plant_name') or 'Plant'}*",
            f"Status     : {status.upper()}",
            f"Since      : {status_at or 'N/A'}",
            f"Power Now  : {float(row.get('power_kw') or 0):,.1f} kW",
            f"Today Gen  : {float(row.get('today_generation_kwh') or 0):,.1f} kWh",
            f"Alerts     : {int(row.get('active_alert_count') or 0)}",
            f"Inactive   : {int(row.get('inactive_component_count') or 0)} components",
            f"Last Data At  : {str(row.get('last_data_at') or 'N/A')[:16]}",
        ]

        return {
            "plant_id": str(plant_id),
            "status"  : status,
            "message" : "\n".join(lines),
        }
    

    async def build_plant_status_summary(self,plant_ids:List[UUID]) -> dict:
        rows = await self.repo.get_latest_status_for_plants(plant_ids)

        if not rows:
            return {
                "message":"No plants"
            }
        
        blocks = []
        for row in rows:
            status, _ = self._extract_latest_status(row.get("status_history"))
            status, _ = self._extract_latest_status(row.get("status_history"))
            icon = "🟢" if status.lower() == "online" else "🔴" if status.lower() == "offline" else "⚪"
            blocks.append(f"{icon} {row.get('plant_name') or 'Plant'} — {status.upper()}")

        message = "📋 *PLANT STATUS*\n\n" + "\n".join(blocks)
        return {"message": message, "plants": rows}
