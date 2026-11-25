from django.db import models


class Order(models.Model):
    """One row = one submission = one care plan. Everything is flat on purpose."""

    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    mrn = models.CharField(max_length=20)
    dob = models.CharField(max_length=20, blank=True)  # kept as text, no validation
    weight_kg = models.CharField(max_length=20, blank=True)
    allergies = models.TextField(blank=True)
    provider_name = models.CharField(max_length=200)
    provider_npi = models.CharField(max_length=20)
    primary_dx = models.CharField(max_length=20)
    additional_dx = models.TextField(blank=True)
    medication = models.CharField(max_length=200)
    medication_history = models.TextField(blank=True)
    records = models.TextField()
    care_plan = models.TextField(blank=True)
    # Which prompt and model produced care_plan, so runs can be compared later
    prompt_name = models.CharField(max_length=50, blank=True)
    prompt_version = models.CharField(max_length=20, blank=True)
    prompt_sha256 = models.CharField(max_length=64, blank=True)
    llm_model = models.CharField(max_length=100, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
