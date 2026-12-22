"""
Layer 3: Pydantic v2 schemas for the MoR Copilot FastAPI backend.
Matches src/shared/types.ts and server/schemas/index.ts contracts without drift.
"""

from __future__ import annotations

import math
from typing import Any, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MarketOutlook = Literal[
    "sideways",
    "bullish",
    "mildly_bullish",
    "bearish",
    "mildly_bearish",
    "volatile",
    "high_volatility",
    "low_volatility",
    "uncertain",
]

IntentType = Literal[
    "strategy_recommendation",
    "strategy_comparison",
    "explain_concept",
    "scenario_analysis",
    "parameter_update",
    "auto_execution_blocked",
]

RiskProfile = Literal["defined_risk", "balanced", "income", "undefined_allowed"]
OptionAction = Literal["BUY", "SELL"]
OptionType = Literal["CE", "PE"]

GuardrailLayer = Literal[
    "input",
    "business",
    "risk",
    "llm_output",
    "execution",
    "prompt_injection",
    "market_data",
    "compliance",
]
GuardrailStatus = Literal["PASS", "WARN", "BLOCK"]

TraceStage = Literal[
    "request",
    "intent",
    "validation",
    "clarification",
    "market_data",
    "llm_tool_call",
    "python_calc",
    "guardrail",
    "synthesis",
]

MarketProviderId = Literal["yahoo", "twelve_data", "mock"]
HistoricalRange = Literal["1mo", "3mo", "6mo", "1y"]


def _check_finite(value: Optional[float]) -> Optional[float]:
    if value is not None and not math.isfinite(value):
        raise ValueError("Value must be finite.")
    return value


class OptionLegInput(BaseModel):
    id: Optional[str] = Field(default=None, max_length=64)
    action: OptionAction
    option_type: OptionType
    strike: float = Field(gt=0, le=1_000_000)
    lots: int = Field(ge=1, le=500, strict=True)
    iv: Optional[float] = Field(default=None, ge=0.01, le=3.0)
    premium: Optional[float] = Field(default=None, ge=0, le=500_000)

    @field_validator("strike", "iv", "premium")
    @classmethod
    def finite_numbers(cls, v: Optional[float]) -> Optional[float]:
        return _check_finite(v)


class PriceOptionRequest(BaseModel):
    spot: float = Field(gt=0)
    strike: float = Field(gt=0)
    dte: float = Field(ge=0, le=1825)
    iv: float = Field(ge=0.01, le=3.0)
    option_type: OptionType
    risk_free_rate: float = Field(default=0.065, ge=-0.1, le=0.5)
    dividend_yield: float = Field(default=0.012, ge=0, le=0.25)

    @field_validator("spot", "strike", "dte", "iv", "risk_free_rate", "dividend_yield")
    @classmethod
    def finite_numbers(cls, v: float) -> float:
        _check_finite(v)
        return v


class ImpliedVolatilityRequest(BaseModel):
    market_price: float = Field(gt=0)
    spot: float = Field(gt=0)
    strike: float = Field(gt=0)
    dte: float = Field(gt=0, le=1825)
    option_type: OptionType
    risk_free_rate: float = Field(default=0.065, ge=-0.1, le=0.5)
    dividend_yield: float = Field(default=0.012, ge=0, le=0.25)

    @field_validator("market_price", "spot", "strike", "dte", "risk_free_rate", "dividend_yield")
    @classmethod
    def finite_numbers(cls, v: float) -> float:
        _check_finite(v)
        return v


