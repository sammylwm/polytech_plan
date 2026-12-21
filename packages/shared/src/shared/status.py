from http import HTTPStatus

from .lib import AppHTTPException

MCP_TOKEN_INVALID = AppHTTPException(
    status_code=HTTPStatus.UNAUTHORIZED,
    detail="Недействительный MCP-токен",
    name="MCP_TOKEN_INVALID",
    headers={"WWW-Authenticate": "Bearer"},
)

MCP_TOKEN_ALREADY_EXISTS = AppHTTPException(
    status_code=HTTPStatus.CONFLICT,
    detail="У пользователя уже есть MCP-токен",
    name="MCP_TOKEN_ALREADY_EXISTS",
)

MCP_TOKEN_NOT_FOUND = AppHTTPException(
    status_code=HTTPStatus.NOT_FOUND,
    detail="У пользователя нет MCP-токена",
    name="MCP_TOKEN_NOT_FOUND",
)

FIO_NOT_FOUND = AppHTTPException(
    status_code=HTTPStatus.NOT_FOUND,
    detail="Фамилия не найдена",
    name="FIO_NOT_FOUND",
)

GROUP_NOT_FOUND = AppHTTPException(
    status_code=HTTPStatus.NOT_FOUND,
    detail="Группа не найдена",
    name="GROUP_NOT_FOUND",
)

INVALID_CREDENTIALS = AppHTTPException(
    status_code=HTTPStatus.UNAUTHORIZED,
    detail="Неверный логин или пароль",
    name="INVALID_CREDENTIALS",
)

LOGIN_NOT_FOUND = AppHTTPException(
    status_code=HTTPStatus.GONE,
    detail="Ссылка для входа устарела. Запроси новую в боте",
    name="LOGIN_NOT_FOUND",
)

INIT_DATA_INVALID = AppHTTPException(
    status_code=HTTPStatus.FORBIDDEN,
    detail="Открой ссылку кнопкой из бота в своём Telegram",
    name="INIT_DATA_INVALID",
)

TOO_MANY_ATTEMPTS = AppHTTPException(
    status_code=HTTPStatus.TOO_MANY_REQUESTS,
    detail="Слишком много попыток. Запроси новую ссылку в боте",
    name="TOO_MANY_ATTEMPTS",
)

LK_UNAVAILABLE = AppHTTPException(
    status_code=HTTPStatus.BAD_GATEWAY,
    detail="Личный кабинет не отвечает, попробуй позже",
    name="LK_UNAVAILABLE",
)

GUEST_FORBIDDEN = AppHTTPException(
    status_code=HTTPStatus.FORBIDDEN,
    detail="Гостям доступен только просмотр дедлайнов. Для управления войди через /login.",
    name="GUEST_FORBIDDEN",
)

BOT_FORBIDDEN = AppHTTPException(
    status_code=HTTPStatus.FORBIDDEN,
    detail="Неверный секрет бота",
    name="BOT_FORBIDDEN",
)

END_AFTER_START = AppHTTPException(
    status_code=HTTPStatus.UNPROCESSABLE_CONTENT,
    detail="end should be >= start",
    name="END_AFTER_START",
)

DEADLINE_GROUP_REQUIRED = AppHTTPException(
    status_code=HTTPStatus.UNPROCESSABLE_CONTENT,
    detail="Укажите одну группу в формате 221-361 или 221-3610.",
    name="DEADLINE_GROUP_REQUIRED",
)

SUBJECT_REQUIRED = AppHTTPException(
    status_code=HTTPStatus.UNPROCESSABLE_CONTENT,
    detail="Не удалось определить предмет. По какому предмету этот дедлайн?",
    name="SUBJECT_REQUIRED",
)

SUBJECT_NOT_FOUND = AppHTTPException(
    status_code=HTTPStatus.NOT_FOUND,
    detail="Предмет не найден в расписании",
    name="SUBJECT_NOT_FOUND",
)

