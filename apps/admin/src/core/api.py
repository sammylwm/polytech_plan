from shared.api.api import BaseApi
from shared.schemas.admin import Audience, Table


class AdminApi(BaseApi):
    prefix = "/admin"

    async def counts(self) -> dict[str, int]:
        return await self.request("GET", "counts/")

    async def rows(self, table: Table, page: int, q: str) -> dict:
        return await self.request(
            "GET", f"rows/{table}/", params={"page": page, "q": q}
        )

    async def export(self, table: Table) -> dict:
        return await self.request("GET", f"export/{table}/")

    async def restore(self, body: bytes) -> dict[str, int]:
        return await self.request("POST", "import/", content=body)

    async def audience(self) -> Audience:
        return await self.request("GET", "audience/", response_model=Audience)
