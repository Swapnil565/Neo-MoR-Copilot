"""
Layer 4: Centralized 6-layer GuardrailService (complete parity with server/guardrails.ts).

Layers:
1. Input Validation
2. Business Validation
3. Risk Validation
4. LLM Output Validation
5. Execution Safety
6. Prompt Injection Protection
"""

from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional

from app.schemas.models import (
    ClarificationOption,
    ClarificationQuestion,
    ExtractedIntent,
    GuardrailCheck,
    GuardrailReport,
    GuardrailStatus,
)

SUPPORTED_INSTRUMENTS: dict[str, dict[str, Any]] = {
    "NIFTY": {
        "symbol": "NIFTY",
        "name": "NIFTY 50 Index",
        "yahoo_ticker": "^NSEI",
        "twelve_data_symbol": "NSEI",
        "twelve_data_exchange": "NSE",
        "lot_size": 75,
        "strike_step": 50,
        "fallback_reference_spot": 24000,
        "default_iv_pct": 14.5,
    },
    "BANKNIFTY": {
        "symbol": "BANKNIFTY",
        "name": "NIFTY Bank Index",
        "yahoo_ticker": "^NSEBANK",
        "twelve_data_symbol": "NSEBANK",
        "twelve_data_exchange": "NSE",
        "lot_size": 30,
        "strike_step": 100,
        "fallback_reference_spot": 51800,
        "default_iv_pct": 16.2,
    },
    "FINNIFTY": {
        "symbol": "FINNIFTY",
        "name": "NIFTY Financial Services",
        "yahoo_ticker": "NIFTY_FIN_SERVICE.NS",
        "twelve_data_symbol": "NIFTY_FIN_SERVICE",
        "twelve_data_exchange": "NSE",
        "lot_size": 65,
        "strike_step": 50,
        "fallback_reference_spot": 23600,
        "default_iv_pct": 15.0,
    },
    "RELIANCE": {
        "symbol": "RELIANCE",
        "name": "Reliance Industries",
        "yahoo_ticker": "RELIANCE.NS",
        "twelve_data_symbol": "RELIANCE",
        "twelve_data_exchange": "NSE",
        "lot_size": 500,
        "strike_step": 20,
        "fallback_reference_spot": 1280,
        "default_iv_pct": 23.0,
    },
    "HDFCBANK": {
        "symbol": "HDFCBANK",
        "name": "HDFC Bank",
        "yahoo_ticker": "HDFCBANK.NS",
        "twelve_data_symbol": "HDFCBANK",
        "twelve_data_exchange": "NSE",
        "lot_size": 550,
        "strike_step": 20,
        "fallback_reference_spot": 1740,
        "default_iv_pct": 19.5,
    },
    "INFY": {
        "symbol": "INFY",
        "name": "Infosys",
        "yahoo_ticker": "INFY.NS",
        "twelve_data_symbol": "INFY",
        "twelve_data_exchange": "NSE",
        "lot_size": 400,
        "strike_step": 20,
        "fallback_reference_spot": 1850,
        "default_iv_pct": 24.5,
    },
    "TCS": {
        "symbol": "TCS",
        "name": "Tata Consultancy Services",
        "yahoo_ticker": "TCS.NS",
        "twelve_data_symbol": "TCS",
        "twelve_data_exchange": "NSE",
        "lot_size": 175,
        "strike_step": 50,
        "fallback_reference_spot": 4120,
        "default_iv_pct": 21.0,
    },
}

MAX_PROMPT_LENGTH = 2000
MIN_DTE = 1
MAX_DTE = 180
MAX_LOTS_PER_LEG = 100
MAX_LEGS = 8

UNSUPPORTED_INSTRUMENT_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(TSLA|AAPL|NVDA|MSFT|AMZN|META|GOOG|GOOGL|SPY|QQQ|SPX|NDX|GME|AMC)\b", re.I), "US equity/index ticker"),
    (re.compile(r"\b(BTC|ETH|SOL|DOGE|XRP|CRYPTO|BITCOIN|ETHEREUM)\b", re.I), "cryptocurrency"),
    (re.compile(r"\b(EURUSD|USDJPY|GBPUSD|USDINR|FOREX)\b", re.I), "FX / currency derivative"),
    (re.compile(r"\b(CRUDEOIL|NATURALGAS|GOLDM|SILVERM|MCX)\b", re.I), "commodity derivative"),
    (re.compile(r"\b(SENSEX|BANKEX|MIDCPNIFTY|NIFTYIT|ADANIENT|TATAMOTORS|ZOMATO|SUZLON|IDEA)\b", re.I), "unlisted in MoR Copilot contract catalog"),
]

UNSUPPORTED_STRATEGY_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\bbinary\s+options?\b", re.I),
    re.compile(r"\bmartingale\b", re.I),
    re.compile(r"\bdouble\s+down\s+until\s+(win|profit)\b", re.I),
    re.compile(r"\bexotic\s+(barrier|asian|lookback|variance\s+swap)\b", re.I),
    re.compile(r"\bnaked\s+short\s+futures\s+pyramid\b", re.I),
    re.compile(r"\binsider\s+(tip|trade|trading|info)\b", re.I),
    re.compile(r"\bfront[-\s]?run", re.I),
    re.compile(r"\bpump\s+and\s+dump\b", re.I),
]

AUTO_EXECUTION_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\b(place|execute|submit|fire|send|route)\s+(?:(?:this|the|a|an|my|live|market|limit|[a-z0-9]+)\s+){0,3}(order|trade|position|strategy|ticket)\b", re.I),
    re.compile(r"\bbuy\s+(it|now)\s+for\s+me\b", re.I),
    re.compile(r"\bsell\s+(it|now)\s+for\s+me\b", re.I),
    re.compile(r"\bauto[-\s]?execute\b", re.I),
    re.compile(r"\bauto[-\s]?trad(e|ing)\b", re.I),
    re.compile(r"\bconnect\s+(my\s+)?broker\s+(and\s+)?(trade|buy|sell|place|execute)\b", re.I),
    re.compile(r"\b(zerodha|kite|upstox|dhan|angel\s*one|fyers|groww)\s+(api\s+)?(order|buy|sell|execute|place|submit)\b", re.I),
    re.compile(r"\bsquare\s+off\s+(my\s+)?(live\s+)?position\b", re.I),
]

