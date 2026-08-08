"""Outbound email — real SMTP in production, always recorded in `mailouts`.

Design rules (immutable):
- Email must NEVER break business logic: every helper catches its own
  errors and only records the outcome (`sent` / `error` on the mailout row).
- Without `SMTP_HOST` nothing leaves the server; the recorded row is the
  dev-mode proof and the exact content an operator would send by hand.
- Keeping `mailouts` capped: rows are small; Master Admin lists the latest.

Templates are English-only (UI language rule, v3.7): Hinglish msg-tone lives
exclusively in Rowdy Care chat + Smart Insights — never in mail or UI.
"""
import asyncio
import smtplib
from email.message import EmailMessage
from typing import Any, Dict, List, Optional

from .config import get_settings
from .utils import fmt_money, now_iso, uid

BRAND = "Rowdy's Den — Club Billing"


def _wrap(title: str, body_rows: List[str], footer: Optional[str] = None) -> str:
    rows = "".join(f'<div style="padding:7px 0;border-bottom:1px solid #2a2a2a">{r}</div>' for r in body_rows)
    foot = footer or "Your club's accounts, in one place — zero hassle."
    return (
        '<div style="background:#111;padding:22px 16px;font-family:Inter,Arial,sans-serif;color:#eee">'
        '<div style="max-width:520px;margin:0 auto;background:#161616;border:1px solid #2a2a2a;'
        'border-radius:12px;padding:18px 20px">'
        f'<div style="font-size:15px;font-weight:800;color:#2ecc71">{BRAND}</div>'
        f'<div style="font-size:17px;font-weight:800;margin:10px 0 4px">{title}</div>'
        f'<div style="font-size:13px;line-height:1.55;color:#c9cdd4">{rows}</div>'
        f'<div style="margin-top:12px;font-size:11px;color:#848a94">{foot}</div>'
        "</div></div>"
    )


def _kv(label: str, value: str) -> str:
    return f'<span style="color:#848a94">{label}</span><br><b style="font-size:15px">{value}</b>'


# ---------------------------------------------------------------- templates

def tpl_subscription(name: str, sub: Dict[str, Any]) -> tuple[str, str]:
    status = sub.get("status")
    plan = sub.get("planName") or "Membership"
    price = fmt_money(sub.get("price"))
    if status == "trial":
        subject = f"Trial started · {plan}"
        heading = f"Hi {name} — your trial is live 🎉"
        rows = [
            _kv("Plan", plan),
            _kv("Status", "TRIAL active"),
            _kv("Trial ends", (sub.get("expiresAt") or "—")[:10]),
            _kv("Plan price", f"{price}/{sub.get('billingCycle', 'monthly')}"),
            "Every feature is unlocked right now — ask the Master Admin to activate your plan before the trial ends.",
        ]
    elif status == "active":
        subject = f"Subscription ACTIVE · {plan}"
        heading = f"Congrats {name} — your subscription is now active ✅"
        rows = [
            _kv("Plan", plan),
            _kv("Status", "ACTIVE"),
            _kv("Valid till", (sub.get("expiresAt") or "—")[:10]),
            _kv("Billing", f"{price}/{sub.get('billingCycle', 'monthly')}"),
            "Billing now runs uninterrupted — the receipt is recorded with the Master Admin.",
        ]
    else:
        subject = f"Subscription request received · {plan}"
        heading = f"Hi {name} — your membership is pending ⏳"
        rows = [
            _kv("Plan", plan),
            _kv("Status", "PENDING activation"),
            _kv("Plan price", f"{price}/{sub.get('billingCycle', 'monthly')}"),
            "The Master Admin activates it as soon as payment is confirmed — the app unlocks right after.",
        ]
    return subject, _wrap(heading, rows)


