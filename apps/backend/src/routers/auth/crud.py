import httpx
from bs4 import BeautifulSoup
from shared.schemas.auth import AuthResponse
from shared.schemas.user import GuestRequest
from shared.status import (
    FIO_NOT_FOUND,
    GROUP_NOT_FOUND,
    INVALID_CREDENTIALS,
    USER_ALREADY_EXISTS,
)
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from core.models import User
from lib.options import options

BASE_URL = "https://old-e.mospolytech.ru/index.php"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
}


async def check_login_with_passord_crud(login: str, password: str) -> AuthResponse:
    async with httpx.AsyncClient(
        headers=HEADERS, follow_redirects=True, timeout=15.0
    ) as client:
        init_resp = await client.get(BASE_URL)
        init_resp.raise_for_status()

        payload = {"ulogin": login, "upassword": password, "auth_action": "userlogin"}

        auth_resp = await client.post(BASE_URL, data=payload)
        auth_resp.raise_for_status()

        if (
            "Неверный логин" in auth_resp.text
            or "Вход в личный кабинет" in auth_resp.text
        ):
            raise INVALID_CREDENTIALS

        resp = await client.get(BASE_URL)
        resp.raise_for_status()

        soup = BeautifulSoup(resp.text, "html.parser")
        full_name = soup.find("h4", style="font-size:20px;")
        if full_name is None:
            raise FIO_NOT_FOUND

        group_link = soup.find("a", href="?p=group", title="Посмотреть одногруппников")
        if group_link is None:
            value = options.get(full_name.get_text())
            if value is None:
                raise GROUP_NOT_FOUND
            group_link = value
        else:
            group_link = group_link.get_text(strip=True)

        return AuthResponse(fio=full_name.get_text(), group=group_link)


async def login_guest(db: AsyncSession, data: GuestRequest) -> User:
    stmt = insert(User).values(
        tg_uid=data.tg_uid, group=data.group, fio="Гость", is_guest=True
    )
    user = await db.scalar(
        stmt.on_conflict_do_update(
            index_elements=[User.tg_uid],
            set_={"group": data.group},
            where=User.is_guest.is_(True),
        ).returning(User)
    )
    if user is None:
        raise USER_ALREADY_EXISTS
    await db.commit()
    return user
