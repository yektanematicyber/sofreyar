from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.auth import (
    PASSWORD_RESET_EXPIRE_MINUTES,
    create_access_token,
    decode_access_token,
    generate_reset_token,
    hash_password,
    hash_reset_token,
    verify_password,
)
from app.database import get_db
from app.dependencies import bearer_scheme, get_current_user
from app.email_service import EmailSender, get_email_sender
from app.exceptions import (
    DatabaseException,
    EmailTakenException,
    InvalidResetTokenException,
    UnauthorizedCredentialsException,
    UsernameTakenException,
)
from app.models import PasswordResetToken, RevokedToken, User
from app.models.pantry_item import utc_now_naive
from app.rate_limiter import RateLimiter
from app.schemas.auth import (
    ForgotPasswordRequest,
    ForgotPasswordResponse,
    ForgotUsernameRequest,
    MessageResponse,
    RegisterResponse,
    ResetPasswordRequest,
    TokenResponse,
    UserLogin,
    UserRegister,
    UserResponse,
)
from app.schemas.error import error_responses

router = APIRouter(prefix="/auth", tags=["Authentication"])

login_rate_limiter = RateLimiter(times=5, seconds=60)
forgot_rate_limiter = RateLimiter(times=3, seconds=600)
forgot_username_rate_limiter = RateLimiter(times=3, seconds=600)
reset_rate_limiter = RateLimiter(times=5, seconds=300)
register_rate_limiter = RateLimiter(times=5, seconds=60)

GENERIC_PASSWORD_RESET_MESSAGE = (
    "If this email is registered, password reset instructions have been sent."
)
GENERIC_USERNAME_REMINDER_MESSAGE = (
    "If this email is registered, your username reminder has been sent."
)


@router.post(
    "/register",
    response_model=RegisterResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(register_rate_limiter)],
    responses=error_responses(
        (409, "EMAIL_TAKEN", "ایمیل قبلاً ثبت شده است."),
        (409, "USERNAME_TAKEN", "نام کاربری قبلاً انتخاب شده است."),
        (422, "INVALID_REQUEST", "داده‌های ورودی نامعتبر است."),
        (429, "RATE_LIMIT_EXCEEDED", "تعداد درخواست بیش از حد مجاز است."),
        (500, "DATABASE_ERROR", "خطای داخلی پایگاه داده."),
    ),
)
def register_user(
    data: UserRegister,
    db: Session = Depends(get_db),
):
    email = str(data.email).strip().lower()

    existing_user = db.scalar(select(User).where(func.lower(User.email) == email))
    if existing_user:
        raise EmailTakenException()

    username = data.username.lower() if data.username is not None else None
    if username is not None:
        existing_username = db.scalar(
            select(User).where(func.lower(User.username) == username)
        )
        if existing_username:
            raise UsernameTakenException()

    user = User(
        name=data.name,
        username=username,
        email=email,
        hashed_password=hash_password(data.password),
    )

    db.add(user)

    try:
        db.commit()
        db.refresh(user)
    except IntegrityError as err:
        db.rollback()
        if username is not None and db.scalar(
            select(User).where(func.lower(User.username) == username)
        ):
            raise UsernameTakenException() from err
        raise EmailTakenException() from err
    except SQLAlchemyError as err:
        db.rollback()
        raise DatabaseException() from err

    token = create_access_token(user.id, token_version=user.token_version)
    return RegisterResponse(
        id=user.id,
        name=user.name,
        username=user.username,
        email=user.email,
        created_at=user.created_at,
        access_token=token,
        token_type="bearer",
    )


@router.post(
    "/login",
    response_model=TokenResponse,
    dependencies=[Depends(login_rate_limiter)],
    responses=error_responses(
        (401, "INVALID_CREDENTIALS", "ایمیل یا رمز عبور اشتباه است."),
        (422, "INVALID_REQUEST", "داده‌های ورودی نامعتبر است."),
        (429, "RATE_LIMIT_EXCEEDED", "تعداد درخواست بیش از حد مجاز است."),
    ),
)
def login_user(
    data: UserLogin,
    db: Session = Depends(get_db),
):
    email = str(data.email).strip().lower()
    user = db.scalar(select(User).where(func.lower(User.email) == email))

    if user is None or not verify_password(data.password, user.hashed_password):
        raise UnauthorizedCredentialsException()

    token = create_access_token(user.id, token_version=user.token_version)

    return {
        "access_token": token,
        "token_type": "bearer",
    }


