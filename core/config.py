"""Фасад настроек ядра: реализация в `core.platform.config`.

Импорты `from core.config import get_settings, CoreSettings, …` остаются каноном для
доменов и api. Секции: DbSettings / LlmSettings / ServerLlmSettings / AppSettings / IntegrationSettings.
"""

from __future__ import annotations

from core.platform.config import (
    AppSettings,
    ConfigError,
    CoreSettings,
    DbSettings,
    IntegrationSettings,
    LlmSettings,
    ServerLlmSettings,
    account_openrouter_key_cache_stale,
    cache_account_openrouter_key,
    cache_account_use_personal_key,
    clear_settings_cache,
    current_account_id,
    current_account_openrouter_key,
    current_account_use_personal_key,
    ensure_env_file,
    env_openrouter_key,
    get_settings,
    llm_available,
    load_settings,
    normalize_openrouter_model,
    reset_current_account_id,
    runtime_openrouter_key,
    set_current_account_id,
    set_runtime_openrouter_key,
    strip_blank_numeric_env,
)

__all__ = [
    "AppSettings",
    "ConfigError",
    "CoreSettings",
    "DbSettings",
    "IntegrationSettings",
    "LlmSettings",
    "ServerLlmSettings",
    "account_openrouter_key_cache_stale",
    "cache_account_openrouter_key",
    "cache_account_use_personal_key",
    "clear_settings_cache",
    "current_account_id",
    "current_account_openrouter_key",
    "current_account_use_personal_key",
    "ensure_env_file",
    "env_openrouter_key",
    "get_settings",
    "llm_available",
    "load_settings",
    "normalize_openrouter_model",
    "reset_current_account_id",
    "runtime_openrouter_key",
    "set_current_account_id",
    "set_runtime_openrouter_key",
    "strip_blank_numeric_env",
]
