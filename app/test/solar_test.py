from app.utils.html_report_builder import HTMLReportGenerator
from app.utils.pdf_generator import PDFGenerator

html_gen = HTMLReportGenerator()
pdf_gen = PDFGenerator()

payload = {
    "tenant": {
        "name": "IntelliSolar Corp"
    },
    "report_date": "2026-06-13",
    "plants": [
        {
            "plant_info": {
                "plant_name": "Surat Solar Park - 1",
                "city": "Surat",
                "district": "Surat",
                "state": "Gujarat",
                "country": "India",
                "dc_capacity_kw": 2500.0,
                "ac_capacity_kw": 2000.0
            },
            "summary": {
                "today_generation_kwh": 9450.5,
                "total_generation_kwh": 1245000.0,
                "peak_power_kw": 1850.2,
                "peak_power_at": "2026-06-13 12:45:00",
                "cuf": 19.68,
                "ac_cuf": 19.68,
                "dc_cuf": 15.75,
                "pr": 78.45,
                "revenue": 47252.5,
                "plant_availability_percent": 99.2,
                "grid_availability_percent": 98.5,
                "inverter_availability_pct": 99.5,
                "active_alarm_count": 1,
                "critical_alarm_count": 0,
                "active_inverter_count": 9,
                "total_inverter_count": 10,
                "active_device_count": 14,
                "total_device_count": 15,
                "irradiation_kwh_m2": 5.42,
                "insolation": 5.35,
                "energy_yield": 4.73,
                "specific_generation": 3.78
            },
            "show_hierarchy": True,
            "hierarchy": [
                {
                    "name": "Block A",
                    "inverters": [
                        {
                            "name": "Inverter A01",
                            "generation_kwh": 945.0,
                            "power_kw": 185.0,
                            "dc_capacity_kw": 250.0,
                            "ac_capacity_kw": 200.0,
                            "is_active": True
                        },
                        {
                            "name": "Inverter A02",
                            "generation_kwh": 910.0,
                            "power_kw": 180.0,
                            "dc_capacity_kw": 250.0,
                            "ac_capacity_kw": 200.0,
                            "is_active": True
                        },
                        {
                            "name": "Inverter A03",
                            "generation_kwh": 0.0,
                            "power_kw": 0.0,
                            "dc_capacity_kw": 250.0,
                            "ac_capacity_kw": 200.0,
                            "is_active": False
                        }
                    ]
                },
                {
                    "name": "Block B",
                    "inverters": [
                        {
                            "name": "Inverter B01",
                            "generation_kwh": 960.0,
                            "power_kw": 190.0,
                            "dc_capacity_kw": 250.0,
                            "ac_capacity_kw": 200.0,
                            "is_active": True
                        }
                    ]
                }
            ]
        }
    ]
}

html = html_gen.generate_html(payload)

pdf_path = pdf_gen.html_to_pdf(html, "solar_report.pdf")

print("PDF generated at:", pdf_path)