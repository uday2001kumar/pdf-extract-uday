import re

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models
from django.utils import timezone


def normalize_mobile(raw):
    """Strip formatting and normalize 10-15 digit mobile numbers (handles +91 prefix)."""
    cleaned = re.sub(r"[\s\-().]+", "", str(raw or "")).lstrip("+")
    if len(cleaned) == 12 and cleaned.startswith("91"):
        cleaned = cleaned[2:]
    return cleaned


def is_valid_mobile(mobile):
    return bool(mobile) and mobile.isdigit() and 10 <= len(mobile) <= 15


class UserManager(BaseUserManager):
    def create_user(self, mobile, password=None, **extra_fields):
        normalized = normalize_mobile(mobile)
        if not is_valid_mobile(normalized):
            raise ValueError("Please enter a valid mobile number (10 to 15 digits).")
        extra_fields.setdefault("is_active", True)
        user = self.model(mobile=normalized, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, mobile, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        return self.create_user(mobile, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    mobile = models.CharField(max_length=15, unique=True)
    full_name = models.CharField(max_length=150, blank=True, default="")
    email = models.EmailField(blank=True, default="")
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    date_joined = models.DateTimeField(default=timezone.now)

    USERNAME_FIELD = "mobile"
    REQUIRED_FIELDS = []

    objects = UserManager()

    def __str__(self):
        return self.full_name or self.mobile
