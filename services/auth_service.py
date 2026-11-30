from datetime import datetime, timezone
import uuid
import bcrypt
from config.database import get_pool
from psycopg.rows import dict_row
from config.settings import ADMIN_USERNAME, ADMIN_PASSWORD

class AuthService:
    def __init__(self):
        self._init_db()

    def _init_db(self):
        """Ensure the users table exists and is seeded with a default user if empty."""
        with get_pool().connection() as conn:
            with conn.cursor() as cur:
                cur.execute('''
                    CREATE TABLE IF NOT EXISTS users (
                        id TEXT PRIMARY KEY,
                        username TEXT UNIQUE,
                        password_hash TEXT,
                        email TEXT,
                        created_at TEXT
                    )
                ''')
                
                cur.execute("SELECT column_name FROM information_schema.columns WHERE table_name='users' AND column_name='email'")
                if not cur.fetchone():
                    cur.execute("ALTER TABLE users ADD COLUMN email TEXT")

                cur.execute("SELECT column_name FROM information_schema.columns WHERE table_name='users' AND column_name='notifications_enabled'")
                if not cur.fetchone():
                    cur.execute("ALTER TABLE users ADD COLUMN notifications_enabled BOOLEAN DEFAULT TRUE")

                cur.execute("SELECT column_name FROM information_schema.columns WHERE table_name='users' AND column_name='webhook_url'")
                if not cur.fetchone():
                    cur.execute("ALTER TABLE users ADD COLUMN webhook_url TEXT")

                cur.execute("SELECT column_name FROM information_schema.columns WHERE table_name='users' AND column_name='webhook_notifications_enabled'")
                if not cur.fetchone():
                    cur.execute("ALTER TABLE users ADD COLUMN webhook_notifications_enabled BOOLEAN DEFAULT TRUE")

                cur.execute("SELECT column_name FROM information_schema.columns WHERE table_name='users' AND column_name='webhook_alert_severities'")
                if not cur.fetchone():
                    cur.execute("ALTER TABLE users ADD COLUMN webhook_alert_severities TEXT DEFAULT 'critical'")
                
                cur.execute('SELECT COUNT(*) as c FROM users')
                count = cur.fetchone()[0]
                if count == 0:
                    user_id = uuid.uuid4().hex
                    hashed_password = self.get_password_hash(ADMIN_PASSWORD)
                    created_at = datetime.now(timezone.utc).isoformat()
                    cur.execute(
                        'INSERT INTO users (id, username, password_hash, created_at) VALUES (%s, %s, %s, %s)',
                        (user_id, ADMIN_USERNAME, hashed_password, created_at)
                    )

    def verify_password(self, plain_password: str, hashed_password: str) -> bool:
        if not plain_password or not hashed_password:
            return False
        return bcrypt.checkpw(plain_password.encode('utf-8'), hashed_password.encode('utf-8'))

    def get_password_hash(self, password: str) -> str:
        return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
        
    def authenticate_user(self, username: str, password: str) -> bool:
        """Verify the username and password against the database."""
        with get_pool().connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                row = cur.execute('SELECT password_hash FROM users WHERE username = %s', (username,)).fetchone()
                if row is None:
                    return False
                return self.verify_password(password, row['password_hash'])

    def change_password(self, username: str, current_password: str, new_password: str) -> bool:
        """Change the password for a user after verifying the current one."""
        if not self.authenticate_user(username, current_password):
            return False
            
        hashed_password = self.get_password_hash(new_password)
        with get_pool().connection() as conn:
            with conn.cursor() as cur:
                cur.execute('UPDATE users SET password_hash = %s WHERE username = %s', (hashed_password, username))
                if cur.rowcount > 0:
                    conn.commit()
                    return True
        return False

    def get_user_info(self, username: str) -> dict | None:
        """Get user information by username.

        The webhook URL is a secret: it is never returned. Callers only learn
        whether one is configured via ``webhook_configured``.
        """
        with get_pool().connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                row = cur.execute(
                    '''SELECT id, username, email, notifications_enabled, created_at,
                              webhook_url, webhook_notifications_enabled,
                              webhook_alert_severities
                       FROM users WHERE username = %s''',
                    (username,)
                ).fetchone()
                if not row:
                    return None

                info = dict(row)
                raw_webhook = info.pop("webhook_url", None)
                info["webhook_configured"] = bool(raw_webhook)

                if info.get("webhook_notifications_enabled") is None:
                    info["webhook_notifications_enabled"] = True

                raw_severities = info.pop("webhook_alert_severities", None) or "critical"
                info["webhook_alert_severities"] = [
                    s.strip() for s in raw_severities.split(",") if s.strip()
                ]
                return info

    def change_email(self, username: str, new_email: str, password: str) -> bool:
        """Change the user's email address."""
        if not self.authenticate_user(username, password):
            return False
            
        with get_pool().connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    'UPDATE users SET email = %s WHERE username = %s',
                    (new_email, username)
                )
                if cur.rowcount > 0:
                    conn.commit()
                    return True
        return False

    def toggle_notifications(self, username: str, enabled: bool) -> bool:
        """Toggle the notifications enabled status."""
        with get_pool().connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    'UPDATE users SET notifications_enabled = %s WHERE username = %s',
                    (enabled, username)
                )
                if cur.rowcount > 0:
                    conn.commit()
                    return True
        return False

    def get_webhook_url(self, username: str) -> str | None:
        """Return the user's stored webhook URL, or None if unset."""
        with get_pool().connection() as conn:
            with conn.cursor() as cur:
                row = cur.execute(
                    'SELECT webhook_url FROM users WHERE username = %s',
                    (username,)
                ).fetchone()
                return row[0] if row and row[0] else None

    def update_webhook_settings(
        self,
        username: str,
        webhook_url: str | None = None,
        enabled: bool | None = None,
        severities: list[str] | None = None,
    ) -> bool:
        """Update a user's webhook alert settings.

        ``webhook_url`` is tri-state:
        - ``None``  -> keep the stored URL untouched
        - ``""``    -> clear the stored URL
        - a value   -> replace the stored URL
        """
        updates: list[str] = []
        params: list = []

        if webhook_url is not None:
            updates.append("webhook_url = %s")
            params.append(webhook_url or None)
        if enabled is not None:
            updates.append("webhook_notifications_enabled = %s")
            params.append(enabled)
        if severities is not None:
            updates.append("webhook_alert_severities = %s")
            params.append(",".join(severities))

        if not updates:
            return True

        params.append(username)
        with get_pool().connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"UPDATE users SET {', '.join(updates)} WHERE username = %s",
                    tuple(params),
                )
                if cur.rowcount > 0:
                    conn.commit()
                    return True
        return False

    def get_webhook_targets(self, severity: str) -> list[str]:
        """Return webhook URLs for users subscribed to ``severity`` alerts."""
        severity = (severity or "").lower()
        targets: list[str] = []
        with get_pool().connection() as conn:
            with conn.cursor() as cur:
                rows = cur.execute(
                    '''SELECT webhook_url, webhook_alert_severities
                       FROM users
                       WHERE webhook_url IS NOT NULL
                         AND webhook_url != ''
                         AND (webhook_notifications_enabled = TRUE
                              OR webhook_notifications_enabled IS NULL)'''
                ).fetchall()
                for url, severities in rows:
                    selected = [
                        s.strip().lower()
                        for s in (severities or "critical").split(",")
                        if s.strip()
                    ]
                    if severity in selected:
                        targets.append(url)
        return targets

    def change_username(self, old_username: str, new_username: str, password: str) -> bool:
        """Change the username after verifying the password."""
        if not self.authenticate_user(old_username, password):
            return False
        
        # Check if new username already exists
        with get_pool().connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                existing = cur.execute(
                    'SELECT username FROM users WHERE username = %s',
                    (new_username,)
                ).fetchone()
                if existing:
                    return False
                
                # Update username
                cur.execute(
                    'UPDATE users SET username = %s WHERE username = %s',
                    (new_username, old_username)
                )
                if cur.rowcount > 0:
                    conn.commit()
                    return True
        return False

    def get_all_alert_emails(self) -> list[str]:
        """Get all configured alert emails where notifications are enabled."""
        emails = []
        with get_pool().connection() as conn:
            with conn.cursor() as cur:
                rows = cur.execute('SELECT email FROM users WHERE email IS NOT NULL AND email != \'\' AND (notifications_enabled = TRUE OR notifications_enabled IS NULL)').fetchall()
                for row in rows:
                    emails.append(row[0])
        return emails

auth_service = AuthService()