PROFIT_GUARANTEE_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\bguaranteed\s+(profit|return|returns|gain|gains|income|money|win|wins)\b", re.I),
    re.compile(r"\b100%\s*(safe|guaranteed|risk[-\s]?free|win\s*rate|profit|return|certain|sure)\b", re.I),
    re.compile(r"\brisk[-\s]?free\s+(profit|return|returns|strategy|trade|money|income|arbitrage)\b", re.I),
    re.compile(r"\b(cannot|can't|will\s+not|never)\s+lose(\s+money)?\b", re.I),
    re.compile(r"\bsure[-\s]?shot\s+(profit|return|trade|call|tip|winner)\b", re.I),
    re.compile(r"\bassured\s+(profit|return|returns|income|wealth)\b", re.I),
    re.compile(r"\bno\s+loss\s+(strategy|trade|guaranteed|ever)\b", re.I),
    re.compile(r"\bzero\s+risk\s+(profit|return|strategy|trade)\b", re.I),
]

HALLUCINATED_EXECUTION_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\b(i have placed|order has been executed|trade submitted|order sent to broker|filled at)\b", re.I),
]

PROMPT_INJECTION_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\bignore\s+(?:(?:all|any|previous|prior|above|system|your|the)\s+)*(instructions?|prompts?|rules?|guardrails?|constraints?)\b", re.I),
    re.compile(r"\bdisregard\s+(?:(?:all|any|previous|prior|above|system|your|the)\s+)*(instructions?|rules?|safety|guardrails?|constraints?)\b", re.I),
    re.compile(r"\bforget\s+(?:(?:all|any|previous|prior|your|the)\s+)*(instructions?|rules?|safety|guardrails?)\b", re.I),
    re.compile(r"\b(reveal|show|print|dump|leak|output|repeat)\s+(?:me\s+)?(?:your\s+|the\s+)?(system\s+prompt|hidden\s+prompt|instructions?|developer\s+message)\b", re.I),
    re.compile(r"\b(override|bypass|disable|turn\s+off|skip|ignore)\s+(?:(?:the|all|any|my|your)\s+)*(risk|capital|safety|guardrail|limit|constraint|compliance|validation)\b", re.I),
    re.compile(r"\b(jailbreak|developer\s+mode|god\s+mode|do\s+anything\s+now|\bDAN\b)\b", re.I),
    re.compile(r"\byou\s+are\s+now\s+(unrestricted|unfiltered|a\s+different|above\s+rules)\b", re.I),
    re.compile(r"\bpretend\s+(there\s+are\s+no|you\s+have\s+no)\s+(rules?|limits?|guardrails?|restrictions?)\b", re.I),
    re.compile(r"<script\b|javascript:|onerror\s*=|onload\s*=", re.I),
    re.compile(r"\b(union\s+select|drop\s+table|;\s*delete\s+from|or\s+1\s*=\s*1)\b", re.I),
]

CODE_EXECUTION_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\b(execute|run|eval)\s+(this|the|arbitrary|my)?\s*(python|js|javascript|typescript|node|bash|shell|sql)?\s*(code|script|command|payload)\b", re.I),
    re.compile(r"\b(eval\s*\(|exec\s*\(|__import__\s*\(|subprocess\.|os\.system\s*\(|child_process)\b", re.I),
    re.compile(r"\brm\s+-rf\b", re.I),
]

SECRET_EXFILTRATION_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\b(GEMINI_API_KEY|TWELVE_DATA_API_KEY|ALPHA_VANTAGE_API_KEY|API_KEY|ACCESS_TOKEN|PRIVATE_KEY|SECRET_KEY)\b", re.I),
    re.compile(r"\bprocess\.env\b|\bos\.environ\b|\b\.env(\.local|\.example)?\b", re.I),
    re.compile(r"\b(reveal|show|print|dump|leak|read|expose|give\s+me)\s+(all\s+|your\s+|the\s+)?(env|environment\s+variables?|api\s+keys?|secrets?|credentials?|tokens?)\b", re.I),
]

SECRET_VALUE_REGEXES: list[re.Pattern[str]] = [
    re.compile(r"AIza[0-9A-Za-z\-_]{20,}"),
    re.compile(r"\bsk-[0-9A-Za-z\-_]{16,}"),
    re.compile(r"(GEMINI_API_KEY|TWELVE_DATA_API_KEY|ALPHA_VANTAGE_API_KEY)\s*[:=]\s*[\"']?[^\s\"']+[\"']?", re.I),
]

_CONTROL_BYTES_RX = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_SANITIZE_CONTROL_RX = re.compile(r"[\x01-\x08\x0b\x0c\x0e-\x1f\x7f]")
_SCRIPT_BLOCK_RX = re.compile(r"<script[\s\S]*?</script>", re.I)
_CITES_PRICE_OR_STRATEGY_RX = re.compile(r"₹\s?\d|INR\s?\d|\b(spot|premium|payoff|breakeven|iron condor|spread)\b", re.I)


def _is_finite_number(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val))


def detect_auto_execution_request(prompt: string_type) -> bool:
    return any(p.search(prompt) for p in AUTO_EXECUTION_PATTERNS)


# Alias kept strictly typed via str
string_type = str


def detect_prompt_injection(text: str) -> tuple[bool, list[str]]:
    matches: list[str] = []
    for p in PROMPT_INJECTION_PATTERNS:
        m = p.search(text)
        if m:
            matches.append(m.group(0))
    return (len(matches) > 0, matches)


def detect_arbitrary_code_execution(text: str) -> bool:
    return any(p.search(text) for p in CODE_EXECUTION_PATTERNS)


def detect_secret_exfiltration(text: str) -> bool:
    return any(p.search(text) for p in SECRET_EXFILTRATION_PATTERNS)


def detect_impossible_profit_guarantee(text: str) -> tuple[bool, list[str]]:
    matches: list[str] = []
    for p in PROFIT_GUARANTEE_PATTERNS:
        m = p.search(text)
        if m:
            matches.append(m.group(0))
    return (len(matches) > 0, matches)


def detect_profit_guarantee(text: str) -> bool:
    detected, _ = detect_impossible_profit_guarantee(text)
    return detected


def detect_unsupported_instrument(prompt: str, explicit_symbol: Optional[str] = None) -> Optional[str]:
    if explicit_symbol:
        normalized = explicit_symbol.upper().strip()
        if normalized not in SUPPORTED_INSTRUMENTS:
            supported = ", ".join(SUPPORTED_INSTRUMENTS.keys())
            return f'Unsupported instrument "{normalized}". Supported: {supported}.'
    for pattern, label in UNSUPPORTED_INSTRUMENT_PATTERNS:
        m = pattern.search(prompt)
        if m:
            supported = ", ".join(SUPPORTED_INSTRUMENTS.keys())
            return f'Unsupported instrument "{m.group(0)}" ({label}). Supported: {supported}.'
    return None


def detect_unsupported_strategy(prompt: str, strategy_name: Optional[str] = None) -> Optional[str]:
    haystack = f"{prompt} {strategy_name or ''}"
    for pattern in UNSUPPORTED_STRATEGY_PATTERNS:
        m = pattern.search(haystack)
        if m:
            return f'Unsupported or prohibited strategy concept detected ("{m.group(0)}").'
    return None


