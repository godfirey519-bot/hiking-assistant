import re

from pydantic import BaseModel, field_validator
from datetime import datetime

# 邮箱格式校验（不引入额外依赖）：本地部分@域名，域名至少含一个点且 TLD>=2 字母
_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}$")


def _validate_email_str(v: str) -> str:
    v = (v or "").strip()
    if not v or len(v) > 254 or not _EMAIL_RE.match(v):
        raise ValueError("邮箱格式不正确")
    return v


class UserRegister(BaseModel):
    username: str
    email: str
    password: str

    @field_validator("email")
    @classmethod
    def _check_email(cls, v: str) -> str:
        return _validate_email_str(v)


class UserLogin(BaseModel):
    username: str
    password: str


class UserResponse(BaseModel):
    id: int
    username: str
    email: str
    avatar: str | None = None
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


class ForgotPasswordRequest(BaseModel):
    email: str

    @field_validator("email")
    @classmethod
    def _check_email(cls, v: str) -> str:
        return _validate_email_str(v)


class ForgotPasswordResponse(BaseModel):
    message: str
    reset_token: str | None = None  # 开发模式直接返回，生产走邮件


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str


class MessageResponse(BaseModel):
    message: str
