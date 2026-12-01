import json
import logging
import os
from datetime import datetime
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

WA_LIMIT = 950
EMAIL_LIMITS = {"email_day": 95, "email_month": 2850}
LOGGER = logging.getLogger(__name__)


def periods(zone):
    today = datetime.now(ZoneInfo(zone)).date()
    return today, today.replace(day=1)


def usage(db, bucket, period):
    row = db.execute("SELECT used FROM delivery_usage WHERE bucket = %s AND period = %s",
                     (bucket, period)).fetchone()
    return row["used"] if row else 0


def reserve(db, bucket, period, limit):
    row = db.execute("""
        INSERT INTO delivery_usage (bucket, period, used) VALUES (%s, %s, 1)
        ON CONFLICT (bucket, period) DO UPDATE SET used = delivery_usage.used + 1
        WHERE delivery_usage.used < %s
        RETURNING used
    """, (bucket, period, limit)).fetchone()
    return row["used"] if row else None


def mail_configured():
    return bool(os.getenv("RESEND_API_KEY") and os.getenv("EMAIL_FROM"))


def reserve_email(db, *, alert=False):
    if not mail_configured():
        return False
    day, month = periods("UTC")
    db.execute("SELECT pg_advisory_xact_lock(461209)")
    limits = (("email_day", day), ("email_month", month))
    reserve_for_alert = 0 if alert else 1
    if any(usage(db, key, period) >= EMAIL_LIMITS[key] - reserve_for_alert for key, period in limits):
        return False
    for key, period in limits:
        reserve(db, key, period, EMAIL_LIMITS[key] - reserve_for_alert)
    return True


def post_json(url, key, payload):
    request = Request(url, json.dumps(payload).encode(), {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "User-Agent": "prat-center/1.0",
    }, method="POST")
    try:
        with urlopen(request, timeout=8):
            return True
    except HTTPError as error:
        LOGGER.warning("Outbound delivery rejected by %s (HTTP %s)", request.host, error.code)
    except (URLError, TimeoutError, OSError) as error:
        LOGGER.warning("Outbound delivery to %s failed (%s)", request.host, type(error).__name__)
    return False


def send_email(recipient, subject, message):
    return post_json("https://api.resend.com/emails", os.environ["RESEND_API_KEY"], {
        "from": os.environ["EMAIL_FROM"], "to": [recipient], "subject": subject, "text": message,
    })


def whatsapp_period():
    return periods(os.getenv("WA_BILLING_TIMEZONE", "Asia/Jerusalem"))[1]


def usage_summary(db):
    day, month = periods("UTC")
    return {
        "whatsapp": usage(db, "whatsapp", whatsapp_period()),
        "whatsapp_limit": WA_LIMIT,
        "email_day": usage(db, "email_day", day),
        "email_day_limit": EMAIL_LIMITS["email_day"],
        "email_month": usage(db, "email_month", month),
        "email_month_limit": EMAIL_LIMITS["email_month"],
    }
