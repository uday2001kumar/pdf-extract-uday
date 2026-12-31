from django.urls import path

from . import views

urlpatterns = [
    path("register/", views.register_view, name="users-register"),
    path("login/", views.login_view, name="users-login"),
    path("me/", views.me_view, name="users-me"),
    path("profile/", views.profile_view, name="users-profile"),
    path("logout/", views.logout_view, name="users-logout"),
]
