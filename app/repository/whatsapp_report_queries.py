from typing import Any, Dict, List, Optional
from uuid import UUID

from app.core.database import db_manager
from app.core.logger import logger


class WhatsAppReportQueries:

    @staticmethod
    def _uuid_key(value: UUID) -> str:
        return str(value)

    # ==========================================================
    # USERS
    # ==========================================================

    @staticmethod
    async def get_active_whatsapp_users() -> List[Dict[str, Any]]:
        try:
            query = """
                SELECT
                    id,
                    tenant_id,
                    full_name,
                    first_name,
                    last_name,
                    email,
                    role,
                    phone,
                    plant_ids,
                    deactivated_plant_ids
                FROM users
                WHERE is_active = TRUE
                AND phone IS NOT NULL
                AND phone <> ''
            """
            rows = await db_manager.execute_query(query)
            return [dict(row) for row in rows]
        except Exception:
            logger.exception("Failed fetching active WhatsApp users")
            raise

    # ==========================================================
    # USER
    # ==========================================================

    @staticmethod
    async def get_user_by_id(user_id: UUID) -> Optional[Dict[str, Any]]:
        try:
            query = """
                SELECT
                    id,
                    tenant_id,
                    full_name,
                    email,
                    phone,
                    plant_ids,
                    deactivated_plant_ids
                FROM users
                WHERE id::text = $1::text
                AND is_active = TRUE
            """
            rows = await db_manager.execute_query(
                query,
                WhatsAppReportQueries._uuid_key(user_id),
            )
            return dict(rows[0]) if rows else None
        except Exception:
            logger.exception(f"Failed fetching user. user_id={user_id}")
            raise

    @staticmethod
    async def get_user_by_phone(phone: str) -> Optional[Dict[str, Any]]:
        """
        Lookup a user by their WhatsApp phone number.
        Strips the 'whatsapp:' prefix Twilio adds.
        Returns None if not found.
        """
        try:
            clean = phone.replace("whatsapp:", "").strip()
            clean = clean.lstrip("+")
            if len(clean) > 10:
                clean = clean[-10:]

            query = """
                SELECT
                    id,
                    full_name,
                    first_name,
                    email,
                    phone,
                    plant_ids,
                    deactivated_plant_ids,
                    role,
                    is_active
                FROM users
                WHERE phone = $1
                LIMIT 1
            """
            rows = await db_manager.execute_query(query, clean)
            return dict(rows[0]) if rows else None
        except Exception:
            logger.exception(f"Failed fetching user by phone. phone={phone}")
            raise

    @staticmethod
    async def get_user_by_clean_phone(clean: str) -> Optional[Dict[str, Any]]:
        """
        Lookup a user by an already-normalised 10-digit phone number.
        Used internally by handler.py after phone normalisation.
        """
        try:
            query = """
                SELECT
                    id,
                    tenant_id,
                    full_name,
                    first_name,
                    email,
                    phone,
                    plant_ids,
                    deactivated_plant_ids,
                    is_active
                FROM users
                WHERE phone = $1
                LIMIT 1
            """
            rows = await db_manager.execute_query(query, clean)
            return dict(rows[0]) if rows else None
        except Exception:
            logger.exception(f"Failed fetching user by clean phone. clean={clean}")
            raise

    # ==========================================================
    # TENANT
    # ==========================================================

    @staticmethod
    async def get_tenant_by_id(tenant_id: UUID) -> Optional[Dict[str, Any]]:
        try:
            query = """
                SELECT
                    id,
                    name,
                    email,
                    phone,
                    logo_url,
                    city,
                    district,
                    state,
                    country,
                    contact_person,
                    contact_email,
                    contact_phone
                FROM tenants
                WHERE id::text = $1::text
                AND is_active = TRUE
            """
            rows = await db_manager.execute_query(
                query,
                WhatsAppReportQueries._uuid_key(tenant_id),
            )
            return dict(rows[0]) if rows else None
        except Exception:
            logger.exception(f"Failed fetching tenant. tenant_id={tenant_id}")
            raise

    # ==========================================================
    # PLANTS
    # ==========================================================

    @staticmethod
    async def get_report_enabled_plants(plant_ids: List[UUID]) -> List[Dict[str, Any]]:
        try:
            if not plant_ids:
                return []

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
                WHERE id = ANY($1::uuid[])
                AND is_active = TRUE
            """
            rows = await db_manager.execute_query(query, plant_ids)
            return [dict(row) for row in rows]
        except Exception:
            logger.exception("Failed fetching report-enabled plants")
            raise

    # ==========================================================
    # USER PLANTS
    # ==========================================================

    @staticmethod
    async def get_user_report_plants(user: Dict[str, Any]) -> List[Dict[str, Any]]:
        try:
            plant_ids             = user.get("plant_ids") or []
            deactivated_plant_ids = user.get("deactivated_plant_ids") or []

            if not plant_ids:
                return []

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
                WHERE id = ANY($1::uuid[])
                AND (
                    $2::uuid[] IS NULL
                    OR array_length($2::uuid[], 1) IS NULL
                    OR id != ALL($2::uuid[])
                )
                AND is_active = TRUE
            """
            rows = await db_manager.execute_query(query, plant_ids, deactivated_plant_ids)
            return [dict(row) for row in rows]
        except Exception:
            logger.exception(f"Failed resolving plants. user_id={user.get('id')}")
            raise


    # ==========================================================
    # USER PROFILE (for "show my details" intent)
    # ==========================================================

    @staticmethod
    async def get_user_profile(clean_phone: str) -> Optional[Dict[str, Any]]:
        """
        Returns full user profile including tenant details and plant summary.
        Used when user asks "how many plants do I have" or "show my details".
        """
        try:
            query = """
                SELECT
                    u.id                    AS user_id,
                    u.full_name,
                    u.first_name,
                    u.email,
                    u.phone,
                    u.role,
                    u.plant_ids,
                    u.deactivated_plant_ids,
                    u.is_active,
                    t.id                    AS tenant_id,
                    t.name                  AS tenant_name,
                    t.email                 AS tenant_email,
                    t.phone                 AS tenant_phone,
                    t.city                  AS tenant_city,
                    t.state                 AS tenant_state,
                    t.country               AS tenant_country,
                    t.contact_person        AS tenant_contact_person,
                    t.contact_email         AS tenant_contact_email,
                    t.contact_phone         AS tenant_contact_phone
                FROM users u
                LEFT JOIN tenants t
                    ON t.id = u.tenant_id
                    AND t.is_active = TRUE
                WHERE u.phone = $1
                LIMIT 1
            """
            rows = await db_manager.execute_query(query, clean_phone)
            return dict(rows[0]) if rows else None
        except Exception:
            logger.exception(f"Failed fetching user profile. phone={clean_phone}")
            raise


    # ==========================================================
    # PLANT SUMMARY (for "how many plants" intent)
    # ==========================================================

    @staticmethod
    async def get_user_plants_summary(user: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Returns plant name, location, capacity, and active status
        for all plants linked to the user (excluding deactivated ones).
        Used for "how many plants do I have" responses.
        """
        try:
            plant_ids             = user.get("plant_ids") or []
            deactivated_plant_ids = user.get("deactivated_plant_ids") or []

            if not plant_ids:
                return []

            query = """
                SELECT
                    p.id,
                    p.plant_name,
                    p.dc_capacity_kw,
                    p.ac_capacity_kw,
                    p.city,
                    p.district,
                    p.state,
                    p.country,
                    p.timezone,
                    p.is_active,
                    p.tenant_id,
                    t.name AS tenant_name
                FROM plants p
                LEFT JOIN tenants t
                    ON t.id = p.tenant_id
                    AND t.is_active = TRUE
                WHERE p.id = ANY($1::uuid[])
                AND (
                    $2::uuid[] IS NULL
                    OR array_length($2::uuid[], 1) IS NULL
                    OR p.id != ALL($2::uuid[])
                )
                ORDER BY p.plant_name ASC
            """
            rows = await db_manager.execute_query(query, plant_ids, deactivated_plant_ids)
            return [dict(row) for row in rows]
        except Exception:
            logger.exception(f"Failed fetching plant summary. user_id={user.get('id')}")
            raise