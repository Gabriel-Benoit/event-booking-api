from django.core.validators import RegexValidator
from rest_framework import serializers

from .models import USER_ID_MAX_LENGTH, USER_ID_PATTERN, User


class UserSerializer(serializers.ModelSerializer):
    id = serializers.CharField(
        max_length=USER_ID_MAX_LENGTH,
        required=False,
        trim_whitespace=False,
        validators=[RegexValidator(USER_ID_PATTERN)],
    )

    class Meta:
        model = User
        fields = ["id", "name", "email"]

    def validate_id(self, value):
        if not isinstance(self.initial_data["id"], str):
            raise serializers.ValidationError("Use a JSON string.")
        if self.instance is not None and value != self.instance.pk:
            raise serializers.ValidationError("The user ID cannot be changed.")
        return value

    def validate(self, attrs):
        if self.instance is None and "id" not in attrs:
            raise serializers.ValidationError({"id": "This field is required."})
        return attrs

    def create(self, validated_data):
        user_id = validated_data.pop("id")
        user, created = User.objects.get_or_create(pk=user_id, defaults=validated_data)
        if not created:
            raise serializers.ValidationError({"id": "A user with this ID already exists."})
        return user