DEADLINE_NOT_FOUND = AppHTTPException(
    status_code=HTTPStatus.NOT_FOUND,
    detail="Дедлайн не найден",
    name="DEADLINE_NOT_FOUND",
)

DATE_OR_TASK_REQUIRED = AppHTTPException(
    status_code=HTTPStatus.UNPROCESSABLE_CONTENT,
    detail="Не удалось определить дату или задание. Укажи их в тексте дедлайна.",
    name="DATE_OR_TASK_REQUIRED",
)

AI_NOT_CONFIGURED = AppHTTPException(
    status_code=HTTPStatus.SERVICE_UNAVAILABLE,
    detail="AI-сервис не настроен",
    name="AI_NOT_CONFIGURED",
)

AI_UNAVAILABLE = AppHTTPException(
    status_code=HTTPStatus.BAD_GATEWAY,
    detail="AI-сервис недоступен",
    name="AI_UNAVAILABLE",
)

INVALID_AI_RESPONSE = AppHTTPException(
    status_code=HTTPStatus.BAD_GATEWAY,
    detail="AI-сервис вернул некорректный ответ",
    name="INVALID_AI_RESPONSE",
)

LESSON_REQUIRES_DATE = AppHTTPException(
    status_code=HTTPStatus.UNPROCESSABLE_CONTENT,
    detail="Lesson requires a date or weekday",
    name="LESSON_REQUIRES_DATE",
)

TEACHER_NOT_FOUND = AppHTTPException(
    status_code=HTTPStatus.NOT_FOUND,
    detail="Преподаватель не найден",
    name="TEACHER_NOT_FOUND",
)

SCHEDULE_NOT_READY = AppHTTPException(
    status_code=HTTPStatus.NOT_FOUND,
    detail="Расписание для группы ещё не опубликовано",
    name="SCHEDULE_NOT_READY",
)

UPSTREAM_UNAVAILABLE = AppHTTPException(
    status_code=HTTPStatus.BAD_GATEWAY,
    detail="Сервис расписания недоступен",
    name="UPSTREAM_UNAVAILABLE",
)

INVALID_SCHEDULE = AppHTTPException(
    status_code=HTTPStatus.BAD_GATEWAY,
    detail="Сервис расписания вернул некорректные данные",
    name="INVALID_SCHEDULE",
)

USER_ALREADY_EXISTS = AppHTTPException(
    status_code=HTTPStatus.CONFLICT,
    detail="user already exists",
    name="USER_ALREADY_EXISTS",
)

USER_NOT_FOUND = AppHTTPException(
    status_code=HTTPStatus.NOT_FOUND,
    detail="user not found",
    name="USER_NOT_FOUND",
)

ALL_ERRORS: tuple[AppHTTPException, ...] = (
    FIO_NOT_FOUND,
    GROUP_NOT_FOUND,
    INVALID_CREDENTIALS,
    LOGIN_NOT_FOUND,
    INIT_DATA_INVALID,
    TOO_MANY_ATTEMPTS,
    LK_UNAVAILABLE,
    BOT_FORBIDDEN,
    GUEST_FORBIDDEN,
    END_AFTER_START,
    DEADLINE_GROUP_REQUIRED,
    SUBJECT_REQUIRED,
    SUBJECT_NOT_FOUND,
    DEADLINE_NOT_FOUND,
    DATE_OR_TASK_REQUIRED,
    AI_NOT_CONFIGURED,
    AI_UNAVAILABLE,
    INVALID_AI_RESPONSE,
    LESSON_REQUIRES_DATE,
    TEACHER_NOT_FOUND,
    SCHEDULE_NOT_READY,
    UPSTREAM_UNAVAILABLE,
    INVALID_SCHEDULE,
    MCP_TOKEN_INVALID,
    MCP_TOKEN_ALREADY_EXISTS,
    MCP_TOKEN_NOT_FOUND,
    USER_ALREADY_EXISTS,
    USER_NOT_FOUND,
)

ERRORS_BY_NAME: dict[str, AppHTTPException] = {
    error.name: error for error in ALL_ERRORS
}
