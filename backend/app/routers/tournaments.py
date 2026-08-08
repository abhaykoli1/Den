"""Club tournaments: knockout brackets, entry fees (income) and prize payouts (expenses).

Entry fees are paid per participant and flow into the PAYMENT ledger with
refType "tournament" (they appear in the monthly + finance reports in the
month received). Prize payouts become expense rows (category "tournament")
on the tournament's completion date.
"""
import math
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase

from ..auth import get_club_or_403, get_current_user, require_subscription
from ..database import get_db
from ..models import (
    MatchPlayIn,
    MatchResultIn,
    TournamentIn,
    TournamentPatchIn,
    TournamentPlayerIn,
    TournamentPlayerPatchIn,
)
from ..services import PROJECTION, add_log
from ..utils import fmt_money, money, now_iso, parse_iso, today_key, uid, valid_date_key

router = APIRouter(prefix="/clubs/{club_id}/tournaments", tags=["tournaments"])

ROUND_NAMES = {
    2: "Final",
    4: "Semi-Final",
    8: "Quarter-Final",
    16: "Round of 16",
    32: "Round of 32",
    64: "Round of 64",
}


# --------------------------------------------------------------- helpers


async def _get_tournament(db: AsyncIOMotorDatabase, club_id: str, tid: str) -> Dict[str, Any]:
    t = await db.tournaments.find_one({"clubId": club_id, "id": tid}, PROJECTION)
    if not t:
        raise HTTPException(404, "Tournament not found")
    return t


async def _save(db: AsyncIOMotorDatabase, club_id: str, t: Dict[str, Any]) -> None:
    t["updatedAt"] = now_iso()
    doc = {k: v for k, v in t.items() if k != "_id"}
    await db.tournaments.update_one({"clubId": club_id, "id": t["id"]}, {"$set": doc})


def _bracket_size(count: int) -> int:
    size = 2
    while size < count:
        size *= 2
    return min(size, 64)


def _round_label(bracket: int, players_in_round: int) -> str:
    return ROUND_NAMES.get(players_in_round, f"Round of {players_in_round}")


def _make_match(round_no: int, label: str, p1: Optional[Dict], p2: Optional[Dict]) -> Dict[str, Any]:
    match = {
        "id": uid(),
        "round": round_no,
        "label": label,
        "p1": p1,
        "p2": p2,
        "score1": None,
        "score2": None,
        "winnerPid": None,
        "loserPid": None,
        "status": "pending",  # pending | table_live | played | bye
        "tableId": None,
        "tableName": None,
        "startedAt": None,
        "endedAt": None,
        "minutes": None,
        "tableAmount": None,
        "playedAt": None,
    }
    if p1 and not p2:  # bye — auto-advance
        match.update(winnerPid=p1["pid"], status="bye", playedAt=now_iso(), score1=0, score2=0)
    elif p2 and not p1:
        match.update(winnerPid=p2["pid"], status="bye", playedAt=now_iso(), score1=0, score2=0)
    return match