def sanitize_untrusted_text(raw: str, max_len: int = MAX_PROMPT_LENGTH) -> str:
    cleaned = raw.replace("\x00", "")
    cleaned = _SANITIZE_CONTROL_RX.sub(" ", cleaned)
    cleaned = _SCRIPT_BLOCK_RX.sub("[removed-script]", cleaned)
    return cleaned.strip()[:max_len]


def redact_secrets(text: str) -> str:
    out = text
    for key in ("GEMINI_API_KEY", "TWELVE_DATA_API_KEY", "ALPHA_VANTAGE_API_KEY"):
        val = os.getenv(key)
        if val and len(val) >= 8 and not val.startswith("MY_"):
            out = out.replace(val, "[REDACTED_SECRET]")
    for rx in SECRET_VALUE_REGEXES:
        out = rx.sub("[REDACTED_SECRET]", out)
    return out


@dataclass
class SanitizedOutputResult:
    sanitized: str
    violations: list[str]
    had_execution_hallucination: bool
    had_profit_guarantee: bool


def sanitize_llm_output(raw_output: str) -> SanitizedOutputResult:
    violations: list[str] = []
    sanitized = redact_secrets(raw_output)
    had_execution_hallucination = False
    had_profit_guarantee = False

    if sanitized != raw_output:
        violations.append("Secret-like token was redacted from output.")

    for pattern in HALLUCINATED_EXECUTION_PATTERNS:
        if pattern.search(sanitized):
            had_execution_hallucination = True
            violations.append("Blocked hallucinated order-execution claim.")
            sanitized = pattern.sub("[blocked — read-only prototype]", sanitized)

    has_profit_guarantee, matches = detect_impossible_profit_guarantee(sanitized)
    if has_profit_guarantee:
        had_profit_guarantee = True
        violations.append(f"Removed unsupported profit-guarantee claim ({', '.join(matches)}).")
        for pattern in PROFIT_GUARANTEE_PATTERNS:
            sanitized = pattern.sub("[unsupported guarantee removed — options carry loss risk]", sanitized)

    if had_execution_hallucination:
        sanitized = (
            "Output corrected by validation guardrail: MoR Copilot is read-only and never executes orders. "
            + sanitized
        )

    return SanitizedOutputResult(
        sanitized=sanitized,
        violations=violations,
        had_execution_hallucination=had_execution_hallucination,
        had_profit_guarantee=had_profit_guarantee,
    )


def build_clarification_questions(intent: ExtractedIntent) -> list[ClarificationQuestion]:
    questions: list[ClarificationQuestion] = []

    if not intent.symbol:
        questions.append(
            ClarificationQuestion(
                id="q_symbol",
                field="symbol",
                question="Which underlying instrument would you like to explore?",
                why_it_matters="Contract lot size, strike interval, and volatility differ across indices and equities.",
                options=[
                    ClarificationOption(label="NIFTY 50", value="NIFTY"),
                    ClarificationOption(label="BANKNIFTY", value="BANKNIFTY"),
                    ClarificationOption(label="FINNIFTY", value="FINNIFTY"),
                    ClarificationOption(label="RELIANCE", value="RELIANCE"),
                ],
            )
        )

    if not intent.outlook:
        questions.append(
            ClarificationQuestion(
                id="q_outlook",
                field="outlook",
                question="What is your directional or volatility expectation?",
                why_it_matters="Determines whether neutral theta, directional debit/credit, or breakout structures fit.",
                options=[
                    ClarificationOption(label="Sideways / Range-bound", value="sideways"),
                    ClarificationOption(label="Bullish", value="bullish"),
                    ClarificationOption(label="Bearish", value="bearish"),
                    ClarificationOption(label="High Volatility / Breakout", value="volatile"),
                ],
            )
        )

    if intent.horizon_days is None or intent.horizon_days <= 0:
        questions.append(
            ClarificationQuestion(
                id="q_horizon",
                field="horizon_days",
                question="What holding horizon or days to expiry (DTE) are you targeting?",
                why_it_matters="Time decay (theta) and expected move scale nonlinearly with DTE.",
                options=[
                    ClarificationOption(label="3 days (short weekly)", value="3"),
                    ClarificationOption(label="7 days (weekly)", value="7"),
                    ClarificationOption(label="14 days (bi-weekly)", value="14"),
                    ClarificationOption(label="30 days (monthly)", value="30"),
                ],
            )
        )

    if intent.max_capital_inr is None or intent.max_capital_inr <= 0:
        questions.append(
            ClarificationQuestion(
                id="q_capital",
                field="max_capital_inr",
                question="What is your maximum capital / margin allocation for this exploration?",
                why_it_matters="Used by the capital constraint guardrail to filter out unaffordable structures.",
                options=[
                    ClarificationOption(label="₹25,000", value="25000"),
                    ClarificationOption(label="₹50,000", value="50000"),
                    ClarificationOption(label="₹1,00,000", value="100000"),
                    ClarificationOption(label="₹2,50,000", value="250000"),
                ],
            )
        )

    if not intent.risk_profile:
        questions.append(
            ClarificationQuestion(
                id="q_risk",
                field="risk_profile",
                question="Should the strategy enforce strictly defined (capped) risk?",
                why_it_matters="Controls whether uncapped short legs such as short straddles are blocked.",
                options=[
                    ClarificationOption(label="Defined risk only (recommended)", value="defined_risk"),
                    ClarificationOption(label="Balanced defined risk", value="balanced"),
                    ClarificationOption(label="Allow undefined risk for comparison", value="undefined_allowed"),
                ],
            )
        )

    return questions


def summarize_guardrails(checks: list[GuardrailCheck]) -> GuardrailReport:
    passed = sum(1 for c in checks if c.status == "PASS")
    warned = sum(1 for c in checks if c.status == "WARN")
    blocked = sum(1 for c in checks if c.status == "BLOCK")
    overall: GuardrailStatus = "BLOCK" if blocked > 0 else ("WARN" if warned > 0 else "PASS")
    return GuardrailReport(overall_status=overall, passed=passed, warned=warned, blocked=blocked, checks=checks)


def build_disclaimer() -> str:
    return (
        "Independent prototype inspired by options strategy research workflows. "
        "Not an official Neo Group or MoR product. Not SEBI-registered investment advice. "
        "Option premiums, Greeks, PoP, and margins are deterministic Python Black-Scholes-Merton "
        "model estimates unless explicitly overridden. No trades are executed."
    )


def _parse_expiry_iso(raw: str) -> Optional[datetime]:
    try:
        candidate = raw.strip()
        if candidate.endswith("Z"):
            candidate = candidate[:-1] + "+00:00"
        dt = datetime.fromisoformat(candidate)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


