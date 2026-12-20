"""Local Ollama AI client using HTTPX with Qwen2.5 primary model, optional Llama fallback, and deterministic offline fallback."""

import json
import logging
import re
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

import httpx

from config.settings import get_settings

logger = logging.getLogger("careerpilot.integrations.ollama")

# Short cooldown (seconds) after a ConnectError so batch workflows fail fast instead of
# waiting on repeated Windows TCP connection-refused retries when Ollama is stopped.
_UNREACHABLE_COOLDOWN_SECONDS = 30.0
_UNREACHABLE_CACHE: Dict[str, Tuple[float, str]] = {}
_RESOLVED_MODEL_CACHE: Dict[str, str] = {}


class OllamaUnavailableError(RuntimeError):
    """Raised when the local Ollama server or requested models cannot be reached."""


def _extract_json_object(raw_text: str) -> Dict[str, Any]:
    """Parse JSON safely even if a local LLM wraps output in markdown fences."""
    cleaned = (raw_text or "").strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, re.DOTALL)
    if fence_match:
        cleaned = fence_match.group(1).strip()
    elif not cleaned.startswith("{"):
        brace_match = re.search(r"(\{.*\})", cleaned, re.DOTALL)
        if brace_match:
            cleaned = brace_match.group(1).strip()

    parsed = json.loads(cleaned or "{}")
    if not isinstance(parsed, dict):
        raise ValueError("Ollama JSON output must be a JSON object.")
    return parsed


