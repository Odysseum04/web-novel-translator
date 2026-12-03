"""Typed, layered configuration.

Priority (lowest to highest): built-in defaults < YAML file < CLI overrides.
Every tunable value lives here; nothing is hard-coded in the pipeline.
Unknown keys in the YAML file are reported (typos are common) instead of
silently ignored.  API keys are never stored in the file: only the *name* of
the environment variable that holds the key is configured.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import yaml

from .errors import ConfigError


@dataclass
class ProviderConfig:
    #: ``anthropic`` | ``openai`` | ``fake`` (offline, for tests / demos)
    name: str = "anthropic"
    #: Translation agent.  Claude Haiku 5.5 (1M context, 128K max output).
    model: str = "claude-haiku-5-5"
    #: Environment variable that holds the API key.
    api_key_env: str = "ANTHROPIC_API_KEY"
    base_url: Optional[str] = None
    #: ``None`` = parameter omitted (some recent models restrict sampling
    #: parameters).  If the API rejects it, the request is retried without it.
    temperature: Optional[float] = None
    #: Anthropic ``output_config.effort`` (low|medium|high|xhigh|max).  Low is
    #: enough for translation and avoids paying for hidden reasoning tokens.
    effort: Optional[str] = "low"
    #: Upper bound of generated tokens per request (thinking included).
    max_output_tokens: int = 64_000
    context_window: int = 1_000_000
    request_timeout: float = 900.0
    #: Optional prices (USD per million tokens) to display a cost estimate.
    price_input_per_mtok: Optional[float] = None
    price_output_per_mtok: Optional[float] = None


@dataclass
class TranslationConfig:
    #: Source segments sent per request.  Chapters that fit are sent whole;
    #: longer ones are split on paragraph boundaries only.
    max_input_tokens: int = 24_000
    #: Expected output/input token ratio, used to stay under the output cap.
    output_expansion: float = 1.5
    #: Previously translated paragraphs re-sent as read-only context.
    context_units: int = 8
    context_max_tokens: int = 1_500
    #: Retries on transient errors (rate limit, network, overload).
    transient_retries: int = 6
    retry_base_delay: float = 5.0
    retry_max_delay: float = 120.0
    #: Attempts for a paragraph whose answer is malformed.
    validation_attempts: int = 3
    #: Free-text instructions appended to the prompt (tone, honorifics...).
    style_notes: str = ""
    #: Let the model propose new glossary entries.
    auto_glossary: bool = True
    max_glossary_terms: int = 150
    #: Translate the table of contents and the book title/description.
    translate_metadata: bool = True


@dataclass
class LoggingConfig:
    level: str = "INFO"
    format: str = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"


@dataclass
class AppConfig:
    provider: ProviderConfig = field(default_factory=ProviderConfig)
    translation: TranslationConfig = field(default_factory=TranslationConfig)
    logging: LoggingConfig = field(default_factory=LoggingConfig)
    #: Non-fatal problems found while loading (unknown keys...).
    warnings: list[str] = field(default_factory=list)

    # -- derived values -----------------------------------------------------

    def chunk_budget(self) -> int:
        """Max source tokens per request, honouring the model's output cap."""
        by_output = int(self.provider.max_output_tokens * 0.85
                        / self.translation.output_expansion)
        by_context = int(self.provider.context_window * 0.4)
        return max(500, min(self.translation.max_input_tokens, by_output, by_context))

    def validate(self) -> None:
        p, t = self.provider, self.translation
        if not p.model:
            raise ConfigError("provider.model must not be empty.")
        if p.max_output_tokens < 1000:
            raise ConfigError("provider.max_output_tokens must be >= 1000.")
        if t.max_input_tokens < 500:
            raise ConfigError("translation.max_input_tokens must be >= 500.")
        if t.output_expansion <= 0:
            raise ConfigError("translation.output_expansion must be > 0.")
        if t.validation_attempts < 1 or t.transient_retries < 0:
            raise ConfigError("Retry counts must be positive.")
        if p.effort not in (None, "low", "medium", "high", "xhigh", "max"):
            raise ConfigError("provider.effort must be low|medium|high|xhigh|max.")

    def to_dict(self) -> dict:
        d = dataclasses.asdict(self)
        d.pop("warnings", None)
        return d


# ---------------------------------------------------------------------------


def _coerce(value: Any, default: Any, key: str) -> Any:
    """Convert *value* to the type of *default* (``None`` defaults accept anything)."""
    if value is None or default is None:
        return value
    try:
        if isinstance(default, bool):
            if isinstance(value, str):
                return value.strip().lower() in ("1", "true", "yes", "on")
            return bool(value)
        if isinstance(default, int):
            return int(value)
        if isinstance(default, float):
            return float(value)
        if isinstance(default, str):
            return str(value)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"Invalid value for '{key}': {value!r}") from exc
    return value


def _apply(section: Any, data: Any, path: str, warnings: list[str]) -> None:
    if data is None:
        return
    if not isinstance(data, dict):
        raise ConfigError(f"Config section '{path}' must be a mapping.")
    known = {f.name for f in dataclasses.fields(section)}
    for key, value in data.items():
        if key not in known:
            warnings.append(f"Unknown config key '{path}.{key}' ignored.")
            continue
        setattr(section, key, _coerce(value, getattr(section, key), f"{path}.{key}"))


def config_from_dict(raw: dict | None) -> AppConfig:
    cfg = AppConfig()
    raw = raw or {}
    if not isinstance(raw, dict):
        raise ConfigError("The configuration file must contain a mapping.")
    for name in ("provider", "translation", "logging"):
        _apply(getattr(cfg, name), raw.get(name), name, cfg.warnings)
    for key in raw:
        if key not in ("provider", "translation", "logging"):
            cfg.warnings.append(f"Unknown config section '{key}' ignored.")
    cfg.validate()
    return cfg


def load_config(path: str | Path | None) -> AppConfig:
    """Load *path* (or return defaults when it is ``None`` / does not exist)."""
    if path is None:
        return config_from_dict({})
    p = Path(path)
    if not p.exists():
        raise ConfigError(f"Config file not found: {p}")
    try:
        raw = yaml.safe_load(p.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigError(f"Cannot parse {p}: {exc}") from exc
    return config_from_dict(raw)


def apply_overrides(cfg: AppConfig, overrides: dict[str, Any]) -> AppConfig:
    """Apply dotted-key overrides, e.g. ``{"provider.model": "x"}``; ``None`` values are skipped."""
    for dotted, value in overrides.items():
        if value is None:
            continue
        section, _, key = dotted.partition(".")
        target = getattr(cfg, section)
        setattr(target, key, _coerce(value, getattr(target, key), dotted))
    cfg.validate()
    return cfg
