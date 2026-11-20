import json

from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_POST

from .llm import generate_care_plan
from .models import Order

FIELDS = [
    "first_name", "last_name", "mrn", "provider_name", "provider_npi",
    "primary_dx", "additional_dx", "medication", "medication_history", "records",
]


def index(request):
    return render(request, "careplan/index.html")


@require_POST
def create_care_plan(request):
    data = json.loads(request.body)
    order = Order.objects.create(**{f: data.get(f, "") for f in FIELDS})
    order.care_plan = generate_care_plan(order)  # blocks until the LLM is done
    order.save()
    return JsonResponse({"id": order.id, "care_plan": order.care_plan})
