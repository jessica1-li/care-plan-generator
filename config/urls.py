from django.urls import path

from careplan import views

urlpatterns = [
    path("", views.index),
    path("api/care-plan", views.create_care_plan),
]
