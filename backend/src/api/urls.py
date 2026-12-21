from django.conf import settings
from django.urls import include, path

from .healthcheck import healthcheck, liveness, readiness

urlpatterns = [
    # API versionnée
    path("v1/", include("api.v1")),
    # Surveillance : appelées par l'hébergeur, sans authentification.
    path("health/", healthcheck, name="health"),
    path("ready/", readiness, name="ready"),
    path("alive/", liveness, name="alive"),
]

# Documentation interactive (Swagger) : développement uniquement. 
if settings.DEBUG:
    from drf_yasg import openapi
    from drf_yasg.views import get_schema_view
    from rest_framework import permissions

    schema_view = get_schema_view(
        openapi.Info(
            title="API de vente de tickets WiFi",
            default_version="v1",
            description="API REST de la plateforme de vente de tickets WiFi en ligne.",
        ),
        public=True,
        permission_classes=(permissions.AllowAny,),
    )
    urlpatterns.append(
        path("docs/", schema_view.with_ui("swagger", cache_timeout=0), name="docs")
    )
