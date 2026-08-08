"""Pydantic request models (API surface uses camelCase, matching Mongo docs)."""
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, EmailStr, Field

PaymentMode = Literal["cash", "upi", "card", "wallet", "due", "mixed"]
PlanPaymentMode = Literal["cash", "upi", "card"]
PlanType = Literal["wallet", "pass", "monthly"]
SubStatus = Literal["pending", "trial", "active", "past_due", "paused", "expired", "cancelled"]
BillingCycle = Literal["monthly", "yearly"]
Role = Literal["owner", "staff", "master"]
Team = Literal["A", "B"]
MatchMode = Literal["solo", "2v2"]


# ------------------------------------------------------------------- auth

class GoogleLoginIn(BaseModel):
    credential: str = Field(min_length=10)


class DevLoginIn(BaseModel):
    email: EmailStr
    name: Optional[str] = None
    phone: Optional[str] = Field(default=None, max_length=24)
    location: Optional[str] = Field(default=None, max_length=120)


class ProfilePatchIn(BaseModel):
    """Account self-service: the fields a user can edit on their own login."""
    name: Optional[str] = Field(default=None, min_length=1, max_length=80)
    phone: Optional[str] = Field(default=None, max_length=24)
    location: Optional[str] = Field(default=None, max_length=120)


# ------------------------------------------------------------ subscriptions

class SubscriptionSelectIn(BaseModel):
    planId: str = Field(min_length=1)


class SellerPlanIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: Optional[str] = None
    price: float = Field(default=0, ge=0)
    billingCycle: BillingCycle = "monthly"
    durationDays: int = Field(default=30, ge=1)
    trialDays: int = Field(default=0, ge=0)
    maxClubs: int = Field(default=1, ge=1)
    features: List[str] = Field(default_factory=list)
    active: bool = True
    recommended: bool = False
    sortOrder: int = 0


class SellerPlanPatchIn(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=80)
    description: Optional[str] = None
    price: Optional[float] = Field(default=None, ge=0)
    billingCycle: Optional[BillingCycle] = None
    durationDays: Optional[int] = Field(default=None, ge=1)
    trialDays: Optional[int] = Field(default=None, ge=0)
    maxClubs: Optional[int] = Field(default=None, ge=1)
    features: Optional[List[str]] = None
    active: Optional[bool] = None
    recommended: Optional[bool] = None
    sortOrder: Optional[int] = None


# ------------------------------------------------------------------- clubs

class ClubCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class ClubUpdateIn(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=80)
    logo: Optional[str] = None  # data-url; empty string clears


class ClubSettingsIn(BaseModel):
    winnerBonus: Optional[float] = Field(default=None, ge=0)
    dueLimit: Optional[float] = Field(default=None, ge=0)
    defaultAdvance: Optional[float] = Field(default=None, ge=0)
    currency: Optional[str] = Field(default=None, max_length=8)
    currencySymbol: Optional[str] = Field(default=None, max_length=4)
    monthlyTableDiscount: Optional[float] = Field(default=None, ge=0, le=100)


class PlatformSupportIn(BaseModel):
    """Master-set Rowdy Care human-support contact."""
    email: Optional[str] = Field(default=None, max_length=120)
    phone: Optional[str] = Field(default=None, max_length=24)


# ------------------------------------------------------------------ tables

class TableIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    active: bool = True
    hourlyRate: float = Field(ge=0)
    ratesByPlayers: Optional[Dict[str, float]] = None
    minCharge: float = Field(default=0, ge=0)
    sortOrder: int = 0
    # Peak/off-peak pricing (optional): within [peakStartHour, peakEndHour) the
    # session is billed at peakHourlyRate instead of hourlyRate. Wrap-around
    # windows (e.g. 18 → 2) are supported. All three must be set together.
    peakHourlyRate: Optional[float] = Field(default=None, ge=0)
    peakStartHour: Optional[int] = Field(default=None, ge=0, le=23)
    peakEndHour: Optional[int] = Field(default=None, ge=0, le=23)
    # Per-glove rental/breakage price for this table (0 = gloves not offered).
    # Charged ONLY when an assigned glove is not back by billing time.
    glovePrice: float = Field(default=0, ge=0, le=100000)


class TablePatchIn(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=60)
    active: Optional[bool] = None
    hourlyRate: Optional[float] = Field(default=None, ge=0)
    ratesByPlayers: Optional[Dict[str, float]] = None
    minCharge: Optional[float] = Field(default=None, ge=0)
    sortOrder: Optional[int] = None
    peakHourlyRate: Optional[float] = Field(default=None, ge=0)
    peakStartHour: Optional[int] = Field(default=None, ge=0, le=23)
    peakEndHour: Optional[int] = Field(default=None, ge=0, le=23)
    glovePrice: Optional[float] = Field(default=None, ge=0, le=100000)


