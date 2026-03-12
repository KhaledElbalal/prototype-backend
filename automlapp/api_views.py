from rest_framework import viewsets, status, permissions
from rest_framework.decorators import action
from rest_framework.response import Response
from django.shortcuts import get_object_or_404
from django.core.files.storage import default_storage
from django.core.files.base import ContentFile
from django.http import HttpResponse
import pandas as pd
import joblib
import json
import io
import ast
import logging
from .models import ModelEntry, User
from .serializers import ModelEntrySerializer
from .tasks import train_model_task
import matplotlib.pyplot as plt
import base64

logger = logging.getLogger(__name__)

def generate_timeseries_plot(predictions, forecast_horizon, target_variable):
    plt.figure(figsize=(12, 6))
    x_values = list(range(1, len(predictions) + 1))
    plt.plot(x_values, predictions, marker='o', linewidth=2.5, markersize=8,
            color='#2E86AB', markerfacecolor='#A23B72', markeredgecolor='white', markeredgewidth=2)
    plt.title(f'Time Series Forecast - Next {forecast_horizon} Timesteps', fontsize=14, fontweight='bold')
    plt.xlabel('Future Timestep', fontsize=12)
    plt.ylabel(target_variable, fontsize=12)
    plt.grid(True, alpha=0.3)
    for i, value in enumerate(predictions):
        plt.annotate(f'{value:.2f}', (x_values[i], value),
                    textcoords="offset points", xytext=(0,15), ha='center',
                    fontsize=10, bbox=dict(boxstyle="round,pad=0.3", facecolor="white", alpha=0.8))
    plt.xticks(x_values)
    plt.tight_layout()
    buffer = io.BytesIO()
    plt.savefig(buffer, format='png', dpi=150, bbox_inches='tight', facecolor='white')
    buffer.seek(0)
    plot_data = buffer.getvalue()
    buffer.close()
    plt.close()
    return base64.b64encode(plot_data).decode('utf-8')

