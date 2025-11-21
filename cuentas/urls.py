# en cuentas/urls.py
from django.urls import path
from .views import login_view, home_view, capturar_huella_view, health_check_view, menu_principal, ejecutar_query, test_model_connection
from django.contrib.auth.views import LogoutView

urlpatterns = [
    path("login/", login_view, name="login"),
    path("", home_view, name="home"),
    path("capturar-huella/", capturar_huella_view, name="capturar_huella"),
    path("health-check/", health_check_view, name="health_check"),  # Nueva
    path("menu-principal/", menu_principal, name="menu_principal"),  # ← Nueva
    path("ejecutar-query/", ejecutar_query, name="ejecutar_query"),  # ← Nueva
    path("logout/", LogoutView.as_view(next_page='login'), name="logout"),  # ← Logout
    path('test_model_connection/', test_model_connection, name='test_model_connection'),
]