# ------------------------------------------------------------------- plans

class PlanIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    type: PlanType
    amount: float = Field(ge=0)
    value: float = Field(default=0, ge=0)
    days: int = Field(default=0, ge=0)
    tableDiscountPercent: float = Field(default=0, ge=0, le=100)
    isDefault: bool = False
    active: bool = True
    description: Optional[str] = None


class PlanPatchIn(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=80)
    type: Optional[PlanType] = None
    amount: Optional[float] = Field(default=None, ge=0)
    value: Optional[float] = Field(default=None, ge=0)
    days: Optional[int] = Field(default=None, ge=0)
    tableDiscountPercent: Optional[float] = Field(default=None, ge=0, le=100)
    isDefault: Optional[bool] = None
    active: Optional[bool] = None
    description: Optional[str] = None


# ----------------------------------------------------------------- members

class MemberIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    phone: str = Field(default="", max_length=24)
    email: Optional[EmailStr] = None
    planId: Optional[str] = None
    walletBalance: float = Field(default=0, ge=0)
    dueAmount: float = Field(default=0, ge=0)
    passFramesLeft: int = Field(default=0, ge=0)
    tableDiscountPercent: float = Field(default=0, ge=0, le=100)
    active: bool = True
    notes: Optional[str] = None
    planPaymentMode: PlanPaymentMode = "cash"


class MemberPatchIn(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=80)
    phone: Optional[str] = Field(default=None, max_length=24)
    email: Optional[EmailStr] = None
    planId: Optional[str] = None  # "" or null clears plan
    walletBalance: Optional[float] = Field(default=None, ge=0)
    dueAmount: Optional[float] = Field(default=None, ge=0)
    passFramesLeft: Optional[int] = Field(default=None, ge=0)
    tableDiscountPercent: Optional[float] = Field(default=None, ge=0, le=100)
    active: Optional[bool] = None
    notes: Optional[str] = None
    planExpiresAt: Optional[str] = None  # ISO date/datetime — admin override or extension
    planPaymentMode: PlanPaymentMode = "cash"


class MemberNotifyIn(BaseModel):
    """Player card → notify the member their current balance (email only, for now)."""
    channel: Literal["email"] = "email"


class PaymentIn(BaseModel):
    amount: float = Field(gt=0)
    mode: PlanPaymentMode = "cash"
    note: Optional[str] = None


# ---------------------------------------------------------------- sessions

class SessionPlayerIn(BaseModel):
    slot: Optional[str] = None
    label: str = Field(min_length=1, max_length=80)
    type: Literal["guest", "member", "new_guest"] = "guest"
    memberId: Optional[str] = None
    team: Optional[Team] = None


class SessionStartIn(BaseModel):
    tableId: str = Field(min_length=1)
    matchMode: MatchMode = "solo"
    players: List[SessionPlayerIn] = Field(min_length=2, max_length=4)
    notes: Optional[str] = None
    # 0-based indexes into `players` who took a glove from the counter. The
    # table's glovePrice is stamped on each assignment at start time.
    gloveSeatIndexes: List[int] = Field(default_factory=list)


class BillLineItemIn(BaseModel):
    itemId: str = Field(min_length=1)
    qty: int = Field(ge=1, le=999)


class SessionItemsIn(BaseModel):
    items: List[BillLineItemIn] = Field(min_length=1)


class SessionConfirmIn(BaseModel):
    winnerPlayerIds: Optional[List[str]] = None
    winningTeam: Optional[Team] = None
    items: List[BillLineItemIn] = Field(default_factory=list)
    discount: float = Field(default=0, ge=0)
    paymentMode: PaymentMode = "cash"
    paidAmount: Optional[float] = Field(default=None, ge=0)
    notes: Optional[str] = None


class WinnerChangeIn(BaseModel):
    winnerPlayerIds: Optional[List[str]] = None
    winningTeam: Optional[Team] = None


# ------------------------------------------------------------------- items

class MenuItemIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    category: str = Field(default="General", max_length=60)
    price: float = Field(ge=0)
    costPrice: float = Field(default=0, ge=0)
    stockQty: int = Field(default=0, ge=0, le=1000000)
    unit: Optional[str] = Field(default=None, max_length=20)
    active: bool = True
    # Per-item low-stock alert threshold (Smart Insights + chips).
    reorderLevel: int = Field(default=5, ge=0, le=1000000)


