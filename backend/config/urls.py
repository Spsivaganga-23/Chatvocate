from django.conf import settings
from django.conf.urls.static import static
from django.http import FileResponse, HttpResponse
from django.urls import include, path


def frontend_index(request):
    index_file = settings.BASE_DIR / "backend" / "static" / "app" / "index.html"
    if index_file.exists():
        return FileResponse(index_file.open("rb"), content_type="text/html; charset=utf-8")
    return HttpResponse(
        "Chatvocate API is running. Start the React frontend with `npm run dev` "
        "or build it with `npm run build`.",
        content_type="text/plain; charset=utf-8",
    )


urlpatterns = [
    path("api/", include("backend.core.urls")),
    path("", frontend_index, name="frontend"),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL, document_root=settings.BASE_DIR / "backend" / "static")
