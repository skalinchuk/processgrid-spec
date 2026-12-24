"""The configuration of a run: models, prices, the spend cap and the languages."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .jsonvalue import (
    DataError,
    JsonObject,
    JsonValue,
    as_int,
    as_list,
    as_number,
    as_object,
    as_str,
    to_json,
)

PROVIDERS = ("anthropic", "openai", "google", "fake")
TIERS = ("frontier", "small")
LANGUAGES = ("cel", "jsonata", "jmespath")
NAME = re.compile(r"^[a-z0-9][a-z0-9.-]*$")
ENV_NAME = re.compile(r"^[A-Z_][A-Z0-9_]*$")
PLACEHOLDER = re.compile(r"^<.*>$")
MAX_OUTPUT_TOKENS = 1_000_000
"""The largest output limit a model may be configured with: far above any vendor's limit."""


class ConfigError(ValueError):
    """A configuration that cannot be used."""


@dataclass(frozen=True)
class Price:
    """US dollars per million tokens."""

    input_per_million: float
    output_per_million: float

    def cost(self, input_tokens: int, output_tokens: int) -> float:
        """The cost of a call that used the given numbers of tokens."""
        return (
            input_tokens * self.input_per_million + output_tokens * self.output_per_million
        ) / 1_000_000


@dataclass(frozen=True)
class ModelConfig:
    """One model of the run.

    ``model`` is the identifier pinned at the vendor; ``name`` is the label used in results.
    ``price`` is ``None`` while the configuration still holds a placeholder for it.
    """

    name: str
    provider: str
    model: str
    tier: str
    key_env: str | None
    price: Price | None
    max_output_tokens: int
    base_url: str | None = None
    params: JsonObject = field(default_factory=dict[str, JsonValue])
    script: str | None = None

    def snapshot(self) -> JsonObject:
        """The configuration as JSON data, for the record of a run. Holds no secret."""
        return {
            "name": self.name,
            "provider": self.provider,
            "model": self.model,
            "tier": self.tier,
            "key_env": self.key_env,
            "price": None
            if self.price is None
            else {
                "input_per_million": self.price.input_per_million,
                "output_per_million": self.price.output_per_million,
            },
            "max_output_tokens": self.max_output_tokens,
            "base_url": self.base_url,
            "params": self.params,
            "script": self.script,
        }


@dataclass(frozen=True)
class RetryConfig:
    """How transient errors of a vendor's API are retried."""

    attempts: int = 4
    initial_delay_s: float = 2.0
    max_delay_s: float = 60.0


@dataclass(frozen=True)
class RunConfig:
    """Everything a run is configured with."""

    spend_cap_usd: float
    models: tuple[ModelConfig, ...]
    languages: tuple[str, ...] = LANGUAGES
    correction_rounds: int = 3
    timeout_s: float = 600.0
    retry: RetryConfig = RetryConfig()
    base_dir: Path = Path()
    task_set: int = 1
    """The revision of the task set the run measures; 1 when the configuration names none."""

    def model(self, name: str) -> ModelConfig:
        """The model with the label ``name``."""
        for model in self.models:
            if model.name == name:
                return model
        raise ConfigError(f"no model named {name!r} in the configuration")

    def snapshot(self) -> JsonObject:
        """The configuration as JSON data, for the record of a run. Holds no secret."""
        return {
            "spend_cap_usd": self.spend_cap_usd,
            "languages": list(self.languages),
            "correction_rounds": self.correction_rounds,
            "task_set": self.task_set,
            "models": [m.snapshot() for m in self.models],
        }


def _finite(value: JsonValue, where: str, *, positive: bool) -> float:
    """A number that is finite, and positive or not negative.

    YAML reads ``.nan`` and ``.inf`` as numbers; a NaN compares false with everything, so a
    NaN cap or price would silently turn every spend check off. They are refused here, once,
    before anything is built from the configuration.
    """
    number = as_number(value, where)
    if not math.isfinite(number):
        raise ConfigError(f"{where}: must be a finite number, not {number}")
    if positive and number <= 0:
        raise ConfigError(f"{where}: must be positive")
    if number < 0:
        raise ConfigError(f"{where}: must not be negative")
    return number


def _optional_str(data: JsonObject, key: str, where: str) -> str | None:
    value = data.get(key)
    return None if value is None else as_str(value, f"{where}.{key}")


def _price(value: JsonValue, where: str) -> Price | None:
    if value is None:
        return None
    data = as_object(value, where)
    unknown = set(data) - {"input_per_million", "output_per_million"}
    if unknown:
        raise ConfigError(f"{where}: unknown keys {sorted(unknown)}")
    numbers: list[float] = []
    for key in ("input_per_million", "output_per_million"):
        item = data.get(key)
        if isinstance(item, str) and PLACEHOLDER.match(item):
            return None
        numbers.append(_finite(item, f"{where}.{key}", positive=False))
    return Price(numbers[0], numbers[1])


MODEL_KEYS = {
    "name",
    "provider",
    "model",
    "tier",
    "key_env",
    "price",
    "max_output_tokens",
    "base_url",
    "params",
    "script",
}


