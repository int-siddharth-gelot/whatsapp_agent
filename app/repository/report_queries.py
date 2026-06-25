from datetime import date, timedelta
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID

from app.core.database import db_manager
from app.core.logger import logger


class ReportPeriod(str, Enum):
    TODAY = "today"
    YESTERDAY = "yesterday"
    CUSTOM = "custom"
    LAST_7_DAYS = "last_7_days"
    LAST_MONTH = "last_month"


class UserRole(str, Enum):
    TENANT = "tenant"
    USER   = "user"


def resolve_date_range(
    period: ReportPeriod,
    reference_date: date,
    custom_start: Optional[date] = None,
    custom_end: Optional[date] = None,
) -> Tuple[date, date]:
    """
    Resolve a ReportPeriod into a (start_date, end_date) tuple.

    For TODAY and YESTERDAY the range is a single day (start == end).
    For CUSTOM, both custom_start and custom_end must be provided.
    """
    if period == ReportPeriod.TODAY:
        return reference_date, reference_date

    if period == ReportPeriod.YESTERDAY:
        yesterday = reference_date - timedelta(days=1)
        return yesterday, yesterday

    if period == ReportPeriod.LAST_7_DAYS:
        return reference_date - timedelta(days=6), reference_date

    if period == ReportPeriod.LAST_MONTH:
        first_of_current = reference_date.replace(day=1)
        last_month_end = first_of_current - timedelta(days=1)
        last_month_start = last_month_end.replace(day=1)
        return last_month_start, last_month_end

    if period == ReportPeriod.CUSTOM:
        if custom_start is None or custom_end is None:
            raise ValueError("custom_start and custom_end are required for CUSTOM period")
        return custom_start, custom_end

    raise ValueError(f"Unknown period: {period}")