@router.post(
    "/logout",
    response_model=MessageResponse,
    status_code=status.HTTP_200_OK,
    responses=error_responses(
        (401, "UNAUTHORIZED", "احراز هویت نامعتبر یا منقضی شده است."),
    ),
)
def logout_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Revokes the caller's current JWT by recording its jti until expiration."""
    payload = decode_access_token(credentials.credentials)
    jti = payload.get("jti")
    exp_ts = payload.get("exp")

    if isinstance(jti, str) and jti:
        if isinstance(exp_ts, (int, float)):
            expires_at = datetime.fromtimestamp(exp_ts, tz=timezone.utc).replace(tzinfo=None)
        else:
            expires_at = utc_now_naive() + timedelta(hours=1)

        if db.get(RevokedToken, jti) is None:
            db.add(
                RevokedToken(
                    jti=jti,
                    user_id=current_user.id,
                    expires_at=expires_at,
                )
            )
            try:
                db.commit()
            except IntegrityError:
                db.rollback()

    return {"message": "Logged out successfully."}


@router.get(
    "/me",
    response_model=UserResponse,
    responses=error_responses(
        (401, "UNAUTHORIZED", "احراز هویت نامعتبر یا منقضی شده است."),
    ),
)
def read_current_user(
    current_user: User = Depends(get_current_user),
):
    return current_user


@router.post(
    "/forgot-password",
    response_model=ForgotPasswordResponse,
    dependencies=[Depends(forgot_rate_limiter)],
    responses=error_responses(
        (422, "INVALID_REQUEST", "ایمیل واردشده نامعتبر است."),
        (429, "RATE_LIMIT_EXCEEDED", "تعداد درخواست بیش از حد مجاز است."),
    ),
)
def forgot_password(
    data: ForgotPasswordRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    email_sender: EmailSender = Depends(get_email_sender),
):
    email = str(data.email).strip().lower()
    forgot_rate_limiter.check_key(f"email:{email}:/auth/forgot-password")

    user = db.scalar(select(User).where(func.lower(User.email) == email))
    if user is None:
        return {"message": GENERIC_PASSWORD_RESET_MESSAGE}

    raw_token = generate_reset_token()
    token_hash = hash_reset_token(raw_token)
    now = utc_now_naive()

    db.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=token_hash,
            expires_at=now + timedelta(minutes=PASSWORD_RESET_EXPIRE_MINUTES),
        )
    )
    db.commit()

    background_tasks.add_task(email_sender.send_password_reset_email, email, raw_token)
    return {"message": GENERIC_PASSWORD_RESET_MESSAGE}


@router.post(
    "/reset-password",
    response_model=MessageResponse,
    dependencies=[Depends(reset_rate_limiter)],
    responses=error_responses(
        (400, "INVALID_RESET_TOKEN", "توکن بازیابی نامعتبر یا منقضی شده است."),
        (422, "INVALID_REQUEST", "داده‌های ورودی نامعتبر است."),
        (429, "RATE_LIMIT_EXCEEDED", "تعداد درخواست بیش از حد مجاز است."),
    ),
)
def reset_password(
    data: ResetPasswordRequest,
    db: Session = Depends(get_db),
):
    token_hash = hash_reset_token(data.token)
    reset_rate_limiter.check_key(f"token:{token_hash[:16]}:/auth/reset-password")

    reset_record = db.scalar(
        select(PasswordResetToken)
        .where(PasswordResetToken.token_hash == token_hash)
        .with_for_update()
    )
    now = utc_now_naive()

    if (
        reset_record is None
        or reset_record.used_at is not None
        or reset_record.expires_at <= now
    ):
        raise InvalidResetTokenException()

    user = db.get(User, reset_record.user_id)
    if user is None:
        raise InvalidResetTokenException()

    reset_rate_limiter.check_key(f"email:{user.email}:/auth/reset-password")

    user.hashed_password = hash_password(data.new_password)
    user.token_version += 1
    reset_record.used_at = now

    # Mark any other unused reset tokens for this user as used
    db.execute(
        update(PasswordResetToken)
        .where(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.used_at.is_(None),
        )
        .values(used_at=now)
    )
    db.commit()

    return {"message": "Password has been reset successfully. You can now log in."}


@router.post(
    "/forgot-username",
    response_model=MessageResponse,
    dependencies=[Depends(forgot_username_rate_limiter)],
    responses=error_responses(
        (422, "INVALID_REQUEST", "ایمیل واردشده نامعتبر است."),
        (429, "RATE_LIMIT_EXCEEDED", "تعداد درخواست بیش از حد مجاز است."),
    ),
)
def forgot_username(
    data: ForgotUsernameRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    email_sender: EmailSender = Depends(get_email_sender),
):
    email = str(data.email).strip().lower()
    forgot_username_rate_limiter.check_key(f"email:{email}:/auth/forgot-username")

    user = db.scalar(select(User).where(func.lower(User.email) == email))
    if user is not None and user.username:
        background_tasks.add_task(
            email_sender.send_username_reminder_email, email, user.username
        )

    return {"message": GENERIC_USERNAME_REMINDER_MESSAGE}
