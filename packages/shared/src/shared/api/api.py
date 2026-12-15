from typing import Any

import httpx
from pydantic import BaseModel


class ApiError(Exception):
    def __init__(self, status_code: int, detail: str, name: str | None = None) -> None:
        self.status_code = status_code
        self.detail = detail
        self.name = name
        super().__init__(f"API error {status_code}: {detail}")


class AppApiError(ApiError):
    """Ошибка из каталога AppHTTPException, name пришёл с сервера."""


class ApiClient:
    def __init__(
        self, base_url: str, client: httpx.AsyncClient, prefix: str = "/api"
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.prefix = "/" + prefix.strip("/")
        self._client = client

    async def request(self, method: str, path: str, **kwargs) -> dict:
        url = f"{self.base_url}{self.prefix}/{path.lstrip('/')}"
        response = await self._client.request(method, url, **kwargs)

        if 300 <= response.status_code < 400:
            raise ApiError(
                response.status_code,
                f"redirect to {response.headers.get('location')}",
            )

        if response.status_code >= 400:
            try:
                payload = response.json()
            except ValueError:
                payload = {}

            detail = payload.get("detail", response.text)
            if not isinstance(detail, str):
                detail = "Некорректные данные запроса"

            name = payload.get("name")
            if name:
                raise AppApiError(response.status_code, detail, name)
            raise ApiError(response.status_code, detail)

        if response.status_code == 204 or not response.content:
            return {}

        return response.json()


class BaseApi:
    prefix: str = ""

    def __init__(self, api: ApiClient) -> None:
        self._api = api

    async def request(
        self,
        method: str,
        path: str,
        *,
        response_model: type[BaseModel] | None = None,
        tg_uid: int | None = None,
        headers: dict[str, str] | None = None,
        json_exclude_unset: bool = False,
        json_exclude_none: bool = False,
        **kwargs,
    ) -> Any:
        body = kwargs.get("json")
        if isinstance(body, BaseModel):
            kwargs["json"] = body.model_dump(
                mode="json",
                exclude_unset=json_exclude_unset,
                exclude_none=json_exclude_none,
            )

        params_body = kwargs.get("params")
        if isinstance(params_body, BaseModel):
            kwargs["params"] = params_body.model_dump(mode="json", exclude_none=True)

        if tg_uid is not None:
            params = dict(kwargs.get("params") or {})
            params["tg_uid"] = tg_uid
            kwargs["params"] = params

        full_path = (
            f"{self.prefix.rstrip('/')}/{path.lstrip('/')}" if self.prefix else path
        )
        data = await self._api.request(method, full_path, headers=headers, **kwargs)
        return response_model.model_validate(data) if response_model else data
