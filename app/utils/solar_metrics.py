from typing import Any, List, Optional


class SolarMetrics:

    # ==========================================================
    # SAFE CONVERSION
    # ==========================================================

    @staticmethod
    def safe_float(value: Any) -> float:
        try:
            if value is None:
                return 0.0
            return float(value)
        except (TypeError, ValueError):
            return 0.0

    # ==========================================================
    # SAFE PICK (SKIPS ZERO AS WELL AS NONE)
    # ==========================================================

    @staticmethod
    def safe_pick(*values) -> float:
        """
        Returns first meaningful numeric value.
        Skips None AND zero so fallbacks are actually reached.
        """
        for v in values:
            if v is None:
                continue
            try:
                f = float(v)
                if f > 0:
                    return f
            except (TypeError, ValueError):
                continue
        return 0.0

    # ==========================================================
    # ARRAY HELPERS
    # ==========================================================

    @staticmethod
    def last_valid(arr: Any) -> Optional[float]:
        """
        Given a time-series array like:
            [null, null, 58427.53, 58444.18, 58472.53]
        returns the last non-null numeric value, or None.
        """
        if not isinstance(arr, list):
            return None
        for v in reversed(arr):
            if v is None:
                continue
            try:
                return float(v)
            except (TypeError, ValueError):
                continue
        return None

    @staticmethod
    def max_valid(arr: Any) -> Optional[float]:
        """
        Returns the maximum non-null numeric value from an array, or None.
        """
        if not isinstance(arr, list):
            return None
        values = []
        for v in arr:
            if v is None:
                continue
            try:
                values.append(float(v))
            except (TypeError, ValueError):
                pass
        if not values:
            return None
        return max(values)

    # ==========================================================
    # JSON HELPERS
    # ==========================================================

    @staticmethod
    def get_data_json(history_row=None):
        history_row = history_row or {}
        return history_row.get("data_json") or {}

    @staticmethod
    def get_soft_tag_json(history_row=None):
        """
        Reads soft_tag from inside data_json (not a top-level key).
        Structure: history_row -> data_json -> soft_tag -> { metric: [...] }
        """
        history_row = history_row or {}
        data_json = history_row.get("data_json") or {}
        return data_json.get("soft_tag") or {}

    # ==========================================================
    # COMPONENT TAG MAPPING
    # ==========================================================

    COMPONENT_TAGS = {

    "P": {
        "generation": ["generationToday"],
        "total_generation": ["totalKwh"],
        "power": ["powerKW"],
    },

    "B": {
        "voltage_r": ["voltageR"],
        "voltage_y": ["voltageY"],
        "voltage_b": ["voltageB"],

        "current_r": ["currentR"],
        "current_y": ["currentY"],
        "current_b": ["currentB"],

        "active_power": ["activepower"],
        "reactive_power": ["reactivepower"],
        "apparent_power": ["apparentpower"],

        "power_factor": ["powerfactor"],
        "frequency": ["frequency"],

        "import_energy": ["importenergy"],
        "export_energy": ["exportenergy"],

        "day_first_import": ["dayfirstimport"],
        "day_first_export": ["dayfirstexport"],

        "avg_voltage": ["avg_voltage"],
        "avg_current": ["avg_current"],
    },

    "INV": {
        "generation": [
            "generationToday",
            "dayfirstgeneration",
        ],

        "total_generation": [
            "totalKwh",
            "forwardKwh",
        ],

        "power": [
            "power",
            "powerKW",
        ],

        "dc_power": [
            "dcPower",
            "dcPowerKW",
        ],

        "dc_voltage": [
            "dcVoltage",
        ],

        "voltage_r": ["voltageR"],
        "voltage_y": ["voltageY"],
        "voltage_b": ["voltageB"],

        "current_r": ["currentR"],
        "current_y": ["currentY"],
        "current_b": ["currentB"],

        "efficiency": ["efficiency"],
    },

    "DC": {
        "voltage": ["voltage"],
        "current": ["current"],
        "power": ["power"],
        "energy": ["energy"],

        "generation_time": [
            "generation_time"
        ],

        "day_first_energy": [
            "day_first_energy"
        ],

        "day_first_generation_time": [
            "day_first_generation_time"
        ],

        "cdt": [
            "cdt"
        ],
    },
}

    # ==========================================================
    # GENERIC EXTRACTOR
    # ==========================================================

    @staticmethod
    def extract_metric(
        component_type: str,
        metric_name: str,
        history_row=None,
        processed_data=None,
    ) -> float:

        history_row = history_row or {}
        processed_data = processed_data or {}

        data_json = SolarMetrics.get_data_json(history_row)
        soft_tag_json = SolarMetrics.get_soft_tag_json(history_row)

        tags = (
            SolarMetrics.COMPONENT_TAGS
            .get(component_type, {})
            .get(metric_name, [])
        )

        # 1. processed_data
        for tag in tags:
            value = SolarMetrics.safe_pick(processed_data.get(tag))
            if value > 0:
                return value

        # 2. data_json
        for tag in tags:
            value = SolarMetrics.last_valid(data_json.get(tag))
            if value is not None and value > 0:
                return round(value, 3)

        # 3. soft_tag (nested inside data_json)
        for tag in tags:
            value = SolarMetrics.last_valid(soft_tag_json.get(tag))
            if value is not None and value > 0:
                return round(value, 3)

        return 0.0

    # ==========================================================
    # PEAK EXTRACTOR
    # ==========================================================

    @staticmethod
    def extract_peak_metric(
        component_type: str,
        metric_name: str,
        history_row=None,
    ) -> float:

        data_json = SolarMetrics.get_data_json(history_row)

        tags = (
            SolarMetrics.COMPONENT_TAGS
            .get(component_type, {})
            .get(metric_name, [])
        )

        for tag in tags:
            value = SolarMetrics.max_valid(data_json.get(tag))
            if value is not None:
                return round(value, 3)

        return 0.0

    # ==========================================================
    # GENERATION METRICS
    # ==========================================================

    @staticmethod
    def extract_generation(history_row=None, processed_data=None) -> float:
        """
        Extract today's generation (kWh) from a device data row.

        NOTE — Bug 3 data mapping:
        If INV 2/3/4 show 0 kWh in the report, the most likely cause is
        that device_data rows for those inverters are stored in the DB
        with component_id pointing to the parent ACDB component, not to
        the INV component itself.  This function receives a single row
        and cannot fix a mis-mapped component_id — that must be corrected
        at the data ingestion layer (ETL / device adapter).

        Checklist to diagnose:
          1. SELECT component_id, today_generation FROM device_data
             WHERE date = <report_date>
             → confirm each INV id has its own row.
          2. If all generation is stored under the ACDB component_id,
             fix the adapter that writes device_data to use the correct
             INV component_id from the components table.
          3. As a temporary workaround, ReportPayloadBuilder can push
             ACDB device data down proportionally to its INV children
             (add a redistribute_ac_data() step after attach_dc_source_data).
        """
        history_row = history_row or {}
        processed_data = processed_data or {}

        data_json = history_row.get("data_json") or {}

        # 1. Flat DB columns (skip if zero — means not populated)
        flat = SolarMetrics.safe_pick(history_row.get("today_generation"))
        if flat > 0:
            return flat

        # 2. Scalar keys in processed_data (today feed)
        scalar = SolarMetrics.safe_pick(processed_data.get("generationToday"))
        if scalar > 0:
            # today feed scalar is in Wh → convert to kWh
            return round(scalar / 1000, 3)

        # 3. Array in data_json → last non-null value (Wh → kWh)
        raw = SolarMetrics.last_valid(data_json.get("generationToday"))
        if raw is not None and raw > 0:
            return round(raw / 1000, 3)

        # 4. Array fallback: forwardGenerationTotal (Wh → kWh)
        raw = SolarMetrics.last_valid(data_json.get("forwardGenerationTotal"))
        if raw is not None and raw > 0:
            return round(raw / 1000, 3)

        return 0.0

    @staticmethod
    def extract_total_generation(history_row=None, processed_data=None) -> float:
        history_row = history_row or {}
        processed_data = processed_data or {}

        data_json = history_row.get("data_json") or {}

        # 1. Flat DB column
        flat = SolarMetrics.safe_pick(history_row.get("total_generation"))
        if flat > 0:
            return flat

        # 2. Scalar in processed_data
        scalar = SolarMetrics.safe_pick(
            processed_data.get("totalKwh"),
            processed_data.get("forwardKwh"),
        )
        if scalar > 0:
            return scalar

        # 3. Array in data_json → last non-null (already kWh for totalKwh)
        raw = SolarMetrics.last_valid(data_json.get("totalKwh"))
        if raw is not None and raw > 0:
            return round(raw, 3)

        raw = SolarMetrics.last_valid(data_json.get("forwardKwh"))
        if raw is not None and raw > 0:
            return round(raw, 3)

        return 0.0

    # ==========================================================
    # POWER METRICS
    # ==========================================================

    @staticmethod
    def extract_peak_power(history_row=None, processed_data=None) -> float:
        history_row = history_row or {}
        processed_data = processed_data or {}

        data_json = history_row.get("data_json") or {}

        # 1. Flat DB column
        flat = SolarMetrics.safe_pick(history_row.get("peak_power_kw"))
        if flat > 0:
            return flat

        # 2. Array in data_json → max non-null value (peak = highest reading)
        arr = data_json.get("powerKW")
        if isinstance(arr, list):
            values = [float(v) for v in arr if v is not None]
            if values:
                return round(max(values), 3)

        # 3. Scalar fallback from processed_data
        scalar = SolarMetrics.safe_pick(processed_data.get("powerKW"))
        if scalar > 0:
            return scalar

        return 0.0

    @staticmethod
    def extract_dc_power(processed_data=None, history_row=None) -> float:
        processed_data = processed_data or {}
        history_row = history_row or {}

        data_json = history_row.get("data_json") or {}

        arr = data_json.get("dcPowerKW")
        if isinstance(arr, list):
            values = [float(v) for v in arr if v is not None]
            if values:
                return round(max(values), 3)

        return SolarMetrics.safe_pick(processed_data.get("dcPowerKW"))

    # ==========================================================
    # ENVIRONMENT METRICS
    # ==========================================================

    @staticmethod
    def extract_efficiency(processed_data=None, history_row=None) -> float:
        """
        Extract efficiency for INV component.
        Lookup order:
          1. data_json["efficiency"] array  → last valid value
          2. processed_data["efficiency"]   → scalar
          3. data_json["soft_tag"]["efficiency"] array → last valid value
        """
        processed_data = processed_data or {}
        history_row = history_row or {}

        data_json = SolarMetrics.get_data_json(history_row)
        soft_tag_json = SolarMetrics.get_soft_tag_json(history_row)

        # 1. data_json array
        raw = SolarMetrics.last_valid(data_json.get("efficiency"))
        if raw is not None and raw > 0:
            return round(raw, 3)

        # 2. processed_data scalar
        scalar = SolarMetrics.safe_pick(processed_data.get("efficiency"))
        if scalar > 0:
            return scalar

        # 3. soft_tag inside data_json
        raw = SolarMetrics.last_valid(soft_tag_json.get("efficiency"))
        if raw is not None and raw > 0:
            return round(raw, 3)

        return 0.0

    @staticmethod
    def extract_temperature(processed_data=None, history_row=None) -> float:
        processed_data = processed_data or {}
        history_row = history_row or {}

        data_json = SolarMetrics.get_data_json(history_row)

        raw = SolarMetrics.last_valid(data_json.get("temperature"))
        if raw is not None and raw > 0:
            return round(raw, 3)

        return SolarMetrics.safe_pick(processed_data.get("temperature"))

    # ==========================================================
    # KPI METRICS
    # ==========================================================

    @staticmethod
    def calculate_pr(
        generation_kwh: float,
        irradiation_kwh_m2: float,
        dc_capacity_kw: float,
    ) -> float:
        generation = SolarMetrics.safe_float(generation_kwh)
        irradiation = SolarMetrics.safe_float(irradiation_kwh_m2)
        capacity = SolarMetrics.safe_float(dc_capacity_kw)

        if generation <= 0 or irradiation <= 0 or capacity <= 0:
            return 0.0

        reference = capacity * irradiation
        if reference <= 0:
            return 0.0

        return round((generation / reference) * 100, 2)

    @staticmethod
    def calculate_cuf(
        generation_kwh: float,
        dc_capacity_kw: float,
        hours: int = 24,
    ) -> float:
        generation = SolarMetrics.safe_float(generation_kwh)
        capacity = SolarMetrics.safe_float(dc_capacity_kw)

        if capacity <= 0 or hours <= 0:
            return 0.0

        return round((generation / (capacity * hours)) * 100, 2)

    @staticmethod
    def calculate_specific_yield(
        generation_kwh: float,
        dc_capacity_kw: float,
    ) -> float:
        generation = SolarMetrics.safe_float(generation_kwh)
        capacity = SolarMetrics.safe_float(dc_capacity_kw)

        if capacity <= 0:
            return 0.0

        return round(generation / capacity, 2)

    @staticmethod
    def calculate_availability(
        active_devices: int,
        total_devices: int,
    ) -> float:
        if total_devices <= 0:
            return 0.0

        return round((active_devices / total_devices) * 100, 2)