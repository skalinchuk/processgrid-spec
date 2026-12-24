"""Building the model of a configuration entry: adding a model is a change of configuration."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from pathlib import Path

from .config import ConfigError, ModelConfig, RunConfig
from .fake import FakeModel, FakeScript, ScriptError
from .model import Model
from .providers import ADAPTERS, HttpClient, Secrets, Transport, UrllibTransport


def build_model(
    config: RunConfig,
    model: ModelConfig,
    *,
    env: Mapping[str, str],
    secrets: Secrets,
    bench: Path,
    transport: Transport | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> Model:
    """The model of one entry. Its key is read from the variable the entry names."""
    if model.provider == "fake":
        script_path = config.base_dir / (model.script or "")
        try:
            return FakeModel(FakeScript.load(script_path), bench, config.task_set)
        except ScriptError as error:
            raise ConfigError(f"model {model.name}: {error}") from error
    variable = model.key_env or ""
    key = env.get(variable, "")
    if not key:
        raise ConfigError(f"model {model.name}: the variable {variable} is not set")
    secrets.add(key)
    client = HttpClient(
        transport=transport or UrllibTransport(),
        retry=config.retry,
        timeout_s=config.timeout_s,
        secrets=secrets,
        sleep=sleep,
    )
    return ADAPTERS[model.provider](model, key, client)
