from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

urlpatterns = [
    path("robots.txt", views.robots_txt),
    path("login/", auth_views.LoginView.as_view(template_name="diary/login.html"), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("leser/", views.reader_home, name="reader_home"),
    path("s/<str:token>/", views.writer_home, name="writer_home"),
]