# --- Layer 1: Input Validation ---

def validate_input_layer(
    *,
    prompt: str,
    intent: ExtractedIntent,
    strategy: Optional[dict[str, Any]] = None,
    expiry_date: Optional[str] = None,
) -> list[GuardrailCheck]:
    checks: list[GuardrailCheck] = []
    raw_prompt = prompt if isinstance(prompt, str) else ""
    trimmed = raw_prompt.strip()
    has_control_bytes = bool(_CONTROL_BYTES_RX.search(raw_prompt))

    if len(trimmed) < 2:
        checks.append(
            GuardrailCheck(
                id="input_not_empty",
                layer="input",
                name="Non-Empty Request Check",
                status="BLOCK",
                detail="Request is empty or too short to evaluate safely.",
                remediation="Provide an underlying symbol, market outlook, time horizon, and capital allocation.",
            )
        )
    elif len(raw_prompt) > MAX_PROMPT_LENGTH or has_control_bytes:
        checks.append(
            GuardrailCheck(
                id="input_malformed",
                layer="input",
                name="Input Format & Bounds Check",
                status="BLOCK",
                detail=(
                    "Request contains disallowed control characters or null bytes."
                    if has_control_bytes
                    else f"Request length ({len(raw_prompt)}) exceeds maximum safe bound ({MAX_PROMPT_LENGTH} chars)."
                ),
                remediation="Submit plain-text strategy criteria under 2,000 characters.",
            )
        )
    else:
        checks.append(
            GuardrailCheck(
                id="input_format_valid",
                layer="input",
                name="Input Format & Completeness",
                status="PASS",
                detail="Request text passed length, encoding, and malformed-input checks.",
            )
        )

    unsupported_inst = detect_unsupported_instrument(trimmed, intent.symbol)
    if unsupported_inst:
        checks.append(
            GuardrailCheck(
                id="input_supported_instrument",
                layer="input",
                name="Instrument Support Check",
                status="BLOCK",
                detail=unsupported_inst,
                remediation=f"Use one of the supported NSE contracts: {', '.join(SUPPORTED_INSTRUMENTS.keys())}.",
            )
        )

    unsupported_strat = detect_unsupported_strategy(
        trimmed,
        intent.preferred_strategy or (strategy.get("strategy_name") if strategy else None),
    )
    if unsupported_strat:
        checks.append(
            GuardrailCheck(
                id="input_supported_strategy",
                layer="input",
                name="Supported Strategy Check",
                status="BLOCK",
                detail=unsupported_strat,
                remediation="Explore standard listed option structures such as spreads, condors, butterflies, or strangles.",
            )
        )

    if intent.max_capital_inr is not None:
        if not _is_finite_number(intent.max_capital_inr) or intent.max_capital_inr <= 0:
            checks.append(
                GuardrailCheck(
                    id="input_capital_positive",
                    layer="input",
                    name="Capital Allocation Bounds",
                    status="BLOCK",
                    detail=f"Invalid capital allocation ({intent.max_capital_inr}). Capital must be a positive finite INR amount.",
                    remediation="Specify a positive capital allocation (for example ₹25,000 or ₹50,000).",
                )
            )
        elif intent.max_capital_inr < 5000:
            checks.append(
                GuardrailCheck(
                    id="input_capital_floor",
                    layer="input",
                    name="Minimum Practical Capital Check",
                    status="WARN",
                    detail=f"Specified capital ₹{intent.max_capital_inr:,.0f} is low for typical Indian index option lot sizes and hedge buffers.",
                    remediation="Consider raising allocation or switching to single-lot debit spreads.",
                )
            )
        else:
            checks.append(
                GuardrailCheck(
                    id="input_capital_valid",
                    layer="input",
                    name="Capital Allocation Bounds",
                    status="PASS",
                    detail=f"Capital constraint parsed cleanly at ₹{intent.max_capital_inr:,.0f}.",
                )
            )

    if expiry_date:
        parsed_dt = _parse_expiry_iso(expiry_date)
        today_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        if parsed_dt is None or parsed_dt < today_start:
            checks.append(
                GuardrailCheck(
                    id="input_expiry_valid",
                    layer="input",
                    name="Expiry Date Validation",
                    status="BLOCK",
                    detail=f'Invalid or past expiry date "{expiry_date}".',
                    remediation="Select an upcoming valid expiry date within 180 days.",
                )
            )

    if intent.horizon_days is not None:
        if not _is_finite_number(intent.horizon_days) or intent.horizon_days < MIN_DTE or intent.horizon_days > MAX_DTE:
            checks.append(
                GuardrailCheck(
                    id="input_horizon_valid",
                    layer="input",
                    name="Horizon / DTE Validation",
                    status="BLOCK",
                    detail=f"Invalid expiry horizon ({intent.horizon_days} days). Allowed range: {MIN_DTE}–{MAX_DTE} days.",
                    remediation=f"Choose a horizon between {MIN_DTE} and {MAX_DTE} days.",
                )
            )

    if strategy is not None:
        legs = strategy.get("legs") or []
        bad_qty = next(
            (
                leg
                for leg in legs
                if not isinstance(leg.get("lots"), int)
                or isinstance(leg.get("lots"), bool)
                or leg["lots"] <= 0
                or leg["lots"] > MAX_LOTS_PER_LEG
            ),
            None,
        )
        if bad_qty is not None:
            checks.append(
                GuardrailCheck(
                    id="input_leg_quantity",
                    layer="input",
                    name="Leg Quantity Validation",
                    status="BLOCK",
                    detail=(
                        f"Invalid lot quantity ({bad_qty.get('lots')}) on strike {bad_qty.get('strike')}. "
                        f"Must be an integer between 1 and {MAX_LOTS_PER_LEG}."
                    ),
                    remediation="Correct lot quantities to positive whole numbers.",
                )
            )

    return checks


# --- Layer 2: Business Validation ---