class OllamaClient:
    """HTTPX client for local Ollama (Qwen2.5/Llama) and optional Ollama Cloud inference."""

    def __init__(
        self,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        fallback_model: Optional[str] = None,
        temperature: Optional[float] = None,
        num_predict: Optional[int] = None,
        timeout: Optional[float] = None,
        enabled: Optional[bool] = None,
        local_only: Optional[bool] = None,
        cloud_enabled: Optional[bool] = None,
        cloud_url: Optional[str] = None,
        cloud_model: Optional[str] = None,
        api_key: Optional[str] = None,
        prefer_cloud: Optional[bool] = None,
    ):
        settings = get_settings()
        self.enabled = settings.ollama_enabled if enabled is None else enabled
        self.local_only = settings.ollama_local_only if local_only is None else local_only
        self.base_url = (
            base_url if base_url is not None else settings.ollama_base_url
        ).rstrip("/")
        self.model = (model if model is not None else settings.ollama_model).strip()
        self.fallback_model = (
            fallback_model
            if fallback_model is not None
            else settings.ollama_fallback_model
        ).strip()
        self.temperature = (
            settings.ollama_temperature if temperature is None else temperature
        )
        self.num_predict = (
            settings.ollama_num_predict if num_predict is None else num_predict
        )
        self.timeout = (
            settings.ollama_timeout_seconds if timeout is None else timeout
        )
        # Strict local-only mode ignores cloud env settings unless the caller
        # explicitly passes cloud_enabled=True or sets local_only=False.
        if cloud_enabled is not None:
            self.cloud_enabled = cloud_enabled
            if cloud_enabled and local_only is None:
                self.local_only = False
        elif enabled is False or self.local_only:
            self.cloud_enabled = False
        else:
            self.cloud_enabled = settings.ollama_cloud_enabled
        self.cloud_url = (
            cloud_url if cloud_url is not None else settings.ollama_cloud_url
        ).rstrip("/")
        self.cloud_model = (
            cloud_model if cloud_model is not None else settings.ollama_cloud_model
        ).strip()
        self.api_key = (api_key if api_key is not None else settings.ollama_api_key).strip()
        self.prefer_cloud = (
            False
            if (self.local_only and not self.cloud_enabled)
            else (settings.ollama_prefer_cloud if prefer_cloud is None else prefer_cloud)
        )
        self.last_error: Optional[str] = None

    @staticmethod
    def clear_connection_cache() -> None:
        """Clear cached unreachable-server and resolved-model entries."""
        _UNREACHABLE_CACHE.clear()
        _RESOLVED_MODEL_CACHE.clear()

    @property
    def local_configured(self) -> bool:
        return bool(self.enabled and self.base_url and self.model)

    @property
    def cloud_configured(self) -> bool:
        return bool(
            self.cloud_enabled
            and self.cloud_url
            and self.cloud_model
            and self.api_key
        )

    @property
    def is_configured(self) -> bool:
        return self.local_configured or self.cloud_configured

    def _httpx_timeout(self, is_cloud: bool = False) -> httpx.Timeout:
        connect_timeout = 3.0 if is_cloud else 0.5
        return httpx.Timeout(connect=connect_timeout, read=self.timeout, write=10.0, pool=5.0)

    def _cloud_endpoint(self, path: str) -> str:
        base = self.cloud_url.rstrip("/")
        clean = path.lstrip("/")
        if base.endswith("/api"):
            return f"{base}/{clean}"
        return f"{base}/api/{clean}"

    def check_connection(self, timeout: float = 0.8) -> Dict[str, Any]:
        """Probe Ollama /api/tags and report safe local + cloud readiness."""
        result: Dict[str, Any] = {
            "available": False,
            "enabled": self.enabled,
            "local_only": self.local_only,
            "base_url": self.base_url,
            "primary_model": self.model,
            "resolved_model": None,
            "fallback_model": self.fallback_model,
            "installed_models": [],
            "primary_model_ready": False,
            "fallback_model_ready": False,
            "cloud_enabled": self.cloud_enabled,
            "cloud_configured": self.cloud_configured,
            "cloud_url": self.cloud_url if self.cloud_enabled else "",
            "cloud_model": self.cloud_model if self.cloud_enabled else "",
            "error": None,
        }
        if not self.enabled:
            result["error"] = (
                "Local Ollama is disabled (OLLAMA_ENABLED=false)."
                if not self.cloud_configured
                else None
            )
            return result

        try:
            with httpx.Client(timeout=timeout) as client:
                resp = client.get(f"{self.base_url}/api/tags")
                resp.raise_for_status()
                data = resp.json()
            _UNREACHABLE_CACHE.pop(self.base_url, None)
            models = [m.get("name", "") for m in data.get("models", []) if m.get("name")]
            result["available"] = True
            result["installed_models"] = models
            primary_match = self._match_model_tag(models, self.model)
            fallback_match = (
                self._match_model_tag(models, self.fallback_model)
                if self.fallback_model
                else None
            )
            result["primary_model_ready"] = primary_match is not None
            result["fallback_model_ready"] = fallback_match is not None
            result["resolved_model"] = primary_match or fallback_match
            if not result["primary_model_ready"]:
                result["error"] = (
                    f"Ollama is running, but primary model '{self.model}' is not pulled. "
                    f"Run: ollama pull {self.model}"
                )
            return result
        except httpx.ConnectError:
            err = (
                f"Ollama server unreachable at {self.base_url}. "
                f"Start Ollama ('ollama serve') and pull '{self.model}' ('ollama pull {self.model}')."
            )
            _UNREACHABLE_CACHE[self.base_url] = (time.monotonic() + _UNREACHABLE_COOLDOWN_SECONDS, err)
            result["error"] = err
            return result
        except httpx.TimeoutException:
            result["error"] = f"Timed out connecting to Ollama at {self.base_url}."
            return result
        except httpx.HTTPStatusError as exc:
            result["error"] = (
                f"Ollama health check failed with HTTP {exc.response.status_code}: "
                f"{exc.response.text[:200]}"
            )
            return result
        except Exception as exc:
            result["error"] = f"Unexpected error checking Ollama at {self.base_url}: {exc}"
            return result

    def _post_chat(
        self, messages: List[Dict[str, str]], model_name: str, json_mode: bool = False
    ) -> str:
        """Send a non-streaming /api/chat request to local Ollama over HTTPX."""
        payload: Dict[str, Any] = {
            "model": model_name,
            "messages": messages,
            "stream": False,
            "options": {
                "temperature": self.temperature,
                "num_ctx": 2048,
                "num_predict": self.num_predict,
            },
        }
        if json_mode:
            payload["format"] = "json"

        with httpx.Client(timeout=self._httpx_timeout(is_cloud=False)) as client:
            resp = client.post(f"{self.base_url}/api/chat", json=payload)
            resp.raise_for_status()
            data = resp.json()

        content = (data.get("message") or {}).get("content", "")
        if not content:
            raise OllamaUnavailableError(
                f"Ollama model '{model_name}' returned an empty response."
            )
        return content

    def _post_cloud_chat(
        self, messages: List[Dict[str, str]], model_name: str, json_mode: bool = False
    ) -> str:
        """Send a non-streaming chat request to Ollama Cloud over HTTPX with Bearer auth."""
        payload: Dict[str, Any] = {
            "model": model_name,
            "messages": messages,
            "stream": False,
            "options": {
                "temperature": self.temperature,
                "num_ctx": 2048,
                "num_predict": self.num_predict,
            },
        }
        if json_mode:
            payload["format"] = "json"

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        endpoint = self._cloud_endpoint("chat")
        with httpx.Client(timeout=self._httpx_timeout(is_cloud=True)) as client:
            resp = client.post(endpoint, json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()

        content = (data.get("message") or {}).get("content", "")
        if not content:
            raise OllamaUnavailableError(
                f"Ollama Cloud model '{model_name}' returned an empty response."
            )
        return content

    @staticmethod
    def _match_model_tag(installed: List[str], target: str) -> Optional[str]:
        """Return exact match or sorted prefix match (e.g., qwen2.5 -> qwen2.5:1.5b)."""
        clean = (target or "").strip()
        if not clean or not installed:
            return None
        if clean in installed:
            return clean
        prefix_matches = sorted(m for m in installed if m.startswith(f"{clean}:"))
        return prefix_matches[0] if prefix_matches else None

    def _fetch_installed_models_quiet(self, timeout: float = 0.5) -> List[str]:
        """Read /api/tags without modifying unreachable-host cache (used after a live 404)."""
        try:
            with httpx.Client(timeout=timeout) as client:
                resp = client.get(f"{self.base_url}/api/tags")
                resp.raise_for_status()
                data = resp.json()
            return [m.get("name", "") for m in data.get("models", []) if m.get("name")]
        except Exception:
            return []

    def _discover_installed_tag(self, primary_only: bool = False) -> Optional[str]:
        """Find a matching installed Ollama model tag (e.g., qwen2.5:1.5b when qwen2.5 is configured)."""
        installed = self._fetch_installed_models_quiet(timeout=0.5)
        if not installed:
            return None
        primary_match = self._match_model_tag(installed, self.model)
        if primary_match:
            return primary_match
        if primary_only:
            return None
        if self.fallback_model:
            fallback_match = self._match_model_tag(installed, self.fallback_model)
            if fallback_match:
                return fallback_match
        return installed[0]

    def _invoke_local(
        self, messages: List[Dict[str, str]], json_mode: bool = False
    ) -> Tuple[str, str]:
        """Try local primary model (resolving prefix tags like qwen2.5:1.5b BEFORE fallback model)."""
        cached = _UNREACHABLE_CACHE.get(self.base_url)
        if cached and time.monotonic() < cached[0]:
            self.last_error = cached[1]
            raise OllamaUnavailableError(cached[1])

        cache_key = f"{self.base_url}::{self.model}"
        resolved_cached = _RESOLVED_MODEL_CACHE.get(cache_key)
        models_to_try: List[str] = []
        if resolved_cached:
            models_to_try.append(resolved_cached)
        if self.model not in models_to_try:
            models_to_try.append(self.model)
        if self.fallback_model and self.fallback_model not in models_to_try:
            models_to_try.append(self.fallback_model)

        last_exc_msg = ""
        all_missing_404 = False
        primary_discovery_checked = False
        idx = 0
        while idx < len(models_to_try):
            model_name = models_to_try[idx]
            try:
                content = self._post_chat(messages, model_name=model_name, json_mode=json_mode)
                _UNREACHABLE_CACHE.pop(self.base_url, None)
                if model_name != self.model and (
                    self._match_model_tag([model_name], self.model) == model_name
                ):
                    _RESOLVED_MODEL_CACHE[cache_key] = model_name
                self.last_error = None
                return content, model_name
            except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                last_exc_msg = (
                    f"Cannot connect to Ollama at {self.base_url}. "
                    f"Ensure Ollama is running ('ollama serve') and model '{model_name}' is pulled."
                )
                _UNREACHABLE_CACHE[self.base_url] = (
                    time.monotonic() + _UNREACHABLE_COOLDOWN_SECONDS,
                    last_exc_msg,
                )
                self.last_error = last_exc_msg
                raise OllamaUnavailableError(last_exc_msg) from exc
            except httpx.TimeoutException as exc:
                last_exc_msg = (
                    f"Ollama request to '{model_name}' timed out after {self.timeout}s."
                )
                self.last_error = last_exc_msg
                raise OllamaUnavailableError(last_exc_msg) from exc
            except httpx.HTTPStatusError as exc:
                detail = exc.response.text[:250]
                last_exc_msg = (
                    f"Ollama HTTP {exc.response.status_code} for model '{model_name}': {detail}"
                )
                is_model_missing = (
                    exc.response.status_code == 404 or "not found" in detail.lower()
                )
                if is_model_missing and model_name == self.model and not primary_discovery_checked:
                    primary_discovery_checked = True
                    prefix_tag = self._discover_installed_tag(primary_only=True)
                    if prefix_tag and prefix_tag not in models_to_try:
                        # Prefer installed matching tag (e.g., qwen2.5:1.5b) before trying fallback_model.
                        models_to_try.insert(idx + 1, prefix_tag)
                        logger.info(
                            "Resolved local Ollama model '%s' -> '%s' before fallback.",
                            self.model,
                            prefix_tag,
                        )
                        idx += 1
                        continue
                if is_model_missing and idx + 1 < len(models_to_try):
                    logger.warning(
                        "Primary Ollama model '%s' unavailable (%s); trying fallback model '%s'.",
                        model_name,
                        detail,
                        models_to_try[idx + 1],
                    )
                    idx += 1
                    continue
                if is_model_missing:
                    all_missing_404 = True
                    break
                self.last_error = last_exc_msg
                raise OllamaUnavailableError(last_exc_msg) from exc
            except OllamaUnavailableError:
                raise
            except Exception as exc:
                last_exc_msg = f"Unexpected Ollama error for '{model_name}': {exc}"
                self.last_error = last_exc_msg
                raise OllamaUnavailableError(last_exc_msg) from exc

        # If exact tag wasn't matched and fallback was missing too, auto-discover any installed tag once
        if all_missing_404:
            discovered_tag = self._discover_installed_tag(primary_only=False)
            if discovered_tag and discovered_tag not in models_to_try:
                try:
                    content = self._post_chat(
                        messages, model_name=discovered_tag, json_mode=json_mode
                    )
                    _RESOLVED_MODEL_CACHE[cache_key] = discovered_tag
                    self.last_error = None
                    logger.info("Resolved local Ollama model '%s' -> '%s'.", self.model, discovered_tag)
                    return content, discovered_tag
                except Exception as exc:
                    last_exc_msg = f"Ollama resolved model '{discovered_tag}' failed: {exc}"

        self.last_error = last_exc_msg or "No local Ollama model succeeded."
        raise OllamaUnavailableError(self.last_error)

    def _invoke_cloud(
        self, messages: List[Dict[str, str]], json_mode: bool = False
    ) -> Tuple[str, str]:
        """Try Ollama Cloud model via HTTPS Bearer authentication."""
        cache_key = f"cloud:{self.cloud_url}"
        cached = _UNREACHABLE_CACHE.get(cache_key)
        if cached and time.monotonic() < cached[0]:
            self.last_error = cached[1]
            raise OllamaUnavailableError(cached[1])

        try:
            content = self._post_cloud_chat(
                messages, model_name=self.cloud_model, json_mode=json_mode
            )
            _UNREACHABLE_CACHE.pop(cache_key, None)
            self.last_error = None
            return content, f"cloud:{self.cloud_model}"
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            err = f"Cannot connect to Ollama Cloud at {self.cloud_url}."
            _UNREACHABLE_CACHE[cache_key] = (
                time.monotonic() + _UNREACHABLE_COOLDOWN_SECONDS,
                err,
            )
            self.last_error = err
            raise OllamaUnavailableError(err) from exc
        except httpx.TimeoutException as exc:
            err = f"Ollama Cloud request to '{self.cloud_model}' timed out after {self.timeout}s."
            self.last_error = err
            raise OllamaUnavailableError(err) from exc
        except httpx.HTTPStatusError as exc:
            err = (
                f"Ollama Cloud HTTP {exc.response.status_code} for model "
                f"'{self.cloud_model}': {exc.response.text[:250]}"
            )
            self.last_error = err
            raise OllamaUnavailableError(err) from exc
        except OllamaUnavailableError:
            raise
        except Exception as exc:
            err = f"Unexpected Ollama Cloud error for '{self.cloud_model}': {exc}"
            self.last_error = err
            raise OllamaUnavailableError(err) from exc

    def _invoke_with_fallback(
        self, messages: List[Dict[str, str]], json_mode: bool = False
    ) -> Tuple[str, str]:
        """Invoke configured Ollama backends (local/cloud) with clean automatic failover."""
        backends: List[Callable[[List[Dict[str, str]], bool], Tuple[str, str]]] = []
        if self.prefer_cloud:
            if self.cloud_configured:
                backends.append(self._invoke_cloud)
            if self.local_configured:
                backends.append(self._invoke_local)
        else:
            if self.local_configured:
                backends.append(self._invoke_local)
            if self.cloud_configured:
                backends.append(self._invoke_cloud)

        errors: List[str] = []
        for idx, backend in enumerate(backends):
            try:
                return backend(messages, json_mode)
            except OllamaUnavailableError as exc:
                errors.append(str(exc))
                if idx + 1 < len(backends):
                    logger.warning("%s Trying secondary Ollama backend.", exc)
                    continue

        self.last_error = "; ".join(errors) if errors else "No Ollama backend configured."
        raise OllamaUnavailableError(self.last_error)

    def chat_json(
        self,
        system_prompt: str,
        user_prompt: str,
        fallback_fn: Callable[[], Dict[str, Any]],
    ) -> Dict[str, Any]:
        """Request a structured JSON object from Ollama (local or cloud), falling back cleanly."""
        if not self.is_configured:
            result = fallback_fn()
            result.setdefault("_model_used", "heuristic_offline")
            return result

        messages = [
            {
                "role": "system",
                "content": (
                    f"{system_prompt}\n"
                    "CRITICAL RULE: Never fabricate skills, degrees, employers, "
                    "years of experience, metrics, or projects not explicitly "
                    "present in the provided candidate profile. Respond with valid JSON only."
                ),
            },
            {"role": "user", "content": user_prompt},
        ]

        try:
            raw_content, used_model = self._invoke_with_fallback(messages, json_mode=True)
            parsed = _extract_json_object(raw_content)
            if used_model.startswith("cloud:"):
                parsed["_model_used"] = f"ollama-cloud:{used_model.split(':', 1)[1]}"
            else:
                parsed["_model_used"] = f"ollama:{used_model}"
            return parsed
        except (OllamaUnavailableError, ValueError, json.JSONDecodeError) as exc:
            self.last_error = str(exc)
            logger.warning("Ollama JSON call unavailable (%s); using local fallback.", exc)
            result = fallback_fn()
            result.setdefault("_model_used", "heuristic_fallback")
            result["_ollama_error"] = str(exc)
            return result

    def chat_text(
        self,
        system_prompt: str,
        user_prompt: str,
        fallback_fn: Callable[[], str],
    ) -> str:
        """Request a text response from local Ollama, falling back cleanly if unavailable."""
        if not self.is_configured:
            return fallback_fn()

        messages = [
            {
                "role": "system",
                "content": (
                    f"{system_prompt}\n"
                    "CRITICAL RULE: Stay 100% truthful to the candidate's real "
                    "profile. Never invent qualifications or experience."
                ),
            },
            {"role": "user", "content": user_prompt},
        ]

        try:
            content, _ = self._invoke_with_fallback(messages, json_mode=False)
            return content.strip() if content.strip() else fallback_fn()
        except OllamaUnavailableError as exc:
            self.last_error = str(exc)
            logger.warning("Ollama text call unavailable (%s); using local fallback.", exc)
            return fallback_fn()