def _model(value: JsonValue, index: int) -> ModelConfig:
    where = f"models[{index}]"
    data = as_object(value, where)
    unknown = set(data) - MODEL_KEYS
    if unknown:
        raise ConfigError(f"{where}: unknown keys {sorted(unknown)}")
    name = as_str(data.get("name"), f"{where}.name")
    if not NAME.match(name):
        raise ConfigError(f"{where}.name: {name!r} is not a lower-case label")
    provider = as_str(data.get("provider"), f"{where}.provider")
    if provider not in PROVIDERS:
        raise ConfigError(f"{where}.provider: {provider!r} is not one of {list(PROVIDERS)}")
    tier = as_str(data.get("tier"), f"{where}.tier")
    if tier not in TIERS:
        raise ConfigError(f"{where}.tier: {tier!r} is not one of {list(TIERS)}")
    key_env = _optional_str(data, "key_env", where)
    if key_env is not None and not ENV_NAME.match(key_env):
        raise ConfigError(f"{where}.key_env: {key_env!r} is not the name of a variable")
    if key_env is None and provider != "fake":
        raise ConfigError(f"{where}.key_env: required for provider {provider!r}")
    max_output = as_int(data.get("max_output_tokens", 8192), f"{where}.max_output_tokens")
    if not 0 < max_output <= MAX_OUTPUT_TOKENS:
        raise ConfigError(
            f"{where}.max_output_tokens: must be positive and at most {MAX_OUTPUT_TOKENS}"
        )
    params = as_object(data.get("params", {}), f"{where}.params")
    script = _optional_str(data, "script", where)
    if provider == "fake" and script is None:
        raise ConfigError(f"{where}.script: required for provider 'fake'")
    return ModelConfig(
        name=name,
        provider=provider,
        model=as_str(data.get("model"), f"{where}.model"),
        tier=tier,
        key_env=key_env,
        price=_price(data.get("price"), f"{where}.price"),
        max_output_tokens=max_output,
        base_url=_optional_str(data, "base_url", where),
        params=params,
        script=script,
    )


RUN_KEYS = {
    "spend_cap_usd",
    "models",
    "languages",
    "correction_rounds",
    "timeout_s",
    "retry",
    "task_set",
}


def parse_config(value: object, base_dir: Path = Path()) -> RunConfig:
    """Build a configuration from parsed YAML data. Relative paths resolve against ``base_dir``."""
    try:
        data = as_object(to_json(value), "configuration")
        unknown = set(data) - RUN_KEYS
        if unknown:
            raise ConfigError(f"configuration: unknown keys {sorted(unknown)}")
        cap = _finite(data.get("spend_cap_usd"), "spend_cap_usd", positive=True)
        models = tuple(
            _model(item, i) for i, item in enumerate(as_list(data.get("models"), "models"))
        )
        if not models:
            raise ConfigError("models: at least one model is required")
        names = [m.name for m in models]
        if len(set(names)) != len(names):
            raise ConfigError("models: names must be unique")
        languages = tuple(
            as_str(item, "languages[]")
            for item in as_list(data.get("languages", list(LANGUAGES)), "languages")
        )
        for language in languages:
            if language not in LANGUAGES:
                raise ConfigError(f"languages: {language!r} is not one of {list(LANGUAGES)}")
        if not languages or len(set(languages)) != len(languages):
            raise ConfigError("languages: at least one, each once")
        rounds = as_int(data.get("correction_rounds", 3), "correction_rounds")
        if rounds < 0:
            raise ConfigError("correction_rounds: must not be negative")
        timeout = _finite(data.get("timeout_s", 600), "timeout_s", positive=True)
        retry_data = as_object(data.get("retry", {}), "retry")
        unknown = set(retry_data) - {"attempts", "initial_delay_s", "max_delay_s"}
        if unknown:
            raise ConfigError(f"retry: unknown keys {sorted(unknown)}")
        retry = RetryConfig(
            attempts=as_int(retry_data.get("attempts", 4), "retry.attempts"),
            initial_delay_s=_finite(
                retry_data.get("initial_delay_s", 2.0), "retry.initial_delay_s", positive=False
            ),
            max_delay_s=_finite(
                retry_data.get("max_delay_s", 60.0), "retry.max_delay_s", positive=False
            ),
        )
        if retry.attempts < 1:
            raise ConfigError("retry.attempts: at least one")
        task_set = as_int(data.get("task_set", 1), "task_set")
        if task_set < 1:
            raise ConfigError("task_set: a revision of the task set, a number from 1")
    except DataError as error:
        raise ConfigError(str(error)) from error
    return RunConfig(
        spend_cap_usd=cap,
        models=models,
        languages=languages,
        correction_rounds=rounds,
        timeout_s=timeout,
        retry=retry,
        base_dir=base_dir,
        task_set=task_set,
    )


def load_config(path: Path) -> RunConfig:
    """Read a configuration file."""
    try:
        data: object = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as error:
        raise ConfigError(f"{path.name}: cannot be read: {error}") from error
    return parse_config(data, path.parent)


def readiness_problems(config: RunConfig) -> list[str]:
    """What still keeps the configuration from a measured run: placeholders and missing prices."""
    problems: list[str] = []
    for model in config.models:
        if PLACEHOLDER.match(model.model):
            problems.append(f"model {model.name}: the identifier is a placeholder")
        if model.price is None:
            problems.append(f"model {model.name}: the price is not set")
    return problems
