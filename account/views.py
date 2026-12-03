from django.db import transaction
from django.db.models import ProtectedError
from rest_framework import generics, status
from rest_framework.parsers import JSONParser
from rest_framework.response import Response

from .models import User
from .serializers import UserSerializer


class UserListCreateView(generics.ListCreateAPIView):
    queryset = User.objects.order_by("pk")
    serializer_class = UserSerializer
    parser_classes = [JSONParser]


class UserDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = User.objects.all()
    serializer_class = UserSerializer
    parser_classes = [JSONParser]

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.request.method in {"PUT", "PATCH", "DELETE"}:
            return queryset.select_for_update()
        return queryset

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        return super().update(request, *args, **kwargs)

    @transaction.atomic
    def destroy(self, request, *args, **kwargs):
        try:
            return super().destroy(request, *args, **kwargs)
        except ProtectedError:
            return Response({"code": "user_has_bookings"}, status=status.HTTP_409_CONFLICT)
