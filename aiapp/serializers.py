from rest_framework import serializers
from .models import Report, ChartData, DataInsight, Dashboard, DataProfile

class ChartDataSerializer(serializers.ModelSerializer):
    class Meta:
        model = ChartData
        fields = '__all__'

class DataInsightSerializer(serializers.ModelSerializer):
    class Meta:
        model = DataInsight
        fields = '__all__'

class ReportSerializer(serializers.ModelSerializer):
    charts = ChartDataSerializer(many=True, read_only=True)
    insights = DataInsightSerializer(many=True, read_only=True)

    class Meta:
        model = Report
        fields = '__all__'

class DashboardSerializer(serializers.ModelSerializer):
    class Meta:
        model = Dashboard
        fields = '__all__'

class DataProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = DataProfile
        fields = '__all__'
