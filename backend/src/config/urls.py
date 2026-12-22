import os

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

ADMIN_URL = os.environ.get("DJANGO_ADMIN_URL", "admin/").strip("/") + "/"

urlpatterns = [
    path(ADMIN_URL, admin.site.urls),
    path("api/", include("api.urls")),
    # Page d'achat publique, ouverte depuis le portail captif.
    path("", include("sales.shop_urls")),
]

# En développement seulement, Django sert lui-même les photos de profil. En
# production, c'est le serveur web ou un stockage externe qui s'en charge.
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
