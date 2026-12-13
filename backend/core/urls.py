from django.urls import path

from .views import ChatView, HealthView, HistoryView, SectionDetailView, SectionsView


urlpatterns = [
    path("health/", HealthView.as_view(), name="health"),
    path("chat/", ChatView.as_view(), name="chat"),
    path("sections/", SectionsView.as_view(), name="sections"),
    path("sections/<str:number>/", SectionDetailView.as_view(), name="section-detail"),
    path("sessions/<str:session_id>/", HistoryView.as_view(), name="session-history"),
]
