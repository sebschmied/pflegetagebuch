from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

urlpatterns = [
    path("robots.txt", views.robots_txt),
    path("login/", auth_views.LoginView.as_view(template_name="diary/login.html"), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("leser/", views.reader_home, name="reader_home"),
    path("leser/tag/<str:day>/", views.reader_day, name="reader_day"),
    path("leser/protokoll/", views.reader_audit, name="reader_audit"),
    path("leser/export/", views.reader_export, name="reader_export"),
    path("s/<str:token>/", views.writer_home, name="writer_home"),
    path("s/<str:token>/hilfe/", views.help_page, name="help"),
    path("s/<str:token>/tag/<str:day>/fertig/", views.day_done, name="day_done"),
    path("s/<str:token>/tag/<str:day>/", views.day_page, name="day"),
    path("s/<str:token>/tag/<str:day>/speichern/", views.day_save, name="day_save"),
]
