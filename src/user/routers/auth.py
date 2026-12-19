"""Accounts: register, verify email, login, tokens, password recovery and profile."""

from fastapi import APIRouter, status

from src.common.schemas import error_responses
from src.user.dependencies import AuthServiceDep, CurrentUser
from src.user.schemas.auth import (
    ChangePasswordRequest,
    EmailRequest,
    LoginRequest,
    MessageResponse,
    RefreshRequest,
    RegisterRequest,
    ResendOTPRequest,
    ResetPasswordRequest,
    ResetTokenResponse,
    TokenResponse,
    UserRead,
    UserUpdate,
    VerifyEmailRequest,
    VerifyOTPRequest,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])

CODE_SENT = (
    "If an account exists for this email, a code has been sent. "
    "Codes expire after a few minutes; you can request a new one every minute."
)


@router.post(
    "/register",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(409, d409="Email already registered"),
)
def register(payload: RegisterRequest, auth: AuthServiceDep) -> UserRead:
    """Create an account. A verification code is emailed; confirm it with /auth/verify-email."""
    return UserRead.model_validate(auth.register(payload))


@router.post("/verify-email", response_model=UserRead, responses=error_responses(400, d400="Invalid code"))
def verify_email(payload: VerifyEmailRequest, auth: AuthServiceDep) -> UserRead:
    return UserRead.model_validate(auth.verify_email(payload.email, payload.code))


@router.post("/resend-otp", response_model=MessageResponse, status_code=status.HTTP_202_ACCEPTED)
def resend_otp(payload: ResendOTPRequest, auth: AuthServiceDep) -> MessageResponse:
    """Send a new code for email verification or password reset."""
    auth.resend_otp(payload.email, payload.purpose)
    return MessageResponse(message=CODE_SENT)


@router.post(
    "/login",
    response_model=TokenResponse,
    responses=error_responses(
        401,
        403,
        429,
        d401="Wrong email or password",
        d403="Email not verified or account disabled",
        d429="Temporarily locked after too many failed attempts",
    ),
)
def login(payload: LoginRequest, auth: AuthServiceDep) -> TokenResponse:
    """Returns an access token (send it as `Authorization: Bearer <token>`) and a refresh token."""
    return auth.login(payload.email, payload.password)


@router.post("/refresh", response_model=TokenResponse, responses=error_responses(401, d401="Invalid token"))
def refresh(payload: RefreshRequest, auth: AuthServiceDep) -> TokenResponse:
    """Exchange a refresh token for a new pair of tokens."""
    return auth.refresh(payload.refresh_token)


@router.post("/logout", response_model=MessageResponse)
def logout(user: CurrentUser, auth: AuthServiceDep) -> MessageResponse:
    """Sign out on every device: all existing tokens stop working."""
    auth.logout(user)
    return MessageResponse(message="You have been signed out.")


@router.post("/forgot-password", response_model=MessageResponse, status_code=status.HTTP_202_ACCEPTED)
def forgot_password(payload: EmailRequest, auth: AuthServiceDep) -> MessageResponse:
    """Step 1 of 3: email a password-reset code."""
    auth.forgot_password(payload.email)
    return MessageResponse(message=CODE_SENT)


@router.post(
    "/verify-otp", response_model=ResetTokenResponse, responses=error_responses(400, d400="Invalid code")
)
def verify_otp(payload: VerifyOTPRequest, auth: AuthServiceDep) -> ResetTokenResponse:
    """Step 2 of 3: check the reset code and get a short-lived reset token."""
    return auth.verify_reset_otp(payload.email, payload.code)


@router.post(
    "/reset-password", response_model=MessageResponse, responses=error_responses(401, d401="Invalid token")
)
def reset_password(payload: ResetPasswordRequest, auth: AuthServiceDep) -> MessageResponse:
    """Step 3 of 3: set a new password. Signs you out everywhere."""
    auth.reset_password(payload.reset_token, payload.new_password)
    return MessageResponse(message="Your password has been reset. You can now sign in.")


@router.get("/me", response_model=UserRead)
def me(user: CurrentUser) -> UserRead:
    return UserRead.model_validate(user)


@router.patch("/me", response_model=UserRead)
def update_me(payload: UserUpdate, user: CurrentUser, auth: AuthServiceDep) -> UserRead:
    return UserRead.model_validate(auth.update_profile(user, payload.full_name))


@router.post(
    "/change-password", response_model=TokenResponse, responses=error_responses(401, d401="Wrong password")
)
def change_password(payload: ChangePasswordRequest, user: CurrentUser, auth: AuthServiceDep) -> TokenResponse:
    """Change your password. Other sessions are signed out; new tokens are returned for this one."""
    return auth.change_password(user, payload.current_password, payload.new_password)
