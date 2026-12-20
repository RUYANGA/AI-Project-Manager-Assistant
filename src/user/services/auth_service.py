"""Business rules for accounts: registration, login, tokens, OTPs and passwords."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.common.exceptions import AuthenticationError, PermissionDeniedError, TooManyRequestsError
from src.core.config import Settings
from src.core.security import (
    DUMMY_PASSWORD_HASH,
    TokenType,
    as_utc,
    create_token,
    decode_token,
    generate_otp,
    hash_otp,
    hash_password,
    otp_matches,
    utcnow,
    verify_password,
)
from src.user.emails import (
    EmailContent,
    password_changed_email,
    password_reset_code_email,
    verification_code_email,
    welcome_email,
)
from src.user.exceptions import EmailAlreadyRegisteredError, EmailNotVerifiedError, InvalidOTPError
from src.user.interfaces import EmailSender, UserRepositoryInterface
from src.user.models import OTPCode, OTPPurpose, User
from src.user.repositories import UserRepository
from src.user.schemas.auth import RegisterRequest, ResetTokenResponse, TokenResponse

logger = logging.getLogger(__name__)

INVALID_CREDENTIALS = "Incorrect email or password."
INVALID_CODE = "The code is invalid or has expired. Request a new one."


class AuthService:
    def __init__(
        self,
        db: Session,
        email_sender: EmailSender,
        settings: Settings,
        now: Callable[[], datetime] = utcnow,
        repo: UserRepositoryInterface | None = None,
    ) -> None:
        self.db = db
        self.repo: UserRepositoryInterface = repo or UserRepository(db)
        self.email = email_sender
        self.settings = settings
        self._now = now

    # ================================================================ registration

    def register(self, data: RegisterRequest) -> User:
        email = data.email.lower()
        if self.repo.get_by_email(email) is not None:
            raise EmailAlreadyRegisteredError("An account with this email already exists.")
        try:
            user = self.repo.add(
                User(email=email, full_name=data.full_name, hashed_password=hash_password(data.password))
            )
        except IntegrityError as exc:
            self.db.rollback()
            raise EmailAlreadyRegisteredError("An account with this email already exists.") from exc
        self._send_otp(user, OTPPurpose.VERIFY_EMAIL)
        logger.info("User %s registered", user.id)
        return user

    def verify_email(self, email: str, code: str) -> User:
        user = self.repo.get_by_email(email)
        if user is None:
            raise InvalidOTPError(INVALID_CODE)
        if user.is_verified:
            return user
        self._consume_otp(user, OTPPurpose.VERIFY_EMAIL, code)
        user.is_verified = True
        user = self.repo.save(user)
        self._deliver(user, welcome_email(app_name=self.settings.app_name, full_name=user.full_name))
        return user

    def resend_otp(self, email: str, purpose: OTPPurpose) -> None:
        """Silently does nothing when there is nothing to send, so emails cannot be probed."""
        user = self.repo.get_by_email(email)
        if user is None or not user.is_active:
            return
        if purpose == OTPPurpose.VERIFY_EMAIL and user.is_verified:
            return
        self._send_otp(user, purpose, quiet=True)

    # ================================================================ login and tokens

    def login(self, email: str, password: str) -> TokenResponse:
        user = self.repo.get_by_email(email)
        if user is None:
            verify_password(password, DUMMY_PASSWORD_HASH)  # same timing as a real check
            raise AuthenticationError(INVALID_CREDENTIALS)

        now = self._now()
        if user.locked_until and as_utc(user.locked_until) > now:
            minutes = max(1, int((as_utc(user.locked_until) - now).total_seconds() // 60) + 1)
            raise TooManyRequestsError(f"Too many failed attempts. Try again in {minutes} minute(s).")

        if not verify_password(password, user.hashed_password):
            user.failed_login_attempts += 1
            if user.failed_login_attempts >= self.settings.login_max_attempts:
                user.failed_login_attempts = 0
                user.locked_until = now + timedelta(minutes=self.settings.login_lockout_minutes)
                logger.warning("User %s locked after too many failed logins", user.id)
            self.repo.save(user)
            raise AuthenticationError(INVALID_CREDENTIALS)

        if not user.is_active:
            raise PermissionDeniedError("This account is disabled.")
        if not user.is_verified:
            raise EmailNotVerifiedError("Verify your email first. Use /auth/resend-otp to get a new code.")

        user.failed_login_attempts = 0
        user.locked_until = None
        user.last_login_at = now
        self.repo.save(user)
        return self._issue_tokens(user)

    def refresh(self, refresh_token: str) -> TokenResponse:
        user = self._user_from_token(refresh_token, "refresh")
        return self._issue_tokens(user)

    def authenticate(self, access_token: str) -> User:
        return self._user_from_token(access_token, "access")

    def logout(self, user: User) -> None:
        """Revokes every access and refresh token of this user (on all devices)."""
        user.token_version += 1
        self.repo.save(user)

    # ================================================================ passwords

    def forgot_password(self, email: str) -> None:
        user = self.repo.get_by_email(email)
        if user is None or not user.is_active:
            return
        self._send_otp(user, OTPPurpose.RESET_PASSWORD, quiet=True)

    def verify_reset_otp(self, email: str, code: str) -> ResetTokenResponse:
        user = self.repo.get_by_email(email)
        if user is None or not user.is_active:
            raise InvalidOTPError(INVALID_CODE)
        self._consume_otp(user, OTPPurpose.RESET_PASSWORD, code)
        lifetime = timedelta(minutes=self.settings.reset_token_expire_minutes)
        token = create_token(user.id, "reset", user.token_version, lifetime)
        return ResetTokenResponse(reset_token=token, expires_in=int(lifetime.total_seconds()))

    def reset_password(self, reset_token: str, new_password: str) -> None:
        user = self._user_from_token(reset_token, "reset")
        user.hashed_password = hash_password(new_password)
        user.token_version += 1  # signs out everywhere and makes this reset token single-use
        user.is_verified = True  # the code was sent to this email, so it is proven
        user.failed_login_attempts = 0
        user.locked_until = None
        self.repo.save(user)
        self._notify_password_changed(user)
        logger.info("User %s reset their password", user.id)

    def change_password(self, user: User, current_password: str, new_password: str) -> TokenResponse:
        if not verify_password(current_password, user.hashed_password):
            raise AuthenticationError("Current password is incorrect.")
        if verify_password(new_password, user.hashed_password):
            raise PermissionDeniedError("The new password must be different from the current one.")
        user.hashed_password = hash_password(new_password)
        user.token_version += 1  # other sessions are signed out; this one gets fresh tokens
        self.repo.save(user)
        self._notify_password_changed(user)
        return self._issue_tokens(user)

    def update_profile(self, user: User, full_name: str) -> User:
        user.full_name = full_name
        return self.repo.save(user)

    # ================================================================ helpers

    def _issue_tokens(self, user: User) -> TokenResponse:
        access_lifetime = timedelta(minutes=self.settings.access_token_expire_minutes)
        refresh_lifetime = timedelta(days=self.settings.refresh_token_expire_days)
        return TokenResponse(
            access_token=create_token(user.id, "access", user.token_version, access_lifetime),
            refresh_token=create_token(user.id, "refresh", user.token_version, refresh_lifetime),
            expires_in=int(access_lifetime.total_seconds()),
        )

    def _user_from_token(self, token: str, token_type: TokenType) -> User:
        payload = decode_token(token, token_type)
        try:
            user = self.repo.get(int(payload["sub"]))
        except (TypeError, ValueError) as exc:
            raise AuthenticationError("Invalid token.") from exc
        if user is None or payload["ver"] != user.token_version:
            raise AuthenticationError("Token has been revoked. Please sign in again.")
        if not user.is_active:
            raise PermissionDeniedError("This account is disabled.")
        return user

    def _send_otp(self, user: User, purpose: OTPPurpose, *, quiet: bool = False) -> None:
        now = self._now()
        latest = self.repo.latest_otp(user.id, purpose)
        cooldown = timedelta(seconds=self.settings.otp_resend_cooldown_seconds)
        if latest is not None and now - as_utc(latest.created_at) < cooldown:
            if quiet:
                return
            raise TooManyRequestsError("Please wait before requesting another code.")

        code = generate_otp(self.settings.otp_length)
        minutes = self.settings.otp_expire_minutes
        self.repo.replace_otp(
            OTPCode(
                user_id=user.id,
                purpose=purpose,
                code_hash=hash_otp(code),
                expires_at=now + timedelta(minutes=minutes),
                created_at=now,
            ),
            now,
        )
        template = (
            verification_code_email if purpose == OTPPurpose.VERIFY_EMAIL else password_reset_code_email
        )
        self._deliver(
            user,
            template(app_name=self.settings.app_name, full_name=user.full_name, code=code, minutes=minutes),
        )

    def _deliver(self, user: User, content: EmailContent) -> None:
        self.email.send(user.email, content.subject, content.text, html=content.html)

    def _notify_password_changed(self, user: User) -> None:
        self._deliver(
            user,
            password_changed_email(
                app_name=self.settings.app_name, full_name=user.full_name, changed_at=self._now()
            ),
        )

    def _consume_otp(self, user: User, purpose: OTPPurpose, code: str) -> None:
        otp = self.repo.latest_otp(user.id, purpose)
        now = self._now()
        if otp is None or otp.consumed_at is not None or as_utc(otp.expires_at) <= now:
            raise InvalidOTPError(INVALID_CODE)
        if otp.attempts >= self.settings.otp_max_attempts:
            raise InvalidOTPError("Too many wrong attempts. Request a new code.")
        if not otp_matches(code, otp.code_hash):
            otp.attempts += 1
            self.repo.save_otp(otp)
            left = self.settings.otp_max_attempts - otp.attempts
            raise InvalidOTPError(f"Incorrect code. {left} attempt(s) left." if left else INVALID_CODE)
        otp.consumed_at = now
        self.repo.save_otp(otp)
