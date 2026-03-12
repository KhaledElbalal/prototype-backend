import pytest
import json
import pandas as pd
from rest_framework.test import APIClient
from django.contrib.auth import get_user_model
from unittest.mock import patch, MagicMock
from automlapp.models import ModelEntry
from .models import Report, ChartData, DataInsight
from .services import ReportGenerationService, ChartExportService
from django.core.files.storage import default_storage
from django.core.files.base import ContentFile
import io

User = get_user_model()

@pytest.fixture
def api_client():
    return APIClient()

@pytest.fixture
def test_user(db):
    return User.objects.create_user(username='testuser', password='password123', email='test@example.com')

@pytest.fixture
def test_model_entry(db):
    return ModelEntry.objects.create(
        name="Test Model",
        description="Test Description",
        task="Classification",
        target_variable="target",
        list_of_features='{"feature1": "float", "feature2": "int"}',
        status='Done',
        model_name="RandomForest",
        evaluation_metric="accuracy",
        evaluation_metric_value=0.85
    )

@pytest.mark.django_db
class TestReportModels:
    def test_report_creation(self, test_model_entry):
        report = Report.objects.create(
            model_entry=test_model_entry,
            title="Test Report",
            description="Test report description",
            report_type="analysis",
            status="completed"
        )
        assert report.title == "Test Report"
        assert str(report) == f"Report for {test_model_entry.name} - Test Report"

@pytest.mark.django_db
class TestReportViews:
    def test_generate_report_view(self, api_client, test_user, test_model_entry, mocker):
        api_client.force_authenticate(user=test_user)
        test_user.models.add(test_model_entry)

        mock_task = mocker.patch('aiapp.api_views.generate_report_async.delay')
        mock_task.return_value.id = 'test-task-id'

        response = api_client.post(
            '/api/v1/reports/generate/',
            data={'model_id': test_model_entry.id, 'async': True},
            format='json'
        )

        assert response.status_code == 202
        assert response.json()['success'] is True
        assert response.json()['task_id'] == 'test-task-id'

    def test_get_report_view(self, api_client, test_user, test_model_entry):
        api_client.force_authenticate(user=test_user)
        test_user.models.add(test_model_entry)

        report = Report.objects.create(
            model_entry=test_model_entry,
            title="Test Report",
            status="completed"
        )

        response = api_client.get(f'/api/v1/reports/{report.id}/')

        assert response.status_code == 200
        assert response.json()['title'] == "Test Report"
