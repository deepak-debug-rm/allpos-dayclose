from django.urls import include, path

urlpatterns = [
    path("api/", include("dayclose.urls")),
]
