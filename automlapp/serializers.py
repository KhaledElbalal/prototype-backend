from rest_framework import serializers
from .models import APIKey, ModelEntry, User

class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ['id', 'username', 'email', 'first_name', 'last_name']

class ModelEntrySerializer(serializers.ModelSerializer):
    class Meta:
        model = ModelEntry
        fields = '__all__'
        read_only_fields = ['id', 'status', 'model_name', 'evaluation_metric', 'evaluation_metric_value']

class APIKeySerializer(serializers.ModelSerializer):
    class Meta:
        model = APIKey
        fields = ['id', 'name', 'key', 'created_at']
        read_only_fields = ['key', 'created_at']