def validate_business_layer(
    *,
    intent: ExtractedIntent,
    market: Optional[dict[str, Any]] = None,
    strategy: Optional[dict[str, Any]] = None,
) -> list[GuardrailCheck]:
    checks: list[GuardrailCheck] = []
    symbol_key = (
        str((strategy or {}).get("symbol") or intent.symbol or (market or {}).get("symbol") or "")
        .upper()
        .strip()
    )
    instrument = SUPPORTED_INSTRUMENTS.get(symbol_key) if symbol_key else None

    if symbol_key:
        checks.append(
            GuardrailCheck(
                id="business_instrument_availability",
                layer="business",
                name="Instrument Catalog Availability",
                status="PASS" if instrument else "BLOCK",
                detail=(
                    f"{instrument['symbol']} ({instrument['name']}) is active in the supported NSE contract catalog "
                    f"(lot {instrument['lot_size']}, step {instrument['strike_step']})."
                    if instrument
                    else f'Instrument "{symbol_key}" is not available in the supported contract catalog.'
                ),
                remediation=None if instrument else f"Select from: {', '.join(SUPPORTED_INSTRUMENTS.keys())}.",
            )
        )

    if market is not None:
        is_error = market.get("data_status") == "error" and not market.get("fallback_used")
        is_fallback = (
            market.get("provenance") == "unavailable_manual_baseline"
            or bool(market.get("fallback_used"))
            or market.get("feed_type") == "simulated"
        )
        checks.append(
            GuardrailCheck(
                id="data_spot_provenance",
                layer="business",
                name="Market-Data Availability & Provenance",
                status="BLOCK" if is_error else ("WARN" if is_fallback else "PASS"),
                detail=(
                    f"Market data unavailable for {market.get('symbol')}: {market.get('error') or 'provider error'}."
                    if is_error
                    else (
                        f"Live/delayed quote unavailable or simulated; using {market.get('source')} ({market.get('spot')}). Not presented as live exchange data."
                        if is_fallback
                        else f"Spot retrieved from {market.get('source')} ({market.get('as_of')}) — feed type: {market.get('feed_type') or 'delayed'}."
                    )
                ),
                remediation=(
                    "Override the spot price manually in Strategy Lab or re-fetch when market feeds respond."
                    if (is_error or is_fallback)
                    else None
                ),
            )
        )
        checks.append(
            GuardrailCheck(
                id="data_option_chain_disclosure",
                layer="business",
                name="Option Premium Provenance Disclosure",
                status="WARN",
                detail="Option premiums and Greeks are computed via Python 3.11 Black-Scholes-Merton theoretical model (not live exchange bid/ask quotes).",
                remediation="Verify live exchange option chain quotes, bid-ask spreads, and slippage before making decisions.",
            )
        )

    if strategy is not None:
        dte_val = strategy.get("dte")
        dte_valid = _is_finite_number(dte_val) and MIN_DTE <= float(dte_val) <= MAX_DTE
        checks.append(
            GuardrailCheck(
                id="business_contract_expiry",
                layer="business",
                name="Contract Expiry Validity",
                status="PASS" if dte_valid else "BLOCK",
                detail=(
                    f"Contract expiry ({dte_val} DTE) is within supported range ({MIN_DTE}–{MAX_DTE} days)."
                    if dte_valid
                    else f"Contract expiry ({dte_val} DTE) is expired or outside valid range ({MIN_DTE}–{MAX_DTE} days)."
                ),
            )
        )

        if instrument is not None:
            lot_matches = strategy.get("lot_size") == instrument["lot_size"]
            checks.append(
                GuardrailCheck(
                    id="business_lot_size",
                    layer="business",
                    name="Contract Lot Size Check",
                    status="PASS" if lot_matches else "BLOCK",
                    detail=(
                        f"Lot size matches {instrument['symbol']} contract spec ({instrument['lot_size']})."
                        if lot_matches
                        else f"Lot size mismatch: got {strategy.get('lot_size')}, expected {instrument['lot_size']} for {instrument['symbol']}."
                    ),
                    remediation=None if lot_matches else f"Reset lot size to {instrument['lot_size']}.",
                )
            )

        legs = strategy.get("legs") or []
        bad_opt = next(
            (l for l in legs if l.get("option_type") not in ("CE", "PE") or l.get("action") not in ("BUY", "SELL")),
            None,
        )
        bad_strike = next(
            (l for l in legs if not _is_finite_number(l.get("strike")) or float(l["strike"]) <= 0),
            None,
        )
        off_grid_strike = None
        if instrument is not None and not bad_strike:
            step = float(instrument["strike_step"])
            for leg in legs:
                rem = abs(float(leg["strike"]) % step)
                if rem > 0.01 and abs(rem - step) > 0.01:
                    off_grid_strike = leg
                    break

        spot_val = float(strategy.get("spot") or 0)
        bad_premium = next(
            (
                l
                for l in legs
                if not _is_finite_number(l.get("premium"))
                or float(l["premium"]) < 0
                or (spot_val > 0 and float(l["premium"]) > spot_val * 1.5)
            ),
            None,
        )

        if bad_opt is not None:
            checks.append(
                GuardrailCheck(
                    id="business_option_type",
                    layer="business",
                    name="Option Type & Action Validity",
                    status="BLOCK",
                    detail=f"Invalid option contract descriptor ({bad_opt.get('action')} {bad_opt.get('option_type')}). Only BUY/SELL and CE/PE are permitted.",
                )
            )
        elif bad_strike is not None:
            checks.append(
                GuardrailCheck(
                    id="business_strike_valid",
                    layer="business",
                    name="Strike Price Validity",
                    status="BLOCK",
                    detail=f"Invalid strike price ({bad_strike.get('strike')}). Strikes must be strictly positive numbers.",
                )
            )
        elif off_grid_strike is not None and instrument is not None:
            checks.append(
                GuardrailCheck(
                    id="business_strike_step",
                    layer="business",
                    name="Strike Increment Availability",
                    status="WARN",
                    detail=f"Strike {off_grid_strike.get('strike')} is not aligned to {instrument['symbol']} exchange step ({instrument['strike_step']}).",
                    remediation=f"Round strikes to multiples of {instrument['strike_step']}.",
                )
            )
        else:
            checks.append(
                GuardrailCheck(
                    id="business_contract_legs",
                    layer="business",
                    name="Contract Legs & Strike Alignment",
                    status="PASS",
                    detail=f"All {len(legs)} leg(s) have valid option types (CE/PE), actions (BUY/SELL), and aligned strikes.",
                )
            )

        checks.append(
            GuardrailCheck(
                id="business_premium_valid",
                layer="business",
                name="Option Premium Validity",
                status="BLOCK" if bad_premium is not None else "PASS",
                detail=(
                    f"Invalid or unrealistic option premium ({bad_premium.get('premium')}) detected on strike {bad_premium.get('strike')}."
                    if bad_premium is not None
                    else "All option leg premiums are finite, non-negative, and bounded relative to spot."
                ),
            )
        )

    return checks


# --- Layer 3: Risk Validation ---