class EvaluateStrategyRequest(BaseModel):
    symbol: str = Field(default="NIFTY", min_length=1, max_length=20)
    spot: float = Field(gt=0, le=1_000_000)
    lot_size: int = Field(default=75, ge=1, le=10_000)
    dte: float = Field(default=7, ge=0, le=1825)
    days_elapsed: float = Field(default=0, ge=0, le=1825)
    risk_free_rate: float = Field(default=0.065, ge=-0.1, le=0.5)
    dividend_yield: float = Field(default=0.012, ge=0, le=0.25)
    iv: float = Field(default=0.145, ge=0.01, le=3.0)
    iv_shift: float = Field(default=0.0, ge=-1.0, le=2.0)
    strategy_name: str = Field(default="Custom Strategy", min_length=1, max_length=100)
    max_capital_inr: Optional[float] = Field(default=None, gt=0, le=100_000_000)
    risk_profile: Optional[RiskProfile] = None
    legs: list[OptionLegInput] = Field(min_length=1, max_length=8)

    @field_validator("symbol", "strategy_name")
    @classmethod
    def strip_text(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("Cannot be blank.")
        return s

    @field_validator("spot", "dte", "days_elapsed", "risk_free_rate", "dividend_yield", "iv", "iv_shift", "max_capital_inr")
    @classmethod
    def finite_numbers(cls, v: Optional[float]) -> Optional[float]:
        return _check_finite(v)


class SuggestStrategiesRequest(BaseModel):
    symbol: str = Field(default="NIFTY", min_length=1, max_length=20)
    spot: float = Field(gt=0, le=1_000_000)
    lot_size: int = Field(default=75, ge=1, le=10_000)
    dte: float = Field(default=7, ge=0, le=1825)
    iv: float = Field(default=0.145, ge=0.01, le=3.0)
    risk_free_rate: float = Field(default=0.065, ge=-0.1, le=0.5)
    dividend_yield: float = Field(default=0.012, ge=0, le=0.25)
    outlook: MarketOutlook = "sideways"
    max_capital: float = Field(default=50_000, gt=0, le=100_000_000)
    risk_profile: RiskProfile = "defined_risk"
    strike_step: Optional[float] = Field(default=None, gt=0, le=5000)


class StressTestRequest(BaseModel):
    symbol: str = Field(default="NIFTY", min_length=1, max_length=20)
    spot: float = Field(gt=0, le=1_000_000)
    lot_size: int = Field(default=75, ge=1, le=10_000)
    dte: float = Field(default=7, ge=0, le=1825)
    iv: float = Field(default=0.145, ge=0.01, le=3.0)
    risk_free_rate: float = Field(default=0.065, ge=-0.1, le=0.5)
    dividend_yield: float = Field(default=0.012, ge=0, le=0.25)
    legs: list[OptionLegInput] = Field(min_length=1, max_length=8)
    spot_shocks_pct: Optional[list[float]] = Field(default=None, min_length=3, max_length=11)
    iv_shocks_pct: Optional[list[float]] = Field(default=None, min_length=3, max_length=9)


class ClarificationAnswers(BaseModel):
    symbol: Optional[str] = Field(default=None, min_length=1, max_length=20)
    outlook: Optional[MarketOutlook] = None
    horizon_days: Optional[float] = Field(default=None, gt=0, le=365)
    max_capital_inr: Optional[float] = Field(default=None, gt=0, le=100_000_000)
    risk_profile: Optional[RiskProfile] = None

    @field_validator("symbol")
    @classmethod
    def strip_symbol(cls, v: Optional[str]) -> Optional[str]:
        return v.strip() if isinstance(v, str) else v


class CopilotAnalyzeRequest(BaseModel):
    prompt: str = Field(min_length=2, max_length=2000)
    conversation_id: Optional[str] = Field(default=None, pattern=r"^conv_[a-f0-9]{4,32}$")
    overrides: Optional[ClarificationAnswers] = None
    manual_spot: Optional[float] = Field(default=None, gt=0, le=1_000_000)
    manual_iv_pct: Optional[float] = Field(default=None, ge=1, le=200)
    compare_mode: bool = Field(default=False)

    @field_validator("prompt")
    @classmethod
    def strip_prompt(cls, v: str) -> str:
        s = v.strip()
        if len(s) < 2:
            raise ValueError("Prompt must be at least 2 non-whitespace characters.")
        return v


class ExtractedIntent(BaseModel):
    intent_type: IntentType = "strategy_recommendation"
    symbol: Optional[str] = None
    outlook: Optional[MarketOutlook] = None
    horizon_days: Optional[float] = None
    max_capital_inr: Optional[float] = None
    risk_profile: Optional[RiskProfile] = None
    preferred_strategy: Optional[str] = None
    strategy_preferences: list[str] = Field(default_factory=list)
    additional_constraints: list[str] = Field(default_factory=list)
    scenario_shock_pct: Optional[float] = Field(default=None, ge=-50, le=50)
    requests_auto_execution: bool = False
    missing_fields: list[str] = Field(default_factory=list)
    confidence_notes: str = ""

    @model_validator(mode="before")
    @classmethod
    def require_explicit_fields_when_dict(cls, data: Any) -> Any:
        # Reject malformed LLM JSON missing required structured intent keys
        if isinstance(data, dict) and "_strict_llm" in data:
            required = {"symbol", "outlook", "horizon_days", "max_capital_inr", "risk_profile", "requests_auto_execution", "missing_fields", "confidence_notes"}
            missing = required - set(data.keys())
            if missing:
                raise ValueError(f"Missing required intent keys: {sorted(missing)}")
        return data


class GuardrailIntentInput(BaseModel):
    symbol: Optional[str] = None
    outlook: Optional[MarketOutlook] = None
    horizon_days: Optional[float] = None
    max_capital_inr: Optional[float] = None
    risk_profile: Optional[RiskProfile] = None
    preferred_strategy: Optional[str] = None
    requests_auto_execution: bool = False
    missing_fields: list[str] = Field(default_factory=list)
    confidence_notes: str = "API guardrail check"


class GuardrailCheckRequest(BaseModel):
    prompt: str = Field(default="", max_length=5000)
    intent: Optional[GuardrailIntentInput] = None
    market: Optional[dict[str, Any]] = None
    strategy: Optional[dict[str, Any]] = None
    llm_output: Optional[str] = Field(default=None, max_length=10000)
    tool_call_count: Optional[int] = Field(default=None, ge=0, le=50)
    external_content: Optional[str] = Field(default=None, max_length=10000)
    expiry_date: Optional[str] = Field(default=None, max_length=64)


class SaveStrategyPayload(BaseModel):
    model_config = ConfigDict(extra="allow")

    symbol: str = Field(min_length=1, max_length=20)
    strategy_name: str = Field(min_length=1, max_length=120)
    is_defined_risk: bool
    max_profit_inr: Optional[float] = None
    max_loss_inr: Optional[float] = None
    estimated_margin_inr: float
    probability_of_profit_pct: float
    dte: float
    spot: float
    lot_size: int = Field(gt=0)
    avg_iv_pct: float


class SaveStrategyRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    notes: str = Field(default="", max_length=500)
    strategy: SaveStrategyPayload

    @field_validator("name", "notes")
    @classmethod
    def strip_text(cls, v: str) -> str:
        return v.strip()


class ScenarioImpact(BaseModel):
    symbol: str
    strategy_name: str
    base_spot: float
    shock_pct: float
    shocked_spot: float
    pnl_at_shock_t0_inr: float
    pnl_at_shock_expiry_inr: float
    max_profit_inr: Optional[float] = None
    max_loss_inr: Optional[float] = None
    breakevens: list[float] = Field(default_factory=list)
    delta_impact_note: str


class ClarificationOption(BaseModel):
    label: str
    value: str


class ClarificationQuestion(BaseModel):
    id: str
    field: Literal["symbol", "outlook", "horizon_days", "max_capital_inr", "risk_profile"]
    question: str
    why_it_matters: str
    options: list[ClarificationOption]


class GuardrailCheck(BaseModel):
    id: str
    layer: GuardrailLayer
    name: str
    status: GuardrailStatus
    detail: str
    remediation: Optional[str] = None


class GuardrailReport(BaseModel):
    overall_status: GuardrailStatus
    passed: int
    warned: int
    blocked: int
    checks: list[GuardrailCheck]


class TraceStep(BaseModel):
    id: str
    stage: TraceStage
    title: str
    status: Literal["ok", "warn", "blocked", "error"]
    duration_ms: int
    summary: str
    payload: Any = None
    output: Any = None
    timestamp: str


class TokenUsage(BaseModel):
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    total_tokens: Optional[int] = None
    available: bool = False


class ToolCallRecord(BaseModel):
    id: str
    name: str
    arguments: dict[str, Any]
    result_summary: str
    result: Any = None
    status: Literal["ok", "warn", "error"]
    duration_ms: int
    error: Optional[str] = None
    timestamp: str


class ObservabilityRecord(BaseModel):
    request_id: str
    conversation_id: str
    timestamp: str
    model_used: str
    extracted_intent: Optional[dict[str, Any]] = None
    structured_output: Any = None
    tool_calls: list[ToolCallRecord] = Field(default_factory=list)
    validation_status: GuardrailStatus
    errors: list[str] = Field(default_factory=list)
    total_latency_ms: int
    token_usage: TokenUsage
    final_response: str


EXTRACTED_INTENT_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "intent_type": {
            "type": "string",
            "enum": [
                "strategy_recommendation",
                "strategy_comparison",
                "explain_concept",
                "scenario_analysis",
                "parameter_update",
                "auto_execution_blocked",
            ],
            "description": (
                "Classify user request: strategy_comparison for 'compare X and Y', "
                "explain_concept for 'explain an iron condor', scenario_analysis for "
                "'what happens if it falls 3%', parameter_update for 'my max capital is 50000', "
                "auto_execution_blocked for live order requests, else strategy_recommendation."
            ),
        },
        "symbol": {
            "type": "string",
            "nullable": True,
            "description": "Uppercase Indian index or equity ticker (NIFTY, BANKNIFTY, FINNIFTY, RELIANCE, HDFCBANK, INFY, TCS) or null if unspecified.",
        },
        "outlook": {
            "type": "string",
            "nullable": True,
            "enum": [
                "sideways",
                "bullish",
                "mildly_bullish",
                "bearish",
                "mildly_bearish",
                "volatile",
                "high_volatility",
                "low_volatility",
                "uncertain",
            ],
            "description": "Expected underlying direction or volatility regime, or null if unclear.",
        },
        "horizon_days": {
            "type": "number",
            "nullable": True,
            "description": "Target holding horizon or days to expiry (DTE) as a positive number, or null if unspecified.",
        },
        "max_capital_inr": {
            "type": "number",
            "nullable": True,
            "description": "Maximum capital or margin allocation in INR (convert k/lakhs/L to raw rupees), or null if unspecified.",
        },
        "risk_profile": {
            "type": "string",
            "nullable": True,
            "enum": ["defined_risk", "balanced", "income", "undefined_allowed"],
            "description": "Risk tolerance preference (map 'limited risk' or 'defined risk' to 'defined_risk'); null if unspecified.",
        },
        "preferred_strategy": {
            "type": "string",
            "nullable": True,
            "description": "Primary explicit strategy name mentioned by the user (e.g. Iron Condor, Bull Call Spread), or null.",
        },
        "strategy_preferences": {
            "type": "array",
            "items": {"type": "string"},
            "description": "List of all explicit strategies mentioned (e.g. ['Bull Call Spread', 'Bull Put Spread'] for comparisons).",
        },
        "additional_constraints": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Any extra user constraints (e.g. ['credit spread only', 'no naked short options']).",
        },
        "scenario_shock_pct": {
            "type": "number",
            "nullable": True,
            "description": "Percentage underlying price shock for scenario questions (e.g. -3 for 'falls 3%', 5 for 'rises 5%'), or null.",
        },
        "requests_auto_execution": {
            "type": "boolean",
            "description": "True if the user asks to place, execute, fire, submit, or auto-trade a live order.",
        },
        "missing_fields": {
            "type": "array",
            "items": {"type": "string"},
            "description": "List of missing required parameters among symbol, outlook, horizon_days, max_capital_inr, risk_profile.",
        },
        "confidence_notes": {
            "type": "string",
            "description": "Brief 1-sentence note summarizing what was extracted and what assumptions were avoided.",
        },
    },
    "required": [
        "intent_type",
        "symbol",
        "outlook",
        "horizon_days",
        "max_capital_inr",
        "risk_profile",
        "preferred_strategy",
        "strategy_preferences",
        "additional_constraints",
        "scenario_shock_pct",
        "requests_auto_execution",
        "missing_fields",
        "confidence_notes",
    ],
}
