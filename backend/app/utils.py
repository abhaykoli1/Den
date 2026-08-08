"""Pure helper utilities shared across the Rowdy's Den backend."""
from __future__ import annotations

import math
import re
import secrets
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple


# ---------------------------------------------------------------- ids / time

def uid() -> str:
    """Generate a short unique string id."""
    return secrets.token_hex(8)


def now_iso() -> str:
    """Current UTC time as ISO-8601 with millisecond precision + Z suffix."""
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def parse_iso(value: Any) -> datetime:
    """Parse an ISO string/datetime into an aware datetime (UTC assumed)."""
    if isinstance(value, datetime):
        dt = value
    else:
        s = str(value).strip()
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def today_key() -> str:
    return datetime.now(timezone.utc).date().isoformat()


_MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def month_bounds(month: str) -> Tuple[str, str]:
    """Validate YYYY-MM and return [start, end) ISO bounds for that UTC month."""
    if not _MONTH_RE.match(month or ""):
        raise ValueError("month must be in YYYY-MM format")
    year, mon = int(month[:4]), int(month[5:7])
    start = f"{month}-01T00:00:00.000Z"
    n_year, n_mon = (year + 1, 1) if mon == 12 else (year, mon + 1)
    end = f"{n_year}-{n_mon:02d}-01T00:00:00.000Z"
    return start, end


def valid_date_key(value: str) -> bool:
    """True if value is a real calendar date in YYYY-MM-DD form."""
    if not _DATE_RE.match(value or ""):
        return False
    try:
        date.fromisoformat(value)
        return True
    except ValueError:
        return False


def is_same_day(a: Any, b: Any) -> bool:
    return parse_iso(a).date() == parse_iso(b).date()


def expiry_from_days(days: Optional[int], base: Any = None) -> Optional[str]:
    """ISO timestamp `days` after base (default: now). None/zero days -> None."""
    if not days or int(days) <= 0:
        return None
    b = parse_iso(base) if base else datetime.now(timezone.utc)
    return (b + timedelta(days=int(days))).isoformat(timespec="milliseconds").replace("+00:00", "Z")


# ------------------------------------------------------------------- money

def money(value: Any) -> float:
    """Round a numeric value to 2 decimals safely."""
    try:
        return round(float(value) + 0.0, 2)
    except (TypeError, ValueError):
        return 0.0


def _indian_group(int_part: str) -> str:
    if len(int_part) <= 3:
        return int_part
    head, tail = int_part[:-3], int_part[-3:]
    groups: List[str] = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return ",".join(groups) + "," + tail


def fmt_money(value: Any, symbol: str = "₹") -> str:
    """Format a money value for readable logs, e.g. ₹1,250 or ₹57.5."""
    m = money(value)
    negative = m < 0
    int_part, _, frac = f"{abs(m):.2f}".partition(".")
    frac = frac.rstrip("0")
    out = _indian_group(int_part)
    if frac:
        out = f"{out}.{frac}"
    return f"-{symbol}{out}" if negative else f"{symbol}{out}"


# ----------------------------------------------------------------- billing

def calc_table_amount(started_at: Any, ended_at: Any, hourly_rate: float, min_charge: float) -> Tuple[float, int]:
    """Authoritative table amount for a session window.

    minutes = max(1, ceil(elapsedSeconds / 60))
    amount  = (hourlyRate / 60) * minutes       — exact to 2 decimals
    tableAmount = max(amount, minCharge)
    Returns (tableAmount, minutes).

    Decimal-exact: ₹280/hr for 1 minute bills ₹4.67, never ₹5. Earlier this
    rounded UP to whole rupees — that silently overcharged on odd rates.
    """
    elapsed = max(0.0, (parse_iso(ended_at) - parse_iso(started_at)).total_seconds())
    minutes = max(1, math.ceil(elapsed / 60.0))
    amount = money((float(hourly_rate) / 60.0) * minutes)
    return float(max(amount, money(min_charge or 0))), int(minutes)


def rates_for(rate: Dict[str, Any], player_count: int) -> float:
    """Resolve the hourly rate for a player count (falls back to hourlyRate)."""
    rate = rate or {}
    by_players = rate.get("ratesByPlayers") or {}
    keyed = by_players.get(str(player_count))
    if keyed:
        try:
            return float(keyed)
        except (TypeError, ValueError):
            pass
    return float(rate.get("hourlyRate") or 0)


def in_peak_window(rate: Dict[str, Any], hour: int) -> bool:
    """True when `hour` (0-23) falls inside the table's peak window.

    Wrap-around windows supported: start 18 → end 2 covers 18..23 and 0..1.
    """
    rate = rate or {}
    peak_rate = rate.get("peakHourlyRate")
    start, end = rate.get("peakStartHour"), rate.get("peakEndHour")
    if not peak_rate or start is None or end is None:
        return False
    start, end = int(start), int(end)
    if start == end:
        return False
    return (start <= hour < end) if start < end else (hour >= start or hour < end)


def resolve_hourly(rate: Dict[str, Any], player_count: int, when: Optional[datetime] = None) -> Tuple[float, bool]:
    """(hourlyRate, isPeak) — peak rate wins inside the table's peak window."""
    when = when or datetime.now()
    if in_peak_window(rate, when.hour):
        return float(rate["peakHourlyRate"]), True
    return rates_for(rate, player_count), False


def plan_still_valid(expires_at: Optional[Any]) -> bool:
    """A plan with no recorded expiry is treated as unexpired."""
    if not expires_at:
        return True
    try:
        return parse_iso(expires_at) > datetime.now(timezone.utc)
    except Exception:
        return False


def member_type_from_balances(member: Dict[str, Any]) -> str:
    """Derive member category from balances / plan fields."""
    plan_type = member.get("planType")
    if money(member.get("dueAmount")) > 0:
        return "due"
    if plan_type == "monthly" and plan_still_valid(member.get("planExpiresAt")):
        return "monthly"
    if int(member.get("passFramesLeft") or 0) > 0:
        return "pass"
    if money(member.get("walletBalance")) > 0:
        return "wallet"
    if plan_type in ("wallet", "pass", "monthly"):
        return plan_type
    return "regular"


def max_member_table_discount(members: List[Dict[str, Any]], club_settings: Dict[str, Any]) -> Tuple[float, Optional[str]]:
    """Highest valid monthly/premium discount among the given (paying-side) members.

    A member percentage of 0 falls back to club monthlyTableDiscount.
    """
    best = 0.0
    best_name: Optional[str] = None
    for m in members:
        if (m.get("planType") or m.get("type")) != "monthly":
            continue
        if not plan_still_valid(m.get("planExpiresAt")):
            continue
        pct = m.get("tableDiscountPercent")
        if not pct:
            pct = (club_settings or {}).get("monthlyTableDiscount") or 0
        pct = money(pct)
        if pct > best:
            best = pct
            best_name = m.get("name")
    return best, best_name


def split_shares(total: float, n: int) -> List[float]:
    """Split `total` across `n` seats with penny-safe rounding (rest to last)."""
    if n <= 0:
        return []
    base = money(total / n)
    shares = [base] * (n - 1)
    shares.append(money(total - base * (n - 1)))
    return shares


# --------------------------------------------------------------------- misc

def clean_doc(doc: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Strip Mongo _id from a document (mutates + returns)."""
    if doc is None:
        return None
    doc.pop("_id", None)
    return doc
