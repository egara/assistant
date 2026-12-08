"""LLM Catalog and Model Discovery manager for Assistant."""

import json
import logging
import re
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from openai import OpenAI, Timeout

logger = logging.getLogger("assistant.llm.catalog")


def _extract_model_capabilities(
    entry: Dict[str, Any],
) -> Tuple[Optional[bool], Optional[bool]]:
    """Extract (supports_thinking, vision_enabled) from a /v1/models entry when advertised.

    Returns ``None`` for any capability not explicitly determinable from the entry.
    """
    caps = entry.get("capabilities")
    supported_params = entry.get("supported_parameters")

    thinking: Optional[bool] = None
    if isinstance(caps, list) and "thinking" in caps:
        thinking = True
    elif isinstance(supported_params, list) and "reasoning" in supported_params:
        thinking = True
    elif isinstance(caps, list) and caps:
        thinking = False

    vision: Optional[bool] = None
    if isinstance(caps, list) and caps:
        vision = "vision" in caps
    else:
        arch = entry.get("architecture")
        if isinstance(arch, dict) and isinstance(arch.get("input_modalities"), list):
            vision = "image" in arch["input_modalities"]

    return thinking, vision


class ModelCatalog:
    """Manages configured LLM endpoints, model presets, and dynamic discovery."""

    def __init__(self, llm_config: Optional[Dict[str, Any]] = None):
        self.config: Dict[str, Any] = llm_config or {}
        self.catalog: Dict[str, Dict[str, Any]] = {}
        self._endpoint_models_cache: Dict[str, Dict[str, Dict[str, Any]]] = {}
        self._load_configured_models()
        self.discover_endpoint_models()
        self.default_model_key: str = self._resolve_default_model_key()

    def _load_configured_models(self) -> None:
        """Parse configuration and instantiate OpenAI clients."""
        models_spec = self.config.get("models")
        if isinstance(models_spec, dict) and models_spec:
            for key, spec in models_spec.items():
                if isinstance(spec, dict):
                    m_key = str(key).strip()
                    m_name = spec.get("name") or spec.get("model") or m_key
                    m_url = spec.get("base_url", "http://127.0.0.1:8080/v1")
                    m_key_auth = spec.get("api_key", "sk-none")
                    m_timeout = float(spec.get("timeout", 180.0))
                    m_vision = spec.get("vision_enabled", True)
                    m_provider = spec.get("provider_name", "local")
                    m_max_rounds = spec.get("max_tool_rounds")

                    m_thinking_spec = spec.get("supports_thinking")
                    if m_thinking_spec is None:
                        m_thinking_spec = spec.get("reasoning_enabled")
                    m_thinking = (
                        bool(m_thinking_spec)
                        if m_thinking_spec is not None
                        else self.probe_model_thinking_support(m_url, m_key_auth, m_name)
                    )

                    client_inst = OpenAI(
                        base_url=m_url,
                        api_key=m_key_auth,
                        timeout=Timeout(m_timeout, connect=10.0),
                    )

                    m_extra_body = spec.get("extra_body") if isinstance(spec.get("extra_body"), dict) else None
                    m_reasoning_params = (
                        spec.get("reasoning_params")
                        if isinstance(spec.get("reasoning_params"), dict)
                        else None
                    )

                    self.catalog[m_key] = {
                        "key": m_key,
                        "name": m_name,
                        "client": client_inst,
                        "base_url": m_url,
                        "api_key": m_key_auth,
                        "vision_enabled": m_vision,
                        "supports_thinking": m_thinking,
                        "provider_name": m_provider,
                        "max_tool_rounds": m_max_rounds,
                        "extra_body": m_extra_body,
                        "reasoning_params": m_reasoning_params,
                        "is_preset": True,
                    }

        # Backward compatibility: if "models" is not defined, read legacy primary and fallback
        if not self.catalog:
            primary_name = self.config.get("model", "Hermes-3-8B")
            primary_url = self.config.get("base_url", "http://127.0.0.1:8080/v1")
            primary_key = self.config.get("api_key", "sk-none")
            primary_timeout = float(self.config.get("timeout", 180.0))
            primary_vision = self.config.get("vision_enabled", True)
            primary_provider = self.config.get("provider_name", "local")
            primary_max_rounds = self.config.get("max_tool_rounds")
            primary_thinking = self.probe_model_thinking_support(primary_url, primary_key, primary_name)

            primary_client = OpenAI(
                base_url=primary_url,
                api_key=primary_key,
                timeout=Timeout(primary_timeout, connect=10.0),
            )

            primary_id = primary_name.split(":")[0].lower() if ":" in primary_name else "primary"
            self.catalog[primary_id] = {
                "key": primary_id,
                "name": primary_name,
                "client": primary_client,
                "base_url": primary_url,
                "api_key": primary_key,
                "vision_enabled": primary_vision,
                "supports_thinking": primary_thinking,
                "provider_name": primary_provider,
                "max_tool_rounds": primary_max_rounds,
                "is_preset": True,
            }

            fallback_conf = self.config.get("fallback")
            if isinstance(fallback_conf, dict):
                fb_name = fallback_conf.get("model", "GLM-5.3-Flash")
                fb_url = fallback_conf.get("base_url", "http://127.0.0.1:8010/v1")
                fb_key = fallback_conf.get("api_key", "sk-none")
                fb_timeout = float(fallback_conf.get("timeout", 180.0))
                fb_vision = fallback_conf.get("vision_enabled", True)
                fb_provider = fallback_conf.get("provider_name", "local")
                fb_thinking = self.probe_model_thinking_support(fb_url, fb_key, fb_name)

                fb_client = OpenAI(
                    base_url=fb_url,
                    api_key=fb_key,
                    timeout=Timeout(fb_timeout, connect=10.0),
                )
                fb_id = fb_name.split(":")[0].lower() if ":" in fb_name else "fallback"
                self.catalog[fb_id] = {
                    "key": fb_id,
                    "name": fb_name,
                    "client": fb_client,
                    "base_url": fb_url,
                    "api_key": fb_key,
                    "vision_enabled": fb_vision,
                    "supports_thinking": fb_thinking,
                    "provider_name": fb_provider,
                    "is_preset": True,
                }

    def _fetch_endpoint_models_map(
        self, base_url: str, api_key: str
    ) -> Dict[str, Dict[str, Any]]:
        """Fetch and cache the /v1/models mapping {model_id: entry} for an endpoint."""
        b_url = (base_url or "").rstrip("/")
        if not b_url:
            return {}
        if b_url in self._endpoint_models_cache:
            return self._endpoint_models_cache[b_url]

        models_url = f"{b_url}/models"
        auth_header = f"Bearer {api_key or 'sk-none'}"
        req = urllib.request.Request(models_url, headers={"Authorization": auth_header})
        models_map: Dict[str, Dict[str, Any]] = {}
        try:
            with urllib.request.urlopen(req, timeout=2.0) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                for m in data.get("data", []):
                    if isinstance(m, dict) and m.get("id"):
                        if m.get("installed") is False:
                            continue
                        models_map[str(m["id"])] = m
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, json.JSONDecodeError, OSError) as e:
            logger.debug(f"[Discovery] Could not fetch models from {models_url}: {e}")

        self._endpoint_models_cache[b_url] = models_map
        return models_map

    def discover_endpoint_models(self) -> None:
        """Query each configured provider base_url/models endpoint to discover models."""
        seen_urls = set()
        endpoints = []
        for info in list(self.catalog.values()):
            b_url = info.get("base_url")
            if not b_url or b_url in seen_urls:
                continue
            seen_urls.add(b_url)
            endpoints.append(info)

        for base_info in endpoints:
            b_url = base_info.get("base_url", "").rstrip("/")
            p_name = base_info.get("provider_name", "Local")
            models_map = self._fetch_endpoint_models_map(
                base_info.get("base_url", ""),
                base_info.get("api_key", "sk-none"),
            )
            for m_id, m in models_map.items():
                already_in_catalog = any(
                    info.get("base_url", "").rstrip("/") == b_url
                    and (info.get("name") == m_id or info.get("key") == m_id)
                    for info in self.catalog.values()
                )
                if already_in_catalog:
                    continue

                cap_thinking, cap_vision = _extract_model_capabilities(m)
                m_thinking = (
                    cap_thinking
                    if cap_thinking is not None
                    else self.probe_model_thinking_support(
                        base_info.get("base_url", ""),
                        base_info.get("api_key", "sk-none"),
                        m_id,
                    )
                )
                m_vision = (
                    cap_vision
                    if cap_vision is not None
                    else base_info.get("vision_enabled", True)
                )
                self.catalog[m_id] = {
                    "key": m_id,
                    "name": m_id,
                    "client": base_info.get("client"),
                    "base_url": base_info.get("base_url"),
                    "api_key": base_info.get("api_key"),
                    "vision_enabled": m_vision,
                    "supports_thinking": m_thinking,
                    "provider_name": p_name,
                    "is_preset": False,
                }
                logger.info(
                    f"[Discovery] Found model '{m_id}' on {p_name} ({b_url}) "
                    f"[vision={m_vision}, thinking={m_thinking}]"
                )

    def probe_model_thinking_support(
        self, base_url: str, api_key: str, model_name: str
    ) -> bool:
        """Safely probe provider endpoint to detect whether the model supports reasoning/thinking.

        Guarded with short timeouts and explicit exception handling so incompatible
        endpoints, timeouts, or network errors never crash or freeze the application.
        """
        if not base_url or not model_name:
            return False

        # 0. Check cached /v1/models capabilities & supported_parameters (FastFlowLM, OpenRouter, etc.)
        models_map = self._fetch_endpoint_models_map(base_url, api_key)
        if model_name in models_map:
            cap_thinking, _ = _extract_model_capabilities(models_map[model_name])
            if cap_thinking is not None:
                return cap_thinking

        root_url = base_url.rstrip("/")
        if root_url.endswith("/v1"):
            root_url = root_url[:-3]
        elif root_url.endswith("/api"):
            root_url = root_url[:-4]

        auth_header = f"Bearer {api_key}" if api_key and api_key != "sk-none" else None

        # 1. Probe Ollama /api/show (POST {"name": model_name})
        show_url = f"{root_url}/api/show"
        try:
            req_headers = {"Content-Type": "application/json"}
            if auth_header:
                req_headers["Authorization"] = auth_header
            req_data = json.dumps({"name": model_name}).encode("utf-8")
            req = urllib.request.Request(show_url, data=req_data, headers=req_headers)
            with urllib.request.urlopen(req, timeout=1.5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                if "thinking" in data:
                    val = data.get("thinking")
                    if isinstance(val, dict) or val is True:
                        return True
                    if val is False or val is None:
                        return False
                caps = data.get("capabilities", [])
                if isinstance(caps, list):
                    if "thinking" in caps:
                        return True
                    if caps:
                        return False
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, json.JSONDecodeError, OSError) as e:
            logger.debug(f"[Catalog] Probe {show_url} failed for '{model_name}': {e}")

        # 2. Probe Ollama /api/tags (GET)
        tags_url = f"{root_url}/api/tags"
        try:
            req_headers = {}
            if auth_header:
                req_headers["Authorization"] = auth_header
            req = urllib.request.Request(tags_url, headers=req_headers)
            with urllib.request.urlopen(req, timeout=1.5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                for m in data.get("models", []):
                    m_n = m.get("name") or m.get("model") or ""
                    if m_n == model_name or m_n.split(":")[0] == model_name.split(":")[0]:
                        caps = m.get("capabilities", [])
                        if isinstance(caps, list):
                            if "thinking" in caps:
                                return True
                            if caps:
                                return False
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, json.JSONDecodeError, OSError) as e:
            logger.debug(f"[Catalog] Probe {tags_url} failed for '{model_name}': {e}")

        # 3. Known reasoning model name heuristic (for OpenAI o1/o3, DeepSeek R1, QwQ, Gemma 4, etc.)
        lower_name = model_name.lower()
        if re.search(r"(?:^|[-_./])(o1|o3|o4|r1|qwq|thinking|gemma4)(?:$|[-_.:/])", lower_name):
            return True

        return False

    def is_thinking_supported(self, key: str) -> bool:
        """Check whether the model corresponding to key supports reasoning / thinking tokens."""
        model_info = self.get_model(key)
        if not model_info:
            return False
        if "supports_thinking" in model_info:
            return bool(model_info["supports_thinking"])
        base_url = model_info.get("base_url", "")
        api_key = model_info.get("api_key", "sk-none")
        model_name = model_info.get("name", key)
        supported = self.probe_model_thinking_support(base_url, api_key, model_name)
        model_info["supports_thinking"] = supported
        return supported

    def _resolve_default_model_key(self) -> str:
        """Determine default initial active model."""
        def_key = self.config.get("default")
        if def_key and def_key in self.catalog:
            return def_key
        return next(iter(self.catalog.keys())) if self.catalog else ""

    def get_model(self, key: str) -> Optional[Dict[str, Any]]:
        """Get model specification by key, falling back to first available."""
        if key in self.catalog:
            return self.catalog[key]
        if self.catalog:
            return next(iter(self.catalog.values()))
        return None

    def is_vision_supported(self, key: str) -> bool:
        """Check whether the model corresponding to key supports multimodal vision inputs."""
        model_info = self.get_model(key)
        if model_info:
            return bool(model_info.get("vision_enabled", False))
        return False

    def get_structured_models_list(self, active_key: str) -> List[Dict[str, Any]]:
        """Return structured list of items (headers and model entries) for the QML popup.

        Ordered by:
          1. Config Presets (Favorites / Defaults)
          2. Discovered Models grouped by provider / endpoint
        """
        res = []

        # 1. Configured Presets Header & Items
        presets = [info for info in self.catalog.values() if info.get("is_preset")]
        if presets:
            res.append({
                "is_header": True,
                "header_title": "󰚩 MODELOS CONFIGURADOS",
                "key": "",
                "name": "",
                "url": "",
                "active": False,
            })
            for info in presets:
                k = info.get("key")
                res.append({
                    "is_header": False,
                    "header_title": "",
                    "key": k,
                    "name": info.get("name", k),
                    "url": info.get("base_url", ""),
                    "active": (k == active_key),
                })

        # 2. Group Discovered Models by Provider
        discovered_by_provider: Dict[str, List[Dict[str, Any]]] = {}
        for info in self.catalog.values():
            if not info.get("is_preset"):
                p_name = info.get("provider_name", "Endpoint Local")
                b_url = info.get("base_url", "")
                group_key = f"{p_name} ({b_url})"
                discovered_by_provider.setdefault(group_key, []).append(info)

        for group_header, items in discovered_by_provider.items():
            res.append({
                "is_header": True,
                "header_title": f"󰒋 {group_header.upper()}",
                "key": "",
                "name": "",
                "url": "",
                "active": False,
            })
            for info in items:
                k = info.get("key")
                res.append({
                    "is_header": False,
                    "header_title": "",
                    "key": k,
                    "name": info.get("name", k),
                    "url": info.get("base_url", ""),
                    "active": (k == active_key),
                })

        return res
