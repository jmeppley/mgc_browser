from django.urls import path

from . import views

app_name = "genes"
urlpatterns = [
    # ex: /genes/
    path("", views.IndexView.as_view(), name="index"),
    # ex: /genes/reps
    path("reps/", views.ClusterRepView.as_view(), name="reps"),
    # ex: /genes/gene/GENE/
    path("gene/<str:pk>/", views.DetailView.as_view(), name="detail"),    
    # ex: /genes/contigs/"
    path("contigs/", views.ContigsView.as_view(), name="contigs"),
    # ex: /genes/contig/CONTIG/
    path("contig/<str:pk>/", views.ContigView.as_view(), name="contig_detail"),    
    path("debug/", views.debug, name="debug"),    
]