def _process_uploaded_data_internal(file_obj, user):
    try:
        df = pd.read_csv(file_obj)
        if df.empty:
            return Response({'success': False, 'message': 'The uploaded data is empty'}, status=status.HTTP_400_BAD_REQUEST)
    except Exception as e:
        return Response({'success': False, 'message': f'Error parsing your data: {str(e)}'}, status=status.HTTP_400_BAD_REQUEST)

    columns = list(df.columns)
    features = {}
    datetime_columns = []
    
    for column in columns:
        if df[column].dtype == 'object':
            try:
                parsed_col = pd.to_datetime(df[column], errors='coerce')
                valid_ratio = parsed_col.notna().sum() / len(df[column])
                if valid_ratio > 0.2:
                    datetime_columns.append(column)
                    features[column] = 'datetime'
            except Exception:
                pass

    for column in columns:
        if column in datetime_columns:
            continue
        unique_values = df[column].nunique()
        total_rows = len(df)

        if unique_values == total_rows and unique_values > 1:
            features[column] = 'unique'
        elif unique_values == 1:
            features[column] = 'constant'
        elif unique_values < 10:
            features[column] = [str(x) for x in df[column].unique() if pd.notna(x)]
        elif df[column].dtype == 'object':
            features[column] = 'categorical'
        elif df[column].dtype in ['int64', 'float64']:
            features[column] = 'numerical'
        else:
            features[column] = 'unknown'

    try:
        entry = ModelEntry.objects.create(
            name="",
            description="",
            task="",
            target_variable="",
            list_of_features=features,
            status='Data Loaded',
            model_name="",
            evaluation_metric="",
            evaluation_metric_value=0
        )
        user.models.add(entry)

        file_path = f'data/{entry.id}.csv'
        csv_buffer = io.StringIO()
        df.to_csv(csv_buffer, index=False)
        default_storage.save(file_path, ContentFile(csv_buffer.getvalue().encode('utf-8')))

        return Response({
            'success': True,
            'features': list(features.keys()),
            'list_of_features': features,
            'suggested_target_variables': columns,
            'datetime_columns': datetime_columns,
            'id': entry.id
        }, status=status.HTTP_201_CREATED)

    except Exception as e:
        return Response({'success': False, 'message': f'Database error: {str(e)}'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

class ModelEntryViewSet(viewsets.ModelViewSet):
    serializer_class = ModelEntrySerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return self.request.user.models.all()

    @action(detail=False, methods=['post'], url_path='upload-data')
    def upload_data(self, request):
        if 'file' not in request.FILES:
            return Response({'success': False, 'message': 'No file provided'}, status=status.HTTP_400_BAD_REQUEST)
        return _process_uploaded_data_internal(request.FILES['file'], request.user)

    @action(detail=True, methods=['post'])
    def train(self, request, pk=None):
        entry = self.get_object()
        data = request.data

        entry.name = data.get('name', entry.name)
        entry.description = data.get('description', entry.description)
        entry.task = data.get('task', entry.task)
        entry.target_variable = data.get('target_variable', entry.target_variable)

        if entry.task == 'TimeSeries':
            entry.datetime_column = data.get('datetime_column')
            entry.date_format = data.get('date_format')
            if not entry.datetime_column or not entry.date_format:
                return Response({'success': False, 'message': 'Datetime column and date format are required for time series'}, status=400)

        entry.status = 'Model Training'
        entry.save()

        task_id = train_model_task.delay(entry.id)
        return Response({'success': True, 'task_id': str(task_id)})

    @action(detail=True, methods=['post'])
    def infer(self, request, pk=None):
        entry = self.get_object()
        data = request.data

        try:
            model_path = f'models/{entry.id}.pkl'
            pipeline_path = f'pipelines/{entry.id}.pkl'
            with default_storage.open(model_path) as f:
                model = joblib.load(f)
            with default_storage.open(pipeline_path) as f:
                pl = joblib.load(f)
        except Exception:
            return Response({'success': False, 'message': 'Model files not found'}, status=404)

        if entry.task == 'TimeSeries':
            forecast_horizon = int(data.get('forecast_horizon', 1))
            prediction = model.forecast(steps=forecast_horizon)
            predictions_list = prediction.tolist() if isinstance(prediction, pd.Series) else prediction.iloc[:, 0].tolist()
            predictions_list = [round(pred, 2) for pred in predictions_list]

            if forecast_horizon == 1:
                return Response({'success': True, 'prediction': predictions_list[0]})
            else:
                plot_base64 = generate_timeseries_plot(predictions_list, forecast_horizon, entry.target_variable)
                return Response({'success': True, 'prediction': predictions_list, 'plot': plot_base64})
        else:
            input_data = data.get('data')
            if not input_data:
                return Response({'success': False, 'message': 'No data provided'}, status=400)
            
            df = pd.DataFrame([input_data])
            processed_df = pl.transform(df)
            if entry.target_variable in processed_df.columns:
                processed_df = processed_df.drop(columns=[entry.target_variable])
            
            prediction = model.predict(processed_df)
            final_prediction = prediction[0].item() if hasattr(prediction[0], 'item') else prediction[0]
            return Response({'success': True, 'prediction': final_prediction})

    @action(detail=True, methods=['get'], url_path='dataset')
    def get_dataset(self, request, pk=None):
        entry = self.get_object()
        dataset_path = f'data/{entry.id}.csv'
        if not default_storage.exists(dataset_path):
            return Response({'success': False, 'message': 'Dataset not found'}, status=404)
        with default_storage.open(dataset_path) as f:
            df = pd.read_csv(f)
        return Response({'success': True, 'data': df.to_dict('records')})

    @action(detail=True, methods=['post'], url_path='batch-predict')
    def batch_predict(self, request, pk=None):
        entry = self.get_object()
        if 'file' not in request.FILES:
            return Response({'success': False, 'message': 'No file provided'}, status=400)

        if entry.task == 'TimeSeries':
            return Response({'success': False, 'message': 'Batch prediction not supported for TimeSeries'}, status=400)

        file_obj = request.FILES['file']
        df = pd.read_csv(file_obj)

        model_path = f'models/{entry.id}.pkl'
        pipeline_path = f'pipelines/{entry.id}.pkl'
        with default_storage.open(model_path) as f:
            model = joblib.load(f)
        with default_storage.open(pipeline_path) as f:
            pl = joblib.load(f)

        processed = pl.transform(df)
        if entry.target_variable in processed.columns:
            processed = processed.drop(entry.target_variable, axis=1)

        preds = model.labels_ if hasattr(model, 'labels_') else model.predict(processed)
        df['prediction'] = preds

        csv_buffer = io.StringIO()
        df.to_csv(csv_buffer, index=False)
        response = HttpResponse(csv_buffer.getvalue(), content_type='text/csv')
        response['Content-Disposition'] = f'attachment; filename="batch_predictions_{entry.id}.csv"'
        return response

    @action(detail=True, methods=['post'])
    def share(self, request, pk=None):
        entry = self.get_object()
        email = request.data.get('email')
        if not email:
            return Response({'success': False, 'message': 'Email required'}, status=400)

        target_user = get_object_or_404(User, email=email)
        if target_user == request.user:
            return Response({'success': False, 'message': 'Cannot share with yourself'}, status=400)

        target_user.models.add(entry)
        return Response({'success': True, 'message': 'Model shared successfully'})