def tpl_plan_sold(club_name: str, member: Dict[str, Any], plan: Dict[str, Any]) -> tuple[str, str]:
    subject = f"Membership started · {plan.get('name')} · {club_name}"
    bits: List[str] = []
    if (plan.get("type") == "wallet") and plan.get("value"):
        bits.append(_kv("Wallet credit", fmt_money(plan.get("value"))))
    if (plan.get("type") == "pass") and plan.get("value"):
        bits.append(_kv("Frames in pass", str(int(plan.get("value") or 0))))
    if plan.get("tableDiscountPercent"):
        bits.append(_kv("Table discount", f"{plan.get('tableDiscountPercent'):g}%"))
    bits.append(_kv("Paid", f"{fmt_money(plan.get('amount'))}"))
    rows = [
        _kv("Club", club_name),
        _kv("Plan", plan.get("name") or "Membership"),
        *bits,
        _kv("Valid till", (member.get("planExpiresAt") or "—")[:10]),
        "Renew before expiry — it's a one-minute job at the counter.",
    ]
    heading = f"Hi {member.get('name')} — your membership is active 🎱"
    return subject, _wrap(heading, rows)


def tpl_balance_notify(club_name: str, member: Dict[str, Any]) -> tuple[str, str]:
    subject = f"Your account summary · {club_name}"
    due = member.get("dueAmount") or 0
    due_row = (
        _kv("Due pending", fmt_money(due))
        if due > 0
        else '<b style="color:#2ecc71">No due — all clear ✅</b>'
    )
    rows = [
        _kv("Club", club_name),
        _kv("Wallet balance", fmt_money(member.get("walletBalance"))),
        _kv("Frame pass left", f"{int(member.get('passFramesLeft') or 0)} frames"),
        due_row,
        f"Plan: {member.get('planName') or 'None'} · valid till {(member.get('planExpiresAt') or '—')[:10]}",
        "Every payment at the counter gets an instant receipt.",
    ]
    heading = f"Hi {member.get('name')} — your current balance 📋"
    return subject, _wrap(heading, rows)


def tpl_plan_expired(club_name: str, member: Dict[str, Any]) -> tuple[str, str]:
    subject = f"Membership expired · {club_name}"
    rows = [
        _kv("Club", club_name),
        _kv("Plan", member.get("planName") or "Membership"),
        _kv("Expired on", (member.get("planExpiresAt") or "—")[:10]),
        _kv("Frame pass left", f"{int(member.get('passFramesLeft') or 0)} frames (renew pe safe)"),
        "Renewal takes a minute at the counter — clear any pending due and pick up a new plan.",
    ]
    heading = f"Hi {member.get('name')} — your plan has expired ⏰"
    return subject, _wrap(heading, rows)


# ------------------------------------------------------------------- engine

def _smtp_send(to_addr: str, subject: str, html: str) -> None:
    s = get_settings()
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = s.mail_from or s.smtp_user or "no-reply@rowdysden.local"
    msg["To"] = to_addr
    msg.set_content("Enable HTML mail to view this message.")
    msg.add_alternative(html, subtype="html")
    if s.smtp_port == 465:
        with smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=15) as smtp:
            if s.smtp_user:
                smtp.login(s.smtp_user, s.smtp_password)
            smtp.send_message(msg)
    else:
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15) as smtp:
            smtp.ehlo()
            smtp.starttls()
            if s.smtp_user:
                smtp.login(s.smtp_user, s.smtp_password)
            smtp.send_message(msg)


async def send_and_record(
    db,
    *,
    to: Optional[str],
    subject: str,
    html: str,
    kind: str,
    club_id: Optional[str] = None,
    user_id: Optional[str] = None,
    member_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Record the email, then try to actually send it. Never raises."""
    doc: Dict[str, Any] = {
        "id": uid(),
        "to": to,
        "subject": subject,
        "html": html,
        "kind": kind,  # subscription | plan_sold | balance_notify | plan_expired
        "clubId": club_id,
        "userId": user_id,
        "memberId": member_id,
        "sent": False,
        "error": None,
        "createdAt": now_iso(),
    }
    settings = get_settings()
    if to and settings.smtp_host:
        try:
            await asyncio.to_thread(_smtp_send, to, subject, html)
            doc["sent"] = True
        except Exception as exc:  # noqa: BLE001 — recorded, never raised
            doc["error"] = str(exc)[:300]
    elif to and not settings.smtp_host:
        doc["error"] = "dev: SMTP not configured (recorded only)"
    elif not to:
        doc["error"] = "no recipient address"
    try:
        await db.mailouts.insert_one(dict(doc))
    except Exception:  # noqa: BLE001 — even the recorder must not crash a bill
        pass
    return doc
