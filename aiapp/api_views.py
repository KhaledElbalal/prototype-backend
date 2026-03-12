from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response
from django.shortcuts import get_object_or_404
from django.http import HttpResponse
from celery.result import AsyncResult
import json
import logging
import pandas as pd
from django.core.files.storage import default_storage
from ydata_profiling import ProfileReport

from automlapp.models import ModelEntry
from .models import Report, ChartData, DataInsight, Dashboard, DataProfile
from .serializers import (
    ReportSerializer, ChartDataSerializer, DataInsightSerializer,
    DashboardSerializer, DataProfileSerializer
)
from .services import (
    ReportGenerationService, ChartExportService, generate_report_async,
    generate_data_profile_js_code, inject_js_into_html
)
from .tasks import suggest_charts_task

logger = logging.getLogger(__name__)

class ReportViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = ReportSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return Report.objects.filter(model_entry__user=self.request.user)

    @action(detail=False, methods=['post'])
    def generate(self, request):
        model_id = request.data.get('model_id')
        report_type = request.data.get('report_type', 'analysis')
        use_async = request.data.get('async', True)

        if not model_id:
            return Response({'success': False, 'message': 'model_id is required'}, status=400)

        model_entry = get_object_or_404(ModelEntry, id=model_id, user=request.user)

        if model_entry.status != 'Done':
            return Response({'success': False, 'message': 'Model must be trained before generating report'}, status=400)

        if use_async:
            task = generate_report_async.delay(model_id, report_type)
            return Response({'success': True, 'task_id': task.id, 'message': 'Report generation started'}, status=202)
        else:
            service = ReportGenerationService()
            report = service.generate_report(model_id, report_type)
            return Response({'success': True, 'report_id': report.id, 'message': 'Report generated successfully'})

    @action(detail=True, methods=['post'])
    def regenerate(self, request, pk=None):
        report = self.get_object()
        model_id = report.model_entry.id
        report_type = report.report_type
        report.delete()
        task = generate_report_async.delay(model_id, report_type)
        return Response({'success': True, 'task_id': task.id, 'message': 'Report regeneration started'}, status=202)

    @action(detail=False, methods=['get'], url_path='by-task/(?P<task_id>[^/.]+)')
    def by_task(self, request, task_id=None):
        report = get_object_or_404(Report, task_id=task_id, model_entry__user=request.user)
        serializer = self.get_serializer(report)
        return Response({'success': True, 'report': serializer.data})

class ChartViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = ChartDataSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return ChartData.objects.filter(report__model_entry__user=self.request.user)

    @action(detail=True, methods=['get'])
    def export_csv(self, request, pk=None):
        chart = self.get_object()
        csv_data = ChartExportService.export_chart_data_to_csv(chart.id)
        response = HttpResponse(csv_data, content_type='text/csv')
        response['Content-Disposition'] = f'attachment; filename="{chart.title.replace(" ", "_")}_data.csv"'
        return response

    @action(detail=True, methods=['get'])
    def stats(self, request, pk=None):
        chart = self.get_object()
        stats = ChartExportService.get_chart_summary_stats(chart.id)
        return Response({'success': True, 'stats': stats})

class DashboardViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = DashboardSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return Dashboard.objects.filter(model_entry__user=self.request.user)

    @action(detail=False, methods=['post'], url_path='suggest')
    def suggest(self, request):
        model_id = request.data.get("model_id")
        if not model_id:
            return Response({"success": False, "message": "model_id required"}, status=400)
        get_object_or_404(ModelEntry, id=model_id, user=request.user)
        task = suggest_charts_task.delay(model_id)
        return Response({"success": True, "task_id": task.id})

class DataProfileViewSet(viewsets.ModelViewSet):
    serializer_class = DataProfileSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return DataProfile.objects.filter(model_entry__user=self.request.user)

    @action(detail=False, methods=['get'], url_path='by-model/(?P<model_id>[^/.]+)')
    def by_model(self, request, model_id=None):
        model_entry = get_object_or_404(ModelEntry, id=model_id, user=request.user)

        try:
            profile = DataProfile.objects.get(model_entry=model_entry)
            serializer = self.get_serializer(profile)
            return Response({'success': True, 'profile': serializer.data, 'cached': True})
        except DataProfile.DoesNotExist:
            dataset_path = f'data/{model_id}.csv'
            if not default_storage.exists(dataset_path):
                return Response({'success': False, 'message': 'Dataset not found'}, status=404)

            with default_storage.open(dataset_path) as f:
                df = pd.read_csv(f)

            profile_report = ProfileReport(df, title=f"Data Profile for Model {model_id}", sample=None)
            html_content = profile_report.to_html()
            js_code = generate_data_profile_js_code()
            html_content = inject_js_into_html(html_content, js_code)

            profile = DataProfile.objects.create(
                model_entry=model_entry,
                html_content=html_content,
                dataset_shape=f"{df.shape[0]}, {df.shape[1]}",
                columns=json.dumps(list(df.columns))
            )
            serializer = self.get_serializer(profile)
            return Response({'success': True, 'profile': serializer.data, 'cached': False})

class TaskStatusViewSet(viewsets.ViewSet):
    permission_classes = [permissions.IsAuthenticated]

    @action(detail=False, methods=['get'], url_path='(?P<task_id>[^/.]+)')
    def status(self, request, task_id=None):
        task_result = AsyncResult(task_id)
        response_data = {
            'success': True,
            'task_id': task_id,
            'status': task_result.status,
            'ready': task_result.ready()
        }
        if task_result.status == 'SUCCESS':
            response_data['result'] = task_result.result
        elif task_result.status == 'FAILURE':
            response_data['error'] = str(task_result.info)
        return Response(response_data)
