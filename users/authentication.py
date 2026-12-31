from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from rest_framework.authentication import TokenAuthentication
from rest_framework.exceptions import AuthenticationFailed

TOKEN_TTL = timedelta(days=getattr(settings, "TOKEN_TTL_DAYS", 7))


def token_expires_at(token):
    return token.created + TOKEN_TTL


def is_token_expired(token):
    return timezone.now() >= token_expires_at(token)


class ExpiringTokenAuthentication(TokenAuthentication):
    """DRF TokenAuthentication that rejects and deletes tokens older than TOKEN_TTL."""

    def authenticate_credentials(self, key):
        user, token = super().authenticate_credentials(key)
        if is_token_expired(token):
            token.delete()
            raise AuthenticationFailed("Token has expired. Please log in again.")
        return user, token
