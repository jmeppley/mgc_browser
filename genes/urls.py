from django.urls import path

from . import views

app_name = "genes"
urlpatterns = [
    # ex: /genes/reps
    path("reps/", views.ClusterRepsTable.as_view(), name="reps"),
    path("rep_abundances/", views.AbundancesTable.as_view(), name="abunds"),
    # ex: /genes/gene/GENE/
    path("gene/<str:pk>/", views.ClusterRepView.as_view(), name="rep_detail"),
    # ex: /genes/nog/OG/
    #path("nog/<str:egg_og>/", views.ClusterRepNogView.as_view(), name="nog_detail"),
    # ex: /genes/contigs/"
    path("contigs/", views.ContigsView.as_view(), name="contigs"),
    # ex: /genes/contig/CONTIG/
    path("contig/<str:pk>/", views.ContigView.as_view(), name="contig_detail"),
    path("sample/<str:pk>/", views.SampleView.as_view(), name="sample_detail"),
    path("samples/", views.SamplesView.as_view(), name="samples"),
    path("ko/<str:pk>/", views.KeggKoView.as_view(), name="ko_detail"),
    path("path/<str:pk>/", views.KeggPathView.as_view(), name="ko_path_detail"),
    path("debug/", views.debug, name="debug"),
]
