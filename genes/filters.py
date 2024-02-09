from django_filters import FilterSet, CharFilter

from .models import ClusterRep

class ClusterRepFilter(FilterSet):

    class Meta:
        model = ClusterRep
        fields = {
            'egg_og': ['iexact'],
            'egg_desc': ['icontains'],
            'kegg_ko_set__ko': ['iexact'],
        }


