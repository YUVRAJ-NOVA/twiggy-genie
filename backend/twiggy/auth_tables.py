"""Sign-in tables. The website's sign-in library (Better Auth) reads and writes them.

They are listed here so that one migration history covers the whole database. The backend itself
only reads the public keys. `pnpm --filter web auth:check` asks the library if they are right.
"""

from sqlalchemy import BigInteger, Boolean, Column, ForeignKey, Integer, Table, Text, func
from sqlalchemy.dialects.postgresql import TIMESTAMP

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
