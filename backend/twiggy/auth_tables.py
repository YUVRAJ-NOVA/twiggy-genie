"""Sign-in tables. The website's sign-in library (Better Auth) reads and writes them.

They are listed here so that one migration history covers the whole database. The backend itself
only reads the public keys, and which AI apps someone has let in. `pnpm --filter web auth:check`
asks the library if they are right.
"""

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    ForeignKey,
    Index,
    Integer,
    Table,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP

from twiggy.tables import Base


def _id() -> Column[str]:
    return Column("id", Text, primary_key=True)


def _time(name: str, *, required: bool = True, now: bool = False) -> Column[object]:
    return Column(
        name,
        TIMESTAMP(timezone=True),
        nullable=not required,
        server_default=func.now() if now else None,
    )


def _user() -> Column[str]:
    return Column(
        "user_id",
        ForeignKey("auth_users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )


auth_users = Table(
    "auth_users",
    Base.metadata,
    _id(),
    Column("name", Text, nullable=False),
    Column("email", Text, nullable=False, unique=True),
    Column("email_verified", Boolean, nullable=False),
    Column("image", Text),
    _time("created_at", now=True),
    _time("updated_at", now=True),
)

auth_sessions = Table(
    "auth_sessions",
    Base.metadata,
    _id(),
    _time("expires_at"),
    Column("token", Text, nullable=False, unique=True),
    _time("created_at", now=True),
    _time("updated_at"),
    Column("ip_address", Text),
    Column("user_agent", Text),
    _user(),
)

auth_accounts = Table(
    "auth_accounts",
    Base.metadata,
    _id(),
    Column("account_id", Text, nullable=False),
    Column("provider_id", Text, nullable=False),
    _user(),
    Column("access_token", Text),
    Column("refresh_token", Text),
    Column("id_token", Text),
    _time("access_token_expires_at", required=False),
    _time("refresh_token_expires_at", required=False),
    Column("scope", Text),
    Column("password", Text, comment="Only a slow hash, never the password"),
    _time("created_at", now=True),
    _time("updated_at"),
)

auth_verifications = Table(
    "auth_verifications",
    Base.metadata,
    _id(),
    Column("identifier", Text, nullable=False, index=True),
    Column("value", Text, nullable=False),
    _time("expires_at"),
    _time("created_at", now=True),
    _time("updated_at", now=True),
)

auth_keys = Table(
    "auth_keys",
    Base.metadata,
    _id(),
    Column("public_key", Text, nullable=False),
    Column("private_key", Text, nullable=False, comment="Encrypted by the website"),
    _time("created_at"),
    _time("expires_at", required=False),
    Column("alg", Text),
    Column("crv", Text),
)

auth_rate_limits = Table(
    "auth_rate_limits",
    Base.metadata,
    _id(),
    Column("key", Text, nullable=False, unique=True),
    Column("count", Integer, nullable=False),
    Column("last_request", BigInteger, nullable=False),
)

# ---------- AI apps that people let in, such as Claude or ChatGPT ----------


def _texts(*names: str) -> list[Column[object]]:
    return [Column(name, Text) for name in names]


def _lists(*names: str) -> list[Column[object]]:
    return [Column(name, JSONB) for name in names]


def _switches(*names: str) -> list[Column[object]]:
    return [Column(name, Boolean) for name in names]


def _app() -> Column[str]:
    return Column(
        "client_id",
        ForeignKey("auth_apps.client_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )


def _login() -> Column[str]:
    # The app stays connected after the person signs out of the website.
    return Column("session_id", ForeignKey("auth_sessions.id", ondelete="SET NULL"), index=True)


auth_apps = Table(
    "auth_apps",
    Base.metadata,
    _id(),
    Column("client_id", Text, nullable=False, unique=True),
    Column("redirect_uris", JSONB, nullable=False),
    Column("user_id", ForeignKey("auth_users.id", ondelete="CASCADE"), index=True),
    *_texts("client_secret", "client_discovery_id", "subject_type", "name", "uri", "icon"),
    *_texts("tos", "policy", "software_id", "software_version", "software_statement"),
    *_texts("backchannel_logout_uri", "token_endpoint_auth_method", "application_type"),
    *_texts("jwks", "jwks_uri", "reference_id"),
    *_lists("scopes", "client_credentials_scopes", "contacts", "post_logout_redirect_uris"),
    *_lists("grant_types", "response_types", "metadata"),
    *_switches("disabled", "skip_consent", "enable_end_session"),
    *_switches("backchannel_logout_session_required", "require_pkce", "dpop_bound_access_tokens"),
    _time("created_at", required=False),
    _time("updated_at", required=False),
)

auth_app_resources = Table(
    "auth_app_resources",
    Base.metadata,
    _id(),
    Column("identifier", Text, nullable=False, unique=True),
    Column("name", Text, nullable=False),
    Column("access_token_ttl", Integer),
    Column("refresh_token_ttl", Integer),
    Column("policy_version", Integer),
    *_texts("signing_algorithm", "signing_key_id"),
    *_lists("allowed_scopes", "custom_claims", "metadata"),
    *_switches("dpop_bound_access_tokens_required", "disabled"),
    _time("created_at", required=False),
    _time("updated_at", required=False),
)

auth_app_uses = Table(
    "auth_app_uses",
    Base.metadata,
    _id(),
    _app(),
    Column(
        "resource_id",
        ForeignKey("auth_app_resources.identifier", ondelete="CASCADE"),
        nullable=False,
        index=True,
    ),
    *_lists("metadata"),
    _time("created_at", required=False),
    Index("uq_auth_app_uses_client_id_resource_id", "client_id", "resource_id", unique=True),
)

auth_app_refresh_tokens = Table(
    "auth_app_refresh_tokens",
    Base.metadata,
    _id(),
    Column("token", Text, nullable=False, unique=True, comment="Only a hash"),
    _app(),
    _login(),
    _user(),
    *_texts("reference_id", "rotation_replay_response"),
    Column("authorization_code_id", Text, index=True),
    *_lists("resources", "requested_user_info_claims", "confirmation"),
    Column("scopes", JSONB, nullable=False),
    _time("expires_at"),
    _time("created_at"),
    _time("revoked", required=False),
    _time("rotated_at", required=False),
    _time("rotation_replay_expires_at", required=False),
    _time("auth_time", required=False),
)

auth_app_access_tokens = Table(
    "auth_app_access_tokens",
    Base.metadata,
    _id(),
    Column("token", Text, nullable=False, unique=True, comment="Only a hash"),
    _app(),
    _login(),
    Column("user_id", ForeignKey("auth_users.id", ondelete="CASCADE"), index=True),
    Column("refresh_id", ForeignKey("auth_app_refresh_tokens.id", ondelete="CASCADE"), index=True),
    *_texts("reference_id"),
    Column("authorization_code_id", Text, index=True),
    *_lists("resources", "requested_user_info_claims", "confirmation"),
    Column("scopes", JSONB, nullable=False),
    _time("expires_at"),
    _time("created_at"),
    _time("revoked", required=False),
)

auth_app_consents = Table(
    "auth_app_consents",
    Base.metadata,
    _id(),
    _app(),
    Column("user_id", ForeignKey("auth_users.id", ondelete="CASCADE"), index=True),
    *_texts("reference_id"),
    *_lists("resources", "requested_user_info_claims"),
    Column("scopes", JSONB, nullable=False),
    _time("created_at"),
    _time("updated_at"),
    Column("last_used_at", TIMESTAMP(timezone=True), comment="Ours. The library does not know it."),
)

auth_app_assertions = Table("auth_app_assertions", Base.metadata, _id(), _time("expires_at"))