def _slot(winner_of: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not winner_of or not winner_of.get("winnerPid"):
        return None
    side = winner_of["p1"] if winner_of["p1"] and winner_of["p1"]["pid"] == winner_of["winnerPid"] else winner_of["p2"]
    return dict(side) if side else None


async def _record_entry_payment(db, club_id, t, player, mode):
    fee = money(t.get("entryFee"))
    if fee <= 0:
        return
    await add_log(
        db, club_id, "PAYMENT",
        f"Tournament entry · {t['name']} · {player['name']} · {fmt_money(fee)} via {mode.upper()}",
        type="payment", amount=fee, mode=mode,
        ref_type="tournament", ref_id=t["id"],
    )


def _paid_summary(t: Dict[str, Any]) -> Dict[str, Any]:
    paid = [p for p in t.get("participants") or [] if p.get("paidEntry")]
    t["collected"] = money(len(paid) * money(t.get("entryFee")))
    t["playerCount"] = len(t.get("participants") or [])
    t["tableCharges"] = money(sum(
        money(m.get("tableAmount")) for m in t.get("matches") or [] if m.get("tableAmount")
    ))
    if (t.get("format") or "knockout") == "league":
        t["standings"] = _standings(t)
    return t


# ----------------------------------------------------------- league (round-robin)


def _league_fixtures(participants: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Round-robin fixtures via the circle method.

    Every pair meets once across N-1 (even N) or N (odd N) rounds. With an odd
    player count a ghost slot rotates; its match auto-completes as a bye so the
    idle player that round is unaffected.
    """
    roster: List[Optional[Dict[str, Any]]] = [
        {"pid": p["pid"], "name": p["name"], "memberId": p.get("memberId")} for p in participants
    ]
    if len(roster) % 2 == 1:
        roster.append(None)  # ghost
    n = len(roster)
    fixed, rest = roster[0], roster[1:]
    matches: List[Dict[str, Any]] = []
    for r in range(n - 1):
        order = [fixed] + rest
        label = f"Round {r + 1}"
        for i in range(n // 2):
            p1, p2 = order[i], order[n - 1 - i]
            # ghost pairing → the real player gets a bye automatically
            matches.append(_make_match(r + 1, label, p1, p2))
        rest = [rest[-1]] + rest[:-1]
    return matches


def _standings(t: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Live points table — win = 3 pts; ties broken by score diff, then wins."""
    rows: Dict[str, Dict[str, Any]] = {
        p["pid"]: {
            "pid": p["pid"], "name": p["name"],
            "played": 0, "won": 0, "lost": 0,
            "scoreFor": 0, "scoreAgainst": 0, "scoreDiff": 0, "points": 0,
        }
        for p in t.get("participants") or []
    }
    for m in t.get("matches") or []:
        if m.get("status") != "played" or not m.get("p1") or not m.get("p2"):
            continue
        a, b = rows.get(m["p1"]["pid"]), rows.get(m["p2"]["pid"])
        if not a or not b:
            continue
        a["played"] += 1
        b["played"] += 1
        a["scoreFor"] += int(m.get("score1") or 0)
        a["scoreAgainst"] += int(m.get("score2") or 0)
        b["scoreFor"] += int(m.get("score2") or 0)
        b["scoreAgainst"] += int(m.get("score1") or 0)
        if m.get("winnerPid") == a["pid"]:
            a["won"] += 1
            a["points"] += 3
            b["lost"] += 1
        else:
            b["won"] += 1
            b["points"] += 3
            a["lost"] += 1
    out = list(rows.values())
    for r in out:
        r["scoreDiff"] = r["scoreFor"] - r["scoreAgainst"]
    out.sort(key=lambda r: (-r["points"], -r["scoreDiff"], -r["won"], str(r["name"]).lower()))
    return out


async def _finish_completed(db, club_id, t) -> None:
    """Shared completion: champion set → status completed + prize expenses."""
    t["status"] = "completed"
    t["completedAt"] = now_iso()
    await add_log(db, club_id, "ADMIN",
                  f"Tournament completed · {t['name']} · champion {t.get('winnerName')}"
                  + (f" · runner-up {t['runnerUpName']}" if t.get("runnerUpName") else ""))
    for key, title in (("prize1", "Winner prize"), ("prize2", "Runner-up prize")):
        amount = money(t.get(key))
        if amount > 0 and (key == "prize1" or t.get("runnerUpName")):
            who = t.get("winnerName") if key == "prize1" else t.get("runnerUpName")
            expense = {
                "id": uid(),
                "clubId": club_id,
                "title": f"{title} · {t['name']} · {who}",
                "category": "tournament",
                "amount": amount,
                "date": today_key(),
                "note": f"Prize pool payout · {t['name']}",
                "refType": "tournament",
                "refId": t["id"],
                "createdAt": now_iso(),
            }
            await db.expenses.insert_one(dict(expense))


async def _maybe_finish_league(db, club_id, t) -> None:
    """League completion: all fixtures decided → champion = standings #1."""
    matches: List[Dict[str, Any]] = t.get("matches") or []
    if not matches:
        return
    if any(m.get("status") not in ("played", "bye") for m in matches):
        return
    standings = _standings(t)
    if not standings:
        return
    champ = standings[0]
    runner = standings[1] if len(standings) > 1 else None
    t["winnerPid"] = champ["pid"]
    t["winnerName"] = champ["name"]
    t["runnerUpName"] = runner["name"] if runner else None
    await add_log(db, club_id, "ADMIN",
                  f"League decided · {t['name']} · {champ['name']} tops the table ({champ['points']} pts)")
    await _finish_completed(db, club_id, t)


async def _maybe_advance(db, club_id, t) -> None:
    """Create the next round when the current one is fully decided; finish on final."""
    bracket = int(t.get("bracket") or 0)
    matches: List[Dict[str, Any]] = t.get("matches") or []
    if not matches:
        return
    current_round = max(m["round"] for m in matches)
    round_matches = [m for m in matches if m["round"] == current_round]
    if any(not m.get("winnerPid") for m in round_matches):
        return

    players_in_round = bracket // (2 ** (current_round - 1))
    if players_in_round <= 2:
        # final decided — complete the tournament
        final = round_matches[0]
        winner = _slot(final)
        loser_side = final["p2"] if final["p1"] and final["p1"]["pid"] == final["winnerPid"] else final["p1"]
        t["status"] = "completed"
        t["winnerName"] = (winner or {}).get("name")
        t["winnerPid"] = final["winnerPid"]
        t["runnerUpName"] = (loser_side or {}).get("name")
        await _finish_completed(db, club_id, t)
        return

    # build the next round from consecutive winners
    next_players = players_in_round // 2
    label = _round_label(bracket, next_players)
    nxt: List[Dict[str, Any]] = []
    for i in range(0, len(round_matches), 2):
        p1 = _slot(round_matches[i])
        p2 = _slot(round_matches[i + 1]) if i + 1 < len(round_matches) else None
        nxt.append(_make_match(current_round + 1, label, p1, p2))
    matches.extend(nxt)
    t["matches"] = matches
    await add_log(db, club_id, "ADMIN",
                  f"Tournament · {t['name']} · {label} bracket ready ({len(nxt)} matches)")


# --------------------------------------------------------------- endpoints


@router.get("")
async def list_tournaments(club_id: str,
                           user: dict = Depends(get_current_user),
                           db: AsyncIOMotorDatabase = Depends(get_db)):
    await get_club_or_403(db, club_id, user)
    cursor = db.tournaments.find({"clubId": club_id}, PROJECTION)
    out = [_paid_summary(t) async for t in cursor.sort("createdAt", -1)]
    return out


@router.post("", status_code=201)
async def create_tournament(club_id: str, payload: TournamentIn,
                            user: dict = Depends(require_subscription),
                            db: AsyncIOMotorDatabase = Depends(get_db)):
    await get_club_or_403(db, club_id, user)
    date_key = (payload.date or "").strip() or today_key()
    if not valid_date_key(date_key):
        raise HTTPException(400, "date must be a valid YYYY-MM-DD date")
    fmt = (payload.format or "knockout").strip().lower()
    if fmt not in ("knockout", "league"):
        raise HTTPException(400, "format must be 'knockout' or 'league'")
    now = now_iso()
    t = {
        "id": uid(),
        "clubId": club_id,
        "name": payload.name.strip(),
        "game": (payload.game or "snooker").strip().lower(),
        "format": fmt,
        "date": date_key,
        "entryFee": money(payload.entryFee),
        "prize1": money(payload.prize1),
        "prize2": money(payload.prize2),
        "maxPlayers": int(payload.maxPlayers),
        "tableRate": money(payload.tableRate) if payload.tableRate else 0,
        "status": "upcoming",  # upcoming | running | completed | cancelled
        "participants": [],
        "matches": [],
        "bracket": 0,
        "winnerPid": None,
        "winnerName": None,
        "runnerUpName": None,
        "notes": payload.notes,
        "createdAt": now,
        "updatedAt": now,
        "completedAt": None,
    }
    await db.tournaments.insert_one(dict(t))
    await add_log(db, club_id, "ADMIN",
                  f"Tournament created · {t['name']} · entry {fmt_money(t['entryFee'])}"
                  + (f" · prize {fmt_money(t['prize1'])}" if t["prize1"] else ""))
    return _paid_summary(t)


@router.patch("/{tid}")
async def update_tournament(club_id: str, tid: str, payload: TournamentPatchIn,
                            user: dict = Depends(require_subscription),
                            db: AsyncIOMotorDatabase = Depends(get_db)):
    await get_club_or_403(db, club_id, user)
    t = await _get_tournament(db, club_id, tid)
    if t.get("status") == "completed":
        raise HTTPException(400, "Completed tournaments cannot be edited")
    updates = {k: v for k, v in payload.model_dump(exclude_unset=True).items() if v is not None}
    if "date" in updates and not valid_date_key(updates["date"]):
        raise HTTPException(400, "date must be a valid YYYY-MM-DD date")
    money_keys = {"entryFee", "prize1", "prize2"}
    updates = {k: (money(v) if k in money_keys else v) for k, v in updates.items()}
    if updates:
        t.update(updates)
        await _save(db, club_id, t)
        await add_log(db, club_id, "ADMIN", f"Tournament updated · {t['name']}")
    return _paid_summary(t)


@router.post("/{tid}/participants", status_code=201)
async def add_participant(club_id: str, tid: str, payload: TournamentPlayerIn,
                          user: dict = Depends(require_subscription),
                          db: AsyncIOMotorDatabase = Depends(get_db)):
    await get_club_or_403(db, club_id, user)
    t = await _get_tournament(db, club_id, tid)
    if t.get("status") != "upcoming":
        raise HTTPException(400, "Players can only be added before the tournament starts")
    participants = t.get("participants") or []
    if len(participants) >= int(t.get("maxPlayers") or 64):
        raise HTTPException(400, f"Tournament is full ({t['maxPlayers']} players)")
    member_id = payload.memberId or None
    name = payload.name.strip()
    if member_id:
        member = await db.members.find_one({"clubId": club_id, "id": member_id}, PROJECTION)
        if not member:
            raise HTTPException(400, "Selected member not found")
        if any(p.get("memberId") == member_id for p in participants):
            raise HTTPException(400, f"{member.get('name')} is already entered")
    phone = (payload.phone or "").strip()
    if member_id and not phone:
        member = await db.members.find_one({"clubId": club_id, "id": member_id}, PROJECTION)
        phone = member.get("phone") or "" if member else ""
    player = {"pid": uid(), "name": name, "phone": phone or None, "memberId": member_id,
              "paidEntry": bool(payload.paidEntry), "seed": len(participants) + 1}
    participants.append(player)
    t["participants"] = participants
    if player["paidEntry"]:
        await _record_entry_payment(db, club_id, t, player, payload.mode)
    await _save(db, club_id, t)
    await add_log(db, club_id, "ADMIN",
                  f"Tournament entry · {t['name']} · {name}"
                  + (f" · paid {fmt_money(t['entryFee'])}" if player["paidEntry"] and money(t["entryFee"]) else " · unpaid"))
    return _paid_summary(t)


@router.patch("/{tid}/participants/{pid}")
async def update_participant(club_id: str, tid: str, pid: str, payload: TournamentPlayerPatchIn,
                             user: dict = Depends(require_subscription),
                             db: AsyncIOMotorDatabase = Depends(get_db)):
    await get_club_or_403(db, club_id, user)
    t = await _get_tournament(db, club_id, tid)
    player = next((p for p in t.get("participants") or [] if p.get("pid") == pid), None)
    if not player:
        raise HTTPException(404, "Participant not found")
    if payload.paidEntry is True and not player.get("paidEntry"):
        player["paidEntry"] = True
        await _record_entry_payment(db, club_id, t, player, payload.mode or "cash")
        await add_log(db, club_id, "ADMIN", f"Tournament entry paid · {t['name']} · {player['name']}")
    elif payload.paidEntry is False and t.get("status") == "upcoming":
        player["paidEntry"] = False  # (no auto-refund — the payment log stays)
    if payload.name is not None and payload.name.strip():
        player["name"] = payload.name.strip()
    if payload.phone is not None:
        player["phone"] = payload.phone.strip() or None
    await _save(db, club_id, t)
    return _paid_summary(t)


@router.delete("/{tid}/participants/{pid}")
async def remove_participant(club_id: str, tid: str, pid: str,
                             user: dict = Depends(require_subscription),
                             db: AsyncIOMotorDatabase = Depends(get_db)):
    await get_club_or_403(db, club_id, user)
    t = await _get_tournament(db, club_id, tid)
    if t.get("status") != "upcoming":
        raise HTTPException(400, "Players can only be removed before the tournament starts")
    player = next((p for p in t.get("participants") or [] if p.get("pid") == pid), None)
    if not player:
        raise HTTPException(404, "Participant not found")
    t["participants"] = [p for p in t["participants"] if p.get("pid") != pid]
    for i, p in enumerate(t["participants"]):
        p["seed"] = i + 1
    await _save(db, club_id, t)
    await add_log(db, club_id, "WARNING",
                  f"Tournament entry removed · {t['name']} · {player['name']}"
                  + (" · entry fee NOT auto-refunded" if player.get("paidEntry") else ""))
    return _paid_summary(t)


@router.post("/{tid}/start")
async def start_tournament(club_id: str, tid: str,
                           user: dict = Depends(require_subscription),
                           db: AsyncIOMotorDatabase = Depends(get_db)):
    await get_club_or_403(db, club_id, user)
    t = await _get_tournament(db, club_id, tid)
    if t.get("status") != "upcoming":
        raise HTTPException(400, "Tournament already started")
    participants = t.get("participants") or []
    if len(participants) < 2:
        raise HTTPException(400, "Need at least 2 players to start")

    if (t.get("format") or "knockout") == "league":
        t["bracket"] = len(participants)  # stored for display; no elim rounds
        t["matches"] = _league_fixtures(participants)
        t["status"] = "running"
        t["startedAt"] = now_iso()
        await _maybe_finish_league(db, club_id, t)  # 2-player edge → instant bye finish guard
        await _save(db, club_id, t)
        rounds = max(m["round"] for m in t["matches"])
        await add_log(db, club_id, "ADMIN",
                      f"League started · {t['name']} · {len(participants)} players · "
                      f"{len(t['matches'])} fixtures in {rounds} rounds")
        return _paid_summary(t)

    bracket = _bracket_size(len(participants))
    players_in_round = bracket
    label = _round_label(bracket, players_in_round)
    slots: List[Optional[Dict[str, Any]]] = [
        {"pid": p["pid"], "name": p["name"], "memberId": p.get("memberId")} for p in participants
    ]
    slots.extend([None] * (bracket - len(slots)))
    t["bracket"] = bracket
    t["matches"] = [
        _make_match(1, label, slots[i], slots[i + 1])
        for i in range(0, bracket, 2)
    ]
    t["status"] = "running"
    t["startedAt"] = now_iso()
    await _maybe_advance(db, club_id, t)  # in case everyone drew a bye (tiny brackets)
    await _save(db, club_id, t)
    await add_log(db, club_id, "ADMIN",
                  f"Tournament started · {t['name']} · {len(participants)} players · bracket of {bracket}")
    return _paid_summary(t)


@router.post("/{tid}/matches/{mid}/play")
async def start_match(club_id: str, tid: str, mid: str, payload: MatchPlayIn,
                      user: dict = Depends(require_subscription),
                      db: AsyncIOMotorDatabase = Depends(get_db)):
    """Put a match on a table — the bracket timer starts ticking."""
    await get_club_or_403(db, club_id, user)
    t = await _get_tournament(db, club_id, tid)
    if t.get("status") != "running":
        raise HTTPException(400, "Tournament is not running")
    match = next((m for m in t.get("matches") or [] if m.get("id") == mid), None)
    if not match:
        raise HTTPException(404, "Match not found")
    if match.get("status") not in ("pending",):
        raise HTTPException(400, "Match already on table or finished")
    if not match.get("p1") or not match.get("p2"):
        raise HTTPException(400, "Both players are not decided yet")

    table = None
    if payload.tableId:
        table = await db.tables.find_one({"clubId": club_id, "id": payload.tableId}, PROJECTION)
        if not table or table.get("active") is False:
            raise HTTPException(400, "Selected table not found or disabled")
        busy_session = await db.sessions.find_one(
            {"clubId": club_id, "tableId": payload.tableId}, {"_id": 1}
        )
        if busy_session:
            raise HTTPException(400, f"{table['name']} is busy with a live session right now")
        busy_match = next(
            (m for m in t.get("matches") or []
             if m.get("status") == "table_live" and m.get("tableId") == payload.tableId),
            None,
        )
        if busy_match:
            raise HTTPException(400, f"{table['name']} already has a live tournament match")

    match.update(
        status="table_live",
        tableId=table["id"] if table else None,
        tableName=table["name"] if table else None,
        startedAt=now_iso(),
    )
    await _save(db, club_id, t)
    rate_note = (f" · {fmt_money(t['tableRate'])}/hr" if t.get("tableRate")
                 else (f" · {fmt_money(table['rate']['hourlyRate'])}/hr" if table else ""))
    await add_log(db, club_id, "ADMIN",
                  f"Match on table · {t['name']} · {match['label']} · "
                  f"{match['p1']['name']} vs {match['p2']['name']}"
                  + (f" · {match['tableName']}" if match.get("tableName") else "") + rate_note)
    return _paid_summary(t)


@router.post("/{tid}/matches/{mid}/result")
async def report_match_result(club_id: str, tid: str, mid: str, payload: MatchResultIn,
                              user: dict = Depends(require_subscription),
                              db: AsyncIOMotorDatabase = Depends(get_db)):
    await get_club_or_403(db, club_id, user)
    t = await _get_tournament(db, club_id, tid)
    if t.get("status") != "running":
        raise HTTPException(400, "Tournament is not running")
    match = next((m for m in t.get("matches") or [] if m.get("id") == mid), None)
    if not match:
        raise HTTPException(404, "Match not found")
    if match.get("status") == "bye":
        raise HTTPException(400, "This match was a bye — no result to record")
    if not match.get("p1") or not match.get("p2"):
        raise HTTPException(400, "Both players are not decided yet")
    winner = match["p1"] if payload.winner == "1" else match["p2"]
    loser = match["p2"] if payload.winner == "1" else match["p1"]

    # stop the table timer and rate the match table charge
    if match.get("startedAt") and not match.get("endedAt"):
        match["endedAt"] = now_iso()
        rate = money(t.get("tableRate"))
        min_charge = 0.0
        if rate <= 0 and match.get("tableId"):
            table = await db.tables.find_one(
                {"clubId": club_id, "id": match["tableId"]}, PROJECTION
            )
            if table:
                rate = money(table["rate"]["hourlyRate"])
                min_charge = money(table["rate"].get("minCharge"))
        if rate > 0:
            started = parse_iso(match["startedAt"])
            minutes = max(1, math.ceil((parse_iso(match["endedAt"]) - started).total_seconds() / 60))
            match["minutes"] = minutes
            # decimal-exact charge (₹280/hr × 1 min = ₹4.67 — mirroring frames)
            match["tableAmount"] = money(max(min_charge, money(rate / 60 * minutes)))

    match.update(
        score1=int(payload.score1), score2=int(payload.score2),
        winnerPid=winner["pid"], loserPid=loser["pid"], status="played", playedAt=now_iso(),
    )
    await _save(db, club_id, t)
    table_note = ""
    if match.get("tableAmount"):
        table_note = f" · table {fmt_money(match['tableAmount'])} ({match['minutes']}m) — {loser['name']} pays"
    await add_log(db, club_id, "ADMIN",
                  f"Match result · {t['name']} · {match['label']} · "
                  f"{match['p1']['name']} {payload.score1}–{payload.score2} {match['p2']['name']}"
                  f" · {winner['name']} advances{table_note}")
    if (t.get("format") or "knockout") == "league":
        await _maybe_finish_league(db, club_id, t)
    else:
        await _maybe_advance(db, club_id, t)
    await _save(db, club_id, t)
    return _paid_summary(t)


@router.post("/{tid}/cancel")
async def cancel_tournament(club_id: str, tid: str,
                            user: dict = Depends(require_subscription),
                            db: AsyncIOMotorDatabase = Depends(get_db)):
    await get_club_or_403(db, club_id, user)
    t = await _get_tournament(db, club_id, tid)
    if t.get("status") == "completed":
        raise HTTPException(400, "Completed tournaments cannot be cancelled")
    t["status"] = "cancelled"
    await _save(db, club_id, t)
    await add_log(db, club_id, "WARNING", f"Tournament cancelled · {t['name']}")
    return _paid_summary(t)


@router.delete("/{tid}")
async def delete_tournament(club_id: str, tid: str,
                            user: dict = Depends(require_subscription),
                            db: AsyncIOMotorDatabase = Depends(get_db)):
    await get_club_or_403(db, club_id, user)
    t = await _get_tournament(db, club_id, tid)
    await db.tournaments.delete_one({"clubId": club_id, "id": tid})
    await add_log(db, club_id, "WARNING", f"Tournament deleted · {t.get('name')}")
    return {"ok": True, "deleted": tid}
