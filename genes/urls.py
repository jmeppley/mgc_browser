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
    path("reps/", views.rep_search, name="reps"),
    path("rep_abundances/", views.not_ported("Abundance download"), name="abunds"),
    # ex: /genes/gene/<rep gene id>/
    path("gene/<str:rep>/", views.rep_detail, name="rep_detail"),
    # ex: /genes/ko/K02588/
    path("ko/<str:ko>/", views.not_ported("KEGG KO"), name="ko_detail"),
    # ex: /genes/path/map00910/
    path("path/<str:pathway>/", views.not_ported("KEGG pathway"), name="ko_path_detail"),

    # contigs and samples
    path("contigs/", views.not_ported("Contigs"), name="contigs"),
    # ex: /genes/contig/<contig id>/
    path("contig/<str:contig>/", views.contig_detail, name="contig_detail"),
    path("sample/<str:sample>/", views.sample_detail, name="sample_detail"),
    path("samples/", views.not_ported("Samples"), name="samples"),

    path("", views.about, name="about"),
]
