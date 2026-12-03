from django.core.validators import RegexValidator
from django.db import models


USER_ID_MAX_LENGTH = 64
USER_ID_PATTERN = rf"\A[A-Za-z0-9_-]{{1,{USER_ID_MAX_LENGTH}}}\Z"


class User(models.Model):
    id = models.CharField(primary_key=True, max_length=USER_ID_MAX_LENGTH, validators=[RegexValidator(USER_ID_PATTERN)])
    name = models.CharField(max_length=200, blank=True)
    email = models.EmailField(blank=True)
