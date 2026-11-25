import json

from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_POST

from .llm import generate_care_plan
from .models import Order

FIELDS = [
    "first_name", "last_name", "mrn", "dob", "weight_kg", "allergies", "provider_name", "provider_npi",
    "primary_dx", "additional_dx", "medication", "medication_history", "records",
]


def index(request):
    return render(request, "careplan/index.html")


@require_POST
def create_care_plan(request):
    data = json.loads(request.body)
    order = Order.objects.create(**{f: data.get(f, "") for f in FIELDS})
    # Optional: pick a prompt version per request (blank = active version in config.yaml)
    text, prompt, model = generate_care_plan(order, data.get("prompt_version") or None)  # blocks
    order.care_plan = text
    order.prompt_name, order.prompt_version, order.prompt_sha256 = prompt.name, prompt.version, prompt.sha256
    order.llm_model = model
    order.save()
    return JsonResponse({
        "id": order.id,
        "care_plan": order.care_plan,
        "prompt": prompt.label,
        "model": model,
    })
