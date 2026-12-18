from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

from .views import (
    AccountTokenObtainPairView, DemoGateLeaveView, DemoGateStatusView, DemoGateVerifyView, GateAccessLogListView,
    GateAdminUnlockView, GatePasswordDetailView, GatePasswordListCreateView, MeView, UpdateSelfAccountView,
)

urlpatterns = [
    path('login/', AccountTokenObtainPairView.as_view(), name='auth-login'),
    path('refresh/', TokenRefreshView.as_view(), name='auth-refresh'),
    path('me/', MeView.as_view(), name='auth-me'),
    path('me/account/', UpdateSelfAccountView.as_view(), name='auth-me-account'),
    path('gate/status/', DemoGateStatusView.as_view(), name='auth-gate-status'),
    path('gate/verify/', DemoGateVerifyView.as_view(), name='auth-gate-verify'),
    path('gate/leave/', DemoGateLeaveView.as_view(), name='auth-gate-leave'),
    path('gate/admin/unlock/', GateAdminUnlockView.as_view(), name='gate-admin-unlock'),
    path('gate/admin/passwords/', GatePasswordListCreateView.as_view(), name='gate-passwords'),
    path('gate/admin/passwords/<int:pk>/', GatePasswordDetailView.as_view(), name='gate-password-detail'),
    path('gate/admin/logs/', GateAccessLogListView.as_view(), name='gate-logs'),
]
