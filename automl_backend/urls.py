from django.contrib import admin
from django.urls import path, include
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import (
    TokenObtainPairView,
    TokenRefreshView,
)
from automlapp.api_views import ModelEntryViewSet
from automlapp.db_views import DBConnectionViewSet
from automlapp.api_key_views import APIKeyViewSet
from automlapp.auth_views import RegisterView
from aiapp.api_views import ReportViewSet, ChartViewSet, DashboardViewSet, DataProfileViewSet, TaskStatusViewSet

router = DefaultRouter()
router.register(r'models', ModelEntryViewSet, basename='model')
router.register(r'db-connections', DBConnectionViewSet, basename='db-connection')
router.register(r'api-keys', APIKeyViewSet, basename='api-key')
router.register(r'reports', ReportViewSet, basename='report')
router.register(r'charts', ChartViewSet, basename='chart')
router.register(r'dashboards', DashboardViewSet, basename='dashboard')
router.register(r'data-profiles', DataProfileViewSet, basename='data-profile')
router.register(r'tasks', TaskStatusViewSet, basename='task-status')

urlpatterns = [
    path('admin/', admin.site.urls),

    # API v1
    path('api/v1/', include([
        path('', include(router.urls)),
        path('auth/register/', RegisterView.as_view(), name='auth_register'),
        path('auth/token/', TokenObtainPairView.as_view(), name='token_obtain_pair'),
        path('auth/token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),
    ])),
]
