from __future__ import annotations

import json
import mimetypes
from pathlib import Path
from urllib.parse import quote, urlsplit, urlunsplit
from typing import Any

import httpx

from openclaw_dify_expert_agent.domain.models import ProbeResult, ProbeStatus
from openclaw_dify_expert_agent.domain.runtime_users import normalize_workflow_user_id
from openclaw_dify_expert_agent.infrastructure.config.settings import LOCAL_DIFY_HOSTS, Settings


class DifyClient:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client = httpx.Client(
            base_url=self._settings.dify_base_url.rstrip("/"),
            timeout=self._settings.dify_request_timeout_seconds,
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
                    response = self._client.post(
                        endpoint,
                        json=payload,
                        timeout=self._settings.dify_login_timeout_seconds,
                    )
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

    def list_apps(self, *, page: int = 1, limit: int = 20) -> tuple[ProbeResult, list[dict[str, Any]]]:
        last_error = "No app endpoint succeeded."
        for endpoint in (
            f"/console/api/apps?page={max(1, page)}&limit={max(1, limit)}",
            f"/v1/apps?page={max(1, page)}&limit={max(1, limit)}",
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

    def list_all_apps(
        self,
        *,
        limit: int = 100,
        max_pages: int = 20,
    ) -> tuple[ProbeResult, list[dict[str, Any]]]:
        items: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        last_probe: ProbeResult | None = None

        for page in range(1, max(1, max_pages) + 1):
            probe, page_items = self.list_apps(page=page, limit=limit)
            last_probe = probe
            if probe.status == ProbeStatus.ERROR:
                return probe, items
            if not page_items:
                break

            new_count = 0
            for item in page_items:
                app_id = str(item.get("id") or "").strip()
                dedupe_key = app_id or json.dumps(item, ensure_ascii=False, sort_keys=True)
                if dedupe_key in seen_ids:
                    continue
                seen_ids.add(dedupe_key)
                items.append(item)
                new_count += 1

            if len(page_items) < max(1, limit) or new_count == 0:
                break

        if last_probe is None:
            last_probe = ProbeResult(
                name="dify.apps",
                status=ProbeStatus.WARN,
                detail="Unable to fetch apps: no app endpoint succeeded.",
            )

        return (
            ProbeResult(
                name="dify.apps",
                status=last_probe.status,
                detail=f"Fetched {len(items)} apps across paginated app listing.",
                metadata={"count": len(items), "page_limit": limit},
            ),
            items,
        )

    def get_app_summary(self, app_id: str) -> tuple[ProbeResult, dict[str, Any] | None]:
        normalized_app_id = str(app_id).strip()
        if not normalized_app_id:
            return (
                ProbeResult(
                    name="dify.app_summary",
                    status=ProbeStatus.ERROR,
                    detail="App id is required.",
                ),
                None,
            )

        probe, items = self.list_all_apps(limit=100, max_pages=20)
        if probe.status == ProbeStatus.ERROR:
            return (
                ProbeResult(
                    name="dify.app_summary",
                    status=ProbeStatus.ERROR,
                    detail=probe.detail,
                    metadata=probe.metadata,
                ),
                None,
            )

        for item in items:
            if str(item.get("id") or "").strip() == normalized_app_id:
                return (
                    ProbeResult(
                        name="dify.app_summary",
                        status=ProbeStatus.OK,
                        detail=f"Fetched app summary for {normalized_app_id}",
                    ),
                    item,
                )

        return (
            ProbeResult(
                name="dify.app_summary",
                status=ProbeStatus.WARN,
                detail=f"App {normalized_app_id} was not found in the accessible Dify app list.",
            ),
            None,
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
                model_properties = item.get("model_properties") or {}
                models.append(
                    {
                        "provider": provider_id,
                        "provider_label": provider.get("label"),
                        "model": item.get("model"),
                        "model_label": item.get("label"),
                        "mode": model_properties.get("mode") or "chat",
                        "status": item.get("status"),
                        "deprecated": item.get("deprecated", False),
                        "context_size": (
                            model_properties.get("context_size")
                            or model_properties.get("context_window")
                            or item.get("context_size")
                            or item.get("context_window")
                        ),
                        "max_input_tokens": (
                            model_properties.get("max_input_tokens")
                            or item.get("max_input_tokens")
                        ),
                        "model_properties": model_properties,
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

    def list_tools(self, kind: str) -> tuple[ProbeResult, list[dict[str, Any]]]:
        endpoint_map = {
            "builtin": "/console/api/workspaces/current/tools/builtin",
            "api": "/console/api/workspaces/current/tools/api",
            "workflow": "/console/api/workspaces/current/tools/workflow",
            "mcp": "/console/api/workspaces/current/tools/mcp",
        }
        endpoint = endpoint_map.get(kind)
        if endpoint is None:
            return (
                ProbeResult(
                    name="dify.tools",
                    status=ProbeStatus.ERROR,
                    detail=f"Unsupported tool kind: {kind}",
                ),
                [],
            )

        try:
            response = self._client.get(endpoint, headers=self._token_headers())
        except Exception as exc:
            return (
                ProbeResult(
                    name="dify.tools",
                    status=ProbeStatus.ERROR,
                    detail=f"Tool list fetch failed for {kind}: {exc}",
                    metadata={"kind": kind},
                ),
                [],
            )

        if response.status_code >= 400:
            return (
                ProbeResult(
                    name="dify.tools",
                    status=ProbeStatus.ERROR,
                    detail=f"Tool list fetch failed for {kind} with {response.status_code}: {response.text[:300]}",
                    metadata={"kind": kind},
                ),
                [],
            )

        items = self._extract_list_payload(self._safe_payload(response))
        return (
            ProbeResult(
                name="dify.tools",
                status=ProbeStatus.OK,
                detail=f"Fetched {kind} tools.",
                metadata={"kind": kind, "count": len(items)},
            ),
            items,
        )

    def list_datasource_plugins(self) -> tuple[ProbeResult, list[dict[str, Any]]]:
        endpoint = "/console/api/rag/pipelines/datasource-plugins"
        try:
            response = self._client.get(endpoint, headers=self._token_headers())
        except Exception as exc:
            return (
                ProbeResult(
                    name="dify.datasource_plugins",
                    status=ProbeStatus.ERROR,
                    detail=f"Datasource plugin fetch failed: {exc}",
                ),
                [],
            )

        if response.status_code >= 400:
            return (
                ProbeResult(
                    name="dify.datasource_plugins",
                    status=ProbeStatus.ERROR,
                    detail=f"Datasource plugin fetch failed with {response.status_code}: {response.text[:300]}",
                ),
                [],
            )

        items = self._extract_list_payload(self._safe_payload(response))
        return (
            ProbeResult(
                name="dify.datasource_plugins",
                status=ProbeStatus.OK,
                detail="Fetched datasource plugins.",
                metadata={"count": len(items)},
            ),
            items,
        )

    def upload_dataset_file(self, file_path: Path) -> tuple[ProbeResult, dict[str, Any] | None]:
        mime_type = mimetypes.guess_type(file_path.name)[0] or "text/plain"
        try:
            with file_path.open("rb") as handle:
                response = self._client.post(
                    "/console/api/files/upload",
                    headers=self._token_headers(),
                    data={"source": "datasets"},
                    files={"file": (file_path.name, handle, mime_type)},
                )
        except Exception as exc:
            return (
                ProbeResult(
                    name="dify.upload_dataset_file",
                    status=ProbeStatus.ERROR,
                    detail=f"Dataset file upload failed: {exc}",
                ),
                None,
            )

        if response.status_code >= 400:
            return (
                ProbeResult(
                    name="dify.upload_dataset_file",
                    status=ProbeStatus.ERROR,
                    detail=f"Dataset file upload failed with {response.status_code}: {response.text[:300]}",
                ),
                None,
            )

        data = self._safe_json(response)
        return (
            ProbeResult(
                name="dify.upload_dataset_file",
                status=ProbeStatus.OK,
                detail=f"Uploaded dataset file {file_path.name}",
                metadata={"file_name": file_path.name},
            ),
            data,
        )

    def upload_workflow_runtime_file(
        self,
        *,
        app_token: str,
        user: str,
        file_path: Path,
    ) -> tuple[ProbeResult, dict[str, Any] | None]:
        mime_type = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
        normalized_user = normalize_workflow_user_id(user, purpose="workflow-file-upload")
        try:
            with file_path.open("rb") as handle:
                response = self._client.post(
                    "/v1/files/upload",
                    headers={"Authorization": f"Bearer {app_token}"},
                    data={"user": normalized_user},
                    files={"file": (file_path.name, handle, mime_type)},
                )
        except Exception as exc:
            return (
                ProbeResult(
                    name="dify.upload_workflow_runtime_file",
                    status=ProbeStatus.ERROR,
                    detail=f"Workflow runtime file upload failed: {exc}",
                ),
                None,
            )

        if response.status_code >= 400:
            return (
                ProbeResult(
                    name="dify.upload_workflow_runtime_file",
                    status=ProbeStatus.ERROR,
                    detail=f"Workflow runtime file upload failed with {response.status_code}: {response.text[:300]}",
                ),
                None,
            )

        data = self._safe_json(response)
        return (
            ProbeResult(
                name="dify.upload_workflow_runtime_file",
                status=ProbeStatus.OK,
                detail=f"Uploaded workflow runtime file {file_path.name}",
                metadata={"file_name": file_path.name},
            ),
            data,
        )

    def initialize_dataset_from_upload(
        self,
        *,
        upload_file_id: str,
        indexing_technique: str,
        process_rule: dict[str, Any],
        retrieval_model: dict[str, Any],
        doc_form: str = "text_model",
        doc_language: str = "English",
        embedding_model: str | None = None,
        embedding_model_provider: str | None = None,
    ) -> tuple[ProbeResult, dict[str, Any] | None]:
        payload: dict[str, Any] = {
            "indexing_technique": indexing_technique,
            "process_rule": process_rule,
            "doc_form": doc_form,
            "doc_language": doc_language,
            "retrieval_model": retrieval_model,
            "data_source": {
                "type": "upload_file",
                "info_list": {
                    "data_source_type": "upload_file",
                    "file_info_list": {
                        "file_ids": [upload_file_id],
                    },
                },
            },
        }
        if embedding_model:
            payload["embedding_model"] = embedding_model
        if embedding_model_provider:
            payload["embedding_model_provider"] = embedding_model_provider

        try:
            response = self._client.post(
                "/console/api/datasets/init",
                headers={**self._token_headers(), "Content-Type": "application/json"},
                json=payload,
            )
        except Exception as exc:
            return (
                ProbeResult(
                    name="dify.init_dataset",
                    status=ProbeStatus.ERROR,
                    detail=f"Dataset initialization failed: {exc}",
                ),
                None,
            )

        if response.status_code >= 400:
            return (
                ProbeResult(
                    name="dify.init_dataset",
                    status=ProbeStatus.ERROR,
                    detail=f"Dataset initialization failed with {response.status_code}: {response.text[:300]}",
                ),
                None,
            )

        data = self._safe_json(response)
        return (
            ProbeResult(
                name="dify.init_dataset",
                status=ProbeStatus.OK,
                detail="Initialized dataset from uploaded file.",
                metadata={"upload_file_id": upload_file_id},
            ),
            data,
        )

    def get_document_indexing_status(
        self,
        *,
        dataset_id: str,
        document_id: str,
    ) -> tuple[ProbeResult, dict[str, Any] | None]:
        endpoint = f"/console/api/datasets/{dataset_id}/documents/{document_id}/indexing-status"
        try:
            response = self._client.get(endpoint, headers=self._token_headers())
        except Exception as exc:
            return (
                ProbeResult(
                    name="dify.document_indexing_status",
                    status=ProbeStatus.ERROR,
                    detail=f"Document indexing status fetch failed: {exc}",
                ),
                None,
            )

        if response.status_code >= 400:
            return (
                ProbeResult(
                    name="dify.document_indexing_status",
                    status=ProbeStatus.ERROR,
                    detail=f"Document indexing status fetch failed with {response.status_code}: {response.text[:300]}",
                ),
                None,
            )

        data = self._safe_json(response)
        return (
            ProbeResult(
                name="dify.document_indexing_status",
                status=ProbeStatus.OK,
                detail=f"Fetched indexing status for document {document_id}",
                metadata={"dataset_id": dataset_id, "document_id": document_id},
            ),
            data,
        )

    def hit_test_dataset(
        self,
        *,
        dataset_id: str,
        query: str,
        retrieval_model: dict[str, Any],
    ) -> tuple[ProbeResult, dict[str, Any] | None]:
        endpoint = f"/console/api/datasets/{dataset_id}/hit-testing"
        try:
            response = self._client.post(
                endpoint,
                headers={**self._token_headers(), "Content-Type": "application/json"},
                json={"query": query, "retrieval_model": retrieval_model},
            )
        except Exception as exc:
            return (
                ProbeResult(
                    name="dify.dataset_hit_testing",
                    status=ProbeStatus.ERROR,
                    detail=f"Dataset hit testing failed: {exc}",
                ),
                None,
            )

        if response.status_code >= 400:
            return (
                ProbeResult(
                    name="dify.dataset_hit_testing",
                    status=ProbeStatus.ERROR,
                    detail=f"Dataset hit testing failed with {response.status_code}: {response.text[:300]}",
                ),
                None,
            )

        data = self._safe_json(response)
        return (
            ProbeResult(
                name="dify.dataset_hit_testing",
                status=ProbeStatus.OK,
                detail=f"Hit testing completed for dataset {dataset_id}",
                metadata={"dataset_id": dataset_id},
            ),
            data,
        )

    def set_dataset_api_status(self, dataset_id: str, *, enabled: bool) -> ProbeResult:
        status = "enable" if enabled else "disable"
        try:
            response = self._client.post(
                f"/console/api/datasets/{dataset_id}/api-keys/{status}",
                headers=self._token_headers(),
            )
        except Exception as exc:
            return ProbeResult(
                name="dify.set_dataset_api_status",
                status=ProbeStatus.ERROR,
                detail=f"Dataset API status update failed: {exc}",
                metadata={"dataset_id": dataset_id, "enabled": enabled},
            )

        if response.status_code >= 400:
            return ProbeResult(
                name="dify.set_dataset_api_status",
                status=ProbeStatus.ERROR,
                detail=f"Dataset API status update failed with {response.status_code}: {response.text[:300]}",
                metadata={"dataset_id": dataset_id, "enabled": enabled},
            )

        return ProbeResult(
            name="dify.set_dataset_api_status",
            status=ProbeStatus.OK,
            detail=f"Dataset API {'enabled' if enabled else 'disabled'} for {dataset_id}",
            metadata={"dataset_id": dataset_id, "enabled": enabled},
        )

    def list_dataset_api_keys(self) -> tuple[ProbeResult, list[dict[str, Any]]]:
        try:
            response = self._client.get(
                "/console/api/datasets/api-keys",
                headers=self._token_headers(),
            )
        except Exception as exc:
            return (
                ProbeResult(
                    name="dify.list_dataset_api_keys",
                    status=ProbeStatus.ERROR,
                    detail=f"Dataset API key list failed: {exc}",
                ),
                [],
            )

        if response.status_code >= 400:
            return (
                ProbeResult(
                    name="dify.list_dataset_api_keys",
                    status=ProbeStatus.ERROR,
                    detail=f"Dataset API key list failed with {response.status_code}: {response.text[:300]}",
                ),
                [],
            )

        items = self._extract_list_payload(self._safe_payload(response))
        return (
            ProbeResult(
                name="dify.list_dataset_api_keys",
                status=ProbeStatus.OK,
                detail="Fetched dataset API keys.",
                metadata={"count": len(items)},
            ),
            items,
        )

    def create_dataset_api_key(self) -> tuple[ProbeResult, dict[str, Any] | None]:
        try:
            response = self._client.post(
                "/console/api/datasets/api-keys",
                headers=self._token_headers(),
            )
        except Exception as exc:
            return (
                ProbeResult(
                    name="dify.create_dataset_api_key",
                    status=ProbeStatus.ERROR,
                    detail=f"Dataset API key creation failed: {exc}",
                ),
                None,
            )

        if response.status_code >= 400:
            return (
                ProbeResult(
                    name="dify.create_dataset_api_key",
                    status=ProbeStatus.ERROR,
                    detail=f"Dataset API key creation failed with {response.status_code}: {response.text[:300]}",
                ),
                None,
            )

        data = self._safe_json(response)
        return (
            ProbeResult(
                name="dify.create_dataset_api_key",
                status=ProbeStatus.OK,
                detail="Created dataset API key.",
                metadata={"api_key_id": data.get("id")},
            ),
            data,
        )

    def ensure_dataset_api_key(self) -> tuple[ProbeResult, dict[str, Any] | None]:
        list_probe, items = self.list_dataset_api_keys()
        if list_probe.status != ProbeStatus.ERROR:
            for item in items:
                token = item.get("token")
                if isinstance(token, str) and token.strip() and "*" not in token:
                    return (
                        ProbeResult(
                            name="dify.ensure_dataset_api_key",
                            status=ProbeStatus.OK,
                            detail="Reusing existing dataset API key.",
                            metadata={"api_key_id": item.get("id")},
                        ),
                        item,
                    )

        create_probe, payload = self.create_dataset_api_key()
        if create_probe.status == ProbeStatus.ERROR or payload is None:
            return create_probe, None

        return (
            ProbeResult(
                name="dify.ensure_dataset_api_key",
                status=ProbeStatus.OK,
                detail="Created dataset API key for workflow use.",
                metadata={"api_key_id": payload.get("id")},
            ),
            payload,
        )

    def delete_dataset(self, dataset_id: str) -> ProbeResult:
        endpoints = (
            ("DELETE", f"/console/api/datasets/{dataset_id}"),
            ("POST", f"/console/api/datasets/{dataset_id}/delete"),
        )

        last_error = "No deletion endpoint succeeded."
        for method, endpoint in endpoints:
            try:
                response = self._client.request(
                    method,
                    endpoint,
                    headers=self._token_headers(),
                )
            except Exception as exc:
                last_error = str(exc)
                continue

            if response.status_code in {200, 204}:
                return ProbeResult(
                    name="dify.delete_dataset",
                    status=ProbeStatus.OK,
                    detail=f"Deleted dataset {dataset_id} via {endpoint}",
                    metadata={"endpoint": endpoint, "method": method, "dataset_id": dataset_id},
                )

            last_error = f"{endpoint} -> {response.status_code}: {response.text[:300]}"

        return ProbeResult(
            name="dify.delete_dataset",
            status=ProbeStatus.ERROR,
            detail=f"Dataset deletion failed for {dataset_id}: {last_error}",
            metadata={"dataset_id": dataset_id},
        )

    def service_api_base_url(self) -> str:
        return f"{self._settings.workflow_service_api_base_url}/v1"

    def normalize_workflow_runtime_url(self, url: str) -> str:
        normalized_url = str(url).strip()
        if not normalized_url or not self._workflow_runs_inside_local_docker():
            return normalized_url

        try:
            parsed = urlsplit(normalized_url)
        except ValueError:
            return normalized_url

        if parsed.scheme not in {"http", "https"}:
            return normalized_url

        hostname = (parsed.hostname or "").strip().lower()
        if hostname not in LOCAL_DIFY_HOSTS:
            return normalized_url

        host_alias = str(self._settings.dify_workflow_host_alias or "").strip()
        if not host_alias:
            return normalized_url

        try:
            return urlunsplit(parsed._replace(netloc=self._replace_netloc_host(parsed, host_alias)))
        except ValueError:
            return normalized_url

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

    def create_app_api_key(self, app_id: str) -> tuple[ProbeResult, dict[str, Any] | None]:
        try:
            response = self._client.post(
                f"/console/api/apps/{app_id}/api-keys",
                headers=self._token_headers(),
            )
        except Exception as exc:
            return (
                ProbeResult(
                    name="dify.create_app_api_key",
                    status=ProbeStatus.ERROR,
                    detail=f"App API key creation failed: {exc}",
                ),
                None,
            )

        if response.status_code >= 400:
            return (
                ProbeResult(
                    name="dify.create_app_api_key",
                    status=ProbeStatus.ERROR,
                    detail=f"App API key creation failed with {response.status_code}: {response.text[:300]}",
                ),
                None,
            )

        data = self._safe_json(response)
        return (
            ProbeResult(
                name="dify.create_app_api_key",
                status=ProbeStatus.OK,
                detail=f"Created app API key for app {app_id}",
                metadata={"api_key_id": data.get("id")},
            ),
            data,
        )

    def delete_app(self, app_id: str) -> ProbeResult:
        endpoints = (
            ("DELETE", f"/console/api/apps/{app_id}"),
            ("POST", f"/console/api/apps/{app_id}/delete"),
        )

        last_error = "No deletion endpoint succeeded."
        for method, endpoint in endpoints:
            try:
                response = self._client.request(
                    method,
                    endpoint,
                    headers=self._token_headers(),
                )
            except Exception as exc:
                last_error = str(exc)
                continue

            if response.status_code in {200, 204}:
                return ProbeResult(
                    name="dify.delete_app",
                    status=ProbeStatus.OK,
                    detail=f"Deleted app {app_id} via {endpoint}",
                    metadata={"endpoint": endpoint, "method": method},
                )

            last_error = f"{endpoint} -> {response.status_code}: {response.text[:300]}"

        return ProbeResult(
            name="dify.delete_app",
            status=ProbeStatus.ERROR,
            detail=f"App deletion failed for {app_id}: {last_error}",
        )

    def delete_app_api_key(self, app_id: str, api_key_id: str) -> ProbeResult:
        try:
            response = self._client.delete(
                f"/console/api/apps/{app_id}/api-keys/{api_key_id}",
                headers=self._token_headers(),
            )
        except Exception as exc:
            return ProbeResult(
                name="dify.delete_app_api_key",
                status=ProbeStatus.ERROR,
                detail=f"App API key deletion failed: {exc}",
            )

        if response.status_code >= 400:
            return ProbeResult(
                name="dify.delete_app_api_key",
                status=ProbeStatus.WARN,
                detail=f"App API key deletion returned {response.status_code}: {response.text[:300]}",
            )

        return ProbeResult(
            name="dify.delete_app_api_key",
            status=ProbeStatus.OK,
            detail=f"Deleted app API key {api_key_id}",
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
        current_event_name = ""
        try:
            with self._client.stream(
                "POST",
                f"/console/api/apps/{app_id}/workflows/draft/run",
                headers=self._token_headers(),
                json={"inputs": inputs, "files": files or []},
                timeout=self._settings.dify_workflow_run_timeout_seconds,
            ) as response:
                if response.status_code >= 400:
                    response.read()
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
                        current_event_name = line.removeprefix("event: ").strip()
                        events.append({"event": current_event_name})
                        continue
                    if not line.startswith("data: "):
                        continue
                    raw = line.removeprefix("data: ").strip()
                    try:
                        payload = json.loads(raw)
                    except Exception:
                        payload = {"event": current_event_name or "raw", "raw": raw}
                    else:
                        if isinstance(payload, dict) and current_event_name and "event" not in payload:
                            payload = {"event": current_event_name, **payload}
                    events.append(payload)
                    if isinstance(payload, dict) and payload.get("event") == "workflow_finished":
                        break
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

    def run_published_workflow(
        self,
        *,
        app_token: str,
        inputs: dict[str, Any],
        user: str,
        files: list[dict[str, Any]] | None = None,
    ) -> tuple[ProbeResult, dict[str, Any] | None]:
        try:
            response = self._client.post(
                "/v1/workflows/run",
                headers={"Authorization": f"Bearer {app_token}"},
                json={
                    "inputs": inputs,
                    "files": files or [],
                    "response_mode": "blocking",
                    "user": user,
                },
                timeout=self._settings.dify_workflow_run_timeout_seconds,
            )
        except Exception as exc:
            return (
                ProbeResult(
                    name="dify.run_published_workflow",
                    status=ProbeStatus.ERROR,
                    detail=f"Published workflow run failed: {exc}",
                ),
                None,
            )

        if response.status_code >= 400:
            return (
                ProbeResult(
                    name="dify.run_published_workflow",
                    status=ProbeStatus.ERROR,
                    detail=f"Published workflow run failed with {response.status_code}: {response.text[:300]}",
                ),
                None,
            )

        data = self._safe_json(response)
        run_data = data.get("data") if isinstance(data.get("data"), dict) else {}
        status = run_data.get("status") if isinstance(run_data, dict) else None
        if not isinstance(status, str) or not status.strip():
            status = "unknown"

        return (
            ProbeResult(
                name="dify.run_published_workflow",
                status=ProbeStatus.OK if status == "succeeded" else ProbeStatus.WARN,
                detail=f"Published workflow run finished with status {status}",
                metadata={
                    "workflow_run_id": data.get("workflow_run_id"),
                    "task_id": data.get("task_id"),
                },
            ),
            data,
        )

    def _probe_profile_with_token(self) -> ProbeResult:
        try:
            response = self._client.get(
                "/console/api/account/profile",
                headers=self._token_headers(),
                timeout=self._settings.dify_login_timeout_seconds,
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
    def _safe_payload(response: httpx.Response) -> Any:
        try:
            return response.json()
        except Exception:
            return {}

    @staticmethod
    def _extract_list_payload(payload: Any) -> list[dict[str, Any]]:
        if isinstance(payload, list):
            return [item for item in payload if isinstance(item, dict)]

        if isinstance(payload, dict):
            data = payload.get("data")
            if isinstance(data, list):
                return [item for item in data if isinstance(item, dict)]

        return []

    @staticmethod
    def _nested_lookup(data: dict[str, Any], *keys: str) -> Any:
        current: Any = data
        for key in keys:
            if not isinstance(current, dict):
                return None
            current = current.get(key)
        return current

    def _workflow_runs_inside_local_docker(self) -> bool:
        parsed = urlsplit(self._settings.dify_base_url)
        return (parsed.hostname or "").strip().lower() in LOCAL_DIFY_HOSTS

    @staticmethod
    def _replace_netloc_host(parsed: Any, host_alias: str) -> str:
        userinfo = ""
        if parsed.username is not None:
            userinfo = quote(parsed.username, safe="")
            if parsed.password is not None:
                userinfo = f"{userinfo}:{quote(parsed.password, safe='')}"
            userinfo = f"{userinfo}@"

        normalized_alias = host_alias.strip()
        if ":" in normalized_alias and not normalized_alias.startswith("["):
            normalized_alias = f"[{normalized_alias}]"

        port = f":{parsed.port}" if parsed.port is not None else ""
        return f"{userinfo}{normalized_alias}{port}"
