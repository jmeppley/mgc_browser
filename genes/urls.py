from django.urls import include, path

from . import views

app_name = "genes"
urlpatterns = [
    # user authentication
    #  creates:
    #    accounts/login/ [name='login']
    #    accounts/logout/ [name='logout']
    #    accounts/password_change/ [name='password_change']
    #    accounts/password_change/done/ [name='password_change_done']
    #    accounts/password_reset/ [name='password_reset']
    #    accounts/password_reset/done/ [name='password_reset_done']
    #    accounts/reset/<uidb64>/<token>/ [name='password_reset_confirm']
    #    accounts/reset/done/ [name='password_reset_complete']
    path("accounts/", include("django.contrib.auth.urls")),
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
