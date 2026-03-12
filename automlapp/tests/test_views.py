# tests/test_views.py
import pytest
from django.urls import reverse
from rest_framework.test import APIClient
from django.core.files.uploadedfile import SimpleUploadedFile
from automlapp.models import ModelEntry, User
from django.core.files.storage import default_storage
import io

@pytest.fixture
def api_client():
    return APIClient()

@pytest.fixture
def test_user(db):
    return User.objects.create_user(username='testuser', password='password123', email='test@example.com')

@pytest.mark.django_db
def test_load_data_view(api_client, test_user):
    api_client.force_authenticate(user=test_user)
    
    # Create a sample CSV file for testing
    sample_data = "feature1,feature2,target\n1,2,A\n3,4,B\n5,6,A"
    sample_file = SimpleUploadedFile("test.csv", sample_data.encode('utf-8'), content_type="text/csv")
    
    # Send POST request to upload-data endpoint
    url = reverse('model-upload-data')
    response = api_client.post(url, {'file': sample_file}, format='multipart')
    
    # Check response
    assert response.status_code == 201
    data = response.json()
    
    # Assert that the response contains the correct keys
    assert data['success'] is True
    assert 'id' in data
    
    # Verify that a new ModelEntry object has been created
    entry = ModelEntry.objects.get(id=data['id'])
    assert entry is not None
    assert test_user.models.filter(id=entry.id).exists()
    
    # Clean up the CSV file saved during the test
    file_path = f'data/{entry.id}.csv'
    default_storage.delete(file_path)

@pytest.mark.django_db
def test_train_model_view(api_client, test_user, mocker):
    api_client.force_authenticate(user=test_user)
    
    # Create a sample ModelEntry object for testing
    entry = ModelEntry.objects.create(
        name="",
        description="",
        task="",
        target_variable="",
        list_of_features='{"feature1": "numerical", "feature2": "numerical"}',
        status="Data Loaded",
        model_name="",
        evaluation_metric="",
        evaluation_metric_value=0
    )
    test_user.models.add(entry)
    
    # Mock the Celery task to avoid actually running it during the test
    mocker.patch('automlapp.tasks.train_model_task.delay')

    # Send POST request to train endpoint
    url = reverse('model-train', kwargs={'pk': entry.id})
    response = api_client.post(url, {
        'name': 'Test Model',
        'description': 'A test model',
        'task': 'classification',
        'target_variable': 'target'
    })
    
    # Check response
    assert response.status_code == 200
    data = response.json()
    
    # Assert the response indicates success
    assert data['success'] is True
    
    # Verify that the ModelEntry has been updated
    entry.refresh_from_db()
    assert entry.name == 'Test Model'
    assert entry.description == 'A test model'
    assert entry.status == 'Model Training'