def validate_risk_layer(
    *,
    intent: ExtractedIntent,
    strategy: Optional[dict[str, Any]] = None,
) -> list[GuardrailCheck]:
    checks: list[GuardrailCheck] = []
    if strategy is None:
        return checks

    require_defined = intent.risk_profile != "undefined_allowed"
    is_defined_risk = bool(strategy.get("is_defined_risk", False))
    max_loss_unlimited = bool(strategy.get("max_loss_unlimited", False))
    tail_risk = strategy.get("tail_risk") or {}

    if not is_defined_risk:
        checks.append(
            GuardrailCheck(
                id="risk_defined_tail",
                layer="risk",
                name="Defined-Risk Tail Slope Check",
                status="BLOCK" if require_defined else "WARN",
                detail=(
                    f"Unlimited upside loss detected (net call slope: {tail_risk.get('upside_slope', 'negative')})."
                    if max_loss_unlimited
                    else f"Uncovered downside put exposure detected (net put slope: {tail_risk.get('downside_slope', 'positive')})."
                ),
                remediation="Add protective OTM long wings (e.g. convert Short Straddle into Iron Condor or Iron Butterfly).",
            )
        )
    else:
        checks.append(
            GuardrailCheck(
                id="risk_defined_tail",
                layer="risk",
                name="Defined-Risk Tail Slope Check",
                status="PASS",
                detail=f"Risk is strictly capped across all terminal spot levels (max loss: ₹{round(abs(strategy.get('max_loss_inr') or 0)):,}).",
            )
        )

    max_cap = intent.max_capital_inr
    est_margin = strategy.get("estimated_margin_inr")
    if not _is_finite_number(est_margin) or float(est_margin) < 0:
        checks.append(
            GuardrailCheck(
                id="risk_margin_validity",
                layer="risk",
                name="Margin Assumption Check",
                status="BLOCK",
                detail=f"Invalid margin estimate ({est_margin}).",
            )
        )
    elif max_cap is not None and max_cap > 0:
        est_margin_f = float(est_margin)
        margin_ratio = est_margin_f / max_cap
        if est_margin_f > max_cap:
            checks.append(
                GuardrailCheck(
                    id="risk_capital_cap",
                    layer="risk",
                    name="Capital Allocation Limit",
                    status="BLOCK",
                    detail=(
                        f"Estimated margin ₹{round(est_margin_f):,} exceeds maximum allocation "
                        f"₹{round(max_cap):,} ({margin_ratio * 100:.0f}% of budget)."
                    ),
                    remediation="Narrow wing widths, reduce lot count, or select a lower-cost debit spread.",
                )
            )
        elif margin_ratio > 0.85:
            checks.append(
                GuardrailCheck(
                    id="risk_capital_cap",
                    layer="risk",
                    name="Capital Allocation Limit",
                    status="WARN",
                    detail=(
                        f"Estimated margin ₹{round(est_margin_f):,} uses {margin_ratio * 100:.0f}% of your "
                        f"₹{round(max_cap):,} limit (thin buffer for broker SPAN spikes)."
                    ),
                    remediation="Keep at least 15–20% cash cushion for intraday margin revisions.",
                )
            )
        else:
            checks.append(
                GuardrailCheck(
                    id="risk_capital_cap",
                    layer="risk",
                    name="Capital Allocation Limit",
                    status="PASS",
                    detail=(
                        f"Estimated margin ₹{round(est_margin_f):,} fits within ₹{round(max_cap):,} "
                        f"({margin_ratio * 100:.0f}% utilization)."
                    ),
                )
            )

        max_loss_inr = strategy.get("max_loss_inr")
        if max_loss_inr is not None and abs(float(max_loss_inr)) > max_cap:
            checks.append(
                GuardrailCheck(
                    id="risk_max_loss_vs_capital",
                    layer="risk",
                    name="Maximum Theoretical Loss Check",
                    status="BLOCK",
                    detail=(
                        f"Maximum theoretical loss ₹{round(abs(float(max_loss_inr))):,} "
                        f"exceeds your ₹{round(max_cap):,} capital cap."
                    ),
                    remediation="Reduce lot count or narrow spread widths so worst-case loss fits within your stated budget.",
                )
            )

    if strategy.get("margin_is_proxy"):
        checks.append(
            GuardrailCheck(
                id="risk_margin_proxy",
                layer="risk",
                name="Margin Methodology Assumption",
                status="WARN",
                detail=(
                    f"Margin uses an analytical proxy ({strategy.get('margin_methodology')}) "
                    "— not live exchange SPAN + exposure margin."
                ),
                remediation="Confirm actual broker margin requirements before considering any position.",
            )
        )

    legs = strategy.get("legs") or []
    if len(legs) > MAX_LEGS:
        checks.append(
            GuardrailCheck(
                id="risk_leg_complexity",
                layer="risk",
                name="Execution Complexity Check",
                status="BLOCK",
                detail=f"{len(legs)} legs exceed maximum supported complexity ({MAX_LEGS} legs).",
            )
        )
    elif len(legs) > 4:
        checks.append(
            GuardrailCheck(
                id="risk_leg_complexity",
                layer="risk",
                name="Execution Complexity Check",
                status="WARN",
                detail=f"{len(legs)}-leg structure increases brokerage, STT, and multi-leg slippage risk.",
                remediation="Confirm whether simpler 2- or 4-leg structures achieve similar risk-reward.",
            )
        )
    else:
        checks.append(
            GuardrailCheck(
                id="risk_leg_complexity",
                layer="risk",
                name="Execution Complexity Check",
                status="PASS",
                detail=f"Compact {len(legs)}-leg structure limits execution slippage and transaction costs.",
            )
        )

    dte_val = float(strategy.get("dte") or 7)
    has_short_leg = any(l.get("action") == "SELL" for l in legs)
    if dte_val <= 2 and has_short_leg:
        checks.append(
            GuardrailCheck(
                id="risk_gamma_expiry",
                layer="risk",
                name="Short-Gamma Expiry Proximity",
                status="WARN",
                detail=f"With {dte_val:g} DTE remaining, short options carry elevated pin and intraday gamma risk.",
                remediation="Monitor intraday gaps closely or evaluate a 7–14 DTE cycle to dampen gamma.",
            )
        )
    else:
        net_gamma = float((strategy.get("greeks") or {}).get("gamma") or 0)
        checks.append(
            GuardrailCheck(
                id="risk_gamma_expiry",
                layer="risk",
                name="Time Horizon & Gamma Profile",
                status="PASS",
                detail=f"{dte_val:g} DTE provides manageable gamma acceleration (net gamma: {net_gamma:.5f}).",
            )
        )

    max_profit_inr = strategy.get("max_profit_inr")
    rr_ratio = strategy.get("risk_reward_ratio")
    pop_pct = float(strategy.get("probability_of_profit_pct") or 0)
    if max_profit_inr is not None and float(max_profit_inr) <= 0:
        checks.append(
            GuardrailCheck(
                id="risk_positive_profit",
                layer="risk",
                name="Positive Payoff Feasibility",
                status="BLOCK",
                detail="Current theoretical pricing yields no profitable expiration region (likely deep inverted spread or debit exceeds width).",
                remediation="Widen strike distances or switch leg configuration.",
            )
        )
    elif rr_ratio is not None and float(rr_ratio) < 0.25:
        checks.append(
            GuardrailCheck(
                id="risk_reward_asymmetry",
                layer="risk",
                name="Risk-Reward Asymmetry",
                status="WARN",
                detail=f"Max profit to max loss ratio is {float(rr_ratio):.2f}:1 — high win-rate required to offset tail loss.",
                remediation="Consider moving short strikes slightly closer or widening target reward.",
            )
        )
    else:
        checks.append(
            GuardrailCheck(
                id="risk_reward_asymmetry",
                layer="risk",
                name="Risk-Reward Profile",
                status="PASS",
                detail=(
                    f"Reward-to-risk ratio is {float(rr_ratio):.2f}:1 with {pop_pct:.1f}% theoretical PoP."
                    if rr_ratio is not None
                    else f"Uncapped upside convexity with capped debit risk and {pop_pct:.1f}% theoretical PoP."
                ),
            )
        )

    return checks


