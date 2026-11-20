from django.db import models


class Order(models.Model):
    """One row = one submission = one care plan. Everything is flat on purpose."""

    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    mrn = models.CharField(max_length=20)
    provider_name = models.CharField(max_length=200)
    provider_npi = models.CharField(max_length=20)
    primary_dx = models.CharField(max_length=20)
    additional_dx = models.TextField(blank=True)
    medication = models.CharField(max_length=200)
    medication_history = models.TextField(blank=True)
    records = models.TextField()
    care_plan = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
