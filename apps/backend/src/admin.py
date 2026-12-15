from secrets import compare_digest, token_urlsafe

from fastapi import FastAPI, Request
from sqladmin import Admin, ModelView
from sqladmin.authentication import AuthenticationBackend

from core.models import Deadline, OwnerSubjects, WeekSchedule, db_helper
from core.models.user import User
from settings.config import settings
from settings.core import AdminConfig


class UserAdmin(ModelView, model=User):
    column_list = (
        User.id,
        User.tg_uid,
        User.group,
        User.reminder_enabled,
        User.reminder_time,
        User.fio,
    )
    column_searchable_list = (User.tg_uid, User.fio)
    column_sortable_list = (User.id, User.tg_uid)


class DeadlineAdmin(ModelView, model=Deadline):
    column_list = (
        Deadline.id,
        Deadline.group,
        Deadline.date,
        Deadline.subject,
        Deadline.description,
    )
    column_searchable_list = (Deadline.group, Deadline.subject)
    column_sortable_list = (Deadline.id, Deadline.date, Deadline.group)


class WeekScheduleAdmin(ModelView, model=WeekSchedule):
    name_plural = "Week schedules"
    column_list = (
        WeekSchedule.id,
        WeekSchedule.owner,
        WeekSchedule.kind,
        WeekSchedule.week_start,
        WeekSchedule.updated_at,
    )
    column_details_list = (
        WeekSchedule.id,
        WeekSchedule.owner,
        WeekSchedule.kind,
        WeekSchedule.week_start,
        WeekSchedule.updated_at,
        WeekSchedule.lessons,
    )
    column_searchable_list = (WeekSchedule.owner,)
    column_sortable_list = (
        WeekSchedule.week_start,
        WeekSchedule.updated_at,
        WeekSchedule.owner,
    )
    column_default_sort = (WeekSchedule.week_start, True)
    can_create = False
    can_edit = False


class OwnerSubjectsAdmin(ModelView, model=OwnerSubjects):
    name_plural = "Owner subjects"
    column_list = (
        OwnerSubjects.id,
        OwnerSubjects.owner,
        OwnerSubjects.subjects,
        OwnerSubjects.updated_at,
    )
    column_searchable_list = (OwnerSubjects.owner,)
    column_sortable_list = (OwnerSubjects.owner, OwnerSubjects.updated_at)
    column_default_sort = (OwnerSubjects.updated_at, True)
    can_create = False
    can_edit = False


class AdminAuth(AuthenticationBackend):
    def __init__(self, config: AdminConfig) -> None:
        if (
            not config.username.strip()
            or not config.password.get_secret_value().strip()
        ):
            raise ValueError(
                "Set APP__CORE__ADMIN__USERNAME and APP__CORE__ADMIN__PASSWORD"
            )
        super().__init__(
            secret_key=token_urlsafe(32),
            session_cookie="polytech_admin",
            path="/admin",
            max_age=3600,
            same_site="strict",
            https_only=True,
        )
        self.config = config

    async def login(self, request: Request) -> bool:
        form = await request.form()
        username = form.get("username")
        password = form.get("password")
        if not isinstance(username, str) or not isinstance(password, str):
            return False
        valid_user = compare_digest(username.encode(), self.config.username.encode())
        valid_password = compare_digest(
            password.encode(), self.config.password.get_secret_value().encode()
        )
        if not (valid_user and valid_password):
            return False
        request.session.clear()
        request.session["user_id"] = self.config.username
        return True

    async def logout(self, request: Request) -> bool:
        request.session.clear()
        return True

    async def authenticate(self, request: Request) -> bool:
        return request.session.get("user_id") == self.config.username


def create_app() -> FastAPI:
    app = FastAPI(openapi_url=None)
    admin = Admin(
        app,
        db_helper.engine,
        title="Polytech Plan",
        authentication_backend=AdminAuth(settings.core.admin),
    )
    admin.add_view(WeekScheduleAdmin)
    admin.add_view(UserAdmin)
    admin.add_view(OwnerSubjectsAdmin)
    admin.add_view(DeadlineAdmin)
    return app
