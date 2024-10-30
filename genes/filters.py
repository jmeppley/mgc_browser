from django_filters import FilterSet, CharFilter

from .models import ClusterRep, Contig

class ClusterRepFilter(FilterSet):

    class Meta:
        model = ClusterRep
        fields = {
            'egg_og': ['iexact'],
            'egg_desc': ['icontains'],
            'kegg_ko_set__ko': ['iexact'],
            'taxon__tax_species': ['icontains','iexact'],
            'taxon__tax_genus': ['icontains','iexact'],
            'taxon__tax_family': ['icontains','iexact'],
            'taxon__tax_order': ['icontains','iexact'],
            'taxon__tax_class': ['icontains','iexact'],
            'taxon__tax_phylum': ['icontains','iexact'],
            'taxon__tax_domain': ['icontains','iexact'],
        }

