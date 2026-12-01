import hashlib
import hmac
import json
import os
import re
import time

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import PlainTextResponse
from psycopg.errors import UniqueViolation

from . import bot
from .db import connect
from .delivery import WA_LIMIT, post_json, reserve, reserve_email, send_email, usage, whatsapp_period
from .i18n import t

router = APIRouter(prefix="/api/whatsapp")
MAX_WEBHOOK = 256 * 1024
SERVICE_WINDOW = 23 * 3600 + 55 * 60


def configuration():
    config = {key: os.getenv("WA_" + key, "") for key in (
        "APP_SECRET", "VERIFY_TOKEN", "ACCESS_TOKEN", "PHONE_NUMBER_ID", "GRAPH_VERSION",
    )}
    if not all(config.values()) or not re.fullmatch(r"[0-9]+", config["PHONE_NUMBER_ID"]):
        return None
    return config if re.fullmatch(r"v[0-9]+\.[0-9]+", config["GRAPH_VERSION"]) else None


@router.get("/webhook", response_class=PlainTextResponse)
def verify_webhook(request: Request):
    config = configuration()
    if config is None:
        return PlainTextResponse(status_code=404)
    params = request.query_params
    if params.get("hub.mode") != "subscribe" or not hmac.compare_digest(
        params.get("hub.verify_token", "").encode(), config["VERIFY_TOKEN"].encode(),
    ):
        return PlainTextResponse(status_code=403)
    return PlainTextResponse(params.get("hub.challenge", ""))


@router.post("/webhook", response_class=PlainTextResponse)
async def receive_webhook(request: Request):
    config = configuration()
    if config is None:
        return PlainTextResponse(status_code=404)
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_WEBHOOK:
            return PlainTextResponse(status_code=413)
        data.extend(chunk)
    expected = "sha256=" + hmac.new(config["APP_SECRET"].encode(), data, hashlib.sha256).hexdigest()
    received = request.headers.get("x-hub-signature-256", "")
    if not hmac.compare_digest(expected.encode(), received.encode()):
        return PlainTextResponse(status_code=403)
    try:
        payload = json.loads(data)
    except (UnicodeError, ValueError):
        return PlainTextResponse(status_code=400)
    await run_in_threadpool(process_payload, payload, config)
    return PlainTextResponse("OK")


def process_payload(payload, config):
    if not isinstance(payload, dict) or payload.get("object") != "whatsapp_business_account":
        return
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            if value.get("metadata", {}).get("phone_number_id") != config["PHONE_NUMBER_ID"]:
                continue
            for message in value.get("messages", []):
                process_message(message, config)


def claim_alert(db, period):
    if usage(db, "whatsapp_alert", period):
        return None
    email = db.execute("SELECT alert_email FROM workspace_branding WHERE id").fetchone()["alert_email"]
    if email and reserve_email(db, alert=True):
        reserve(db, "whatsapp_alert", period, 1)
        return email
    return None


def process_message(message, config):
    sender, message_id = message.get("from", ""), message.get("id", "")
    if not re.fullmatch(r"[1-9][0-9]{7,14}", sender) or not 1 <= len(message_id) <= 256:
        return
    try:
        timestamp = int(message["timestamp"])
    except (KeyError, TypeError, ValueError):
        return
    if not -60 <= time.time() - timestamp < SERVICE_WINDOW:
        return
    reply = None
    alert = None
    with connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(461211)")
        seen = db.execute("""
            INSERT INTO whatsapp_deliveries (message_id) VALUES (%s)
            ON CONFLICT DO NOTHING RETURNING message_id
        """, (message_id,)).fetchone()
        if not seen:
            return
        db.execute("DELETE FROM whatsapp_deliveries WHERE received_at < now() - interval '2 days'")
        period = whatsapp_period()
        used = reserve(db, "whatsapp", period, WA_LIMIT)
        if used is not None:
            if message.get("type") == "text":
                reply = reply_to(db, "+" + sender, message.get("text", {}).get("body", ""))
            else:
                reply = t("whatsapp.unsupported")
        if used in (WA_LIMIT, None):
            alert = claim_alert(db, period)

    if reply and time.time() - timestamp < SERVICE_WINDOW:
        url = f'https://graph.facebook.com/{config["GRAPH_VERSION"]}/{config["PHONE_NUMBER_ID"]}/messages'
        post_json(url, config["ACCESS_TOKEN"], {
            "messaging_product": "whatsapp", "to": sender, "type": "text",
            "context": {"message_id": message_id},
            "text": {"body": reply[:4096], "preview_url": False},
        })
    if alert:
        send_email(alert, t("delivery.quota_alert_subject"), t("delivery.quota_alert_body"))


def reply_to(db, phone, message):
    actor = db.execute("""
        SELECT a.id AS account_id, a.person_id FROM phone_links l
        JOIN requester_accounts a ON a.id = l.account_id
        WHERE l.phone = %s AND l.active AND l.approved AND NOT l.test_only
    """, (phone,)).fetchone()
    if not actor:
        return t("whatsapp.unlinked")
    state = bot.view(db, actor["account_id"])
    if not isinstance(message, str):
        return t("whatsapp.unsupported")
    message = message.strip()
    if len(message) > 2000:
        return t("errors.answer_too_long", limit=2000)
    step = state["step"]
    try:
        with db.transaction():
            if message == "0" or step in {"done", "unavailable", "answer", "summary"}:
                state = bot.apply(db, actor, "menu", state["revision"], None)
            elif step == "menu" and message in {"1", "2"}:
                state = bot.apply(db, actor, "start" if message == "1" else "lookup", state["revision"], None)
            elif step == "events" and re.fullmatch(r"[0-9]{1,19}", message):
                state = bot.apply(db, actor, "select", state["revision"], int(message))
            elif step == "free_text":
                state = bot.apply(db, actor, "submit", state["revision"], state["attempt_id"], message)
            elif step == "lookup" and message:
                state = bot.apply(db, actor, "reference", state["revision"], message.upper())
    except bot.BotError as error:
        return error.message + "\n" + t("whatsapp.back")
    except UniqueViolation:
        return t("errors.active_request_exists") + "\n" + t("whatsapp.back")
    return describe(state)


def describe(state):
    match state["step"]:
        case "events":
            entries = "\n".join(f'{event["id"]}. {event["name"]}' for event in state["events"])
            return t("whatsapp.select", events=entries[:3500]) if entries else t("chat.no_events") + "\n" + t("whatsapp.back")
        case "free_text":
            return t("chat.describe_request") + "\n" + t("whatsapp.back")
        case "done":
            return t("chat.created", reference=state["reference"]) + "\n" + t("whatsapp.back")
        case "lookup":
            lines = "\n".join(f'{row["reference"]} · {row["event_type"]} · {t("status." + row["status"])}'
                              for row in state["requests"][:15])
            return t("whatsapp.lookup", requests=lines or t("requests.empty"))
        case _:
            return t("whatsapp.menu")
