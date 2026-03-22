from __future__ import annotations

import json
from urllib.parse import quote
from typing import Any

import httpx

from openclaw_dify_expert_agent.domain.models import ProbeResult, ProbeStatus
from openclaw_dify_expert_agent.infrastructure.config.settings import Settings


class DifyClient:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client = httpx.Client(
            base_url=self._settings.dify_base_url.rstrip("/"),
            timeout=self._settings.dify_login_timeout_seconds,
            follow_redirects=False,
        )

    def _token_headers(self) -> dict[str, str]:
        headers: dict[str, str] = {}
        if self._settings.dify_console_token:
            headers["Authorization"] = (
                f"Bearer {self._settings.dify_console_token.get_secret_value()}"
            )
        return headers

    def probe_public_surface(self) -> ProbeResult:
        try:
            response = self._client.get("/signin")
            return ProbeResult(
                name="dify.public_surface",
                status=ProbeStatus.OK,
                detail=f"Dify sign-in reachable with status {response.status_code}",
                metadata={"status_code": response.status_code},
            )
        except Exception as exc:  # pragma: no cover - integration path
            return ProbeResult(
                name="dify.public_surface",
                status=ProbeStatus.ERROR,
                detail=f"Failed to reach Dify: {exc}",
            )

    def login(self) -> ProbeResult:
        if self._settings.dify_console_token:
            return self._probe_profile_with_token()

        if not self._settings.dify_email or not self._settings.dify_password:
            return ProbeResult(
                name="dify.login",
                status=ProbeStatus.WARN,
                detail="DIFY_EMAIL or DIFY_PASSWORD not configured; skipping console login.",
            )

        payloads = [
            {
                "email": self._settings.dify_email,
                "password": self._settings.dify_password.get_secret_value(),
                "remember_me": True,
            },
            {
                "email": self._settings.dify_email,
                "password": self._settings.dify_password.get_secret_value(),
            },
            {
                "email": self._settings.dify_email,
                "password": self._settings.dify_password.get_secret_value(),
                "remember_me": True,
                "language": "zh-Hans",
            },
        ]
        endpoints = ("/console/api/login", "/api/login")

        for endpoint in endpoints:
            for payload in payloads:
                try:
                    response = self._client.post(endpoint, json=payload)
                except Exception:
                    continue
                if response.status_code >= 400:
                    continue

                data = self._safe_json(response)
                token = (
                    data.get("access_token")
                    or data.get("token")
                    or self._nested_lookup(data, "data", "access_token")
                )
                if token:
                    self._client.headers.update({"Authorization": f"Bearer {token}"})

                if token or bool(self._client.cookies):
                    return ProbeResult(
                        name="dify.login",
                        status=ProbeStatus.OK,
                        detail=f"Console login succeeded via {endpoint}",
                        metadata={
                            "endpoint": endpoint,
                            "cookie_count": len(self._client.cookies),
                            "has_token": bool(token),
                        },
                    )

        return ProbeResult(
            name="dify.login",
            status=ProbeStatus.ERROR,
            detail="Console login failed for all known endpoints.",
        )

    def list_apps(self) -> tuple[ProbeResult, list[dict[str, Any]]]:
        last_error = "No app endpoint succeeded."
        for endpoint in (
            "/console/api/apps?page=1&limit=20",
            "/v1/apps?page=1&limit=20",
        ):
            try:
                response = self._client.get(endpoint, headers=self._token_headers())
            except Exception as exc:
                last_error = str(exc)
                continue

            if response.status_code >= 400:
                last_error = f"{endpoint} -> {response.status_code}"
                continue

            data = self._safe_json(response)
            apps = data.get("data") if isinstance(data.get("data"), list) else data
            if not isinstance(apps, list):
                apps = []
            return (
                ProbeResult(
                    name="dify.apps",
                    status=ProbeStatus.OK,
                    detail=f"Fetched apps from {endpoint}",
                    metadata={"endpoint": endpoint},
                ),
                apps,
            )

        return (
            ProbeResult(
                name="dify.apps",
                status=ProbeStatus.WARN,
                detail=f"Unable to fetch apps: {last_error}",
            ),
            [],
        )

    def list_datasets(self) -> tuple[ProbeResult, list[dict[str, Any]]]:
        last_error = "No dataset endpoint succeeded."
        for endpoint in (
            "/console/api/datasets?page=1&limit=100",
            "/console/api/workspaces/current/datasets?page=1&limit=100",
            "/console/api/knowledge?page=1&limit=100",
        ):
            try:
                response = self._client.get(endpoint, headers=self._token_headers())
            except Exception as exc:
                last_error = str(exc)
                continue

            if response.status_code >= 400:
                last_error = f"{endpoint} -> {response.status_code}"
                continue

            data = self._safe_json(response)
            datasets = data.get("data") if isinstance(data.get("data"), list) else data
            if not isinstance(datasets, list):
                datasets = []
            return (
                ProbeResult(
                    name="dify.datasets",
                    status=ProbeStatus.OK,
                    detail=f"Fetched datasets from {endpoint}",
                    metadata={"endpoint": endpoint},
                ),
                datasets,
            )

        return (
            ProbeResult(
                name="dify.datasets",
                status=ProbeStatus.WARN,
                detail=f"Unable to fetch datasets: {last_error}",
            ),
            [],
        )

    def list_llm_models(self) -> tuple[ProbeResult, list[dict[str, Any]]]:
        last_error = "No model provider endpoint succeeded."
        try:
            response = self._client.get(
                "/console/api/workspaces/current/model-providers",
                headers=self._token_headers(),
            )
        except Exception as exc:
            return (
                ProbeResult(
                    name="dify.models",
                    status=ProbeStatus.ERROR,
                    detail=f"Unable to fetch model providers: {exc}",
                ),
                [],
            )

        if response.status_code >= 400:
            return (
                ProbeResult(
                    name="dify.models",
                    status=ProbeStatus.ERROR,
                    detail=f"Model providers request failed with {response.status_code}",
                ),
                [],
            )

        payload = self._safe_json(response)
        providers = payload.get("data") if isinstance(payload.get("data"), list) else []
        models: list[dict[str, Any]] = []
        for provider in providers:
            provider_id = provider.get("provider")
            if not provider_id:
                continue

            if "llm" not in (provider.get("supported_model_types") or []):
                continue

            encoded_provider = quote(provider_id, safe="")
            endpoint = f"/console/api/workspaces/current/model-providers/{encoded_provider}/models"

            try:
                model_response = self._client.get(endpoint, headers=self._token_headers())
            except Exception as exc:
                last_error = str(exc)
                continue

            if model_response.status_code >= 400:
                last_error = f"{endpoint} -> {model_response.status_code}"
                continue

            model_payload = self._safe_json(model_response)
            items = model_payload.get("data") if isinstance(model_payload.get("data"), list) else []
            for item in items:
                if item.get("model_type") != "llm":
                    continue
                models.append(
                    {
                        "provider": provider_id,
                        "provider_label": provider.get("label"),
                        "model": item.get("model"),
                        "model_label": item.get("label"),
                        "mode": self._nested_lookup(item, "model_properties", "mode") or "chat",
                        "status": item.get("status"),
                        "deprecated": item.get("deprecated", False),
                    }
                )

        if models:
            return (
                ProbeResult(
                    name="dify.models",
                    status=ProbeStatus.OK,
                    detail="Fetched available LLM models.",
                    metadata={"count": len(models)},
                ),
                models,
            )

        return (
            ProbeResult(
                name="dify.models",
                status=ProbeStatus.WARN,
                detail=f"No active LLM models found. Last error: {last_error}",
            ),
            [],
        )

    def select_default_llm_model(self) -> tuple[ProbeResult, dict[str, Any] | None]:
        probe, models = self.get_ranked_llm_models()
        if probe.status == ProbeStatus.ERROR:
            return probe, None

        if not models:
            return (
                ProbeResult(
                    name="dify.default_model",
                    status=ProbeStatus.ERROR,
                    detail="No chat-capable LLM model is available.",
                ),
                None,
            )

        selected = models[0]
        return (
            ProbeResult(
                name="dify.default_model",
                status=ProbeStatus.OK,
                detail=(
                    "Selected default LLM "
                    f"{selected['provider']}::{selected['model']}"
                ),
            ),
            selected,
        )

    def get_ranked_llm_models(self) -> tuple[ProbeResult, list[dict[str, Any]]]:
        probe, models = self.list_llm_models()
        if probe.status == ProbeStatus.ERROR:
            return probe, []

        def score(item: dict[str, Any]) -> tuple[int, int, int, str]:
            provider = item.get("provider") or ""
            preferred = [
                "langgenius/ollama/ollama",
                "langgenius/gemini/google",
                "langgenius/openrouter/openrouter",
                "langgenius/openai/openai",
                "langgenius/deepseek/deepseek",
                "langgenius/siliconflow/siliconflow",
            ]
            provider_rank = preferred.index(provider) if provider in preferred else len(preferred)
            active_rank = 0 if item.get("status") == "active" else 1
            deprecated_rank = 1 if item.get("deprecated") else 0
            model_name = item.get("model") or ""
            return (active_rank, deprecated_rank, provider_rank, model_name)

        candidates = [
            item
            for item in models
            if item.get("model") and item.get("mode") == "chat"
        ]
        return probe, sorted(candidates, key=score)

    def create_app(self, *, name: str, mode: str, description: str = "") -> tuple[ProbeResult, dict[str, Any] | None]:
        try:
            response = self._client.post(
                "/console/api/apps",
                headers=self._token_headers(),
                json={"name": name, "mode": mode, "description": description},
            )
        except Exception as exc:
            return (
                ProbeResult(
                    name="dify.create_app",
                    status=ProbeStatus.ERROR,
                    detail=f"App creation failed: {exc}",
                ),
                None,
            )

        if response.status_code >= 400:
            return (
                ProbeResult(
                    name="dify.create_app",
                    status=ProbeStatus.ERROR,
                    detail=f"App creation failed with {response.status_code}: {response.text[:300]}",
                ),
                None,
            )

        data = self._safe_json(response)
        return (
            ProbeResult(
                name="dify.create_app",
                status=ProbeStatus.OK,
                detail=f"Created Dify app {data.get('id')}",
            ),
            data,
        )

    def get_draft_workflow(self, app_id: str) -> tuple[ProbeResult, dict[str, Any] | None]:
        try:
            response = self._client.get(
                f"/console/api/apps/{app_id}/workflows/draft",
                headers=self._token_headers(),
            )
        except Exception as exc:
            return (
                ProbeResult(
                    name="dify.get_draft",
                    status=ProbeStatus.ERROR,
                    detail=f"Draft fetch failed: {exc}",
                ),
                None,
            )

        if response.status_code >= 400:
            return (
                ProbeResult(
                    name="dify.get_draft",
                    status=ProbeStatus.WARN,
                    detail=f"Draft fetch returned {response.status_code}: {response.text[:200]}",
                ),
                None,
            )

        return (
            ProbeResult(
                name="dify.get_draft",
                status=ProbeStatus.OK,
                detail=f"Fetched draft workflow for app {app_id}",
            ),
            self._safe_json(response),
        )

    def list_default_workflow_block_configs(
        self,
        app_id: str,
    ) -> tuple[ProbeResult, dict[str, Any] | None]:
        try:
            response = self._client.get(
                f"/console/api/apps/{app_id}/workflows/default-workflow-block-configs",
                headers=self._token_headers(),
            )
        except Exception as exc:
            return (
                ProbeResult(
                    name="dify.default_block_configs",
                    status=ProbeStatus.ERROR,
                    detail=f"Default block config list failed: {exc}",
                ),
                None,
            )

        if response.status_code >= 400:
            return (
                ProbeResult(
                    name="dify.default_block_configs",
                    status=ProbeStatus.ERROR,
                    detail=(
                        "Default block config list failed with "
                        f"{response.status_code}: {response.text[:300]}"
                    ),
                ),
                None,
            )

        data = self._safe_json(response)
        return (
            ProbeResult(
                name="dify.default_block_configs",
                status=ProbeStatus.OK,
                detail=f"Fetched default workflow block configs for app {app_id}",
            ),
            data,
        )

    def get_default_workflow_block_config(
        self,
        *,
        app_id: str,
        block_type: str,
        filters: dict[str, Any] | None = None,
    ) -> tuple[ProbeResult, dict[str, Any] | None]:
        params: dict[str, str] = {}
        if filters:
            params["q"] = json.dumps(filters, ensure_ascii=False)

        try:
            response = self._client.get(
                f"/console/api/apps/{app_id}/workflows/default-workflow-block-configs/{block_type}",
                headers=self._token_headers(),
                params=params or None,
            )
        except Exception as exc:
            return (
                ProbeResult(
                    name="dify.default_block_config",
                    status=ProbeStatus.ERROR,
                    detail=f"Default block config fetch failed: {exc}",
                ),
                None,
            )

        if response.status_code >= 400:
            return (
                ProbeResult(
                    name="dify.default_block_config",
                    status=ProbeStatus.ERROR,
                    detail=(
                        "Default block config fetch failed with "
                        f"{response.status_code}: {response.text[:300]}"
                    ),
                ),
                None,
            )

        data = self._safe_json(response)
        return (
            ProbeResult(
                name="dify.default_block_config",
                status=ProbeStatus.OK,
                detail=f"Fetched default block config for {block_type}",
                metadata={"block_type": block_type},
            ),
            data,
        )

    def sync_draft_workflow(
        self,
        *,
        app_id: str,
        graph: dict[str, Any],
        features: dict[str, Any],
        environment_variables: list[dict[str, Any]] | None = None,
        conversation_variables: list[dict[str, Any]] | None = None,
        draft_hash: str | None = None,
    ) -> tuple[ProbeResult, dict[str, Any] | None]:
        payload: dict[str, Any] = {
            "graph": graph,
            "features": features,
            "environment_variables": environment_variables or [],
            "conversation_variables": conversation_variables or [],
        }
        if draft_hash:
            payload["hash"] = draft_hash

        try:
            response = self._client.post(
                f"/console/api/apps/{app_id}/workflows/draft",
                headers={**self._token_headers(), "Content-Type": "application/json"},
                json=payload,
            )
        except Exception as exc:
            return (
                ProbeResult(
                    name="dify.sync_draft",
                    status=ProbeStatus.ERROR,
                    detail=f"Draft sync failed: {exc}",
                ),
                None,
            )

        if response.status_code >= 400:
            return (
                ProbeResult(
                    name="dify.sync_draft",
                    status=ProbeStatus.ERROR,
                    detail=f"Draft sync failed with {response.status_code}: {response.text[:300]}",
                ),
                None,
            )

        data = self._safe_json(response)
        return (
            ProbeResult(
                name="dify.sync_draft",
                status=ProbeStatus.OK,
                detail=f"Draft workflow synced for app {app_id}",
                metadata={"hash": data.get("hash")},
            ),
            data,
        )

    def run_draft_workflow(
        self,
        *,
        app_id: str,
        inputs: dict[str, Any],
        files: list[dict[str, Any]] | None = None,
    ) -> tuple[ProbeResult, list[dict[str, Any]]]:
        events: list[dict[str, Any]] = []
        try:
            with self._client.stream(
                "POST",
                f"/console/api/apps/{app_id}/workflows/draft/run",
                headers=self._token_headers(),
                json={"inputs": inputs, "files": files or []},
            ) as response:
                if response.status_code >= 400:
                    return (
                        ProbeResult(
                            name="dify.run_draft",
                            status=ProbeStatus.ERROR,
                            detail=f"Draft run failed with {response.status_code}: {response.text[:300]}",
                        ),
                        [],
                    )

                for line in response.iter_lines():
                    if not line:
                        continue
                    if line.startswith("event: "):
                        events.append({"event": line.removeprefix("event: ").strip()})
                        continue
                    if not line.startswith("data: "):
                        continue
                    raw = line.removeprefix("data: ").strip()
                    try:
                        events.append(json.loads(raw))
                    except Exception:
                        events.append({"event": "raw", "raw": raw})
        except Exception as exc:
            return (
                ProbeResult(
                    name="dify.run_draft",
                    status=ProbeStatus.ERROR,
                    detail=f"Draft run failed: {exc}",
                ),
                [],
            )

        final_event = next((item for item in reversed(events) if item.get("event") == "workflow_finished"), None)
        if final_event:
            status = self._nested_lookup(final_event, "data", "status") or "unknown"
            return (
                ProbeResult(
                    name="dify.run_draft",
                    status=ProbeStatus.OK if status == "succeeded" else ProbeStatus.WARN,
                    detail=f"Draft run finished with status {status}",
                    metadata={
                        "workflow_run_id": final_event.get("workflow_run_id"),
                        "task_id": final_event.get("task_id"),
                    },
                ),
                events,
            )

        return (
            ProbeResult(
                name="dify.run_draft",
                status=ProbeStatus.WARN,
                detail="Draft run stream completed without workflow_finished event.",
            ),
            events,
        )

    def publish_workflow(
        self,
        *,
        app_id: str,
        marked_name: str = "",
        marked_comment: str = "",
    ) -> tuple[ProbeResult, dict[str, Any] | None]:
        try:
            response = self._client.post(
                f"/console/api/apps/{app_id}/workflows/publish",
                headers=self._token_headers(),
                json={"marked_name": marked_name, "marked_comment": marked_comment},
            )
        except Exception as exc:
            return (
                ProbeResult(
                    name="dify.publish_workflow",
                    status=ProbeStatus.ERROR,
                    detail=f"Workflow publish failed: {exc}",
                ),
                None,
            )

        if response.status_code >= 400:
            return (
                ProbeResult(
                    name="dify.publish_workflow",
                    status=ProbeStatus.ERROR,
                    detail=f"Workflow publish failed with {response.status_code}: {response.text[:300]}",
                ),
                None,
            )

        data = self._safe_json(response)
        return (
            ProbeResult(
                name="dify.publish_workflow",
                status=ProbeStatus.OK,
                detail=f"Published workflow for app {app_id}",
            ),
            data,
        )

    def _probe_profile_with_token(self) -> ProbeResult:
        try:
            response = self._client.get(
                "/console/api/account/profile",
                headers=self._token_headers(),
            )
        except Exception as exc:
            return ProbeResult(
                name="dify.login",
                status=ProbeStatus.ERROR,
                detail=f"Token profile probe failed: {exc}",
            )

        if response.status_code >= 400:
            return ProbeResult(
                name="dify.login",
                status=ProbeStatus.ERROR,
                detail=f"Configured token rejected with status {response.status_code}",
            )

        return ProbeResult(
            name="dify.login",
            status=ProbeStatus.OK,
            detail="Configured console token is accepted.",
        )

    @staticmethod
    def _safe_json(response: httpx.Response) -> dict[str, Any]:
        try:
            data = response.json()
        except Exception:
            return {}
        return data if isinstance(data, dict) else {}

    @staticmethod
    def _nested_lookup(data: dict[str, Any], *keys: str) -> Any:
        current: Any = data
        for key in keys:
            if not isinstance(current, dict):
                return None
            current = current.get(key)
        return current
