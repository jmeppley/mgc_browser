from django.urls import path

from . import views

app_name = "genes"
urlpatterns = [
    # ex: /polls/
    path("", views.IndexView.as_view(), name="index"),
    # ex: /genes/GENE/
    path("<str:pk>/", views.DetailView.as_view(), name="detail"),    
]