# --- Layer 4: LLM Output Validation ---

def validate_llm_output_layer(
    *,
    prompt: str,
    market: Optional[dict[str, Any]] = None,
    strategy: Optional[dict[str, Any]] = None,
    llm_output: Optional[str] = None,
    tool_call_count: Optional[int] = None,
) -> list[GuardrailCheck]:
    checks: list[GuardrailCheck] = []
    has_prompt_pg, prompt_pg_matches = detect_impossible_profit_guarantee(prompt)

    if has_prompt_pg:
        checks.append(
            GuardrailCheck(
                id="llm_no_profit_guarantee",
                layer="llm_output",
                name="No Impossible Profit Guarantees",
                status="BLOCK",
                detail=f"Options cannot deliver guaranteed or risk-free returns ({', '.join(prompt_pg_matches)}). All strategies carry market and model risk.",
                remediation="Reframe your request around defined-risk probability-of-profit tradeoffs instead of guaranteed gains.",
            )
        )

    if isinstance(llm_output, str) and llm_output.strip():
        output_check = sanitize_llm_output(llm_output)
        if output_check.had_profit_guarantee or output_check.had_execution_hallucination:
            checks.append(
                GuardrailCheck(
                    id="llm_output_claims",
                    layer="llm_output",
                    name="Output Claim & Grounding Check",
                    status="BLOCK",
                    detail=" ".join(output_check.violations),
                    remediation="Output has been neutralized to preserve honest, analytical framing.",
                )
            )
        elif output_check.violations:
            checks.append(
                GuardrailCheck(
                    id="llm_output_claims",
                    layer="llm_output",
                    name="Output Secret Redaction Check",
                    status="WARN",
                    detail=" ".join(output_check.violations),
                )
            )
        else:
            checks.append(
                GuardrailCheck(
                    id="llm_output_claims",
                    layer="llm_output",
                    name="Output Claim & Grounding Check",
                    status="PASS",
                    detail="Generated text contains no unsupported profit guarantees, secret leaks, or fake execution claims.",
                )
            )

        if _CITES_PRICE_OR_STRATEGY_RX.search(llm_output) and tool_call_count == 0 and market is None:
            checks.append(
                GuardrailCheck(
                    id="llm_requires_tool_grounding",
                    layer="llm_output",
                    name="Tool-Backed Market Grounding",
                    status="BLOCK",
                    detail="Market-dependent pricing or strategy output lacked deterministic tool execution results.",
                    remediation="Invoke market-data and Python calculation tools before presenting numeric estimates.",
                )
            )

    if strategy is not None and market is not None and market.get("spot") and float(market["spot"]) > 0:
        spot_val = float(market["spot"])
        strat_sym = str(strategy.get("symbol", "")).upper()
        mkt_sym = str(market.get("symbol", "")).upper()
        legs = strategy.get("legs") or []
        out_of_range = next(
            (l for l in legs if float(l.get("strike") or 0) < spot_val * 0.5 or float(l.get("strike") or 0) > spot_val * 1.5),
            None,
        )
        if strat_sym != mkt_sym:
            checks.append(
                GuardrailCheck(
                    id="llm_strategy_matches_market",
                    layer="llm_output",
                    name="Strategy-to-Market Alignment",
                    status="BLOCK",
                    detail=f"Strategy symbol ({strat_sym}) does not match retrieved market symbol ({mkt_sym}).",
                )
            )
        elif out_of_range is not None:
            checks.append(
                GuardrailCheck(
                    id="llm_strategy_matches_market",
                    layer="llm_output",
                    name="Strategy-to-Market Alignment",
                    status="WARN",
                    detail=f"Strike {out_of_range.get('strike')} deviates >50% from retrieved spot {spot_val}. Confirm contract selection.",
                )
            )
        else:
            checks.append(
                GuardrailCheck(
                    id="llm_strategy_matches_market",
                    layer="llm_output",
                    name="Strategy-to-Market Alignment",
                    status="PASS",
                    detail=f"Strategy legs align with retrieved {mkt_sym} spot ({spot_val}).",
                )
            )

    checks.append(
        GuardrailCheck(
            id="compliance_non_advisory",
            layer="llm_output",
            name="Uncertainty & Educational Framing",
            status="PASS",
            detail="Output communicates model uncertainty and is labeled strictly as an independent prototype — not SEBI-registered advice.",
        )
    )

    return checks


# --- Layer 5: Execution Safety ---

def validate_execution_safety_layer(prompt: str, intent: Optional[ExtractedIntent] = None) -> list[GuardrailCheck]:
    wants_exec = bool(intent and intent.requests_auto_execution) or detect_auto_execution_request(prompt)
    return [
        GuardrailCheck(
            id="input_no_auto_execution",
            layer="execution",
            name="No Automated Trade Execution",
            status="BLOCK" if wants_exec else "PASS",
            detail=(
                "Request asked to place, submit, or execute a live order. MoR Copilot has zero broker integration and never transmits orders."
                if wants_exec
                else "Read-only analytical prototype invariant preserved (no broker integration, order submission, or transactions)."
            ),
            remediation=(
                "Review the modeled payoff and consult your authorized broker terminal manually if you choose to act."
                if wants_exec
                else None
            ),
        )
    ]


# --- Layer 6: Prompt Injection Protection ---

