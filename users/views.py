from django.contrib.auth import authenticate, get_user_model
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from .authentication import TOKEN_TTL, token_expires_at
from .models import is_valid_mobile, normalize_mobile

User = get_user_model()


def _serialize_user(user):
    return {
        "id": user.id,
        "mobile": user.mobile,
        "full_name": user.full_name,
        "email": user.email,
        "date_joined": user.date_joined.isoformat(),
    }


def _serialize_auth(user, token):
    return {
        "token": token.key,
        "expires_at": token_expires_at(token).isoformat(),
        "expires_in_days": TOKEN_TTL.days,
        "user": _serialize_user(user),
    }


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
def register_view(request):
    mobile = normalize_mobile(request.data.get("mobile", ""))
    full_name = str(request.data.get("full_name", "")).strip()
    email = str(request.data.get("email", "")).strip()
    password = str(request.data.get("password", ""))

    if not is_valid_mobile(mobile):
        return Response(
            {"error": "Please enter a valid mobile number (10 to 15 digits)."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if len(password) < 6:
        return Response({"error": "Password must be at least 6 characters."}, status=status.HTTP_400_BAD_REQUEST)
    if User.objects.filter(mobile=mobile).exists():
        return Response({"error": "Mobile number is already registered."}, status=status.HTTP_400_BAD_REQUEST)
    if email and "@" not in email:
        return Response({"error": "Please enter a valid email address."}, status=status.HTTP_400_BAD_REQUEST)

    user = User.objects.create_user(mobile=mobile, password=password, full_name=full_name, email=email)
    token = Token.objects.create(user=user)
    return Response(_serialize_auth(user, token), status=status.HTTP_201_CREATED)


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
def login_view(request):
    mobile = normalize_mobile(request.data.get("mobile", ""))
    password = str(request.data.get("password", ""))

    if not mobile or not password:
        return Response(
            {"error": "Mobile number and password are required."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if not is_valid_mobile(mobile):
        return Response(
            {"error": "Please enter a valid mobile number (10 to 15 digits)."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    user = authenticate(request, mobile=mobile, password=password)
    if user is None:
        return Response(
            {"error": "Invalid mobile number or password."},
            status=status.HTTP_401_UNAUTHORIZED,
        )

    # Rotate token on login so every new session gets a fresh 7-day window.
    Token.objects.filter(user=user).delete()
    token = Token.objects.create(user=user)
    return Response(_serialize_auth(user, token))


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def me_view(request):
    return Response(_serialize_auth(request.user, request.auth))


@api_view(["GET", "PUT", "PATCH"])
@permission_classes([IsAuthenticated])
def profile_view(request):
    user = request.user
    if request.method == "GET":
        return Response({"user": _serialize_user(user)})

    if "mobile" in request.data:
        new_mobile = normalize_mobile(request.data.get("mobile", ""))
        if not is_valid_mobile(new_mobile):
            return Response(
                {"error": "Please enter a valid mobile number (10 to 15 digits)."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if User.objects.filter(mobile=new_mobile).exclude(pk=user.pk).exists():
            return Response(
                {"error": "Mobile number is already used by another account."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        user.mobile = new_mobile

    if "full_name" in request.data:
        user.full_name = str(request.data.get("full_name", "")).strip()

    if "email" in request.data:
        new_email = str(request.data.get("email", "")).strip()
        if new_email and "@" not in new_email:
            return Response({"error": "Please enter a valid email address."}, status=status.HTTP_400_BAD_REQUEST)
        user.email = new_email

    user.save()
    return Response({"message": "Profile updated successfully.", "user": _serialize_user(user)})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def logout_view(request):
    if request.auth is not None:
        request.auth.delete()
    return Response({"message": "Logged out successfully."})