class MenuItemPatchIn(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=80)
    category: Optional[str] = Field(default=None, max_length=60)
    price: Optional[float] = Field(default=None, ge=0)
    costPrice: Optional[float] = Field(default=None, ge=0)
    reorderLevel: Optional[int] = Field(default=None, ge=0, le=1000000)
    unit: Optional[str] = Field(default=None, max_length=20)
    active: Optional[bool] = None


class RestockIn(BaseModel):
    qty: int = Field(gt=0, le=1000000)
    unitCost: Optional[float] = Field(default=None, ge=0)


class ExpenseIn(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    category: str = Field(default="misc", max_length=40)
    amount: float = Field(gt=0, le=100000000)
    date: Optional[str] = Field(default=None, max_length=10)  # YYYY-MM-DD, defaults to today
    note: Optional[str] = Field(default=None, max_length=300)


class ItemBillIn(BaseModel):
    customerName: str = Field(min_length=1, max_length=80)
    memberId: Optional[str] = None
    items: List[BillLineItemIn] = Field(min_length=1)
    discount: float = Field(default=0, ge=0)
    paymentMode: PaymentMode = "cash"
    paidAmount: Optional[float] = Field(default=None, ge=0)
    notes: Optional[str] = None


class ItemBillPatchIn(BaseModel):
    customerName: Optional[str] = Field(default=None, min_length=1, max_length=80)
    notes: Optional[str] = None


class MarkPaidIn(BaseModel):
    amount: float = Field(gt=0)
    mode: PlanPaymentMode = "cash"


# ------------------------------------------------------------ tournaments

class TournamentIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    game: str = Field(default="snooker", max_length=30)  # snooker / pool / 8-ball…
    date: Optional[str] = Field(default=None, max_length=10)  # YYYY-MM-DD, defaults to today
    entryFee: float = Field(default=0, ge=0)
    prize1: float = Field(default=0, ge=0)
    prize2: float = Field(default=0, ge=0)
    maxPlayers: int = Field(default=16, ge=2, le=64)
    tableRate: Optional[float] = Field(default=None, ge=0)  # override ₹/hr for match tables
    notes: Optional[str] = Field(default=None, max_length=300)
    # knockout (single-elim bracket) | league (round-robin + points table)
    format: str = Field(default="knockout", max_length=10)


class SessionAdvanceIn(BaseModel):
    amount: float = Field(gt=0, le=1000000)
    # mode of the money collected right now — becomes a PAYMENT ledger entry
    mode: Literal["cash", "upi", "card"] = "cash"


class SessionNoteIn(BaseModel):
    notes: str = Field(default="", max_length=300)


class SessionGloveIn(BaseModel):
    playerId: str = Field(min_length=1)
    returned: bool = True


class SessionMoveIn(BaseModel):
    tableId: str = Field(min_length=1)


class TournamentPatchIn(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=80)
    game: Optional[str] = Field(default=None, max_length=30)
    date: Optional[str] = Field(default=None, max_length=10)
    entryFee: Optional[float] = Field(default=None, ge=0)
    prize1: Optional[float] = Field(default=None, ge=0)
    prize2: Optional[float] = Field(default=None, ge=0)
    tableRate: Optional[float] = Field(default=None, ge=0)
    notes: Optional[str] = Field(default=None, max_length=300)


class TournamentPlayerIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    phone: Optional[str] = Field(default=None, max_length=24)
    memberId: Optional[str] = None
    paidEntry: bool = True
    mode: PlanPaymentMode = "cash"


class TournamentPlayerPatchIn(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=80)
    phone: Optional[str] = Field(default=None, max_length=24)
    paidEntry: Optional[bool] = None
    mode: Optional[PlanPaymentMode] = None


class MatchResultIn(BaseModel):
    winner: Literal["1", "2"]
    score1: int = Field(default=0, ge=0, le=99)
    score2: int = Field(default=0, ge=0, le=99)


class MatchPlayIn(BaseModel):
    tableId: Optional[str] = None  # occupy a club table for this match (optional)


# ------------------------------------------------------------------ master

class MasterUserPatchIn(BaseModel):
    role: Optional[Role] = None
    active: Optional[bool] = None
    clubIds: Optional[List[str]] = None


class MasterSubscriptionPatchIn(BaseModel):
    planId: Optional[str] = None
    planName: Optional[str] = None
    status: Optional[SubStatus] = None
    price: Optional[float] = Field(default=None, ge=0)
    billingCycle: Optional[BillingCycle] = None
    durationDays: Optional[int] = Field(default=None, ge=1)
    maxClubs: Optional[int] = Field(default=None, ge=1)
    startsAt: Optional[str] = None
    expiresAt: Optional[str] = None
    notes: Optional[str] = None
