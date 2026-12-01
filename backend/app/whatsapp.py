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
            kind = message.get("type")
            if kind == "text":
                reply = reply_to(db, "+" + sender, message.get("text", {}).get("body", ""))
            elif kind == "interactive":
                selection = message.get("interactive", {})
                if selection.get("type") in {"button_reply", "list_reply"}:
                    action = selection.get(selection["type"], {}).get("id")
                    if isinstance(action, str):
                        reply = reply_to(db, "+" + sender, action=action)
            else:
                reply = t("whatsapp.unsupported")
        if used in (WA_LIMIT, None):
            alert = claim_alert(db, period)

    if reply and time.time() - timestamp < SERVICE_WINDOW:
        url = f'https://graph.facebook.com/{config["GRAPH_VERSION"]}/{config["PHONE_NUMBER_ID"]}/messages'
        post_json(url, config["ACCESS_TOKEN"], {
            "messaging_product": "whatsapp", "to": sender,
            "context": {"message_id": message_id},
            **(reply if isinstance(reply, dict) else {"type": "text", "text": {"body": reply[:4096]}}),
        })
    if alert:
        send_email(alert, t("delivery.quota_alert_subject"), t("delivery.quota_alert_body"))


def reply_to(db, phone, message="", *, action=None):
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
    revision = state["revision"]
    page = 0
    try:
        with db.transaction():
            if action == "menu" or step in {"done", "unavailable", "answer", "summary"}:
                state = bot.apply(db, actor, "menu", revision, None)
            elif step == "menu" and action in {"start", "lookup"}:
                state = bot.apply(db, actor, action, revision, None)
            elif step == "events" and action and re.fullmatch(r"event:[0-9]{1,19}", action):
                state = bot.apply(db, actor, "select", revision, int(action.split(":")[1]))
            elif step == "free_text" and action is None:
                state = bot.apply(db, actor, "submit", revision, state["attempt_id"], message)
            elif step == "lookup" and action and action.startswith("request:"):
                result = bot.apply(db, actor, "reference", revision, action.removeprefix("request:"))
                row = result["requests"][0]
                return back_button(f'{row["reference"]} · {row["event_type"]} · {t("status." + row["status"])}')
            elif step in {"events", "lookup"} and action and re.fullmatch(r"page:[0-9]{1,9}", action):
                page = int(action.split(":")[1])
    except bot.BotError as error:
        return back_button(error.message)
    except UniqueViolation:
        return back_button(t("errors.active_request_exists"))
    return describe(state, page)


def interactive(kind, body, action):
    return {"type": "interactive", "interactive": {"type": kind, "body": {"text": body}, "action": action}}


def buttons(body, choices):
    return interactive("button", body, {"buttons": [
        {"type": "reply", "reply": {"id": key, "title": label}} for key, label in choices
    ]})


def back_button(body):
    return buttons(body, [("menu", t("whatsapp.back"))])


def choice_list(body, choices, page):
    # Keep three of WhatsApp's ten rows available for navigation.
    page_size = 7
    page = min(page, (len(choices) - 1) // page_size)
    start = page * page_size
    rows = choices[start:start + page_size]
    if page:
        rows.append({"id": f"page:{page - 1}", "title": t("pagination.previous")})
    if start + page_size < len(choices):
        rows.append({"id": f"page:{page + 1}", "title": t("pagination.next")})
    rows.append({"id": "menu", "title": t("whatsapp.back")})
    return interactive("list", body, {"button": t("whatsapp.show_choices"), "sections": [{"rows": rows}]})


def describe(state, page=0):
    match state["step"]:
        case "events":
            choices = [{"id": f'event:{row["id"]}', "title": row["name"][:24],
                        **({"description": row["name"][:72]} if len(row["name"]) > 24 else {})}
                       for row in state["events"]]
            return choice_list(t("whatsapp.select"), choices, page) if choices else back_button(t("chat.no_events"))
        case "free_text":
            return back_button(t("whatsapp.describe_request"))
        case "done":
            return back_button(t("chat.created", reference=state["reference"]))
        case "lookup":
            choices = [{"id": f'request:{row["reference"]}', "title": row["reference"],
                        "description": f'{t("status." + row["status"])} · {row["event_type"]}'[:72]}
                       for row in state["requests"]]
            return choice_list(t("whatsapp.lookup"), choices, page) if choices else back_button(t("requests.empty"))
        case _:
            return buttons(t("whatsapp.menu"), [("start", t("chat.new_request")), ("lookup", t("chat.existing_request"))])