class ReportQueries:
    """
    Repository layer for report generation.

    Responsibilities:
    - Plant information
    - Plant summary statistics
    - Component hierarchy
    - Device data:
        TODAY               → today_device_data   (live/intraday rows)
        YESTERDAY / CUSTOM
        LAST_7_DAYS /
        LAST_MONTH          → history_device_data (daily-aggregated rows)
    - Alarm data

    Role-based plant access
    -----------------------
    TENANT  → get_plants_by_tenant()   all active plants under the tenant
    USER    → get_plants_by_user()     only plants assigned to that user

    Recommended dispatcher:
        ReportQueries.get_accessible_plants(role, tenant_id, user_id)
    """

    # ==========================================================
    # PLANT
    # ==========================================================

    @staticmethod
    async def get_plant(
        plant_id: UUID,
    ) -> Optional[Dict[str, Any]]:
        try:
            logger.info(f"Fetching plant. plant_id={plant_id}")

            query = """
                SELECT
                    id,
                    tenant_id,
                    plant_name,
                    dc_capacity_kw,
                    ac_capacity_kw,
                    city,
                    district,
                    state,
                    country,
                    timezone,
                    is_active
                FROM plants
                WHERE id = $1::uuid
            """

            rows = await db_manager.execute_query(query, plant_id)

            return dict(rows[0]) if rows else None

        except Exception:
            logger.exception(f"Failed fetching plant. plant_id={plant_id}")
            raise

    # ----------------------------------------------------------
    # ROLE-BASED PLANT ACCESS
    # ----------------------------------------------------------
    @staticmethod
    async def get_plants_by_tenant(
        tenant_id: UUID,
    ) -> List[Dict[str, Any]]:
        """
        TENANT role — return ALL active plants that belong to this tenant.
        """
        try:
            logger.info(f"Fetching all plants for tenant. tenant_id={tenant_id}")

            query = """
                SELECT
                    id,
                    tenant_id,
                    plant_name,
                    dc_capacity_kw,
                    ac_capacity_kw,
                    city,
                    district,
                    state,
                    country,
                    timezone,
                    is_active
                FROM plants
                WHERE tenant_id = $1::uuid
                AND is_active = TRUE
                ORDER BY plant_name
            """

            rows = await db_manager.execute_query(query, tenant_id)

            return [dict(row) for row in rows]

        except Exception:
            logger.exception(
                f"Failed fetching plants for tenant. tenant_id={tenant_id}"
            )
            raise

    @staticmethod
    async def get_plants_by_user(
        user_id: UUID,
    ) -> List[Dict[str, Any]]:
        """
        USER role — return only the plants explicitly assigned to this user.
        Assumes the users table has a plant_ids UUID[] column.
        """
        try:
            logger.info(f"Fetching plants for user. user_id={user_id}")

            query = """
                SELECT
                    p.id,
                    p.tenant_id,
                    p.plant_name,
                    p.dc_capacity_kw,
                    p.ac_capacity_kw,
                    p.city,
                    p.district,
                    p.state,
                    p.country,
                    p.timezone,
                    p.is_active
                FROM plants p
                JOIN users u ON p.id = ANY(u.plant_ids)
                WHERE u.id = $1::uuid
                AND u.is_active = TRUE
                AND p.is_active = TRUE
                ORDER BY p.plant_name
            """

            rows = await db_manager.execute_query(query, user_id)

            return [dict(row) for row in rows]

        except Exception:
            logger.exception(
                f"Failed fetching plants for user. user_id={user_id}"
            )
            raise

    @staticmethod
    async def get_accessible_plants(
        role: UserRole,
        tenant_id: UUID,
        user_id: Optional[UUID] = None,
    ) -> List[Dict[str, Any]]:
        """
        Single entry-point for role-based plant access.

        Routing
        -------
        TENANT  →  all active plants under the tenant   (tenant_id required)
        USER    →  only plants assigned to the user     (user_id required)

        Usage
        -----
        # Tenant sees all their plants
        plants = await ReportQueries.get_accessible_plants(
            role=UserRole.TENANT,
            tenant_id=tenant_id,
        )
        # Regular user sees only their assigned plants
        plants = await ReportQueries.get_accessible_plants(
            role=UserRole.USER,
            tenant_id=tenant_id,
            user_id=user_id,
        )
        """
        if role == UserRole.TENANT:
            return await ReportQueries.get_plants_by_tenant(tenant_id)

        if role == UserRole.USER:
            if user_id is None:
                raise ValueError("user_id is required for USER role")
            return await ReportQueries.get_plants_by_user(user_id)

        raise ValueError(f"Unknown role: {role}")

    # ==========================================================
    # PLANT SUMMARY
    # ==========================================================
    @staticmethod
    async def get_plant_stats(
        plant_id: UUID,
        report_date: date,
    ) -> Optional[Dict[str, Any]]:
        try:
            logger.info(
                f"Fetching plant stats. plant_id={plant_id}, date={report_date}"
            )

            query = """
                SELECT
                    plant_id,
                    date,
                    plant_name,
                    ac_capacity_kw,
                    dc_capacity_kw,
                    today_generation_kwh,
                    total_generation_kwh,
                    today_export_kwh,
                    total_export_kwh,
                    today_import_kwh,
                    total_import_kwh,
                    power_kw,
                    import_power_kw,
                    ac_cuf,
                    dc_cuf,
                    pr,
                    active_alert_count,
                    inactive_component_count,
                    last_data_at
                FROM plant_stats
                WHERE plant_id = $1::uuid
                AND date = $2
            """

            rows = await db_manager.execute_query(
                query,
                plant_id,
                report_date,
            )

            return dict(rows[0]) if rows else None

        except Exception:
            logger.exception(
                f"Failed fetching plant stats. plant_id={plant_id}"
            )
            raise

    @staticmethod
    async def get_yesterday_plant_stats(
        plant_id: UUID,
        report_date: date,
    ) -> Optional[Dict[str, Any]]:
        """Fetch plant stats for the day before report_date."""
        yesterday = report_date - timedelta(days=1)
        return await ReportQueries.get_plant_stats(plant_id, yesterday)

    @staticmethod
    async def get_plant_stats_range(
        plant_id: UUID,
        start_date: date,
        end_date: date,
    ) -> List[Dict[str, Any]]:
        """
        Fetch plant stats for a date range (inclusive on both ends).
        Covers: custom range, last 7 days, last month.
        """
        try:
            logger.info(
                f"Fetching plant stats range. plant_id={plant_id}, "
                f"start={start_date}, end={end_date}"
            )

            query = """
                SELECT
                    plant_id,
                    date,
                    plant_name,
                    ac_capacity_kw,
                    dc_capacity_kw,
                    today_generation_kwh,
                    total_generation_kwh,
                    today_export_kwh,
                    total_export_kwh,
                    today_import_kwh,
                    total_import_kwh,
                    power_kw,
                    import_power_kw,
                    ac_cuf,
                    dc_cuf,
                    pr,
                    active_alert_count,
                    inactive_component_count,
                    last_data_at
                FROM plant_stats
                WHERE plant_id = $1::uuid
                AND date BETWEEN $2 AND $3
                ORDER BY date ASC
            """

            rows = await db_manager.execute_query(query, plant_id, start_date, end_date)
            return [dict(row) for row in rows]

        except Exception:
            logger.exception(
                f"Failed fetching plant stats range. plant_id={plant_id}"
            )
            raise

    @staticmethod
    async def get_last_7_days_plant_stats(
        plant_id: UUID,
        report_date: date,
    ) -> List[Dict[str, Any]]:
        """Fetch plant stats for the 7 days ending on report_date (inclusive)."""
        start_date = report_date - timedelta(days=6)
        return await ReportQueries.get_plant_stats_range(plant_id, start_date, report_date)

    @staticmethod
    async def get_last_month_plant_stats(
        plant_id: UUID,
        report_date: date,
    ) -> List[Dict[str, Any]]:
        """Fetch plant stats for the full calendar month prior to report_date."""
        first_of_current = report_date.replace(day=1)
        last_month_end = first_of_current - timedelta(days=1)
        last_month_start = last_month_end.replace(day=1)
        return await ReportQueries.get_plant_stats_range(
            plant_id, last_month_start, last_month_end
        )

    # ==========================================================
    # COMPONENT HIERARCHY (ONLY STRUCTURE TABLE)
    # ==========================================================

    @staticmethod
    async def get_plant_components(
        plant_id: UUID,
    ) -> List[Dict[str, Any]]:
        try:
            logger.info(f"Fetching plant components. plant_id={plant_id}")

            query = """
                SELECT
                    id,
                    plant_id,
                    parent_id,
                    component_type,
                    component_name,
                    device_id,
                    status,
                    is_active,
                    dc_capacity_kw,
                    ac_capacity_kw
                FROM components
                WHERE plant_id = $1::uuid
                AND is_active = TRUE
                ORDER BY parent_id, component_type
            """

            rows = await db_manager.execute_query(query, plant_id)

            return [dict(row) for row in rows]

        except Exception:
            logger.exception(f"Failed fetching components. plant_id={plant_id}")
            raise

    # ==========================================================
    # TODAY DEVICE DATA
    # ==========================================================

    @staticmethod
    async def get_today_device_data(
        plant_id: UUID,
        report_date: date,
    ) -> List[Dict[str, Any]]:
        """
        Fetch today's device data for all components of a plant.

        Sorted ASC by last_data_at so that when the caller merges rows
        via dict.update() (last-write-wins), the most recent reading
        for each key wins rather than the oldest.

        Note: _merge_today_rows in ReportBuilder iterates all rows and
        calls dict.update(), so the last row in the list wins.  ASC order
        ensures that is the most recent row.
        """
        try:
            logger.info(
                f"Fetching today device data. plant_id={plant_id}, date={report_date}"
            )

            query = """
                SELECT
                    plant_id,
                    component_id,
                    device_id,
                    processed_data,
                    status,
                    alarms,
                    last_data_at
                FROM today_device_data
                WHERE plant_id = $1::uuid
                AND last_data_at >= $2::date
                AND last_data_at < ($2::date + INTERVAL '1 day')
                ORDER BY last_data_at ASC
            """

            rows = await db_manager.execute_query(query, plant_id, report_date)

            return [dict(row) for row in rows]

        except Exception:
            logger.exception("Failed fetching today device data")
            raise

    # ==========================================================
    # HISTORY DEVICE DATA
    # ==========================================================

    @staticmethod
    async def get_history_device_data(
        plant_id: UUID,
        report_date: date,
    ) -> List[Dict[str, Any]]:
        try:
            logger.info(
                f"Fetching history data. plant_id={plant_id}, date={report_date}"
            )

            query = """
                SELECT
                    id,
                    plant_id,
                    tenant_id,
                    component_id,
                    device_id,
                    date,
                    data_json,
                    metadata,
                    created_at
                FROM history_device_data
                WHERE plant_id = $1::uuid
                AND date = $2
                ORDER BY device_id
            """

            rows = await db_manager.execute_query(query, plant_id, report_date)

            return [dict(row) for row in rows]

        except Exception:
            logger.exception(f"Failed fetching history data. plant_id={plant_id}")
            raise

    @staticmethod
    async def get_yesterday_device_data(
        plant_id: UUID,
        report_date: date,
    ) -> List[Dict[str, Any]]:
        """Fetch history device data for the day before report_date."""
        yesterday = report_date - timedelta(days=1)
        return await ReportQueries.get_history_device_data(plant_id, yesterday)

    @staticmethod
    async def get_history_device_data_range(
        plant_id: UUID,
        start_date: date,
        end_date: date,
    ) -> List[Dict[str, Any]]:
        """
        Fetch history device data for a date range (inclusive on both ends).
        Covers: custom range, last 7 days, last month.
        """
        try:
            logger.info(
                f"Fetching history data range. plant_id={plant_id}, "
                f"start={start_date}, end={end_date}"
            )

            query = """
                SELECT
                    id,
                    plant_id,
                    tenant_id,
                    component_id,
                    device_id,
                    date,
                    data_json,
                    metadata,
                    created_at
                FROM history_device_data
                WHERE plant_id = $1::uuid
                AND date BETWEEN $2 AND $3
                ORDER BY date ASC, device_id
            """

            rows = await db_manager.execute_query(query, plant_id, start_date, end_date)

            return [dict(row) for row in rows]

        except Exception:
            logger.exception(
                f"Failed fetching history data range. plant_id={plant_id}"
            )
            raise

    @staticmethod
    async def get_last_7_days_device_data(
        plant_id: UUID,
        report_date: date,
    ) -> List[Dict[str, Any]]:
        """Fetch history device data for the 7 days ending on report_date (inclusive)."""
        start_date = report_date - timedelta(days=6)
        return await ReportQueries.get_history_device_data_range(
            plant_id, start_date, report_date
        )

    @staticmethod
    async def get_last_month_device_data(
        plant_id: UUID,
        report_date: date,
    ) -> List[Dict[str, Any]]:
        """Fetch history device data for the full calendar month prior to report_date."""
        first_of_current = report_date.replace(day=1)
        last_month_end = first_of_current - timedelta(days=1)
        last_month_start = last_month_end.replace(day=1)
        return await ReportQueries.get_history_device_data_range(
            plant_id, last_month_start, last_month_end
        )

    # ----------------------------------------------------------
    # DEVICE DATA  — unified dispatcher
    # ----------------------------------------------------------

    @staticmethod
    async def get_device_data(
        plant_id: UUID,
        period: ReportPeriod,
        reference_date: date,
        custom_start: Optional[date] = None,
        custom_end: Optional[date] = None,
    ) -> List[Dict[str, Any]]:
        """
        Single entry-point for all device-data queries.

        Routing rules
        -------------
        TODAY       → today_device_data   (live intraday rows, sorted ASC)
        all others  → history_device_data (daily-aggregated rows)

        Parameters
        ----------
        period          : which report window to fetch
        reference_date  : the "anchor" date (usually date.today())
        custom_start /
        custom_end      : required only when period == CUSTOM

        Usage examples
        --------------
        # Today (live data)
        await ReportQueries.get_device_data(plant_id, ReportPeriod.TODAY, date.today())

        # Yesterday
        await ReportQueries.get_device_data(plant_id, ReportPeriod.YESTERDAY, date.today())

        # Last 7 days
        await ReportQueries.get_device_data(plant_id, ReportPeriod.LAST_7_DAYS, date.today())

        # Last month
        await ReportQueries.get_device_data(plant_id, ReportPeriod.LAST_MONTH, date.today())

        # Custom range
        await ReportQueries.get_device_data(
            plant_id, ReportPeriod.CUSTOM, date.today(),
            custom_start=date(2025, 1, 1), custom_end=date(2025, 1, 31),
        )
        """
        start, end = resolve_date_range(period, reference_date, custom_start, custom_end)

        if period == ReportPeriod.TODAY:
            return await ReportQueries.get_today_device_data(plant_id, start)

        if start == end:
            return await ReportQueries.get_history_device_data(plant_id, start)

        return await ReportQueries.get_history_device_data_range(plant_id, start, end)

    # ==========================================================
    # ALARMS
    # ==========================================================

    @staticmethod
    async def get_plant_alarms(
        plant_id: UUID,
        report_date: date,
    ) -> List[Dict[str, Any]]:
        try:
            logger.info(
                f"Fetching alarms. plant_id={plant_id}, date={report_date}"
            )

            query = """
                SELECT
                    id,
                    plant_id,
                    component_id,
                    device_id,
                    severity,
                    alarm_name,
                    created_at
                FROM alarms
                WHERE plant_id = $1::uuid
                AND created_at >= $2::date
                AND created_at < ($2::date + INTERVAL '1 day')
                ORDER BY created_at DESC
            """

            rows = await db_manager.execute_query(query, plant_id, report_date)

            return [dict(row) for row in rows]

        except Exception:
            logger.exception(f"Failed fetching alarms. plant_id={plant_id}")
            raise

    @staticmethod
    async def get_yesterday_alarms(
        plant_id: UUID,
        report_date: date,
    ) -> List[Dict[str, Any]]:
        """Fetch alarms for the day before report_date."""
        yesterday = report_date - timedelta(days=1)
        return await ReportQueries.get_plant_alarms(plant_id, yesterday)

    @staticmethod
    async def get_alarms_range(
        plant_id: UUID,
        start_date: date,
        end_date: date,
    ) -> List[Dict[str, Any]]:
        """
        Fetch alarms for a date range (inclusive on both ends).
        Covers: custom range, last 7 days, last month.
        """
        try:
            logger.info(
                f"Fetching alarms range. plant_id={plant_id}, "
                f"start={start_date}, end={end_date}"
            )

            query = """
                SELECT
                    id,
                    plant_id,
                    component_id,
                    device_id,
                    severity,
                    alarm_name,
                    created_at
                FROM alarms
                WHERE plant_id = $1::uuid
                AND created_at >= $2::date
                AND created_at < ($3::date + INTERVAL '1 day')
                ORDER BY created_at DESC
            """

            rows = await db_manager.execute_query(
                query, plant_id, start_date, end_date
            )

            return [dict(row) for row in rows]

        except Exception:
            logger.exception(f"Failed fetching alarms range. plant_id={plant_id}")
            raise

    @staticmethod
    async def get_last_7_days_alarms(
        plant_id: UUID,
        report_date: date,
    ) -> List[Dict[str, Any]]:
        """Fetch alarms for the 7 days ending on report_date (inclusive)."""
        start_date = report_date - timedelta(days=6)
        return await ReportQueries.get_alarms_range(plant_id, start_date, report_date)

    @staticmethod
    async def get_last_month_alarms(
        plant_id: UUID,
        report_date: date,
    ) -> List[Dict[str, Any]]:
        """Fetch alarms for the full calendar month prior to report_date."""
        first_of_current = report_date.replace(day=1)
        last_month_end = first_of_current - timedelta(days=1)
        last_month_start = last_month_end.replace(day=1)
        return await ReportQueries.get_alarms_range(
            plant_id, last_month_start, last_month_end
        )

    # ==========================================================
    # TENANT / USER / HIERARCHY
    # ==========================================================

    @staticmethod
    async def get_tenant_by_plant_id(plant_id: UUID):
        try:
            logger.info(f"Fetching tenant for plant_id={plant_id}")

            query = """
                SELECT t.id, t.name
                FROM tenants t
                JOIN plants p ON p.tenant_id = t.id
                WHERE p.id = $1::uuid
            """

            rows = await db_manager.execute_query(query, plant_id)

            return dict(rows[0]) if rows else None

        except Exception:
            logger.exception(f"Failed fetching tenant for plant_id={plant_id}")
            raise

    @staticmethod
    async def get_user_by_plant_id(plant_id: UUID):
        try:
            logger.info(f"Fetching user for plant_id={plant_id}")

            query = """
                SELECT full_name
                FROM users
                WHERE $1::uuid = ANY(plant_ids)
                AND is_active = true
                LIMIT 1
            """

            rows = await db_manager.execute_query(query, plant_id)

            return dict(rows[0]) if rows else None

        except Exception:
            logger.exception(f"Failed fetching user for plant_id={plant_id}")
            raise

    @staticmethod
    async def get_plant_hierarchy(plant_id: UUID) -> List[Dict[str, Any]]:
        try:
            logger.info(f"Fetching hierarchy. plant_id={plant_id}")

            query = """
                SELECT
                    id,
                    plant_id,
                    parent_id,
                    component_type,
                    component_name,
                    component_code,
                    device_id,
                    ac_capacity_kw,
                    dc_capacity_kw,
                    is_active
                FROM components
                WHERE plant_id = $1::uuid
                AND is_active = TRUE
                ORDER BY component_type, component_name
            """

            rows = await db_manager.execute_query(query, plant_id)
            return [dict(row) for row in rows]

        except Exception:
            logger.exception(f"Failed fetching hierarchy. plant_id={plant_id}")
            raise

    @staticmethod
    async def get_latest_plant_status(
        plant_id: UUID
    ) -> Optional[Dict[str,Any]]:
        """
        Lightweight lookup for the 'plant_status' whatsApp intent
        Returns just enough to report current status -no alarms
        no hierarchy,no device data
        """
        try:
            logger.info(f"Fetching latest plant status.plant_id = {plant_id}")

            query = """
                SELECT
                     plant_id,
                     plant_name,
                     power_kw,
                     today_generation_kwh,
                     active_alert_count,
                     inactive_component_count,
                     status_history,
                     last_data_at
                FROM plant_stats
                WHERE plant_id = $1::uuid
                ORDER BY date desc
                LIMIT 1
            """

            rows = await db_manager.execute_query(query,plant_id)
            return dict(rows[0]) if rows else None
        
        except Exception:
            logger.exception(f"failed fetching latest plant status. plant_id = {plant_id}")
            raise

    
    @staticmethod
    async def get_latest_status_for_plants(
        plant_ids: List[UUID]
    ) -> List[Dict[str,Any]]:
        """
        
        """
        try:
            if not plant_ids:
                return []
            
            query = """
                SELECT DISTINCT ON (plant_id)
                       plant_id,
                       plant_name,
                       power_kw,
                       today_generation_kwh,
                       active_alert_count,
                       inactive_componenet_count,
                       status_history,
                       last_data_at
                FROM plant_stats
                WHERE plant_id = ANY($1::uuid[])
                ORDER BY plant_id,date DESC
        """
            rows = await db_manager.execute_query(query,plant_ids)
            return dict(rows[0]) if rows else None
        
        except Exception:
            logger.exception("Failed fetching latest status for plants")
            raise