from django_filters import FilterSet, CharFilter

from .models import ClusterRep, Contig

class ClusterRepFilter(FilterSet):

    class Meta:
        model = ClusterRep
        fields = {
            'egg_og': ['iexact'],
            'egg_desc': ['icontains'],
            'kegg_ko_set__ko': ['iexact'],
            'tax_species': ['icontains','iexact'],
            'tax_genus': ['icontains','iexact'],
            'tax_family': ['icontains','iexact'],
            'tax_order': ['icontains','iexact'],
            'tax_class': ['icontains','iexact'],
            'tax_phylum': ['icontains','iexact'],
            'tax_domain': ['icontains','iexact'],
        }

