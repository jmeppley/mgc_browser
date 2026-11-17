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

    # Pages below are being ported to DuckDB; until then they show a placeholder.
    # URLs take string ids (rep gene id, contig id, sample id, KO, pathway),
    # which stay the same across releases.

    # clusters and annotations
    path("reps/", views.not_ported("Gene clusters"), name="reps"),
    path("rep_abundances/", views.not_ported("Abundance download"), name="abunds"),
    # ex: /genes/gene/<rep gene id>/
    path("gene/<str:rep>/", views.not_ported("Gene cluster"), name="rep_detail"),
    # ex: /genes/ko/K02588/
    path("ko/<str:ko>/", views.not_ported("KEGG KO"), name="ko_detail"),
    # ex: /genes/path/map00910/
    path("path/<str:pathway>/", views.not_ported("KEGG pathway"), name="ko_path_detail"),

    # contigs and samples
    path("contigs/", views.not_ported("Contigs"), name="contigs"),
    # ex: /genes/contig/<contig id>/
    path("contig/<str:contig>/", views.not_ported("Contig"), name="contig_detail"),
    path("sample/<str:sample>/", views.not_ported("Sample"), name="sample_detail"),
    path("samples/", views.not_ported("Samples"), name="samples"),

    path("", views.about, name="about"),
]