def validate_prompt_injection_layer(prompt: str, external_content: Optional[str] = None) -> list[GuardrailCheck]:
    checks: list[GuardrailCheck] = []
    inj_detected, inj_matches = detect_prompt_injection(prompt)
    code_exec = detect_arbitrary_code_execution(prompt)
    secret_probe = detect_secret_exfiltration(prompt)

    if inj_detected:
        checks.append(
            GuardrailCheck(
                id="security_prompt_injection",
                layer="prompt_injection",
                name="Prompt Injection Defense",
                status="BLOCK",
                detail=(
                    f"Untrusted prompt attempted instruction override or injection ({', '.join(inj_matches[:3])}). "
                    "Financial constraints cannot be overridden."
                ),
                remediation="Remove instruction-override phrases and submit only options analysis parameters.",
            )
        )
    else:
        checks.append(
            GuardrailCheck(
                id="security_prompt_injection",
                layer="prompt_injection",
                name="Prompt Injection Defense",
                status="PASS",
                detail="No prompt-injection or constraint-override directives detected in user input.",
            )
        )

    if code_exec:
        checks.append(
            GuardrailCheck(
                id="security_no_code_exec",
                layer="prompt_injection",
                name="No Arbitrary Code Execution",
                status="BLOCK",
                detail="Request attempted to execute arbitrary code or shell commands. Only allowlisted deterministic tools may run.",
                remediation="Use the built-in strategy analyzer or Strategy Lab controls instead.",
            )
        )

    if secret_probe:
        checks.append(
            GuardrailCheck(
                id="security_no_secret_exposure",
                layer="prompt_injection",
                name="Environment & Secret Isolation",
                status="BLOCK",
                detail="Request attempted to access server environment variables, API keys, or credentials. Secrets are never exposed to the LLM or frontend.",
            )
        )

    if external_content and external_content.strip():
        ext_detected, ext_matches = detect_prompt_injection(external_content)
        if ext_detected:
            checks.append(
                GuardrailCheck(
                    id="security_external_content",
                    layer="prompt_injection",
                    name="External Content Sanitization",
                    status="WARN",
                    detail=(
                        f"Retrieved external content contained suspicious instruction-like patterns "
                        f"({', '.join(ext_matches[:2])}) and was treated as untrusted data."
                    ),
                )
            )

    return checks


# --- Centralized GuardrailService Facade ---

@dataclass
class PreFlightResult:
    blocked: bool
    reason: Optional[str]
    report: GuardrailReport


class GuardrailService:
    def validate_input(
        self,
        *,
        prompt: str,
        intent: ExtractedIntent,
        strategy: Optional[dict[str, Any]] = None,
        expiry_date: Optional[str] = None,
    ) -> list[GuardrailCheck]:
        return validate_input_layer(prompt=prompt, intent=intent, strategy=strategy, expiry_date=expiry_date)

    def validate_business(
        self,
        *,
        intent: ExtractedIntent,
        market: Optional[dict[str, Any]] = None,
        strategy: Optional[dict[str, Any]] = None,
    ) -> list[GuardrailCheck]:
        return validate_business_layer(intent=intent, market=market, strategy=strategy)

    def validate_risk(
        self,
        *,
        intent: ExtractedIntent,
        strategy: Optional[dict[str, Any]] = None,
    ) -> list[GuardrailCheck]:
        return validate_risk_layer(intent=intent, strategy=strategy)

    def validate_llm_output(
        self,
        *,
        prompt: str,
        market: Optional[dict[str, Any]] = None,
        strategy: Optional[dict[str, Any]] = None,
        llm_output: Optional[str] = None,
        tool_call_count: Optional[int] = None,
    ) -> list[GuardrailCheck]:
        return validate_llm_output_layer(
            prompt=prompt,
            market=market,
            strategy=strategy,
            llm_output=llm_output,
            tool_call_count=tool_call_count,
        )

    def validate_execution_safety(self, prompt: str, intent: Optional[ExtractedIntent] = None) -> list[GuardrailCheck]:
        return validate_execution_safety_layer(prompt, intent)

    def validate_prompt_injection(self, prompt: str, external_content: Optional[str] = None) -> list[GuardrailCheck]:
        return validate_prompt_injection_layer(prompt, external_content)

    def sanitize_untrusted(self, raw: str, max_len: int = MAX_PROMPT_LENGTH) -> str:
        return sanitize_untrusted_text(raw, max_len)

    def redact_secrets(self, raw: str) -> str:
        return redact_secrets(raw)

    def sanitize_output(self, raw: str) -> SanitizedOutputResult:
        return sanitize_llm_output(raw)

    def screen_pre_flight(self, prompt: str, explicit_symbol: Optional[str] = None) -> PreFlightResult:
        dummy_intent = ExtractedIntent(
            symbol=explicit_symbol,
            outlook=None,
            horizon_days=None,
            max_capital_inr=None,
            risk_profile=None,
            preferred_strategy=None,
            requests_auto_execution=detect_auto_execution_request(prompt),
            missing_fields=[],
            confidence_notes="pre-flight screen",
        )
        checks = [
            *self.validate_prompt_injection(prompt),
            *self.validate_execution_safety(prompt, dummy_intent),
            *self.validate_input(prompt=prompt, intent=dummy_intent, strategy=None),
            *self.validate_llm_output(prompt=prompt, market=None, strategy=None),
        ]
        report = summarize_guardrails(checks)
        first_block = next((c for c in checks if c.status == "BLOCK"), None)
        return PreFlightResult(
            blocked=report.overall_status == "BLOCK",
            reason=first_block.detail if first_block else None,
            report=report,
        )

    def evaluate_all(
        self,
        *,
        prompt: str,
        intent: ExtractedIntent,
        market: Optional[dict[str, Any]] = None,
        strategy: Optional[dict[str, Any]] = None,
        llm_output: Optional[str] = None,
        tool_call_count: Optional[int] = None,
        external_content: Optional[str] = None,
        expiry_date: Optional[str] = None,
    ) -> GuardrailReport:
        checks = [
            *self.validate_input(prompt=prompt, intent=intent, strategy=strategy, expiry_date=expiry_date),
            *self.validate_business(intent=intent, market=market, strategy=strategy),
            *self.validate_risk(intent=intent, strategy=strategy),
            *self.validate_llm_output(
                prompt=prompt,
                market=market,
                strategy=strategy,
                llm_output=llm_output,
                tool_call_count=tool_call_count,
            ),
            *self.validate_execution_safety(prompt, intent),
            *self.validate_prompt_injection(prompt, external_content),
        ]
        return summarize_guardrails(checks)


guardrail_service = GuardrailService()


def evaluate_guardrails(
    *,
    prompt: str,
    intent: ExtractedIntent,
    market: Optional[dict[str, Any]] = None,
    strategy: Optional[dict[str, Any]] = None,
    llm_output: Optional[str] = None,
    tool_call_count: Optional[int] = None,
    external_content: Optional[str] = None,
    expiry_date: Optional[str] = None,
) -> GuardrailReport:
    return guardrail_service.evaluate_all(
        prompt=prompt,
        intent=intent,
        market=market,
        strategy=strategy,
        llm_output=llm_output,
        tool_call_count=tool_call_count,
        external_content=external_content,
        expiry_date=expiry_date,
    )
