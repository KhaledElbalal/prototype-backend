from rest_framework import viewsets, permissions
from .models import APIKey
from .serializers import APIKeySerializer

class APIKeyViewSet(viewsets.ModelViewSet):
    serializer_class = APIKeySerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return self.request.user.api_keys.all()

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)
